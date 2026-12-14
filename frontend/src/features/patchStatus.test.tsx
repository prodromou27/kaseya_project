import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import type { PatchStatus, PatchStatusRow, PatchStatusSummary } from "../lib/types";
import { customerA, makeMe, mockFetch, page, renderApp } from "../test/utils";

const base = `/api/v1/customers/${customerA.id}`;

function device(over: Partial<PatchStatusRow> = {}): PatchStatusRow {
  return {
    asset_id: "a1", hostname: "PC1", site_name: "Head office", group_external_id: "51", group_name: "Workstations",
    policy: "Ring 1", ring: "Ring 1", pending: 2, critical: 1, oldest_days: 40, last_install_at: "2026-12-01T03:00:00+00:00",
    last_install_source: "script", script: "collected", script_ran_at: new Date().toISOString(), script_stale: false,
    reboot_pending: true, reboot_reasons: ["WindowsUpdate"], reboot_since: "2026-12-05T03:00:00+00:00", reboot_days: 9,
    failed_attempts_30d: 3, failing_updates: [{ at: "2026-12-10T03:00:00+00:00", kb: "KB5099001", code: "0x80070643", attempts: 3 }, { at: "2026-12-08T03:00:00+00:00", kb: "KB5099002", code: "0x800f0922", attempts: 1 }],
    repeat_failing: true,
    last_failure: { at: "2026-12-10T03:00:00+00:00", kb: "KB5099001", code: "0x80070643", attempts: 3, meaning: "Fatal error during installation", likely_cause: "Broken .NET", fix: "Repair .NET" },
    ...over,
  };
}

function summary(over: Partial<PatchStatusSummary> = {}): PatchStatusSummary {
  return {
    devices: 3, configured: true, script_collected: 2, script_never_run: 1, script_stale: 0, oldest_script_run: new Date().toISOString(),
    reboot_pending: 1, reboot_over_7d: 1, failing: 1, repeat_failing: 1, failed_attempts_30d: 3, pending: 1, overdue_30d: 1, pending_reporting: 2, ...over,
  };
}

function routes(body: PatchStatus) {
  window.sessionStorage.setItem("okp.selectedCustomer", customerA.id);
  return mockFetch({
    "GET /api/v1/auth/me/": { body: makeMe() },
    "GET /api/v1/customers/": { body: page([customerA]) },
    [`GET ${base}/patch-status/`]: { body },
    [`GET ${base}/assets/facets/`]: { body: { os: [] } },
    [`GET ${base}/datasets/`]: { body: [] },
    [`GET ${base}/saved-views/`]: { body: page([]) },
  } as never);
}

const ROWS = [
  device(),
  device({ asset_id: "a2", hostname: "PC2", pending: 0, critical: 0, oldest_days: null, reboot_pending: false, reboot_reasons: [], reboot_since: null, reboot_days: null, failed_attempts_30d: 0, failing_updates: [], repeat_failing: false, last_failure: null }),
  device({ asset_id: "a3", hostname: "PC3", pending: null, script: "never_run", script_ran_at: null, reboot_pending: null, reboot_reasons: [], reboot_since: null, reboot_days: null, failed_attempts_30d: null, failing_updates: [], repeat_failing: false, last_failure: null, last_install_at: "2026-11-30T10:00:00", last_install_source: "vsax" }),
];

describe("patch status (PST-01)", () => {
  it("shows reboots and failures per device and never turns missing script data into 'no'", async () => {
    routes({ summary: summary(), count: 3, results: ROWS });
    renderApp("/patching/status");
    const table = await screen.findByRole("table", { name: "Patch status per device" });
    const pc1 = within(table).getByRole("row", { name: /PC1/ });
    expect(pc1).toHaveTextContent("Yes, 9 d");
    expect(pc1).toHaveTextContent("KB5099001");
    expect(pc1).toHaveTextContent("0x80070643");
    expect(pc1).toHaveTextContent("+1 more failing");
    expect(pc1).toHaveTextContent("failed 3 times");
    expect(pc1).toHaveTextContent("oldest 40 d");
    await userEvent.click(within(pc1).getByRole("button", { name: "Failing updates on PC1" }));
    expect(screen.getByRole("note")).toHaveTextContent("Fix: Repair .NET");
    expect(screen.getByRole("note")).toHaveTextContent("KB5099001 failed 3 times in 30 days.");
    const pc3 = within(table).getByRole("row", { name: /PC3/ });
    expect(pc3).toHaveTextContent("Not collected");
    expect(pc3).toHaveTextContent("Script has not run");
    expect(pc3).toHaveTextContent("VSA X");
    expect(within(table).getByRole("row", { name: /PC2/ })).toHaveTextContent("None");
    expect(screen.getByText("Failing updates", { selector: "span" }).closest("div")).toHaveTextContent("1 failing repeatedly · 3 failed attempts in 30 days");
    expect(screen.getByRole("link", { name: "Export CSV" }).getAttribute("href")).toContain("type=csv");
    expect(screen.queryByText(/Reboots and failures need the Patch state script/)).not.toBeInTheDocument();
  });

  it("explains the setup and sends the filter to the server when the script is not configured", async () => {
    const { calls } = routes({ summary: summary({ configured: false, script_collected: 0, reboot_pending: 0, failing: 0 }), count: 0, results: [] });
    renderApp("/patching/status");
    expect(await screen.findByText(/Reboots and failures need the Patch state script/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Download PatchState.ps1" })).toHaveAttribute("href", "/api/v1/patch-state-script/");
    await userEvent.selectOptions(screen.getByLabelText("Show"), "reboot");
    await waitFor(() => expect(calls.some((c) => c.url.includes("/patch-status/") && c.url.includes("show=reboot"))).toBe(true));
  });
});
