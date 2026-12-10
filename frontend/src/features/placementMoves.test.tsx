import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { moveBatchRoutes } from "../test/moveBatchRoutes";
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
  groups: [
    { id: "g1", name: "Λογιστήριο", site_id: "901", site_name: "Υπουργείο Υγείας", instance: "i1" },
    { id: "g2", name: "IT", site_id: "901", site_name: "Υπουργείο Υγείας", instance: "i1" },
    { id: "g3", name: "IT", site_id: "902", site_name: "Ministry of Finance", instance: "i1" },
  ],
  to_map: [
    { site_value: "MoF", group_value: "it", instance: "i1", devices: 3, status: "site_not_found", site: null,
      suggestion: { id: "g3", name: "IT", site_id: "902", site_name: "Ministry of Finance", score: 95, why: "group: same name; site: abbreviation" } },
    { site_value: "DRCOR", group_value: "", instance: "i1", devices: 2, status: "site_not_found", site: null, suggestion: null },
  ],
  coverage: { devices: 40, read: 12, budget: 10, refresh_hours: 168 },
  execution_available: true, execution_unavailable_reason: "", move_now_allowed: true,
};
const moved = { id: "p1", asset: "a1", target_group: "g1", state: "approved", execution: { state: "succeeded", error_code: "", answer: null } };

function routes(ruleSet = true, planData = plan) {
  window.sessionStorage.setItem("okp.selectedCustomer", customerA.id);
  return mockFetch({
    ...moveBatchRoutes(customerA.id),
    "GET /api/v1/auth/me/": { body: makeMe({ email: "admin@example.test" }) },
    "GET /api/v1/customers/": { body: page([admin]) },
    [`GET ${base}/group-moves/`]: { body: page([]) },
    [`GET ${base}/data-coverage/`]: { body: {
      devices: 40, last_sync: null, next_sync_at: null, complete: false,
      kinds: Object.fromEntries(["installed_updates", "applied_policies", "notifications", "custom_fields"].map((k) => [k,
        k === "custom_fields"
          ? { enabled: true, read: 12, carried_forward: 0, failed: 0, never_read: 28, oldest_read_at: null, complete: false }
          : { enabled: true, read: 40, carried_forward: 0, failed: 0, never_read: 0, oldest_read_at: null, complete: true }])),
    } },
    [`GET ${base}/group-placement/rule/`]: { body: { site_field: ruleSet ? "Ministry" : "", group_field: ruleSet ? "Department" : "", updated_at: null, updated_by: "", approved_fields: ["Department", "Ministry"] } },
    [`POST ${base}/group-placement/rule/`]: { body: { site_field: "Ministry", group_field: "Department", updated_at: null, updated_by: "", approved_fields: ["Department", "Ministry"] } },
    [`GET ${base}/group-placement/plan/`]: { body: planData },
    [`GET ${base}/group-placement/aliases/`]: { body: { aliases: [] } },
    [`POST ${base}/group-placement/aliases/`]: { status: 201, body: { id: "x1", kind: "site", value: "MoF", instance: "i1", site: "", target: "902", target_name: "Ministry of Finance" } },
    [`POST ${base}/group-moves/move-now/`]: { body: moved },
  } as never);
}

describe("group moves by custom fields (GMP-01)", () => {
  it("never implicitly accepts mapping suggestions outside the visible 300 rows", async () => {
    const combos = Array.from({ length: 301 }, (_, i) => ({ ...plan.to_map[0]!, site_value: `Ministry ${i}` }));
    const { calls } = routes(true, { ...plan, to_map: combos });
    renderApp("/group-moves?tab=placement");
    const table = await screen.findByRole("table", { name: "Value combinations to map" });
    expect(within(table).queryByLabelText("Agent group for Ministry 300 / it")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save 0 chosen mappings on this page" })).toBeDisabled();
    await userEvent.selectOptions(within(table).getByLabelText("Agent group for Ministry 0 / it"), "g3");
    await userEvent.click(screen.getByRole("button", { name: "Save 1 chosen mapping on this page" }));
    await waitFor(() => expect(calls.filter((c) => c.method === "POST" && c.url.endsWith("/aliases/"))).toHaveLength(1));
  }, 60_000); // 301 rendered rows: slow when the whole suite runs in parallel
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
    await waitFor(() => expect(calls.filter((c) => c.method === "POST" && c.url.endsWith("/group-move-batches/")).length).toBe(1));
    const body = JSON.parse(String(calls.find((c) => c.method === "POST" && c.url.endsWith("/group-move-batches/"))?.init?.body));
    expect(body.items).toEqual([{ asset: "a1", target_group: "g1" }, { asset: "a2", target_group: "g2" }]);
    expect(body.origin).toBe("placement");
  });

  it("maps value combinations to agent groups, requiring explicit acceptance of suggestions, and says how many devices were read", async () => {
    const { calls } = routes();
    renderApp("/group-moves?tab=placement");
    const note = await screen.findByRole("status", { name: "Custom fields coverage" });
    expect(note).toHaveTextContent("Custom fields read for 12 of 40 devices · 28 not read yet");
    const table = await screen.findByRole("table", { name: "Value combinations to map" });
    const mof = within(table).getByLabelText("Agent group for MoF / it") as HTMLSelectElement;
    expect(mof.value).toBe("");
    await userEvent.selectOptions(mof, "g3");
    expect(within(table).getByText(/suggested 95%/)).toBeInTheDocument();
    expect(within(table).getByText("No suggestion: choose the group.")).toBeInTheDocument();
    await userEvent.selectOptions(within(table).getByLabelText("Agent group for DRCOR / no value"), "g1");
    await userEvent.click(screen.getByRole("button", { name: "Save 2 chosen mappings on this page" }));
    await waitFor(() => expect(calls.filter((c) => c.method === "POST" && c.url.endsWith("/group-placement/aliases/")).length).toBe(2));
    const bodies = calls.filter((c) => c.method === "POST" && c.url.endsWith("/group-placement/aliases/")).map((c) => JSON.parse(String(c.init?.body)));
    expect(bodies).toEqual([
      { kind: "pair", value: "MoF", group_value: "it", instance: "i1", target: "g3" },
      { kind: "pair", value: "DRCOR", group_value: "", instance: "i1", target: "g1" },
    ]);
  });
});
