import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { makeMe, mockFetch, page, renderApp } from "../test/utils";

const schedule = {
  id: "s1", mapping: "m1", customer: { id: "c1", code: "ACME" }, integration: "VSA live", external_org_id: "1001",
  interval_hours: 24, enabled: true, next_run_at: "2026-12-02T07:00:00Z", last_run_at: "2026-12-01T07:00:00Z",
};

function routes() {
  const admin = makeMe({ is_super_admin: true, global_capabilities: ["system.manage", "system.cross_customer", "system.audit.read"] });
  return mockFetch({
    "GET /api/v1/auth/me/": { body: admin },
    "GET /api/v1/customers/": { body: page([]) },
    "GET /api/v1/mappings/": { body: page([]) },
    "GET /api/v1/sync-schedules/": { body: page([schedule]) },
    "PATCH /api/v1/sync-schedules/s1/": { body: { ...schedule, interval_hours: 6, enabled: false } },
    "POST /api/v1/sync-schedules/s1/run-now/": { body: schedule },
  } as never);
}

describe("sync schedules", () => {
  it("edits a schedule's interval and on/off, and runs it now", async () => {
    const { calls } = routes();
    renderApp("/admin?tab=sync-schedules");
    const table = await screen.findByRole("table", { name: "Sync schedules" });
    await userEvent.click(within(table).getByRole("button", { name: "Run now" }));
    expect(calls.some((c) => c.method === "POST" && c.url === "/api/v1/sync-schedules/s1/run-now/")).toBe(true);
    expect(await screen.findByText("Starts within a minute.")).toBeInTheDocument();

    await userEvent.click(within(table).getByRole("button", { name: "Edit" }));
    const form = screen.getByRole("form", { name: "Edit schedule for ACME" });
    const hours = within(form).getByRole("spinbutton");
    await userEvent.clear(hours);
    await userEvent.type(hours, "6");
    await userEvent.click(within(form).getByRole("checkbox", { name: "Enabled" }));
    await userEvent.click(within(form).getByRole("button", { name: "Save" }));
    const patch = calls.find((c) => c.method === "PATCH" && c.url === "/api/v1/sync-schedules/s1/");
    expect(JSON.parse(String(patch?.init?.body))).toEqual({ interval_hours: 6, enabled: false });
  });
});
