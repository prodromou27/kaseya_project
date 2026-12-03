import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import type { Customer, HealthSummary, TrendResponse } from "../lib/types";
import { customerA, makeMe, mockFetch, page, renderApp } from "../test/utils";

const customerB: Customer = { ...customerA, id: "bbbbbbbb-0000-0000-0000-000000000002", code: "BETA", name: "Beta plc" };
const base = `/api/v1/customers/${customerA.id}`;

const health = {
  as_of: ["2026-11-13T10:00:00Z"], data_basis: ["live"], devices: 40, thresholds: {}, labels: {}, by_group: [], notes: [],
  dimensions: {
    connectivity: { seen_recently: 35, offline: 3, stale: 1, never_seen: 1 },
    disk: { ok: 30, warning: 6, critical: 2 },
    antivirus: { enabled_up_to_date: 37, disabled: 1, enabled_outdated: 2 },
    firewall: { enabled: 39, disabled: 1 },
  },
} as unknown as HealthSummary;

const trends: TrendResponse = {
  days: 7, method: "",
  points: [{
    day: "2026-11-13", as_of: "2026-11-13T10:00:00Z", source: "VSA", generation_id: "g1", data_basis: "live", devices: 40,
    software: { evaluation_id: "e", catalog_revision_ids: [], algorithm_version: "v", current: 90, outdated: 12, comparable: 102, eligible: 110, devices_with_outdated: 9 },
    os_updates: { devices_reporting: 38, devices_not_reporting: 2, devices_with_available: 20, devices_with_critical: 7 },
    health: { devices: 40, offline: 5, disk_critical: 2, antivirus: 3 },
  }],
};

function routes(opts: { superAdmin?: boolean; customers?: Customer[]; integrations?: unknown[]; approved?: number; healthFails?: boolean; noUpdateData?: boolean; status?: unknown } = {}) {
  const me = opts.superAdmin
    ? makeMe({ is_super_admin: true, memberships: [], global_capabilities: ["system.manage", "system.cross_customer"] })
    : makeMe();
  const customers = opts.customers ?? [customerA];
  return mockFetch({
    "GET /api/v1/auth/me/": { body: me },
    "GET /api/v1/customers/": { body: page(customers) },
    "GET /api/v1/integrations/": { body: page(opts.integrations ?? []) },
    "GET /api/v1/connector-hosts/": { body: { results: [], deployment: [] } },
    "GET /api/v1/mappings/": { body: { ...page([]), count: opts.approved ?? 0 } },
    [`GET ${base}/device-health/summary/`]: opts.healthFails ? { status: 503, body: { error: { code: "unavailable", message: "Health summary unavailable." } } } : { body: health },
    [`GET ${base}/trends/`]: { body: trends },
    [`GET ${base}/software/summary/`]: { body: { unique_assets_with_outdated: 19, totals: { outdated: 24 }, comparable_installations: 202, eligible_installations: 210 } },
    [`GET ${base}/os-updates/summary/`]: { body: { devices_total: 40, devices_reporting_updates: opts.noUpdateData ? 0 : 38, devices_by_severity: { Critical: 17 } } },
    [`GET ${base}/datasets/`]: { body: [] },
    [`GET ${base}/`]: { body: customers[0] },
    [`GET ${base}/operations-summary/`]: { body: {
      kpis: { devices: 40, online: 35, offline: 5, patch_compliance_pct: 90, patch_target_pct: 95, failed_patch_devices: 0, new_devices_30d: 1 },
      update_status: { os: { compliant: 36, missing_critical: 0, missing_other: 2, not_reporting: 2 }, third_party: { current: 1, outdated: 0, unknown: 0 } },
      compliance_trend: [], top_errors: [], sites: [],
    } },
    [`GET ${base}/issues/`]: { body: { issues: [], computed_at: "2026-12-03T10:00:00Z" } },
    [`GET ${base}/reports/`]: { body: page([]) },
    ...(opts.status ? { "GET /api/v1/system/status/": { body: opts.status } } : {}),
  } as never);
}

// OPS-03: the six figure tiles moved off the dashboard (it shows the Operations dashboard); they remain on the
// customer's Summary tab, so these checks run there.
const summaryTab = `/customers/${customerA.id}`;

