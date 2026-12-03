import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { expect, it } from "vitest";

import { GroupSuggestions } from "./groups/GroupSuggestions";
import { moveBatchRoutes } from "../test/moveBatchRoutes";
import { customerA, mockFetch, page } from "../test/utils";

function setup(results: unknown[] = [], status = 200, count = results.length) {
  const calls = mockFetch({ [`GET /api/v1/customers/${customerA.id}/groups/51/suggestions/`]: { status, body: {
    ...page(results), count, is_onboarding: true, suggestion_note: "Network first. Manual transfer only.",
  } } }).calls;
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={["/groups/51?suggestion_view=device"]}><GroupSuggestions customer={customerA} groupId="51" instance="source-a" /></MemoryRouter>
  </QueryClientProvider>);
  return calls;
}

it("shows network evidence before weaker naming hints on the onboarding group", async () => {
  const calls = setup([{ asset_id: "a1", hostname: "NIC-PC001", suggestions_ambiguous: true, suggestions: [
    { id: "g1", name: "Office LAN", basis: "observed_subnet", matches: [{ cidr: "10.4.0.0/24", addresses: ["10.4.0.9"], basis: "observed_subnet", peer_devices: 4 }] },
    { id: "g2", name: "NIC Office", basis: "naming", matches: [], naming_evidence: ["Device naming token 'nic' matches the group name."] },
  ] }]);
  const table = await screen.findByRole("table", { name: "Onboarding device suggestions" });
  expect(table).toHaveTextContent("Office LANObserved subnet");
  expect(table).toHaveTextContent("NIC OfficeNaming only");
  expect(within(table).getByText(/observed on 4 destination device/)).toBeInTheDocument();
  expect(within(table).getByText(/Several groups match/)).toBeInTheDocument();
  expect(within(table).getByRole("link", { name: "NIC-PC001" })).toHaveAttribute("href", "/assets/a1?tab=operations");
  expect(calls.filter((call) => call.method === "POST")).toHaveLength(0);
});

it("keeps devices without evidence visible without inventing a destination", async () => {
  setup([{ asset_id: "a1", hostname: "Unknown-device", suggestions_ambiguous: false, suggestions: [] }]);
  expect(await screen.findByText(/No matching subnet or naming evidence/)).toBeInTheDocument();
  expect(screen.getByText(/Placement is not classified as incorrect/)).toBeInTheDocument();
});

it("pages and filters the complete source-qualified onboarding population", async () => {
  const calls = setup([{ asset_id: "a1", hostname: "NIC-PC001", suggestions_ambiguous: false, suggestions: [] }], 200, 205);
  await screen.findByRole("table", { name: "Onboarding device suggestions" });
  await userEvent.click(screen.getByRole("button", { name: "Next" }));
  await waitFor(() => expect(calls.some((call) => call.url.includes("page=2"))).toBe(true));
  await userEvent.type(screen.getByRole("searchbox", { name: "Find onboarding device" }), "NIC");
  await waitFor(() => expect(calls.some((call) => call.url.includes("search=NIC") && call.url.includes("page=1") && call.url.includes("instance=source-a"))).toBe(true));
});

it("shows API failure with no fabricated placement hint", async () => {
  setup([], 503);
  expect(await screen.findByRole("alert")).toBeInTheDocument();
  expect(screen.queryByRole("table")).not.toBeInTheDocument();
});

it("explains stale data and offers a sync instead of a generic load error", async () => {
  mockFetch({
    [`GET /api/v1/customers/${customerA.id}/groups/51/suggestions/`]: { status: 400, body: { error: { code: "validation_error", message: "Invalid input.", details: { detail: ["Source inventory is stale. Synchronize before reviewing suggestions."] }, request_id: "r" } } },
    [`GET /api/v1/customers/${customerA.id}/datasets/`]: { body: [] },
  });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={["/groups/51?suggestion_view=device"]}><GroupSuggestions customer={customerA} groupId="51" instance="source-a" /></MemoryRouter>
  </QueryClientProvider>);
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent("Suggestions are paused because this customer's data is out of date.");
  expect(alert).toHaveTextContent("Settings → System status");
});

it("groups onboarding devices by destination and lists ties separately", async () => {
  mockFetch({
    [`GET /api/v1/customers/${customerA.id}/groups/51/suggestions/plan/`]: { body: {
      is_onboarding: true, devices: 4, truncated: false, suggestion_note: "Network first.",
      destinations: [{ external_id: "61", name: "Finance", site_external_id: "6", site_name: "Nicosia", devices: [
        { asset_id: "a1", hostname: "FINUSR01", basis: "naming", evidence: ["Name starts with 'FIN', the start of the group name 'Finance'."] },
        { asset_id: "a2", hostname: "FINUSR02", basis: "observed_subnet", evidence: ["10.4.0.0/24 (observed subnet)"] },
      ] }],
      ambiguous: [{ asset_id: "a3", hostname: "SALES9", candidates: ["Sales HQ", "Sales Branch"] }],
      unmatched: [{ asset_id: "a4", hostname: "XYZ" }],
    } },
  });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter><GroupSuggestions customer={customerA} groupId="51" instance="source-a" /></MemoryRouter>
  </QueryClientProvider>);
  const finance = await screen.findByRole("region", { name: "Move to Finance" });
  expect(finance).toHaveTextContent("Move 2 device(s) to Finance");
  expect(finance).toHaveTextContent("Site Nicosia");
  expect(within(finance).getByRole("link", { name: "FINUSR01" })).toHaveAttribute("href", "/assets/a1?tab=operations");
  expect(screen.getByRole("region", { name: "Needs a decision" })).toHaveTextContent("could go to Sales HQ or Sales Branch");
  expect(screen.getByRole("button", { name: "Download move list (CSV)" })).toBeInTheDocument();
});

