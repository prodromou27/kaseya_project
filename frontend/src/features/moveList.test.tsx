import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { moveBatchRoutes } from "../test/moveBatchRoutes";
import { customerA, makeMe, mockFetch, page, renderApp } from "../test/utils";

const admin = { ...customerA, my_capabilities: ["customer.read", "customer.group_move.propose", "customer.group_move.approve"] };
const base = `/api/v1/customers/${customerA.id}/group-moves`;
const row = (line: number, input: string, status: string, note: string, asset: string | null) => ({
  line, input, status, note, asset_id: asset, hostname: asset ? input : "", current_group: asset ? "Onboarding" : "", site: "", has_pending_suggestion: false,
});
const check = (moveNowAllowed: boolean) => ({
  target: { id: "g52", name: "Sales", external_id: "52", organization: "1001" },
  rows: [row(1, "WS-01", "move", "Will be moved", "a1"), row(2, "WS-02", "move", "Will be moved", "a2"), row(3, "GHOST-PC", "not_in_vsa", "Not in VSA X (not onboarded) - skipped", null)],
  counts: { move: 2, not_in_vsa: 1 }, to_move: 2,
  execution_available: moveNowAllowed, execution_unavailable_reason: moveNowAllowed ? "" : "Moving is switched off.", move_now_allowed: moveNowAllowed,
});
const moved = (errorCode = "") => ({
  id: "p1", asset: "a1", target_group: "g52", device_name: "WS-01", source_group_name: "Onboarding", target_group_name: "Sales", target_group_external_id: "52",
  reason: "", policy_impact: "", state: "approved", requested_by: "admin@example.test", reviewed_by: "admin@example.test", review_reason: "",
  created_at: "2026-11-27T08:00:00Z", expires_at: "2026-11-28T08:00:00Z", expired: false, execution_enabled: false, execution_available: true, execution_blocked_reason: "",
  execution: { state: errorCode ? "failed" : "succeeded", executed_by: "admin@example.test", started_at: "2026-11-27T09:00:00Z", finished_at: "2026-11-27T09:00:01Z",
    http_status: 200, error_code: errorCode, observed_group_id: errorCode ? "51" : "52", verified_at: "2026-11-27T09:00:01Z",
    answer: errorCode ? { documented_answer: false, content_type: "text/html; charset=utf-8", content_length: 5120, answered_by: 'page title "Request Rejected"; Server: BigIP' } : null },
});

function routes(moveNowAllowed: boolean, errorCode = "") {
  window.sessionStorage.setItem("okp.selectedCustomer", customerA.id);
  return mockFetch({
    ...moveBatchRoutes(customerA.id, errorCode ? ["WS-01"] : ["WS-01", "WS-02"], errorCode ? "VSA X answered OK but did not apply the move. Stopped: the remaining 1 device(s) were not sent. VSA X's answer: HTTP 200, text/html; charset=utf-8, 5120 bytes - not the documented API answer (an HTML page usually means a proxy). Answered by: page title \"Request Rejected\"; Server: BigIP." : "Moved in VSA X", Boolean(errorCode)),
    "GET /api/v1/auth/me/": { body: makeMe({ email: "admin@example.test" }) },
    "GET /api/v1/customers/": { body: page([admin]) },
    [`GET ${base}/`]: { body: page([]) },
    [`GET ${base}/destinations/`]: { body: { groups: [{ id: "g52", name: "Sales", external_id: "52", site: "2001", organization: "1001", source: "VSA" }] } },
    [`POST ${base}/check-list/`]: { body: check(moveNowAllowed) },
    [`POST ${base}/move-now/`]: { body: moved(errorCode) },
    [`POST ${base}/`]: { body: { ...moved(), state: "pending", execution: null } },
  } as never);
}

async function checkList() {
  renderApp("/group-moves?tab=list");
  await userEvent.type(await screen.findByLabelText("Devices"), "WS-01\nWS-02\nGHOST-PC");
  const select = screen.getByLabelText("Move to group");
  await within(select).findByRole("option", { name: /Sales/ });
  await userEvent.selectOptions(select, "g52");
  await userEvent.click(screen.getByRole("button", { name: "Check list" }));
  return screen.findByRole("region", { name: "List check" });
}

