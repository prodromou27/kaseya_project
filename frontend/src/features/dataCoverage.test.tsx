import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import type { DataCoverage } from "../lib/types";
import { customerA, makeMe, mockFetch, page, renderApp } from "../test/utils";

const base = `/api/v1/customers/${customerA.id}`;
const kind = (over: Partial<DataCoverage["kinds"]["applied_policies"]> = {}) => ({
  enabled: true, read: 961, carried_forward: 0, failed: 0, never_read: 0, oldest_read_at: "2026-12-03T04:00:00Z", complete: true, ...over,
});
const incomplete: DataCoverage = {
  devices: 961,
  last_sync: { state: "completed", trigger: "schedule", started_at: "2026-12-03T04:00:00Z", ended_at: "2026-12-03T04:20:00Z" },
  next_sync_at: "2026-12-03T11:00:00Z",
  kinds: {
    installed_updates: kind(),
    applied_policies: kind({ read: 930, carried_forward: 10, failed: 3, never_read: 18, complete: false }),
    notifications: kind(),
    custom_fields: kind({ enabled: false, read: 0, never_read: 961, oldest_read_at: null, complete: false }),
  },
  complete: false,
};
const complete: DataCoverage = { ...incomplete, kinds: { ...incomplete.kinds, applied_policies: kind() }, complete: true };

function routes(coverage: DataCoverage, caps: string[] = []) {
  const customer = { ...customerA, my_capabilities: [...customerA.my_capabilities, ...caps] };
  window.sessionStorage.setItem("okp.selectedCustomer", customer.id);
  return mockFetch({
    "GET /api/v1/auth/me/": { body: makeMe() },
    "GET /api/v1/customers/": { body: page([customer]) },
    [`GET ${base}/data-coverage/`]: { body: coverage },
    [`POST ${base}/sync-runs/`]: { status: 202, body: {} },
  } as never);
}

describe("data coverage", () => {
  it("says how many devices were read when the numbers are incomplete", async () => {
    routes(incomplete);
    renderApp("/patch-policies?tab=overview");
    const note = await screen.findByRole("status", { name: "Patch policies coverage" });
    expect(note).toHaveTextContent("Patch policies read for 940 of 961 devices");
    expect(note).toHaveTextContent("18 not read yet");
    expect(note).toHaveTextContent("3 failed");
    expect(note).toHaveTextContent(/oldest read \d+ d ago/); // AGE-01
    expect(within(note).queryByRole("button", { name: "Sync now" })).not.toBeInTheDocument(); // no sync capability
  });

  it("a complete kind is one quiet line saying how old the reads are (AGE-01)", async () => {
    routes(complete);
    renderApp("/patch-policies?tab=overview");
    expect(await screen.findByText(/Patch policies read for all 961 devices · oldest read \d+ d ago\./)).toBeInTheDocument();
    expect(screen.queryByRole("status", { name: "Patch policies coverage" })).not.toBeInTheDocument();
  });

  it("Windows updates, Pending updates and Patch errors say how old their reads are (AGE-01)", async () => {
    routes(complete);
    const { unmount } = renderApp("/patching/pending");
    expect(await screen.findByText(/Windows update details read for all 961 devices · oldest read/)).toBeInTheDocument();
    unmount();
    renderApp("/patching/errors");
    expect(await screen.findByText(/Notifications read for all 961 devices · oldest read/)).toBeInTheDocument();
  });

  it("Sync now posts a sync run", async () => {
    const { calls } = routes(incomplete, ["customer.sync"]);
    renderApp("/patch-policies?tab=overview");
    const note = await screen.findByRole("status", { name: "Patch policies coverage" });
    await userEvent.click(within(note).getByRole("button", { name: "Sync now" }));
    expect(calls.some((c) => c.method === "POST" && c.url === `${base}/sync-runs/`)).toBe(true);
  });

  it("the Data coverage tab lists every kind", async () => {
    window.sessionStorage.setItem("okp.selectedCustomer", customerA.id);
    const admin = makeMe({ is_super_admin: true, global_capabilities: ["system.manage", "system.cross_customer", "system.audit.read"] });
    mockFetch({
      "GET /api/v1/auth/me/": { body: admin },
      "GET /api/v1/customers/": { body: page([customerA]) },
      [`GET ${base}/data-coverage/`]: { body: incomplete },
    } as never);
    renderApp("/admin?tab=data-coverage");
    const table = await screen.findByRole("table", { name: "Data coverage for ACME" });
    const rows = within(table).getAllByRole("row");
    expect(rows).toHaveLength(5);
    const policies = within(table).getByRole("row", { name: /Patch policies/ });
    expect(policies).toHaveTextContent("930");
    expect(policies).toHaveTextContent("18");
    expect(policies).toHaveTextContent("Incomplete");
    const off = within(table).getByRole("row", { name: /Custom fields/ });
    expect(off).toHaveTextContent("Off");
    expect(off).not.toHaveTextContent("961"); // a switched-off kind shows no counts
    expect(within(off).getAllByText("—")).toHaveLength(5);
  });
});
