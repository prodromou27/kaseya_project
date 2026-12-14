import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import type { PatchingOverview, PendingDevice } from "../lib/types";
import { customerA, makeMe, mockFetch, page, renderApp } from "../test/utils";

const base = `/api/v1/customers/${customerA.id}`;

const row = (key: string, label: string, pct: number | null) => ({
  key, label, devices: 10, up_to_date: 6, pending: 2, failed: 1, not_reporting: 1, compliance_pct: pct,
});

function overview(over: Partial<PatchingOverview> = {}): PatchingOverview {
  return {
    kpis: { devices: 40, reporting: 36, up_to_date: 28, pending: 6, failed: 2, not_reporting: 4, compliance_pct: 80.6, target_pct: 95, reboot_required: null },
    reboot_note: "Not available: VSA X documents no reboot-required field that the portal collects.",
    trend: [{ day: "2026-12-02", pct: 79 }, { day: "2026-12-03", pct: 80.6 }],
    ring_field: "Patch Ring",
    breakdown: {
      site: [row("5", "Head office", 70), row("6", "Branch", 90)],
      group: [row("51", "Workstations", 75)],
      policy: [row("Default", "Default", 80)],
      ring: [row("Ring 0", "Ring 0", 95)],
    },
    ...over,
  };
}

const PENDING: PendingDevice[] = [
  { asset_id: "a1", hostname: "PC1", site_name: "Head office", group_external_id: "51", group_name: "Workstations", available: 3, critical: 1, important: 2, oldest_release: "2026-10-14", age_days: 51, kbs: ["KB5099002", "KB5099001"] },
];

function routes(opts: { data?: PatchingOverview } = {}) {
  window.sessionStorage.setItem("okp.selectedCustomer", customerA.id);
  return mockFetch({
    "GET /api/v1/auth/me/": { body: makeMe() },
    "GET /api/v1/customers/": { body: page([customerA]) },
    [`GET ${base}/patching-overview/`]: { body: opts.data ?? overview() },
    [`GET ${base}/os-updates/pending/`]: { body: page(PENDING) },
    [`GET ${base}/patch-failures/groups/`]: { body: { days: 14, window_days: 30, groups: [], coverage: { devices: 40, notifications_collected: 40, notifications: 0, notifications_enabled: true } } },
    [`GET ${base}/patch-failures/summary/`]: { body: { days: 14, window_days: 30, failures: 0, devices_affected: 0, by_kind: { os: 0, third_party: 0 }, devices_by_kind: { os: 0, third_party: 0 }, by_day: [], top_devices: [], top_messages: [], by_policy: [], coverage: { devices: 0, notifications_collected: 0 }, note: "" } },
    [`GET ${base}/patch-failures/`]: { body: page([]) },
    [`GET ${base}/assets/facets/`]: { body: { os: [] } },
    [`GET ${base}/datasets/`]: { body: [] },
    [`GET ${base}/saved-views/`]: { body: page([]) },
  } as never);
}