describe("move a list of devices (MOV-02)", () => {
  it("filters the checked devices by result and text", async () => {
    routes(true);
    const result = await checkList();
    const table = within(result).getByRole("table", { name: "Devices in the list" });
    const rows = () => within(table).getAllByRole("row").length - 1;
    expect(rows()).toBe(3);
    await userEvent.click(within(result).getByRole("button", { name: "Will be moved (2)" }));
    expect(rows()).toBe(2);
    await userEvent.click(within(result).getByRole("button", { name: "not in VSA X (1)" }));
    expect(within(table).getByText("GHOST-PC")).toBeInTheDocument();
    expect(rows()).toBe(1);
    await userEvent.click(within(result).getByRole("button", { name: "All (3)" }));
    await userEvent.type(within(result).getByLabelText("Find"), "ws-02");
    expect(rows()).toBe(1);
    expect(within(result).getByText("1 of 3 shown")).toBeInTheDocument();
  });

  it("checks the list, skips devices not in VSA X and moves the rest one by one after confirmation", async () => {
    const { calls } = routes(true);
    const result = await checkList();
    expect(result).toHaveTextContent("2 will be moved");
    expect(result).toHaveTextContent("1 skipped: not in VSA X");
    expect(JSON.parse(String(calls.find((c) => c.url.endsWith("/check-list/"))?.init?.body))).toEqual({ text: "WS-01\nWS-02\nGHOST-PC", target_group: "g52" });
    // APR-01: nothing moves until Approve is pressed; then Apply, Download python script and Discard appear.
    const approval = screen.getByRole("group", { name: "Approve the move" });
    expect(approval).toHaveTextContent("Move 2 devices to Sales in VSA X");
    expect(within(approval).queryByRole("button", { name: "Apply" })).not.toBeInTheDocument();
    await userEvent.click(within(approval).getByRole("button", { name: "Approve" }));
    expect(within(approval).getByRole("button", { name: "Download python script" })).toBeInTheDocument();
    expect(within(approval).getByRole("button", { name: "Discard" })).toBeInTheDocument();
    await userEvent.click(within(approval).getByRole("button", { name: "Apply" }));
    await waitFor(() => expect(screen.getByRole("list", { name: "Move results" }).querySelectorAll("li")).toHaveLength(2));
    const post = calls.find((c) => c.method === "POST" && c.url.endsWith("/group-move-batches/"));
    expect(JSON.parse(String(post?.init?.body)).items).toEqual([{ asset: "a1", target_group: "g52" }, { asset: "a2", target_group: "g52" }]);
  });

  it("stops the list when VSA X answers OK without applying the move", async () => {
    const { calls } = routes(true, "accepted_not_applied");
    await checkList();
    await userEvent.click(screen.getByRole("button", { name: "Approve" }));
    await userEvent.click(screen.getByRole("button", { name: "Apply" }));
    expect(await screen.findByText(/the remaining 1 device\(s\) were not sent/)).toBeInTheDocument();
    expect(calls.filter((c) => c.method === "POST" && c.url.endsWith("/group-move-batches/"))).toHaveLength(1);
    expect(calls.filter((c) => c.url.endsWith("/move-now/"))).toHaveLength(0);
    const results = screen.getByRole("list", { name: "Move results" });
    expect(results).toHaveTextContent(
      "VSA X's answer: HTTP 200, text/html; charset=utf-8, 5120 bytes - not the documented API answer (an HTML page usually means a proxy",
    );
    expect(results).toHaveTextContent('Answered by: page title "Request Rejected"; Server: BigIP.');
  });

  it("discards the checked list after Approve without moving anything", async () => {
    const { calls } = routes(true);
    await checkList();
    await userEvent.click(screen.getByRole("button", { name: "Approve" }));
    await userEvent.click(screen.getByRole("button", { name: "Discard" }));
    expect(screen.queryByRole("region", { name: "List check" })).not.toBeInTheDocument();
    expect(calls.some((c) => c.url.endsWith("/move-now/") || c.url.endsWith("/list-script/"))).toBe(false);
  });

  it("records suggestions with a reason when moving directly is not available", async () => {
    const { calls } = routes(false);
    await checkList();
    expect(screen.getByText(/Moving in VSA X is not available: Moving is switched off/)).toBeInTheDocument();
    const suggest = screen.getByRole("button", { name: "Suggest 2 moves" });
    expect(suggest).toBeDisabled();
    await userEvent.type(screen.getByLabelText(/Reason/), "New site for finance");
    await userEvent.click(suggest);
    await waitFor(() => expect(calls.filter((c) => c.method === "POST" && c.url.endsWith("/group-move-batches/"))).toHaveLength(1));
    expect(JSON.parse(String(calls.find((c) => c.method === "POST" && c.url.endsWith("/group-move-batches/"))?.init?.body)).mode).toBe("suggest");
  });
});

