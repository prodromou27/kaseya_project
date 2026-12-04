import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { makeMe, mockFetch, page, renderApp } from "../test/utils";

describe("dashboard & alerts settings (OPS-03)", () => {
  it("loads, validates and saves the patch target and onboarding days", async () => {
    const admin = makeMe({ is_super_admin: true, global_capabilities: ["system.manage", "system.cross_customer"] });
    const { calls } = mockFetch({
      "GET /api/v1/auth/me/": { body: admin },
      "GET /api/v1/customers/": { body: page([]) },
      "GET /api/v1/system/portal-settings/": { body: { patch_target_pct: 95, onboarding_stuck_days: 14, ring_field_name: "" } },
      "PATCH /api/v1/system/portal-settings/": { body: { patch_target_pct: 90, onboarding_stuck_days: 14, ring_field_name: "" } },
    } as never);
    renderApp("/admin?tab=dashboard-settings");
    const form = await screen.findByRole("form", { name: "Dashboard and alert settings" });
    const target = within(form).getByLabelText(/Patch compliance target/);
    expect(target).toHaveValue(95);
    await userEvent.clear(target);
    await userEvent.type(target, "40");
    expect(within(form).getByRole("button", { name: "Save" })).toBeDisabled();
    await userEvent.clear(target);
    await userEvent.type(target, "90");
    await userEvent.click(within(form).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(calls.some((c) => c.method === "PATCH")).toBe(true));
    expect(JSON.parse(String(calls.find((c) => c.method === "PATCH")?.init?.body))).toEqual({ patch_target_pct: 90, onboarding_stuck_days: 14, ring_field_name: "" });
    expect(await within(form).findByRole("status")).toHaveTextContent("Saved");
  });
});
