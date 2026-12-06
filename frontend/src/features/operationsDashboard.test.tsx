import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import type { Issue, OperationsSummary } from "../lib/types";
import { customerA, makeMe, mockFetch, page, renderApp } from "../test/utils";

const base = `/api/v1/customers/${customerA.id}`;

function summary(over: Partial<OperationsSummary["kpis"]> = {}): OperationsSummary {
  return {
    kpis: { devices: 40, online: 35, offline: 5, patch_compliance_pct: 82.5, patch_target_pct: 95, failed_patch_devices: 3, new_devices_30d: 4, ...over },
    update_status: { os: { compliant: 33, missing_critical: 2, missing_other: 3, not_reporting: 2 }, third_party: { current: 90, outdated: 12, unknown: 8 } },
    compliance_trend: [{ day: "2026-12-01", pct: 80 }, { day: "2026-12-02", pct: 81.2 }, { day: "2026-12-03", pct: 82.5 }],
    top_errors: [{ kind: "os", message: "Cumulative Update for Windows (KB…) failed with error 0x80070643", count: 6 }],
    sites: [
      { instance_id: "i1", site_external_id: "5", site_name: "Head office", devices: 30, low_disk: 2, not_seen: 3, no_group: 0, issues: 4 },
      { instance_id: "i1", site_external_id: "", site_name: "", devices: 2, low_disk: 0, not_seen: 2, no_group: 2, issues: 2 },
    ],
  };
}

const issue = (over: Partial<Issue>): Issue => ({
  key: "low_disk", category: "health", title: "Low disk space", devices: 2, since: "2026-12-01T08:00:00Z",
  link: "/device-health?disk=warning,critical", action_label: "Open devices", acknowledged: false, snoozed_until: null, ...over,
});

const ISSUES: Issue[] = [
  issue({ key: "patch_errors:os", category: "patching", title: "OS patch errors in the last 7 days", devices: 3, link: "/patching/errors?kind=os&days=7", action_label: "Review errors" }),
  issue({}),
  issue({ key: "wrong_group", category: "placement", title: "Devices in the wrong group", devices: 7, link: "/group-moves?tab=placement", action_label: "Plan moves" }),
  issue({ key: "not_seen", title: "Devices not seen recently", devices: 5, acknowledged: true }),
];

function routes(opts: { data?: OperationsSummary; issues?: Issue[] } = {}) {
  window.sessionStorage.setItem("okp.selectedCustomer", customerA.id);
  const acked = new Set<string>(); // like the server: an acknowledgement is remembered
  return mockFetch({
    "GET /api/v1/auth/me/": { body: makeMe() },
    "GET /api/v1/customers/": { body: page([customerA]) },
    [`GET ${base}/operations-summary/`]: { body: opts.data ?? summary() },
    [`GET ${base}/issues/`]: () => ({ body: {
      issues: (opts.issues ?? ISSUES).map((i) => (acked.has(i.key) ? { ...i, acknowledged: true } : i)), computed_at: "2026-12-03T10:00:00Z",
    } }),
    [`POST ${base}/issues/acknowledge/`]: (init?: RequestInit) => {
      acked.add(JSON.parse(String(init?.body)).key);
      return { body: { key: "low_disk", state: "acknowledged" } };
    },
    [`POST ${base}/issues/snooze/`]: { body: { key: "low_disk", state: "snoozed" } },
    [`GET ${base}/datasets/`]: { body: [] },
    [`GET ${base}/trends/`]: { body: { days: 30, method: "", points: [] } },
  } as never);
}

