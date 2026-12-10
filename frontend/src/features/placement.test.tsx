import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { customerA, makeMe, mockFetch, page, renderApp } from "../test/utils";

const base = `/api/v1/customers/${customerA.id}`;
const g = (external_id: string, name: string) => ({ external_id, name });
const ev = (kind: string, group: object | null, detail: string, ambiguous = false) => ({ kind, group, detail, ambiguous });
const rows = [
  { asset_id: "a5", hostname: "BRPC5", current: g("51", "HQ"), site_name: "Main", status: "move", suggested: g("61", "Branch"),
    reason: "The subnet and name point to Branch.", ring: { field: "Patch Ring", current: "Ring 0", suggested: "Ring 1", reason: "2 of 2 devices in Branch are in Ring 1." },
    evidence: [ev("subnet", g("61", "Branch"), "Address in 10.0.2.0/24, approved for Branch."), ev("custom_field", null, "No placement rule is saved."), ev("name", g("61", "Branch"), "Name starts with 'BRPC' like 2 of 2 device(s) in this group.")] },
  { asset_id: "a6", hostname: "BRPC6", current: g("51", "HQ"), site_name: "Main", status: "conflict", suggested: null,
    reason: "The evidence disagrees (subnet -> HQ; name -> Branch). Decide manually.", ring: null,
    evidence: [ev("subnet", g("51", "HQ"), "Address in 10.0.1.0/24, approved for its current group."), ev("custom_field", null, "No placement rule is saved."), ev("name", g("61", "Branch"), "Name starts with 'BRPC'.")] },
];

function routes(capabilities = ["customer.read", "customer.group_move.propose", "customer.custom_field.assign"]) {
  window.sessionStorage.setItem("okp.selectedCustomer", customerA.id);
  return mockFetch({
    "GET /api/v1/auth/me/": { body: makeMe() },
    "GET /api/v1/customers/": { body: page([{ ...customerA, my_capabilities: capabilities }]) },
    [`GET ${base}/group-placement/compare/`]: { body: { ...page(rows), rule: null, note: "Network evidence takes priority." } },
    [`GET ${base}/group-moves/options/`]: { body: { source_group: "HQ", groups: [], suggestions: [], suggestions_ambiguous: false, move_now_allowed: false } },
  } as never);
}

describe("placement evidence (PLC-01)", () => {
  it("shows each device's evidence, the suggestion and its reason, and passes the device filters", async () => {
    const { calls } = routes();
    renderApp("/placement?group_id=51&placement=wrong");
    const table = await screen.findByRole("table", { name: "Placement evidence" });
    const pc5 = within(table).getByRole("row", { name: /BRPC5/ });
    expect(pc5).toHaveTextContent("10.0.2.0/24");
    expect(pc5).toHaveTextContent("Move to Branch");
    expect(pc5).toHaveTextContent("Ring 1");
    expect(calls.some((c) => c.url.startsWith(`${base}/group-placement/compare/?`) && c.url.includes("group_id=51") && c.url.includes("placement=wrong"))).toBe(true);
    expect(screen.getByText(/whose custom fields point to another group/)).toBeInTheDocument();
  });

  it("without a placement rule the custom fields column is left out and said once (PLC-TIDY)", async () => {
    routes();
    renderApp("/placement");
    const table = await screen.findByRole("table", { name: "Placement evidence" });
    expect(within(table).queryByRole("columnheader", { name: "Custom fields" })).toBeNull();
    expect(within(table).getByRole("columnheader", { name: "Subnet" })).toBeInTheDocument();
    expect(within(table).queryByText("No placement rule is saved.")).toBeNull();
    expect(screen.getByText(/No placement rule is saved, so custom fields give no evidence\./)).toBeInTheDocument();
  });

  it("shows conflicting evidence without picking a group", async () => {
    routes();
    renderApp("/placement");
    const row = within(await screen.findByRole("table", { name: "Placement evidence" })).getByRole("row", { name: /BRPC6/ });
    expect(row).toHaveTextContent("Conflicting evidence");
    expect(row).toHaveTextContent("Decide manually");
    expect(row).not.toHaveTextContent("Move to");
  });

  it("proposes a move with the existing move step and links ring assignment", async () => {
    routes();
    renderApp("/placement");
    const row = within(await screen.findByRole("table", { name: "Placement evidence" })).getByRole("row", { name: /BRPC5/ });
    expect(within(row).getByRole("link", { name: "Assign ring for BRPC5" })).toHaveAttribute("href", "/rings?tab=assignments&search=BRPC5");
    await userEvent.click(within(row).getByRole("button", { name: "Propose move for BRPC5" }));
    expect(await screen.findByRole("region", { name: "Move to another group" })).toBeInTheDocument();
  });

  it("offers no move without the move permission", async () => {
    routes(["customer.read"]);
    renderApp("/placement");
    await screen.findByRole("table", { name: "Placement evidence" });
    expect(screen.queryByRole("button", { name: /Propose move/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Assign ring/ })).not.toBeInTheDocument(); // the Rings page would not offer it
    await waitFor(() => expect(screen.getByText(/Network evidence takes priority/)).toBeInTheDocument());
  });
});
