import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { customerA, makeMe, mockFetch, page, renderApp } from "../test/utils";

const asset = {
  id: "a1", external_id: "ext-1", hostname: "DEMOA-WS001", description: "", device_type: "windows",
  group_name: "Workstations", site_external_id: "2001", site_name: "HQ", group_external_id: "20011",
  organization_external_id: "1001", client_version: "5.1.2", last_seen_online: "2026-11-12T08:00:00Z",
  last_seen_stale: false, os_name: "Windows 11", os_version: "10.0", manufacturer: "", model: "", serial_number: "SN1",
  domain: "", tags: [], software_status: "collected", software_count: 0, active: true, source: "VSA X",
  data_basis: "live", generation_id: "g1", as_of: "2026-11-12T09:00:00Z", instance_id: "i1",
};
const health = {
  asset_id: "a1", hostname: "DEMOA-WS001", site_external_id: "2001", site_name: "HQ", group_external_id: "20011",
  group_name: "Workstations", device_type: "windows", last_seen_online: "2026-11-12T08:00:00Z", days_since_seen: 0,
  snapshot_at: "2026-11-12T09:00:00Z", client_version: "5.1.2", connectivity: "seen_recently", agent_installed: "installed",
  agent_version: "current", disk: "warning", worst_disk_free_pct: 12, antivirus: "unknown", firewall: "unknown",
  patch_policy: "", reported_aggregates: {}, hardware: { cpu: "", cores: "", logical_processors: "", memory_total_raw: "" },
  thresholds: { source: "approved", minimum_agent_version: "" },
};
const full = {
  id: "a1", external_id: "ext-1", active: true, in_current_dataset: true,
  customer: { id: customerA.id, code: "ACME", name: "Acme Ltd" }, asset, health,
  ring: { field: "Patch Ring", value: "Ring 1", status: "collected" },
  details: { network_status: "collected", public_ip: "", adapters: [{ name: "Ethernet", mac: "", mac_locally_administered: false,
    dhcp_enabled: true, subnet_mask: "255.255.255.0", gateways: [], dns_servers: [], sources: [],
    addresses: [{ raw: "10.0.1.5", address: "10.0.1.5", version: 4, kind: "private", network_cidr: "10.0.1.0/24", cidr_status: "derived" }] }] },
  policies: { collection_status: "collected", collected_at: null, patch_state: "assigned", patch_policy_id: "p1",
    patch_policy_name: "Workstation patching", applied: [], definition: null, note: "" },
  third_party_patch_status: null, os_updates: null, software: [], history: [],
};
const bare = { ...full, health: null, ring: null, details: null, policies: null };

const FAILURE = { id: "n1", asset: "a1", hostname: "DEMOA-WS001", kind: "os", priority: "elevated", occurred_at: "2026-12-03T09:00:00Z",
  occurred_raw: "", message: "KB5099999 failed with error 0x80070643", patch_policy: "" };

function setup(detail: object, failures: object[] = [FAILURE]) {
  window.sessionStorage.setItem("okp.selectedCustomer", customerA.id);
  return mockFetch({
    "GET /api/v1/auth/me/": { body: makeMe() },
    "GET /api/v1/customers/": { body: page([customerA]) },
    "GET /api/v1/assets/a1/": { body: detail },
    [`GET /api/v1/customers/${customerA.id}/patch-failures/`]: { body: page(failures) },
  } as never);
}

describe("device page Back link", () => {
  it("returns to the page the device was opened from, with its filters", async () => {
    setup(full);
    window.sessionStorage.setItem("okp.lastPage", "/patching/errors?kb=KB5099999");
    renderApp("/assets/a1");
    expect(await screen.findByRole("link", { name: "Back to Patching: Errors" })).toHaveAttribute("href", "/patching/errors?kb=KB5099999");
  });

  it("returns to the device list with its filters", async () => {
    setup(full);
    window.sessionStorage.setItem("okp.lastPage", "/assets?os=Windows+11");
    renderApp("/assets/a1");
    expect(await screen.findByRole("link", { name: "Back to devices" })).toHaveAttribute("href", "/assets?os=Windows+11");
  });

  it("never links outside the portal", async () => {
    setup(full);
    window.sessionStorage.setItem("okp.lastPage", "//evil.example/x");
    renderApp("/assets/a1");
    expect(await screen.findByRole("link", { name: "Back to devices" })).toHaveAttribute("href", "/assets");
  });
});

function summaryItem(name: string) {
  const term = within(screen.getByRole("region", { name: "Summary" })).getByText(name, { selector: "dt" });
  return term.nextElementSibling as HTMLElement;
}