it("lets an engineer suggest all ticked devices of one destination in one action", async () => {
  const proposer = { ...customerA, my_capabilities: ["customer.read", "customer.group_move.propose"] };
  const { calls } = mockFetch({
    ...moveBatchRoutes(customerA.id, ["FINUSR01", "FINUSR02"]),
    [`GET /api/v1/customers/${customerA.id}/groups/51/suggestions/plan/`]: { body: {
      is_onboarding: true, devices: 3, truncated: false, suggestion_note: "Network first.",
      destinations: [{ id: "g61", external_id: "61", name: "Finance", site_external_id: "6", site_name: "Nicosia", devices: [
        { asset_id: "a1", hostname: "FINUSR01", basis: "naming", evidence: [] },
        { asset_id: "a2", hostname: "FINUSR02", basis: "observed_subnet", evidence: [] },
        { asset_id: "a3", hostname: "FINUSR03", basis: "observed_subnet", evidence: [] },
      ] }],
      ambiguous: [], unmatched: [],
    } },
    [`POST /api/v1/customers/${customerA.id}/group-moves/`]: { status: 201, body: {} },
  });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter><GroupSuggestions customer={proposer} groupId="51" instance="source-a" /></MemoryRouter>
  </QueryClientProvider>);
  const finance = await screen.findByRole("region", { name: "Move to Finance" });
  await userEvent.click(within(finance).getByLabelText("Include FINUSR03"));
  await userEvent.click(within(finance).getByRole("button", { name: "Suggest moving 2 devices" }));
  expect(await within(finance).findByText(/2 suggestion\(s\) sent/)).toBeInTheDocument();
  const posts = calls.filter((c) => c.method === "POST").map((c) => JSON.parse(String(c.init?.body)));
  expect(posts).toEqual([{ mode: "suggest", origin: "manual", reason: "Onboarding: move to Finance (subnet/name evidence)", items: [{ asset: "a1", target_group: "g61" }, { asset: "a2", target_group: "g61" }] }]);
});

it("lets an administrator move all ticked devices of one destination now", async () => {
  const admin = { ...customerA, my_capabilities: ["customer.read", "customer.group_move.propose", "customer.group_move.approve"] };
  const moved = { id: "p", execution: { state: "succeeded", executed_by: "a", started_at: "2026-11-24T10:00:00Z", finished_at: null,
    http_status: 200, error_code: "", observed_group_id: "61", verified_at: null } };
  const { calls } = mockFetch({
    ...moveBatchRoutes(customerA.id, ["FINUSR01", "FINUSR02"]),
    [`GET /api/v1/customers/${customerA.id}/groups/51/suggestions/plan/`]: { body: {
      is_onboarding: true, devices: 2, truncated: false, suggestion_note: "Network first.", move_now_allowed: true,
      destinations: [{ id: "g61", external_id: "61", name: "Finance", site_external_id: "6", site_name: "Nicosia", devices: [
        { asset_id: "a1", hostname: "FINUSR01", basis: "naming", evidence: [] },
        { asset_id: "a2", hostname: "FINUSR02", basis: "observed_subnet", evidence: [] },
      ] }],
      ambiguous: [], unmatched: [],
    } },
    [`POST /api/v1/customers/${customerA.id}/group-moves/move-now/`]: { body: moved },
  });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter><GroupSuggestions customer={admin} groupId="51" instance="source-a" /></MemoryRouter>
  </QueryClientProvider>);
  const finance = await screen.findByRole("region", { name: "Move to Finance" });
  const go = within(finance).getByRole("button", { name: "Move 2 devices now" });
  expect(go).toBeDisabled();
  await userEvent.click(within(finance).getByLabelText(/Move 2 devices to Finance in VSA X now/));
  await userEvent.click(go);
  expect(await within(finance).findByText(/2 device\(s\) moved and confirmed in VSA X/)).toBeInTheDocument();
  const posts = calls.filter((c) => c.method === "POST");
  expect(posts).toHaveLength(1);
  expect(posts[0]?.url).toContain("/group-move-batches/");
  expect(JSON.parse(String(posts[0]?.init?.body)).items.map((item: { asset: string }) => item.asset)).toEqual(["a1", "a2"]);
});
