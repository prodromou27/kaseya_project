import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { customerA, makeMe, mockFetch, page, renderApp } from "../test/utils";
import type { PolicyStatusBody, PolicyStatusDevice, PolicyStatusRow } from "./policies/PolicyStatus";

const base = `/api/v1/customers/${customerA.id}`;

const row = (over: Partial<PolicyStatusRow>): PolicyStatusRow => ({
  key: "policy:301", policy_id: "301", name: "WS weekly", devices: 2, offline_7d: 0, missing_critical: 0, missing_important: 0,
  up_to_date: 2, data_collected: 2, not_collected: 0, last_install: "2026-11-30", no_install_30d: 0, failures_7d: 0,
  failed_devices_7d: 0, failures_30d: 0, off_baseline: 0, verdict: "healthy", verdict_label: "Healthy", reasons: [],
  configuration: { status: "collected", name: "WS weekly", schedule: { FrequencyInterval: { Text: "Weekly" } }, reboot_option: "DO_NOT_REBOOT",
    automatic_update: null, os_rules: 1, software_rules: 2, changed_since_previous: false },
  oldest_read_at: new Date(Date.now() - 3600_000).toISOString(),
  ...over,
});

const body: PolicyStatusBody = {
  devices: 5,
  policies: [
    row({ verdict: "at_risk", verdict_label: "At risk", missing_critical: 1, up_to_date: 1, reasons: ["1 device missing Critical OS updates"],
      configuration: { status: "collected", name: "WS weekly", schedule: null, reboot_option: null, automatic_update: null, os_rules: 1, software_rules: 0, changed_since_previous: true } }),
    row({ key: "policy:303", policy_id: "303", name: "Quiet", devices: 1, up_to_date: 1, data_collected: 1 }),
    row({ key: "explicit_none", policy_id: "", name: "No policy (explicitly configured)", devices: 1, verdict: "no_policy", verdict_label: "No policy", configuration: null }),
  ],
  verdict_counts: { at_risk: 1, attention: 0, not_enough_data: 0, healthy: 1, no_policy: 1, unknown: 0 },
  verdict_labels: { at_risk: "At risk", attention: "Attention", not_enough_data: "Not enough data", healthy: "Healthy", no_policy: "No policy", unknown: "Unknown" },
  thresholds: { offline_days: 7, no_install_days: 30, failure_days: 7, failure_share: 20 },
  note: "Status is derived from what VSA X reports per device.",
};

const pc1: PolicyStatusDevice = {
  asset_id: "a1", hostname: "PC1", site_name: "HQ", group_name: "Workstations", update_data: "collected", missing_critical: 1,
  missing_important: 0, up_to_date: false, last_install: "2026-11-30", no_install_30d: false, last_seen_online: "2026-12-02T08:00:00Z",
  offline_7d: false, failures_7d: 0, failures_30d: 0, off_baseline: false,
};

function routes() {
  window.sessionStorage.setItem("okp.selectedCustomer", customerA.id);
  return mockFetch({
    "GET /api/v1/auth/me/": { body: makeMe() },
    "GET /api/v1/customers/": { body: page([customerA]) },
    [`GET ${base}/patch-policies/status/`]: { body },
    [`GET ${base}/patch-policies/status-devices/`]: { body: page([pc1]) },
  } as never);
}

const sixDaysAgo = new Date(Date.now() - 6 * 86400_000).toISOString();
const stale = { ...body, policies: [...body.policies, row({ key: "not_reported", policy_id: "", name: "No Patch Management entry reported", devices: 673, verdict: "unknown", verdict_label: "Unknown", configuration: null, oldest_read_at: sixDaysAgo })] };

function staleRoutes(canSync: boolean) {
  window.sessionStorage.setItem("okp.selectedCustomer", customerA.id);
  const customer = { ...customerA, my_capabilities: canSync ? [...customerA.my_capabilities, "customer.sync"] : customerA.my_capabilities };
  return mockFetch({
    "GET /api/v1/auth/me/": { body: makeMe() },
    "GET /api/v1/customers/": { body: page([customer]) },
    [`GET ${base}/patch-policies/status/`]: { body: stale },
    [`POST ${base}/patch-policies/re-read/`]: { status: 202, body: { devices: 673, sync_run_ids: ["r1"], detail: "Their policies are read on this sync." } },
  } as never);
}

describe("policy reads that may be out of date (NOT-EMPTY)", () => {
  it("shows how old each row's policy reads are and re-reads a row", async () => {
    const { calls } = staleRoutes(true);
    renderApp("/patch-policies");
    const table = await screen.findByRole("table", { name: "Patch policy status" });
    expect(within(table).getByText("Policies read 6 days ago")).toBeInTheDocument();
    expect(within(table).getAllByText("Policies read today").length).toBeGreaterThan(0);
    // Only the stale row offers a re-read (getByRole fails if there is more than one).
    await userEvent.click(within(table).getByRole("button", { name: "Re-read now: No Patch Management entry reported" }));
    const post = calls.find((c) => c.method === "POST");
    expect(JSON.parse(String(post?.init?.body))).toEqual({ policy: "not_reported" });
    expect(await within(table).findByRole("status")).toHaveTextContent("673 devices are read again on the sync that just started.");
  });

  it("does not offer a re-read without the sync permission", async () => {
    staleRoutes(false);
    renderApp("/patch-policies");
    const table = await screen.findByRole("table", { name: "Patch policy status" });
    expect(within(table).getByText("Policies read 6 days ago")).toBeInTheDocument();
    expect(within(table).queryByRole("button", { name: /Re-read now/ })).not.toBeInTheDocument();
  });
});

describe("patch policy status", () => {
  it("opens first and shows a verdict with its reasons per policy", async () => {
    routes();
    renderApp("/patch-policies");
    const table = await screen.findByRole("table", { name: "Patch policy status" });
    expect(screen.getByRole("tab", { name: "Policy status" })).toHaveAttribute("aria-selected", "true");
    expect(within(table).getByText("At risk")).toBeInTheDocument();
    expect(within(table).getByText("1 device missing Critical OS updates")).toBeInTheDocument();
    expect(within(table).getByText("changed since previous sync")).toBeInTheDocument();
    expect(within(table).getByText(/schedule Weekly · reboot: do not reboot · 1 OS \/ 2 software rules/)).toBeInTheDocument();
    expect(within(table).getByText("No policy (explicitly configured)")).toBeInTheDocument();
    expect(screen.getByText(/derived from what VSA X reports/)).toBeInTheDocument();
  });

  it("drills into the devices missing Critical updates", async () => {
    const { calls } = routes();
    renderApp("/patch-policies");
    await userEvent.click(await screen.findByRole("button", { name: "1 devices missing Critical updates on WS weekly" }));
    const devices = await screen.findByRole("table", { name: "Devices on WS weekly" });
    expect(within(devices).getByRole("link", { name: "PC1" })).toHaveAttribute("href", "/assets/a1");
    expect(within(devices).getByText("1 Critical")).toBeInTheDocument();
    const url = calls.filter((c) => c.url.includes("status-devices")).at(-1)?.url ?? "";
    expect(url).toContain("policy=policy%3A301");
    expect(url).toContain("issue=missing_critical");
  });
});
