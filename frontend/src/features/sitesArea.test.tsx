import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { HierarchyResponse, NodeCounts } from "../lib/types";
import { customerA, makeMe, mockFetch, page, renderApp } from "../test/utils";

const base = `/api/v1/customers/${customerA.id}`;
const counts = (o: Partial<NodeCounts> = {}): NodeCounts => ({
  devices: 4, stale: 0, never_seen: 0, agent_not_installed: 0, no_network_data: 0, no_update_data: 0,
  offline: 0, low_disk: 0, patch_known: 0, patch_compliant: 0, patch_failed: 0, wrong_placement: null, ...o,
});
const group = counts({ devices: 4, offline: 2, stale: 1, never_seen: 1, low_disk: 3, patch_known: 4, patch_compliant: 3, patch_failed: 1, wrong_placement: 2 });
const tree: HierarchyResponse = {
  as_of: ["2026-12-04T09:00:00Z"], data_basis: ["fixture"], hierarchy_status: ["collected"], devices_without_asset: 0,
  stale_days: 7, unassigned: counts({ devices: 0 }), note: "",
  organizations: [{
    external_id: "1001", name: "Demo Org A", instance_id: "i1", source: "VSA", counts: group,
    sites: [{ external_id: "2001", name: "HQ", counts: group,
      groups: [{ external_id: "20011", name: "Workstations", is_active: true, is_onboarding: true, counts: group }] }],
  }],
};
const overview = {
  kpis: { devices: 4, reporting: 4, up_to_date: 3, pending: 0, failed: 1, not_reporting: 0, compliance_pct: 75, target_pct: 95, reboot_required: null },
  reboot_note: "", trend: [], ring_field: "Patch Ring",
  breakdown: { site: [], group: [], policy: [], ring: [
    { key: "Ring 0", label: "Ring 0", devices: 1, up_to_date: 1, pending: 0, failed: 0, not_reporting: 0, compliance_pct: 100 },
    { key: "Ring 1", label: "Ring 1", devices: 3, up_to_date: 2, pending: 0, failed: 1, not_reporting: 0, compliance_pct: 66.7 },
  ] },
};
const net = {
  instance_id: "i1", group: { external_id: "20011", name: "Workstations", is_active: true, site_external_id: "2001", organization_external_id: "1001" },
  group_listed: true, as_of: ["2026-12-04T09:00:00Z"], data_basis: ["fixture"],
  counts: { devices: 4, with_reported_addresses: 4, network_not_collected: 0, multi_adapter: 0 },
  subnets: [], addresses_without_derived_subnet: {}, duplicate_ips: [], mac_reuse: [], gateways: [], dns_servers: [], public_ips: [],
  devices: [], note: "Reported adapter data.", flags_note: "",
};

function routes() {
  window.sessionStorage.setItem("okp.selectedCustomer", customerA.id);
  return mockFetch({
    "GET /api/v1/auth/me/": { body: makeMe() },
    "GET /api/v1/customers/": { body: page([customerA]) },
    [`GET ${base}/datasets/`]: { body: [] },
    [`GET ${base}/hierarchy/`]: { body: tree },
    [`GET ${base}/groups/20011/network/`]: { body: net },
    [`GET ${base}/groups/20011/settings/`]: { body: { is_onboarding: true } },
    [`GET ${base}/group-suggestions/`]: { body: page([]) },
    [`GET ${base}/patching-overview/`]: { body: overview },
    [`GET ${base}/expected-subnets/`]: { body: [] },
  } as never);
}

describe("sites & groups area (SIT-02)", () => {
  it("opens on the hierarchy with health columns that link to the matching devices", async () => {
    routes();
    renderApp("/groups");
    expect(await screen.findByRole("heading", { name: "Sites & groups" })).toBeInTheDocument();
    const t = await screen.findByRole("table", { name: "Organisations, sites and groups" });
    const q = "group_id=20011&instance=i1";
    expect(within(t).getByRole("link", { name: /Workstations compliance: 75%/ })).toHaveAttribute("href", `/assets?${q}&missing_updates=any`);
    expect(within(t).getByRole("link", { name: "Workstations Failed: 1, open devices" })).toHaveAttribute("href", `/assets?${q}&patch_failure=any`);
    expect(within(t).getByRole("link", { name: "Workstations Low disk: 3, open devices" })).toHaveAttribute("href", `/assets?${q}&issue=low_disk`);
    expect(within(t).getByRole("link", { name: "Workstations Offline: 2, open devices" })).toHaveAttribute("href", `/assets?${q}&offline=true&offline_days=7`);
    expect(within(t).getByRole("link", { name: "Workstations Wrong placement: 2, open devices" })).toHaveAttribute("href", `/placement?${q}&placement=wrong`);
    expect(screen.getByRole("tab", { name: "Hierarchy" })).toHaveAttribute("aria-selected", "true");
    expect(screen.queryByRole("tab", { name: "Subnets" })).not.toBeInTheDocument();
  });

  it("says Not set up when no placement rule exists and Not reported when no update data", async () => {
    routes();
    tree.organizations[0]!.sites[0]!.groups[0]!.counts = counts({ devices: 2 });
    renderApp("/groups");
    const t = await screen.findByRole("table", { name: "Organisations, sites and groups" });
    const row = within(t).getByRole("row", { name: /Workstations/ });
    expect(row).toHaveTextContent("Not reported");
    expect(row).toHaveTextContent("Not set up");
    tree.organizations[0]!.sites[0]!.groups[0]!.counts = group;
  });

  it("the group page shows patch status by ring and the onboarding flag", async () => {
    const { calls } = routes();
    renderApp("/groups/20011?instance=i1");
    const status = await screen.findByRole("region", { name: "Patch status" });
    expect(await within(status).findByText("75%")).toBeInTheDocument();
    expect(within(status).getByRole("row", { name: /Ring 1/ })).toHaveTextContent("66.7%");
    expect(calls.some((c) => c.url.startsWith(`${base}/patching-overview/?`) && c.url.includes("group_id=20011") && c.url.includes("instance=i1"))).toBe(true);
    expect(screen.getByText("Onboarding group")).toBeInTheDocument();
    // The overview's "failed" is failures in the last 7 days: not linked to the any-time patch_failure device list.
    expect(within(status).getByText(/1 failed in the last 7 days/)).toBeInTheDocument();
    expect(within(status).queryByRole("link", { name: /failed/ })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open devices" })).toHaveAttribute("href", "/assets?group_id=20011&instance=i1");
  });
});