describe("dashboard", () => {
  it("keeps failed health data visible as an error and unknown counts", async () => {
    routes({ healthFails: true });
    renderApp(summaryTab);
    const summary = await screen.findByRole("region", { name: "Summary" });
    expect(within(summary).getByRole("alert")).toHaveTextContent("Health summary unavailable.");
    expect(within(summary).getByRole("link", { name: /^Devices/ })).toHaveTextContent("—");
    expect(within(summary).getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("does not display zero missing updates when no devices reported evidence", async () => {
    routes({ noUpdateData: true });
    renderApp(summaryTab);
    const summary = await screen.findByRole("region", { name: "Summary" });
    expect(within(summary).getByRole("link", { name: /Critical updates/ })).toHaveTextContent("—of 0 devices reporting");
  });
  it("shows headline numbers that link to their pages", async () => {
    routes();
    renderApp(summaryTab);
    const summary = await screen.findByRole("region", { name: "Summary" });
    const offline = within(summary).getByRole("link", { name: /Offline \/ stale/ });
    expect(offline).toHaveTextContent("5");
    expect(offline).toHaveAttribute("href", "/device-health?connectivity=offline,stale,never_seen");
    // Current customer totals differ from the last single-source historical point (7 and 9).
    expect(within(summary).getByRole("link", { name: /Critical updates/ })).toHaveTextContent("17of 38 devices reporting");
    expect(within(summary).getByRole("link", { name: /Outdated software/ })).toHaveTextContent("19");
    expect(within(summary).getByRole("link", { name: /Outdated software/ })).toHaveAttribute("href", "/software?state=outdated");
    expect(within(summary).getByRole("link", { name: /Antivirus issues/ })).toHaveTextContent("3");
  });

  it("shows the user's role instead of capability codes", async () => {
    routes();
    renderApp("/");
    expect(await screen.findByText("Engineer")).toBeInTheDocument();
    expect(screen.queryByText(/customer\.export/)).not.toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Setup checklist" })).not.toBeInTheDocument();
  });

  it("lets a multi-customer user pick a customer in place", async () => {
    routes({ customers: [customerA, customerB] });
    renderApp("/assets");
    const list = await screen.findByRole("list", { name: "Customers" });
    await userEvent.click(within(list).getByRole("button", { name: /BETA/ }));
    expect(screen.getByLabelText("Customer")).toHaveValue(customerB.id);
  });

  it("asks a super admin to connect VSA until data can flow", async () => {
    routes({ superAdmin: true, customers: [] });
    renderApp("/");
    const card = await screen.findByRole("region", { name: "Get started" });
    expect(card).toHaveTextContent("Connect VSA X to get started");
    expect(within(card).getByRole("link", { name: "Connect VSA" })).toHaveAttribute("href", "/setup");
  });

  it("shows a super admin a system problem and the status page explains it", async () => {
    const status = {
      generated_at: "2026-11-15T10:00:00Z", level: "error", worker: { checked: true, answering: 0 },
      queue: { queued_stuck: 1, running_long: 0, oldest_queued_minutes: 22 },
      syncs_24h: { by_state: { queued: 1, completed: 3 }, errors: {} }, stale_sources: [{ customer: "ACME", integration: "VSA", as_of: null }],
      exports_24h: 2, failed_logins_24h: 0,
      findings: [
        { level: "error", code: "worker_down", message: "No background worker answered: syncs and reports cannot run." },
        { level: "warn", code: "data_stale", message: "1 customer source(s) older than 26 h or never synced." },
      ],
    };
    routes({ superAdmin: true, approved: 1, status,
      integrations: [{ id: "i", name: "VSA", provider: "vsa_x", is_fixture: false, credential_configured: true, last_test_outcome: "ok", enabled: true }] });
    renderApp("/");
    const banner = await screen.findByRole("alert", { name: "System problem" });
    expect(banner).toHaveTextContent("No background worker answered");
    await userEvent.click(within(banner).getByRole("link", { name: "Open system status" }));
    expect(await screen.findByRole("region", { name: "Overall status" })).toHaveTextContent("Problem");
    expect(screen.getByRole("list", { name: "Findings" })).toHaveTextContent("older than 26 h");
    expect(screen.getByText("22 min")).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Out-of-date data" })).toHaveTextContent("ACME via VSA · never synced");
  });

  it("hides the call to action once VSA is connected", async () => {
    routes({
      superAdmin: true,
      approved: 1,
      integrations: [{ id: "i", name: "VSA", provider: "vsa_x", is_fixture: false, credential_configured: true, last_test_outcome: "ok", enabled: true }],
    });
    renderApp("/");
    expect(await screen.findByRole("region", { name: "Key figures" })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Get started" })).not.toBeInTheDocument();
  });

  it("exposes engineer workflows in searchable sections and retains role restrictions", async () => {
    routes();
    renderApp("/");
    const nav = await screen.findByRole("navigation", { name: "Main" });
    for (const label of ["Dashboards", "Patching", "Devices", "Sites & groups", "Reports", "Group moves", "Rings"]) {
      expect(within(nav).getByRole("link", { name: label })).toBeInTheDocument();
    }
    expect(within(nav).queryByRole("link", { name: "Settings" })).not.toBeInTheDocument(); // not a super admin
    await userEvent.type(within(nav).getByRole("combobox", { name: "Search everything" }), "onboarding");
    expect(within(screen.getByRole("listbox", { name: "Search results" })).getByRole("option", { name: /Onboarding check/ })).toBeInTheDocument();
  });
});
