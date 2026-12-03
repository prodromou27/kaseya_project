import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { makeMe, mockFetch, page, renderApp } from "../test/utils";

const schedule = {
  id: "s1", mapping: "m1", customer: { id: "c1", code: "ACME" }, integration: "VSA live", external_org_id: "1001",
  interval_hours: 24, times: [] as string[], time_zone: "Asia/Nicosia", enabled: true,
  next_run_at: "2026-12-02T07:00:00Z", last_run_at: "2026-12-01T07:00:00Z",
};
const timed = { ...schedule, id: "s2", customer: { id: "c2", code: "GOV" }, times: ["06:00", "13:00", "19:00"] };

function routes() {
  const admin = makeMe({ is_super_admin: true, global_capabilities: ["system.manage", "system.cross_customer", "system.audit.read"] });
  return mockFetch({
    "GET /api/v1/auth/me/": { body: admin },
    "GET /api/v1/customers/": { body: page([]) },
    "GET /api/v1/mappings/": { body: page([]) },
    "GET /api/v1/sync-schedules/": { body: page([schedule, timed]) },
    "PATCH /api/v1/sync-schedules/s2/": { body: { ...timed, times: ["06:00", "19:00", "22:30"] } },
    "PATCH /api/v1/sync-schedules/s1/": { body: { ...schedule, interval_hours: 6, enabled: false } },
    "POST /api/v1/sync-schedules/s1/run-now/": { body: schedule },
  } as never);
}

describe("sync schedules", () => {
  it("edits a schedule's interval and on/off, and runs it now", async () => {
    const { calls } = routes();
    renderApp("/admin?tab=sync-schedules");
    const table = await screen.findByRole("table", { name: "Sync schedules" });
    await userEvent.click(within(table).getAllByRole("button", { name: "Run now" })[0] as HTMLElement);
    expect(calls.some((c) => c.method === "POST" && c.url === "/api/v1/sync-schedules/s1/run-now/")).toBe(true);
    expect(await screen.findByText("Starts within a minute.")).toBeInTheDocument();

    await userEvent.click(within(table).getAllByRole("button", { name: "Edit" })[0] as HTMLElement);
    const form = screen.getByRole("form", { name: "Edit schedule for ACME" });
    const hours = within(form).getByRole("spinbutton");
    await userEvent.clear(hours);
    await userEvent.type(hours, "6");
    await userEvent.click(within(form).getByRole("checkbox", { name: "Enabled" }));
    await userEvent.click(within(form).getByRole("button", { name: "Save" }));
    const patch = calls.find((c) => c.method === "PATCH" && c.url === "/api/v1/sync-schedules/s1/");
    expect(JSON.parse(String(patch?.init?.body))).toEqual({ times: [], interval_hours: 6, enabled: false });
  });

  it("shows the daily times and edits them", async () => {
    const { calls } = routes();
    renderApp("/admin?tab=sync-schedules");
    const table = await screen.findByRole("table", { name: "Sync schedules" });
    expect(within(table).getByText("Daily at 06:00, 13:00, 19:00 (Asia/Nicosia)")).toBeInTheDocument();
    await userEvent.click(within(table).getAllByRole("button", { name: "Edit" })[1] as HTMLElement);
    const form = screen.getByRole("form", { name: "Edit schedule for GOV" });
    expect(within(form).getByRole("radio", { name: "At set times" })).toBeChecked();
    await userEvent.click(within(form).getByRole("button", { name: "Remove 13:00" }));
    await userEvent.type(within(form).getByLabelText("Add a time"), "22:30");
    await userEvent.click(within(form).getByRole("button", { name: "Add" }));
    await userEvent.click(within(form).getByRole("button", { name: "Save" }));
    const patch = calls.find((c) => c.method === "PATCH" && c.url === "/api/v1/sync-schedules/s2/");
    expect(JSON.parse(String(patch?.init?.body))).toEqual({ times: ["06:00", "19:00", "22:30"], enabled: true });
  });
});
