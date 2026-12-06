import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { currentUrl, customerA, makeMe, mockFetch, page, renderApp } from "../test/utils";

const base = `/api/v1/customers/${customerA.id}`;
const listing = { subnets: 0, by_status: { assigned: 0, contained: 0, unassigned: 0 }, mixed_groups: 0, devices_outside_expected: 0, count: 0, results: [] };
const expected = [
  { id: "e1", scope_type: "group", scope_external_id: "51", cidr: "10.0.1.0/24", reason: "office LAN", state: "proposed", proposed_by: "eng@a", reviewed_by: null, reviewed_at: null, created_at: "2026-12-01T09:00:00Z" },
  { id: "e2", integration_instance: "i1", scope_type: "site", scope_external_id: "5", cidr: "10.0.0.0/16", reason: "site", state: "approved", proposed_by: "eng@a", reviewed_by: "adm@a", reviewed_at: "2026-12-02T09:00:00Z", created_at: "2026-12-01T09:00:00Z" },
];

function routes(capabilities?: string[]) {
  window.sessionStorage.setItem("okp.selectedCustomer", customerA.id);
  const customer = capabilities ? { ...customerA, my_capabilities: capabilities } : customerA;
  return mockFetch({
    "GET /api/v1/auth/me/": { body: makeMe() },
    "GET /api/v1/customers/": { body: page([customer]) },
    [`GET ${base}/datasets/`]: { body: [] },
    [`GET ${base}/hierarchy/`]: { body: { as_of: [], data_basis: [], hierarchy_status: [], devices_without_asset: 0, stale_days: 7, organizations: [], unassigned: {}, note: "" } },
    [`GET ${base}/subnets/`]: { body: listing },
    [`GET ${base}/expected-subnets/`]: { body: expected },
    [`POST ${base}/expected-subnets/e1/approve/`]: { body: { ...expected[0], state: "approved" } },
  } as never);
}

describe("networks area (NET-01)", () => {
  it("has Subnets, Unexpected subnets and Expected subnets tabs; Unexpected sends the review filter", async () => {
    const { calls } = routes();
    renderApp("/networks");
    expect(await screen.findByRole("heading", { name: "Networks" })).toBeInTheDocument();
    for (const name of ["Subnets", "Unexpected subnets", "Expected subnets"]) expect(screen.getByRole("tab", { name })).toBeInTheDocument();
    await screen.findByText("Subnets observed");
    await userEvent.click(screen.getByRole("tab", { name: "Unexpected subnets" }));
    await waitFor(() => expect(calls.some((c) => c.url.startsWith(`${base}/subnets/?`) && c.url.includes("status=unassigned"))).toBe(true));
    expect(screen.queryByRole("combobox", { name: /Approved subnet/ })).not.toBeInTheDocument();
  });

  it("reviews expected subnets when allowed to manage networks", async () => {
    const { calls } = routes(["customer.read", "customer.networks.manage"]);
    renderApp("/networks?tab=expected");
    const table = await screen.findByRole("table", { name: "Expected subnets" });
    const row = within(table).getByRole("row", { name: /10\.0\.1\.0\/24/ });
    await userEvent.click(within(row).getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url === `${base}/expected-subnets/e1/approve/`)).toBe(true));
    expect(within(table).getByRole("link", { name: "group 51" })).toHaveAttribute("href", "/groups/51");
    expect(within(table).getByRole("link", { name: "site 5" })).toHaveAttribute("href", "/assets?site=5&instance=i1");
  });

  it("offers no review actions without the networks permission", async () => {
    routes(["customer.read"]);
    renderApp("/networks?tab=expected");
    await screen.findByRole("table", { name: "Expected subnets" });
    expect(screen.queryByRole("button", { name: "Approve" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Retire" })).not.toBeInTheDocument();
  });

  it("the old Groups subnets view opens Networks", async () => {
    routes();
    renderApp("/groups?view=subnets");
    expect(await screen.findByRole("heading", { name: "Networks" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Subnets" })).toHaveAttribute("aria-selected", "true");
  });
});

describe("subnet filters in the address (NAV-02)", () => {
  it("restores search and the 'spans several groups' filter from the URL and writes changes back", async () => {
    const { calls } = routes();
    renderApp("/networks?subnet_q=10.0&subnet_mixed=true");
    expect(await screen.findByRole("searchbox", { name: "Search" })).toHaveValue("10.0");
    expect(screen.getByRole("checkbox", { name: "Spans several groups" })).toBeChecked();
    await waitFor(() => expect(calls.some((c) => c.url.startsWith(`${base}/subnets/?`) && c.url.includes("mixed=true") && c.url.includes("search=10.0"))).toBe(true));
    await userEvent.click(screen.getByRole("checkbox", { name: "Spans several groups" }));
    expect(currentUrl()).toBe("/networks?subnet_q=10.0");
  });
});