describe("operations dashboard (OPS-03)", () => {
  it("kpi tiles link to their devices", async () => {
    routes();
    renderApp("/");
    const kpis = await screen.findByRole("region", { name: "Key figures" });
    const devices = within(kpis).getByRole("link", { name: /Devices/ });
    expect(devices).toHaveAttribute("href", "/assets");
    expect(devices).toHaveTextContent("40");
    expect(devices).toHaveTextContent("35 online · 5 offline");
    expect(within(kpis).getByRole("link", { name: /Failed patches/ })).toHaveAttribute("href", "/patching/errors?days=7");
    expect(within(kpis).getByRole("link", { name: /New in 30 days/ })).toHaveTextContent("4");
  });

  it("patch compliance below target shows a warning icon", async () => {
    routes();
    renderApp("/");
    const kpis = await screen.findByRole("region", { name: "Key figures" });
    const tile = within(kpis).getByRole("link", { name: /Patch compliance/ });
    expect(tile).toHaveTextContent("82.5%");
    expect(tile).toHaveTextContent("target 95%");
    expect(within(tile).getByRole("img", { name: "Below target" })).toBeInTheDocument();
  });

  it("patch compliance without data shows a dash, not 0%", async () => {
    routes({ data: summary({ patch_compliance_pct: null }) });
    renderApp("/");
    const kpis = await screen.findByRole("region", { name: "Key figures" });
    expect(within(kpis).getByRole("link", { name: /Patch compliance/ })).toHaveTextContent("—");
  });

  it("alerts tabs filter by category", async () => {
    routes();
    renderApp("/");
    const alerts = await screen.findByRole("region", { name: "Alerts" });
    await within(alerts).findByText("Low disk space");
    expect(within(alerts).getAllByRole("listitem")).toHaveLength(3); // the acknowledged one is hidden
    await userEvent.click(within(alerts).getByRole("tab", { name: /Placement/ }));
    expect(within(alerts).getAllByRole("listitem").map((li) => li.textContent)).toEqual([expect.stringContaining("Devices in the wrong group")]);
    expect(within(alerts).getByRole("link", { name: "Plan moves" })).toHaveAttribute("href", "/group-moves?tab=placement");
  });

  it("with two sources a site link names its source", async () => {
    const data = summary();
    data.sites = [
      { ...data.sites[0]!, instance_id: "i1" },
      { ...data.sites[0]!, instance_id: "i2", site_name: "Warehouse" },
    ];
    routes({ data });
    renderApp("/");
    const sites = await screen.findByRole("region", { name: "Sites needing attention" });
    expect(within(sites).getByRole("link", { name: "Head office" })).toHaveAttribute("href", "/assets?site=5&instance=i1");
    expect(within(sites).getByRole("link", { name: "Warehouse" })).toHaveAttribute("href", "/assets?site=5&instance=i2");
  });

  it("alert tabs work with the arrow keys and name their panel", async () => {
    routes();
    renderApp("/");
    const alerts = await screen.findByRole("region", { name: "Alerts" });
    await within(alerts).findByText("Low disk space");
    const all = within(alerts).getByRole("tab", { name: /All/ });
    expect(all).toHaveAttribute("tabindex", "0");
    expect(within(alerts).getByRole("tab", { name: /Patching/ })).toHaveAttribute("tabindex", "-1");
    all.focus();
    await userEvent.keyboard("{ArrowRight}");
    const patching = within(alerts).getByRole("tab", { name: /Patching/ });
    expect(patching).toHaveFocus();
    expect(patching).toHaveAttribute("aria-selected", "true");
    const panel = within(alerts).getByRole("tabpanel");
    expect(patching.getAttribute("aria-controls")).toBe(panel.id);
    expect(panel).toHaveAttribute("aria-labelledby", patching.id);
    await userEvent.keyboard("{End}");
    expect(within(alerts).getByRole("tab", { name: /Placement/ })).toHaveFocus();
  });

  it("acknowledge posts and hides the alert", async () => {
    const { calls } = routes();
    renderApp("/");
    const alerts = await screen.findByRole("region", { name: "Alerts" });
    await within(alerts).findByText("Low disk space");
    await userEvent.click(within(alerts).getByRole("button", { name: "Low disk space options" }));
    await userEvent.click(within(alerts).getByRole("menuitem", { name: "Acknowledge" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url === `${base}/issues/acknowledge/`)).toBe(true));
    const post = calls.find((c) => c.url === `${base}/issues/acknowledge/`);
    expect(JSON.parse(String(post?.init?.body))).toEqual({ key: "low_disk" });
    await waitFor(() => expect(within(alerts).queryByText("Low disk space")).not.toBeInTheDocument());
  });

  it("snooze posts 7 days", async () => {
    const { calls } = routes();
    renderApp("/");
    const alerts = await screen.findByRole("region", { name: "Alerts" });
    await within(alerts).findByText("Low disk space");
    await userEvent.click(within(alerts).getByRole("button", { name: "Low disk space options" }));
    await userEvent.click(within(alerts).getByRole("menuitem", { name: "Snooze 7 days" }));
    await waitFor(() => expect(calls.some((c) => c.url === `${base}/issues/snooze/`)).toBe(true));
    expect(JSON.parse(String(calls.find((c) => c.url === `${base}/issues/snooze/`)?.init?.body))).toEqual({ key: "low_disk", days: 7 });
  });

  it("hidden alerts can be shown again", async () => {
    routes();
    renderApp("/");
    const alerts = await screen.findByRole("region", { name: "Alerts" });
    await userEvent.click(await within(alerts).findByRole("button", { name: "Show 1 hidden" }));
    expect(within(alerts).getByText("Devices not seen recently")).toBeInTheDocument();
  });

  it("charts have a table view", async () => {
    routes();
    renderApp("/");
    const status = await screen.findByRole("region", { name: "Update status" });
    const table = within(status).getByRole("table", { name: "OS update status" });
    expect(within(table).getByRole("row", { name: /Missing critical/ })).toHaveTextContent("2");
    // "Up to date" and "Not reporting" have no list of their own: no link that would open the available updates.
    expect(within(table).queryByRole("link", { name: "Up to date" })).not.toBeInTheDocument();
    expect(within(table).queryByRole("link", { name: "Not reporting" })).not.toBeInTheDocument();
    expect(within(table).getByRole("link", { name: "Missing critical" })).toHaveAttribute("href", "/windows-updates?state=available&severity=Critical");
    await userEvent.click(within(status).getByRole("button", { name: "Third-party" }));
    expect(within(within(status).getByRole("table", { name: "Third-party update status" })).getByRole("row", { name: /Outdated/ })).toHaveTextContent("12");
    await userEvent.click(within(status).getByRole("button", { name: "Show trend as table" }));
    const trend = within(status).getByRole("table", { name: "Patch compliance, last 30 days" });
    expect(within(trend).getAllByRole("row")).toHaveLength(4); // header + 3 days
  });

  it("no devices shows the empty state", async () => {
    routes({ data: { ...summary({ devices: 0, online: 0, offline: 0, patch_compliance_pct: null, failed_patch_devices: 0, new_devices_30d: 0 }), sites: [], top_errors: [], compliance_trend: [] }, issues: [] });
    renderApp("/");
    expect(await screen.findByText(/No devices yet/)).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Alerts" })).not.toBeInTheDocument();
  });

  it("sites link to their devices and top errors link to the failures page", async () => {
    routes();
    renderApp("/");
    const sites = await screen.findByRole("region", { name: "Sites needing attention" });
    expect(within(sites).getByRole("link", { name: "Head office" })).toHaveAttribute("href", "/assets?site=5");
    // Devices without a site open filtered to exactly those, not the whole list.
    expect(within(sites).getByRole("link", { name: "(no site)" })).toHaveAttribute("href", "/assets?site=__none__");
    const errors = screen.getByRole("region", { name: "Top patch errors" });
    expect(within(errors).getByText(/0x80070643/)).toBeInTheDocument();
    expect(within(errors).getByRole("link", { name: "View details" })).toHaveAttribute("href", "/patching/errors?days=7");
  });
});
