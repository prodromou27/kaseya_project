import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { customerA, makeMe, mockFetch, page, renderApp } from "../test/utils";

const admin = { ...customerA, my_capabilities: ["customer.read", "customer.group_move.propose", "customer.group_move.approve"] };
const base = `/api/v1/customers/${customerA.id}`;
const row = (over: Record<string, unknown>) => ({
  asset_id: "a1", device: "101", hostname: "PC1", instance: "i1", site_value: "Υπουργείο Υγείας", group_value: "", current_site: "New devices",
  current_group: "Onboarding", site: { id: "901", name: "Υπουργείο Υγείας" }, target: null, choices: [], status: "move", note: "", has_pending_suggestion: false, ...over,
});
const plan = {
  rule: { site_field: "Ministry", group_field: "Department" }, sites: [{ id: "901", name: "Υπουργείο Υγείας", instance: "i1" }, { id: "902", name: "Ministry of Finance", instance: "i1" }],
  rows: [
    row({ group_value: "Λογιστήριο", target: { id: "g1", name: "Λογιστήριο", external_id: "9011" }, note: "Will be moved" }),
    row({ asset_id: "a2", hostname: "PC2", status: "pick_group", note: "No group value", choices: [{ id: "g1", name: "Λογιστήριο" }, { id: "g2", name: "IT" }] }),
    row({ asset_id: "a3", hostname: "PC3", site_value: "MoF", site: null, status: "site_not_found", note: "No site has this name" }),
  ],
  counts: { move: 1, pick_group: 1, site_not_found: 1 }, to_move: 1,
  unmatched_sites: [{ value: "MoF", instance: "i1", devices: 1, status: "site_not_found" }], unmatched_groups: [],
  execution_available: true, execution_unavailable_reason: "", move_now_allowed: true,
};
const moved = { id: "p1", asset: "a1", target_group: "g1", state: "approved", execution: { state: "succeeded", error_code: "", answer: null } };

function routes(ruleSet = true) {
  window.sessionStorage.setItem("okp.selectedCustomer", customerA.id);
  return mockFetch({
    "GET /api/v1/auth/me/": { body: makeMe({ email: "admin@example.test" }) },
    "GET /api/v1/customers/": { body: page([admin]) },
    [`GET ${base}/group-moves/`]: { body: page([]) },
    [`GET ${base}/group-placement/rule/`]: { body: { site_field: ruleSet ? "Ministry" : "", group_field: ruleSet ? "Department" : "", updated_at: null, updated_by: "", approved_fields: ["Department", "Ministry"] } },
    [`POST ${base}/group-placement/rule/`]: { body: { site_field: "Ministry", group_field: "Department", updated_at: null, updated_by: "", approved_fields: ["Department", "Ministry"] } },
    [`GET ${base}/group-placement/plan/`]: { body: plan },
    [`GET ${base}/group-placement/aliases/`]: { body: { aliases: [] } },
    [`POST ${base}/group-placement/aliases/`]: { status: 201, body: { id: "x1", kind: "site", value: "MoF", instance: "i1", site: "", target: "902", target_name: "Ministry of Finance" } },
    [`POST ${base}/group-moves/move-now/`]: { body: moved },
  } as never);
}

describe("group moves by custom fields (GMP-01)", () => {
  it("saves which fields hold the site and the group", async () => {
    const { calls } = routes(false);
    renderApp("/group-moves?tab=placement");
    const siteField = await screen.findByLabelText("Site field");
    await within(siteField).findByRole("option", { name: "Ministry" });
    await userEvent.selectOptions(siteField, "Ministry");
    await userEvent.selectOptions(screen.getByLabelText("Group field"), "Department");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url.endsWith("/group-placement/rule/"))).toBe(true));
    const sent = calls.find((c) => c.method === "POST" && c.url.endsWith("/group-placement/rule/"));
    expect(JSON.parse(String(sent?.init?.body))).toEqual({ site_field: "Ministry", group_field: "Department" });
  });

  it("moves each device to its own group after Approve, with a group chosen for devices without Department", async () => {
    const { calls } = routes();
    renderApp("/group-moves?tab=placement");
    const table = await screen.findByRole("table", { name: "Devices and proposed groups" });
    expect(within(table).getByText("PC1")).toBeInTheDocument();
    expect(within(table).queryByText("PC3")).not.toBeInTheDocument(); // "To do" view: site not matched is listed under Mappings
    await userEvent.selectOptions(within(table).getByLabelText("Group for PC2"), "g2");
    const group = screen.getByRole("group", { name: "Approve the moves" });
    expect(group).toHaveTextContent("Move 2 devices to 2 groups");
    await userEvent.click(within(group).getByRole("button", { name: "Approve" }));
    await userEvent.click(within(group).getByRole("button", { name: "Apply" }));
    await waitFor(() => expect(calls.filter((c) => c.url.endsWith("/move-now/")).length).toBe(2));
    const bodies = calls.filter((c) => c.url.endsWith("/move-now/")).map((c) => JSON.parse(String(c.init?.body)));
    expect(bodies.map((b) => [b.asset, b.target_group])).toEqual([["a1", "g1"], ["a2", "g2"]]);
  });

  it("maps a site value once", async () => {
    const { calls } = routes();
    renderApp("/group-moves?tab=placement");
    const unmatched = await screen.findByRole("table", { name: "Site values not matched" });
    await userEvent.selectOptions(within(unmatched).getByLabelText("Site for MoF"), "902");
    await userEvent.click(within(unmatched).getByRole("button", { name: "Save mapping" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url.endsWith("/group-placement/aliases/"))).toBe(true));
    const sent = calls.find((c) => c.method === "POST" && c.url.endsWith("/group-placement/aliases/"));
    expect(JSON.parse(String(sent?.init?.body))).toEqual({ kind: "site", value: "MoF", instance: "i1", target: "902" });
  });
});