describe("patching area (PAT-05)", () => {
  it("overview shows the key figures with reboot required not available", async () => {
    routes();
    renderApp("/patching");
    const kpis = await screen.findByRole("region", { name: "Patching key figures" });
    const compliance = within(kpis).getByRole("link", { name: /Compliance/ });
    expect(compliance).toHaveTextContent("80.6%");
    expect(within(compliance).getByRole("img", { name: "Below target" })).toBeInTheDocument();
    expect(within(kpis).getByRole("link", { name: /Pending/ })).toHaveAttribute("href", "/patching/pending");
    expect(within(kpis).getByRole("link", { name: /Failed/ })).toHaveAttribute("href", "/patching/errors?days=7");
    // How the tiles relate to the compliance figure is said on the page.
    expect(screen.getByText(/Each device is counted in one tile/)).toHaveTextContent("failed devices included");
    const reboot = within(kpis).getByRole("link", { name: /Reboot required/ });
    expect(reboot).toHaveTextContent("—");
    expect(reboot).toHaveTextContent("needs the Patch state script");
    expect(reboot).toHaveAttribute("href", "/patching/status");
  });

  it("breakdown switches between site, group, ring and policy with links to pending devices", async () => {
    routes();
    renderApp("/patching");
    const widget = await screen.findByRole("region", { name: "Compliance by" });
    const table = within(widget).getByRole("table", { name: "Compliance by site" });
    expect(within(table).getByRole("link", { name: "Head office" })).toHaveAttribute("href", "/patching/pending?site=5");
    expect(within(table).getByRole("row", { name: /Head office/ })).toHaveTextContent("70%");
    await userEvent.click(within(widget).getByRole("button", { name: "Group" }));
    expect(within(within(widget).getByRole("table", { name: "Compliance by group" })).getByRole("link", { name: "Workstations" })).toHaveAttribute("href", "/patching/pending?group_id=51");
    await userEvent.click(within(widget).getByRole("button", { name: "Ring" }));
    expect(within(widget).getByRole("table", { name: "Compliance by ring" })).toHaveTextContent("Ring 0");
    await userEvent.click(within(widget).getByRole("button", { name: "Policy" }));
    expect(within(widget).getByRole("table", { name: "Compliance by policy" })).toHaveTextContent("Default");
  });

  it("ring breakdown explains how to set the ring field when none is set", async () => {
    routes({ data: overview({ ring_field: "", breakdown: { ...overview().breakdown, ring: [] } }) });
    renderApp("/patching");
    const widget = await screen.findByRole("region", { name: "Compliance by" });
    await userEvent.click(within(widget).getByRole("button", { name: "Ring" }));
    expect(within(widget).getByText(/No ring custom field is set/)).toBeInTheDocument();
  });

  it("trend has a table view", async () => {
    routes();
    renderApp("/patching");
    const trend = await screen.findByRole("region", { name: "Compliance trend" });
    await userEvent.click(within(trend).getByRole("button", { name: "Show trend as table" }));
    expect(within(within(trend).getByRole("table", { name: "Patch compliance, last 30 days" })).getAllByRole("row")).toHaveLength(3);
  });

  it("pending lists devices with age and KBs and puts the severity in the URL", async () => {
    const { calls } = routes();
    renderApp("/patching/pending?site=5");
    const table = await screen.findByRole("table", { name: "Devices with pending updates" });
    const pc1 = within(table).getByRole("row", { name: /PC1/ });
    expect(pc1).toHaveTextContent("51 days");
    expect(pc1).toHaveTextContent("KB5099002");
    expect(within(pc1).getByRole("link", { name: "PC1" })).toHaveAttribute("href", "/assets/a1");
    await userEvent.selectOptions(screen.getByLabelText("Severity"), "Critical");
    await waitFor(() => expect(calls.some((c) => c.url.startsWith(`${base}/os-updates/pending/`) && c.url.includes("severity=Critical") && c.url.includes("site=5"))).toBe(true));
  });

  it("the patching pages are in the menu", async () => {
    routes();
    renderApp("/patching");
    await screen.findByRole("region", { name: "Patching key figures" });
    const tabs = screen.getByRole("navigation", { name: "Patching pages" });
    for (const [name, href] of [["Overview", "/patching"], ["Errors", "/patching/errors"], ["Pending", "/patching/pending"], ["Policies", "/patch-policies"], ["Windows updates", "/windows-updates"], ["Third-party", "/software?view=third-party"]]) {
      expect(within(tabs).getByRole("link", { name })).toHaveAttribute("href", href);
    }
    expect(within(tabs).getByRole("link", { name: "Overview" })).toHaveAttribute("aria-current", "page");
  });

  it("the old patch failures tab opens the errors page with its filters", async () => {
    const { calls } = routes();
    renderApp("/patch-policies?tab=failures&kind=os&days=7");
    expect(await screen.findByRole("heading", { level: 1, name: "Patch errors" })).toBeInTheDocument();
    // The old tab was the failure list: it opens "All failures", so saved views and policy filters keep working.
    expect(await screen.findByRole("button", { name: "All failures" })).toHaveAttribute("aria-pressed", "true");
    await waitFor(() => expect(calls.some((c) => c.url.startsWith(`${base}/patch-failures/?`))).toBe(true));
    const req = calls.find((c) => c.url.startsWith(`${base}/patch-failures/?`))?.url ?? "";
    expect(req).toContain("kind=os");
    expect(req).toContain("days=7");
    expect(req).not.toContain("tab=");
  });
});