describe("match a list by name (NPS-01)", () => {
  it("matches by the first characters and moves only the ticked devices", async () => {
    const prefixRow = (asset: string, host: string, many = false) => ({ ...row(1, "MCWDCAL2CKALAPODAS", "move", "Will be moved", asset), hostname: host, key: "mcwdcal2ckala", many });
    window.sessionStorage.setItem("okp.selectedCustomer", customerA.id);
    const body = {
      ...check(true), prefix_length: 13,
      rows: [prefixRow("a1", "MCWDCAL2CKALAPODAS"), prefixRow("a2", "MCWDCAL2CKALAXX"), { ...prefixRow("a3", "MCWDCAL2CKALAYY"), line: 2, input: "MCWDCAL2CKALAYY2", many: true },
        { ...prefixRow("a4", "MCWDCAL2CKALAZZ"), status: "not_onboarding", note: "Not in an onboarding group (now in Finance) - skipped" }],
      counts: { move: 3, not_onboarding: 1 }, to_move: 3, onboarding_groups: 1,
    };
    const { calls: c2 } = mockFetch({
      ...moveBatchRoutes(customerA.id, ["MCWDCAL2CKALAPODAS"]),
      "GET /api/v1/auth/me/": { body: makeMe({ email: "admin@example.test" }) },
      "GET /api/v1/customers/": { body: page([admin]) },
      [`GET ${base}/`]: { body: page([]) },
      [`GET ${base}/destinations/`]: { body: { groups: [{ id: "g52", name: "Sales", external_id: "52", site: "2001", organization: "1001", source: "VSA" }] } },
      [`POST ${base}/check-prefix/`]: { body },
      [`POST ${base}/move-now/`]: { body: moved() },
      [`POST ${base}/list-script/`]: { body: {} },
    } as never);
    renderApp("/group-moves?tab=prefix");
    await userEvent.type(await screen.findByLabelText("Devices"), "MCWDCAL2CKALAPODAS");
    const select = screen.getByLabelText("Move to group");
    await within(select).findByRole("option", { name: /Sales/ });
    await userEvent.selectOptions(select, "g52");
    expect(screen.queryByLabelText("Characters to compare")).not.toBeInTheDocument(); // whole names only (NPS-04)
    await userEvent.click(screen.getByRole("button", { name: "Check list" }));
    const result = await screen.findByRole("region", { name: "List check" });
    expect(JSON.parse(String(c2.find((c) => c.url.endsWith("/check-prefix/"))?.init?.body))).toEqual({ text: "MCWDCAL2CKALAPODAS", target_group: "g52", prefix_length: 13 });
    expect(within(result).getByRole("checkbox", { name: "Move MCWDCAL2CKALAYY" })).not.toBeChecked(); // many matches
    expect(within(result).getByRole("button", { name: "not in an onboarding group (1)" })).toBeInTheDocument();
    expect(within(result).queryByRole("checkbox", { name: "Move MCWDCAL2CKALAZZ" })).not.toBeInTheDocument();
    expect(within(result).queryByText(/No onboarding group is marked/)).not.toBeInTheDocument();
    await userEvent.click(within(result).getByRole("checkbox", { name: "Move MCWDCAL2CKALAXX" }));
    // The script holds only the ticked devices (the server re-checks the list with the same rules).
    await userEvent.click(screen.getByRole("button", { name: "Approve" }));
    await userEvent.click(screen.getByRole("button", { name: "Download python script" }));
    await waitFor(() => expect(c2.some((c) => c.url.endsWith("/list-script/"))).toBe(true));
    expect(JSON.parse(String(c2.find((c) => c.url.endsWith("/list-script/"))?.init?.body))).toEqual({
      text: "MCWDCAL2CKALAPODAS", target_group: "g52", prefix_length: 13, assets: ["a1"],
    });
    expect(c2.some((c) => c.url.endsWith("/move-now/"))).toBe(false); // the script sends nothing
    await userEvent.click(screen.getByRole("button", { name: "Apply" }));
    await waitFor(() => expect(c2.filter((c) => c.method === "POST" && c.url.endsWith("/group-move-batches/"))).toHaveLength(1));
    expect(JSON.parse(String(c2.find((c) => c.method === "POST" && c.url.endsWith("/group-move-batches/"))?.init?.body)).items).toEqual([{ asset: "a1", target_group: "g52" }]);
  });

  it("warns when no onboarding group is marked", async () => {
    window.sessionStorage.setItem("okp.selectedCustomer", customerA.id);
    const r = { ...row(1, "MCWDCAL2CKALAPODAS", "not_onboarding", "Not in an onboarding group (now in Finance) - skipped", "a1"), key: "mcwdcal2ckala", many: false };
    mockFetch({
      "GET /api/v1/auth/me/": { body: makeMe({ email: "admin@example.test" }) },
      "GET /api/v1/customers/": { body: page([admin]) },
      [`GET ${base}/`]: { body: page([]) },
      [`GET ${base}/destinations/`]: { body: { groups: [{ id: "g52", name: "Sales", external_id: "52", site: "2001", organization: "1001", source: "VSA" }] } },
      [`POST ${base}/check-prefix/`]: { body: { ...check(true), prefix_length: 13, onboarding_groups: 0, rows: [r], counts: { not_onboarding: 1 }, to_move: 0 } },
    } as never);
    renderApp("/group-moves?tab=prefix");
    await userEvent.type(await screen.findByLabelText("Devices"), "MCWDCAL2CKALAPODAS");
    const select = screen.getByLabelText("Move to group");
    await within(select).findByRole("option", { name: /Sales/ });
    await userEvent.selectOptions(select, "g52");
    await userEvent.click(screen.getByRole("button", { name: "Check list" }));
    const result = await screen.findByRole("region", { name: "List check" });
    expect(within(result).getByRole("alert")).toHaveTextContent(/No onboarding group is marked/);
  });
});