describe("device page (DEV-03)", () => {
  it("opens on Summary with status, site and group links, ring, patch policy, disk, network and last seen", async () => {
    setup(full);
    renderApp("/assets/a1");
    await screen.findByRole("region", { name: "Summary" });
    expect(screen.getByRole("tab", { name: "Summary" })).toHaveAttribute("aria-selected", "true");
    expect(within(summaryItem("Status")).getByRole("img", { name: "Fine" })).toBeInTheDocument();
    expect(summaryItem("Status")).toHaveTextContent("Seen recently");
    expect(within(summaryItem("Site")).getByRole("link", { name: "HQ" })).toHaveAttribute("href", "/assets?site=2001&instance=i1");
    expect(within(summaryItem("Group")).getByRole("link", { name: "Workstations" })).toHaveAttribute("href", "/assets?group_id=20011&instance=i1");
    expect(summaryItem("Ring")).toHaveTextContent("Ring 1");
    expect(summaryItem("Patch policy")).toHaveTextContent("Workstation patching");
    expect(summaryItem("Disk")).toHaveTextContent("12% free");
    expect(summaryItem("Network")).toHaveTextContent("10.0.1.5");
    expect(summaryItem("Last seen")).not.toHaveTextContent("Not reported");
  });

  it("says Not reported for anything missing and Open in VSA X is not available", async () => {
    setup(bare);
    renderApp("/assets/a1");
    await screen.findByRole("region", { name: "Summary" });
    for (const name of ["Status", "Ring", "Patch policy", "Disk", "Network"]) {
      expect(summaryItem(name)).toHaveTextContent("Not reported");
    }
    expect(screen.queryByRole("link", { name: /Open in VSA X/ })).not.toBeInTheDocument();
    expect(screen.getByText(/Open in VSA X: not available/)).toBeInTheDocument();
  });

  it("the Patching tab lists this device's patch errors and the Changes tab links to its changes", async () => {
    const { calls } = setup(full);
    renderApp("/assets/a1");
    await userEvent.click(await screen.findByRole("tab", { name: "Patching" }));
    expect(await screen.findByText(/failed with error 0x80070643/)).toBeInTheDocument();
    await waitFor(() => expect(calls.some((c) => c.url.includes("/patch-failures/?") && c.url.includes("asset=a1"))).toBe(true));
    await userEvent.click(screen.getByRole("tab", { name: "Changes" }));
    expect(screen.getByRole("link", { name: /changes for DEMOA-WS001/i })).toHaveAttribute("href", "/changes?q=DEMOA-WS001");
  });

  it("says patch errors were not reported when the device's notifications were not collected", async () => {
    setup({ ...full, notifications: { status: "not_collected", collected_at: null, reported: null, stored: null, dropped: null, window_days: 14, items: [] } }, []);
    const { unmount } = renderApp("/assets/a1");
    await userEvent.click(await screen.findByRole("tab", { name: "Patching" }));
    expect(await screen.findByText(/Not reported: notifications were not collected/)).toBeInTheDocument();
    expect(screen.queryByText(/No patch errors reported/)).not.toBeInTheDocument();
    unmount();
    setup({ ...full, notifications: { status: "collected", collected_at: "2026-12-03T09:00:00Z", reported: 0, stored: 0, dropped: 0, window_days: 14, items: [] } }, []);
    renderApp("/assets/a1");
    await userEvent.click(await screen.findByRole("tab", { name: "Patching" }));
    expect(await screen.findByText(/No patch errors reported/)).toBeInTheDocument();
  });
});

describe("device Patching tab (PST-02)", () => {
  const status = (configured: boolean, results: object[]) => ({
    summary: { devices: 1, configured, script_collected: results.length, script_never_run: 0, script_stale: 0, oldest_script_run: null,
      reboot_pending: 1, reboot_over_7d: 1, failing: 1, repeat_failing: 1, failed_attempts_30d: 4, pending: 0, overdue_30d: 0, pending_reporting: 1 },
    count: results.length, results,
  });
  const row = {
    asset_id: "a1", hostname: "DEMOA-WS001", site_name: "HQ", group_external_id: "20011", group_name: "Workstations", policy: "", ring: "",
    pending: 0, critical: 0, oldest_days: null, last_install_at: "2026-12-01T03:00:00+00:00", last_install_source: "script",
    script: "collected", script_ran_at: new Date().toISOString(), script_stale: false, reboot_pending: true, reboot_reasons: ["WindowsUpdate"],
    reboot_since: "2026-12-05T03:00:00+00:00", reboot_days: 9, failed_attempts_30d: 4, repeat_failing: true,
    failing_updates: [{ at: "2026-12-10T03:00:00+00:00", kb: "KB5099001", code: "0x80070643", attempts: 2 }],
    last_failure: { at: "2026-12-10T03:00:00+00:00", kb: "KB5099001", code: "0x80070643", attempts: 2, meaning: "", likely_cause: "", fix: "" },
  };

  function routes(body: object) {
    window.sessionStorage.setItem("okp.selectedCustomer", customerA.id);
    return mockFetch({
      "GET /api/v1/auth/me/": { body: makeMe() },
      "GET /api/v1/customers/": { body: page([customerA]) },
      "GET /api/v1/assets/a1/": { body: full },
      [`GET /api/v1/customers/${customerA.id}/patch-failures/`]: { body: page([]) },
      [`GET /api/v1/customers/${customerA.id}/patch-status/`]: { body },
    } as never);
  }

  it("shows the restart and failing updates from the Patch state script for this device only", async () => {
    const { calls } = routes(status(true, [row]));
    renderApp("/assets/a1?tab=patching");
    const block = await screen.findByRole("region", { name: "Restart and failed installs" });
    await waitFor(() => expect(block).toHaveTextContent("Yes, 9 d"));
    expect(block).toHaveTextContent("KB5099001");
    expect(block).toHaveTextContent("failed 2 times");
    expect(block).toHaveTextContent("2026-12-01 (Windows Update history)");
    expect(calls.some((c) => c.url.includes("/patch-status/") && c.url.includes("asset=a1"))).toBe(true);
  });

  it("says the script is needed instead of showing 'no restart'", async () => {
    routes(status(false, []));
    renderApp("/assets/a1?tab=patching");
    const block = await screen.findByRole("region", { name: "Restart and failed installs" });
    await waitFor(() => expect(block).toHaveTextContent("Not collected: needs the Patch state script."));
    expect(within(block).getByRole("link", { name: "How to set it up" })).toHaveAttribute("href", "/patching/status");
  });
});
