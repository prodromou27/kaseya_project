import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import type { CfItem, CfJob, CustomFieldDef } from "../lib/types";
import { customerA, makeMe, mockFetch, page, renderApp } from "../test/utils";

const base = `/api/v1/customers/${customerA.id}`;
const engineerCaps = ["customer.read", "customer.export", "customer.custom_field.assign"];
const adminCaps = [...engineerCaps, "customer.custom_field.bulk_assign", "customer.custom_field.approve"];
const field = (over: Partial<CustomFieldDef> = {}): CustomFieldDef => ({
  id: "f1", external_id: "901", name: "PatchRing", description: "Patch deployment ring", type: "Text", default_value: "Ring 2",
  is_read_only: false, contexts: ["Organization", "Device"], expiration_date: null, present: true, fetched_at: "2026-11-18T08:00:00Z",
  portal_writable: true, requires_approval: false, allowed_values: [], integration: "VSA", editable: true, device_capable: true, reason: "", ...over,
});
const job = (over: Partial<CfJob> = {}): CfJob => ({
  id: "j1", field: "f1", field_name: "PatchRing", field_type: "Text", field_external_id: "901", integration: "VSA", value: "Ring 0",
  per_device_values: false, source: "list", source_label: "Pasted list", source_filename: "", retry_of: null, state: "draft",
  state_label: "Draft (review matches)", created_by: "eng@example.test", created_at: "2026-11-18T09:00:00Z", previewed_at: null, preview_expires_at: null,
  confirmed_by: null, confirmed_at: null, approval_required: false, approved_by: null, approved_at: null, cancel_requested: false,
  started_at: null, finished_at: null, error_code: "", counts: { items: 3, match: { matched: 2, not_found: 1 } },
  writes: { available: true, reason: "" }, ...over,
});
const item = (over: Partial<CfItem>): CfItem => ({
  id: "i1", position: 0, input_identifier: "WS-FIN-001", input_kind: "hostname", input_row: null, match_status: "matched",
  match_label: "Matched", match_note: "", candidates: [], asset: "a1", device_external_id: "d1", hostname: "WS-FIN-001", site: "HQ",
  group: "Workstations", requested_value: "Ring 0", included: true, current_value: null, current_source: "", device_assigned: null,
  action: "", action_label: "Not previewed", action_note: "", result: "pending", result_label: "Pending", final_value: null,
  http_status: null, error_code: "", finished_at: null, ...over,
});

function routes(extra: Record<string, unknown> = {}, caps: string[] = adminCaps) {
  const me = { ...customerA, my_capabilities: caps };
  return mockFetch({
    "GET /api/v1/auth/me/": { body: makeMe({ memberships: [{ customer: { id: customerA.id, code: "ACME", name: "Acme Ltd" }, role: caps === adminCaps ? "admin" : "engineer", capabilities: caps }] }) },
    "GET /api/v1/customers/": { body: page([me]) },
    [`GET ${base}/custom-fields/`]: { body: [field(), field({ id: "f2", name: "Cost Center", type: "Number" })] },
    [`GET ${base}/custom-field-jobs/`]: { body: page([]) },
    [`GET ${base}/assets/`]: { body: page([]) },
    [`GET ${base}/custom-field-allowlist/`]: { body: [{ id: "w1", name: "PatchRing", state: "approved" }] },
    ...extra,
  } as never);
}

describe("Custom fields", () => {
  it("pastes a list, previews by itself and applies after one explicit confirmation", async () => {
    let state = job();
    const items = { current: [item({}), item({ id: "i2", position: 1, input_identifier: "WS-HR-005", hostname: "WS-HR-005" }), item({ id: "i3", position: 2, input_identifier: "NOPE", match_status: "not_found", match_label: "Not found", hostname: "", included: false })] };
    const { calls } = routes({
      [`POST ${base}/custom-field-jobs/`]: { status: 201, body: state },
      [`GET ${base}/custom-field-jobs/j1/`]: () => ({ body: state }),
      [`GET ${base}/custom-field-jobs/j1/items/`]: () => ({ body: page(items.current) }),
      [`POST ${base}/custom-field-jobs/j1/preview/`]: () => {
        state = job({ state: "previewed", state_label: "Preview ready", counts: { items: 3, action: { update: 1, assign: 1 }, to_change: 2, updates: 1 } });
        items.current = [
          item({ action: "update", action_label: "Update", current_value: "Ring 1", current_source: "device", device_assigned: true }),
          item({ id: "i2", position: 1, input_identifier: "WS-HR-005", hostname: "WS-HR-005", action: "assign", action_label: "Assign", current_value: "Ring 2", current_source: "inherited" }),
        ];
        return { body: state };
      },
      [`POST ${base}/custom-field-jobs/j1/confirm/`]: () => {
        state = job({ state: "completed", state_label: "Completed", counts: { items: 3, result: { verified: 2, not_run: 1 }, to_change: 2 } });
        items.current = [item({ result: "verified", result_label: "Verified success", final_value: "Ring 0" }), item({ id: "i2", position: 1, hostname: "WS-HR-005", input_identifier: "WS-HR-005", result: "verified", result_label: "Verified success", final_value: "Ring 0" })];
        return { body: state };
      },
    });
    renderApp("/custom-fields");
    await userEvent.click(await screen.findByRole("tab", { name: "Import list" }));
    await userEvent.type(screen.getByLabelText(/Workstations \(one per line/), "WS-FIN-001{enter}WS-HR-005{enter}NOPE");
    await userEvent.selectOptions(screen.getByLabelText("Custom field"), "f1");
    await userEvent.type(screen.getByLabelText("Value"), "Ring 0");
    await userEvent.click(screen.getByRole("button", { name: "Find devices" }));
    const created = calls.find((c) => c.method === "POST" && c.url === `${base}/custom-field-jobs/`);
    expect(JSON.parse(String(created?.init?.body))).toEqual({ field: "f1", value: "Ring 0", source: "list", text: "WS-FIN-001\nWS-HR-005\nNOPE" });

    // No line needs a choice, so the preview starts without another click.
    const preview = await screen.findByRole("table", { name: "Preview of changes" });
    expect(calls.filter((c) => c.url === `${base}/custom-field-jobs/j1/preview/`)).toHaveLength(1);
    expect(within(preview).getByText("Ring 1")).toBeInTheDocument();
    expect(within(preview).getByText("inherited")).toBeInTheDocument();
    // APR-01: nothing is sent until Approve is pressed; then Apply, Download python script and Discard appear.
    const approval = screen.getByRole("group", { name: "Approve the change" });
    expect(approval).toHaveTextContent("Set PatchRing on 2 workstations in VSA X, overwriting a different value on 1 of them");
    expect(within(approval).queryByRole("button", { name: "Apply" })).not.toBeInTheDocument();
    await userEvent.click(within(approval).getByRole("button", { name: "Approve" }));
    expect(within(approval).getByRole("link", { name: "Download python script" })).toHaveAttribute("href", `${base}/custom-field-jobs/j1/script/`);
    expect(within(approval).getByRole("button", { name: "Discard" })).toBeEnabled();
    await userEvent.click(within(approval).getByRole("button", { name: "Apply" }));
    const confirmCall = calls.find((c) => c.url === `${base}/custom-field-jobs/j1/confirm/`);
    expect(JSON.parse(String(confirmCall?.init?.body))).toEqual({ confirm: true, acknowledge_overwrite: true });
    const results = await screen.findByRole("table", { name: "Results" });
    expect(within(results).getAllByText("Verified success")).toHaveLength(2);
    expect(screen.getByRole("link", { name: "Download results (Excel)" })).toHaveAttribute("href", `${base}/custom-field-jobs/j1/report/?type=xlsx`);
  });

  it("shows a dropdown of predefined values and sends the chosen one", async () => {
    const { calls } = routes({
      [`GET ${base}/custom-fields/`]: { body: [field({ allowed_values: ["Ring 1", "Ring 2", "TBD"] })] },
      [`GET ${base}/assets/`]: { body: page([{ id: "a1", hostname: "WS-1", site_name: "HQ", site_external_id: "1", group_name: "WS", os_name: "Windows 11", serial_number: "S1" }]) },
      [`POST ${base}/custom-field-jobs/`]: { status: 201, body: job({ source: "selection" }) },
      [`GET ${base}/custom-field-jobs/j1/`]: { body: job() },
      [`POST ${base}/custom-field-jobs/j1/preview/`]: { body: job({ state: "previewing" }) },
      [`GET ${base}/custom-field-jobs/j1/items/`]: { body: page([]) },
    });
    renderApp("/custom-fields");
    await userEvent.click(await screen.findByLabelText("Select WS-1"));
    await userEvent.selectOptions(screen.getByLabelText("Custom field"), "f1");
    const valueField = screen.getByLabelText("Value");
    expect(valueField.tagName).toBe("SELECT"); // a dropdown, not a free-text input
    expect(within(valueField).getByRole("option", { name: "Ring 1" })).toBeInTheDocument();
    await userEvent.selectOptions(valueField, "Ring 1");
    await userEvent.click(screen.getByRole("button", { name: "Review devices" }));
    const created = calls.find((c) => c.method === "POST" && c.url === `${base}/custom-field-jobs/`);
    expect(JSON.parse(String(created?.init?.body)).value).toBe("Ring 1");
  });

  it("keeps the device selection across pages and sends a fixed list", async () => {
    const dev = (i: number) => ({ id: `a${i}`, hostname: `WS-${i}`, site_name: "HQ", site_external_id: "1", group_name: "WS", os_name: "Windows 11", serial_number: `S${i}` });
    const { calls } = routes({
      [`GET ${base}/assets/`]: (_init: unknown, url: URL) => ({ body: url.search.includes("page=2")
        ? { count: 3, next: null, previous: "p1", results: [dev(3)] }
        : { count: 3, next: "p2", previous: null, results: [dev(1), dev(2)] } }),
      [`POST ${base}/custom-field-jobs/`]: { status: 201, body: job({ source: "selection" }) },
      [`GET ${base}/custom-field-jobs/j1/`]: { body: job() },
      [`POST ${base}/custom-field-jobs/j1/preview/`]: { body: job({ state: "previewing" }) },
      [`GET ${base}/custom-field-jobs/j1/items/`]: { body: page([]) },
    });
    renderApp("/custom-fields");
    await userEvent.click(await screen.findByLabelText("Select WS-1"));
    await userEvent.click(screen.getByRole("button", { name: "Next" }));
    await userEvent.click(await screen.findByLabelText("Select WS-3"));
    expect(screen.getByText(/2 devices selected/)).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText("Custom field"), "f2");
    expect(screen.getByLabelText("Value")).toHaveAttribute("type", "number");
    await userEvent.type(screen.getByLabelText("Value"), "42");
    await userEvent.click(screen.getByRole("button", { name: "Review devices" }));
    const created = calls.find((c) => c.method === "POST" && c.url === `${base}/custom-field-jobs/`);
    expect(JSON.parse(String(created?.init?.body))).toEqual({ field: "f2", value: "42", source: "selection", assets: ["a1", "a3"] });
  });

  it("puts a placeholder on every device without a value and leaves the others unchanged", async () => {
    const { calls } = routes({
      [`GET ${base}/assets/`]: { body: { count: 130, next: null, previous: null, results: [] } },
      [`GET ${base}/assets/facets/`]: { body: { sites: [{ site_external_id: "11", site_name: "HQ" }], groups: [] } },
      [`POST ${base}/custom-field-jobs/`]: { status: 201, body: job({ source: "selection", value: "TBD", only_if_empty: true }) },
      [`GET ${base}/custom-field-jobs/j1/`]: { body: job({ value: "TBD", only_if_empty: true }) },
      [`POST ${base}/custom-field-jobs/j1/preview/`]: { body: job({ state: "previewing", only_if_empty: true }) },
      [`GET ${base}/custom-field-jobs/j1/items/`]: { body: page([]) },
    });
    renderApp("/custom-fields");
    await userEvent.click(await screen.findByRole("tab", { name: "Placeholder for all devices" }));
    const fieldSelect = await screen.findByLabelText("Field");
    expect(within(fieldSelect).queryByRole("option", { name: "Cost Center" })).not.toBeInTheDocument(); // text fields only
    await userEvent.selectOptions(fieldSelect, "f1");
    expect(screen.getByLabelText("Placeholder value")).toHaveValue("TBD");
    expect(await screen.findByText(/will be checked; only those without a value are changed/)).toHaveTextContent("130 devices");
    await userEvent.click(screen.getByRole("button", { name: "Review devices" }));
    const created = calls.find((c) => c.method === "POST" && c.url === `${base}/custom-field-jobs/`);
    expect(JSON.parse(String(created?.init?.body))).toEqual({ field: "f1", value: "TBD", source: "selection", filters: {}, only_if_empty: true });
    expect(await screen.findByText("only devices without a value")).toBeInTheDocument();
  });

  it("selects every device whose field is still the placeholder, to set the final value", async () => {
    const { calls } = routes({
      [`GET ${base}/assets/`]: { body: { count: 2, next: null, previous: null, results: [] } },
      [`POST ${base}/custom-field-jobs/`]: { status: 201, body: job({ source: "selection" }) },
      [`GET ${base}/custom-field-jobs/j1/`]: { body: job() },
      [`POST ${base}/custom-field-jobs/j1/preview/`]: { body: job({ state: "previewing" }) },
      [`GET ${base}/custom-field-jobs/j1/items/`]: { body: page([]) },
    });
    renderApp("/custom-fields");
    const by = await screen.findByLabelText("Filter by custom field");
    await within(by).findByRole("option", { name: "PatchRing" }); // approved names load first
    await userEvent.selectOptions(by, "PatchRing");
    await userEvent.selectOptions(screen.getByLabelText("Condition"), "equals");
    await userEvent.type(screen.getByLabelText("Compare with"), "TBD");
    await userEvent.click(await screen.findByLabelText(/Use all 2 devices matching/));
    await userEvent.selectOptions(screen.getByLabelText("Custom field"), "f1");
    await userEvent.type(screen.getByLabelText("Value"), "Ring 0");
    await userEvent.click(screen.getByRole("button", { name: "Review devices" }));
    const list = calls.filter((c) => c.url.startsWith(`${base}/assets/?`)).at(-1);
    expect(list?.url).toContain("custom_field=PatchRing");
    expect(list?.url).toContain("custom_field_state=equals");
    const created = calls.find((c) => c.method === "POST" && c.url === `${base}/custom-field-jobs/`);
    expect(JSON.parse(String(created?.init?.body)).filters).toEqual({ custom_field: "PatchRing", custom_field_state: "equals", custom_field_value: "TBD" });
  });

  it("says why nothing can be applied when every device already has a value", async () => {
    const previewed = job({ state: "previewed", value: "TBD", only_if_empty: true, previewed_at: "2026-11-25T09:00:00Z",
      counts: { items: 3, match: { matched: 3 }, action: { skip: 3 }, to_change: 0, updates: 0,
        not_changed: { "Has a value from the organisation, site or group; left unchanged": 2, "Already has a value; left unchanged": 1 } } });
    routes({
      [`GET ${base}/custom-field-jobs/`]: { body: page([previewed]) },
      [`GET ${base}/custom-field-jobs/j1/`]: { body: previewed },
      [`GET ${base}/custom-field-jobs/j1/items/`]: { body: page([]) },
    });
    renderApp("/custom-fields");
    await userEvent.click(await screen.findByRole("tab", { name: "Assignment history" }));
    await userEvent.click(await screen.findByRole("button", { name: /PatchRing = TBD/ }));
    expect(await screen.findByText(/Nothing to apply:/)).toBeInTheDocument();
    const reasons = screen.getByRole("list", { name: "Why devices are not changed" });
    expect(reasons).toHaveTextContent("2 devices: Has a value from the organisation, site or group; left unchanged");
    expect(reasons).toHaveTextContent("1 device: Already has a value; left unchanged");
    expect(screen.queryByRole("button", { name: "Approve" })).not.toBeInTheDocument();
  });

  it("explains why the change cannot be applied while writes are off", async () => {
    routes({
      [`GET ${base}/custom-field-jobs/`]: { body: page([job({ state: "previewed", state_label: "Preview ready", counts: { to_change: 1, action: { assign: 1 } }, writes: { available: false, reason: "Writing custom fields to VSA X is switched off on this server." } })]) },
      [`GET ${base}/custom-field-jobs/j1/`]: { body: job({ state: "previewed", state_label: "Preview ready", counts: { to_change: 1, action: { assign: 1 } }, writes: { available: false, reason: "Writing custom fields to VSA X is switched off on this server." } }) },
      [`GET ${base}/custom-field-jobs/j1/items/`]: { body: page([item({ action: "assign", action_label: "Assign", current_source: "none" })]) },
    });
    renderApp("/custom-fields");
    // Administrators see prepared jobs at the top of the page; no trip through the history.
    const waiting = await screen.findByRole("region", { name: "Waiting for you to apply" });
    expect(waiting).toHaveTextContent("Prepared by eng@example.test");
    await userEvent.click(within(waiting).getByRole("button", { name: "Review and apply" }));
    expect(await screen.findByText(/Cannot apply yet: Writing custom fields to VSA X is switched off/)).toBeInTheDocument();
    expect(screen.getByText("Unassigned")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Approve" }));
    expect(screen.getByRole("button", { name: "Apply" })).toBeDisabled();
    // The script stays available: it runs from a workstation, not from this server.
    expect(screen.getByRole("link", { name: "Download python script" })).toBeInTheDocument();
  });

  it("discards prepared jobs from the waiting list, all with nothing to apply at once", async () => {
    const empty1 = job({ id: "e1", state: "previewed", counts: { to_change: 0, action: { skip: 3 } } });
    const empty2 = job({ id: "e2", state: "previewed", counts: { to_change: 0, action: { skip: 1 } } });
    const real = job({ id: "r1", state: "previewed", value: "Ring 2", counts: { to_change: 9, action: { update: 9 } } });
    const { calls } = routes({
      [`GET ${base}/custom-field-jobs/`]: { body: page([empty1, empty2, real]) },
      [`POST ${base}/custom-field-jobs/e1/cancel/`]: { body: { ...empty1, state: "cancelled" } },
      [`POST ${base}/custom-field-jobs/e2/cancel/`]: { body: { ...empty2, state: "cancelled" } },
      [`POST ${base}/custom-field-jobs/r1/cancel/`]: { body: { ...real, state: "cancelled" } },
    });
    renderApp("/custom-fields");
    const waiting = await screen.findByRole("region", { name: "Waiting for you to apply" });
    expect(within(waiting).getAllByText("nothing to apply")).toHaveLength(2);
    expect(waiting).toHaveTextContent("on 9 devices");
    await userEvent.click(within(waiting).getByRole("button", { name: "Discard 2 with nothing to apply" }));
    const cancelled = () => calls.filter((c) => c.method === "POST" && c.url.endsWith("/cancel/")).map((c) => c.url.split("/").at(-3));
    await waitFor(() => expect(cancelled()).toEqual(["e1", "e2"]));
    await userEvent.click(within(waiting).getAllByRole("button", { name: /^Discard PatchRing set to Ring 2/ })[0]!);
    await waitFor(() => expect(cancelled()).toEqual(["e1", "e2", "r1"]));
  });

  it("stops a running job at once", async () => {
    const running = job({ state: "running", counts: { to_change: 4, result: { pending: 3, verified: 1 } } });
    const { calls } = routes({
      [`GET ${base}/custom-field-jobs/`]: { body: page([running]) },
      [`GET ${base}/custom-field-jobs/j1/`]: { body: running },
      [`GET ${base}/custom-field-jobs/j1/items/`]: { body: page([]) },
      [`POST ${base}/custom-field-jobs/j1/cancel/`]: { body: { ...running, state: "cancelled", error_code: "stopped" } },
    });
    renderApp("/custom-fields");
    await userEvent.click(await screen.findByRole("tab", { name: "Assignment history" }));
    await userEvent.click(await screen.findByRole("button", { name: "PatchRing = Ring 0" }));
    await userEvent.click(await screen.findByRole("button", { name: "Stop job" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url.endsWith("/j1/cancel/"))).toBe(true));
  });

  it("lets engineers preview but leaves applying to an administrator", async () => {
    const previewed = job({ state: "previewed", state_label: "Preview ready", counts: { to_change: 1, action: { assign: 1 } } });
    routes({
      [`GET ${base}/custom-field-jobs/`]: { body: page([previewed]) },
      [`GET ${base}/custom-field-jobs/j1/`]: { body: previewed },
      [`GET ${base}/custom-field-jobs/j1/items/`]: { body: page([item({ action: "assign", action_label: "Assign", current_source: "none" })]) },
    }, engineerCaps);
    renderApp("/custom-fields");
    await userEvent.click(await screen.findByRole("tab", { name: "Assignment history" }));
    await userEvent.click(await screen.findByRole("button", { name: "PatchRing = Ring 0" }));
    expect(await screen.findByText("Ready for an administrator")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Waiting for you to apply" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Download python script" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Preview again" })).toBeEnabled();
  });

  it("shows read-only users the history and field overview only", async () => {
    mockFetch({
      "GET /api/v1/auth/me/": { body: makeMe() },
      "GET /api/v1/customers/": { body: page([customerA]) },
      [`GET ${base}/custom-fields/`]: { body: [field(), field({ id: "f3", name: "Script Managed Tag", editable: false, device_capable: false, reason: "Read-only in VSA X", portal_writable: false })] },
      [`GET ${base}/custom-field-jobs/`]: { body: page([]) },
    } as never);
    renderApp("/custom-fields");
    expect(await screen.findByRole("tab", { name: "Assignment history" })).toBeInTheDocument();
    expect(screen.queryByRole("tab", { name: "Import list" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: "Field overview" }));
    const table = await screen.findByRole("table", { name: "Custom fields in VSA X" });
    expect(within(table).getByText("Read-only in VSA X")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Read fields from VSA X" })).not.toBeInTheDocument();
  });

  it("rings by name prepares a custom field job for the ticked devices (NPS-01)", async () => {
    const ringRow = (asset: string | null, host: string, status: string, over = {}) => ({
      line: 1, input: "MCWDCAL2CKALAPODAS", key: "mcwdcal2ckala", status, note: status === "excluded" ? "Server: workstations only" : "",
      asset_id: asset, hostname: host, site: "HQ", group: "WS", many: false, ...over,
    });
    const { calls } = routes({
      [`GET ${base}/custom-fields/`]: { body: [field({ allowed_values: ["Ring 1", "Ring 2"] }), field({ id: "f2", name: "Cost Center", type: "Text" })] },
      [`POST ${base}/custom-field-jobs/check-prefix/`]: { body: { match: "whole_name", rows: [
        ringRow("a1", "MCWDCAL2CKALAPODAS", "matched"), ringRow("s1", "MCWDCAL2CKALASRV", "excluded", { line: 3, input: "MCWDCAL2CKALASRV" }),
        ringRow(null, "", "not_found", { line: 2, input: "NOPE-NOT-HERE-1", key: "nope-not-here" }),
      ] } },
      [`POST ${base}/custom-field-jobs/`]: { status: 201, body: job({ source: "selection", value: "Ring 2" }) },
      [`GET ${base}/custom-field-jobs/j1/`]: { body: job({ value: "Ring 2" }) },
      [`POST ${base}/custom-field-jobs/j1/preview/`]: { body: job({ state: "previewing" }) },
      [`GET ${base}/custom-field-jobs/j1/items/`]: { body: page([]) },
    });
    renderApp("/custom-fields");
    await userEvent.click(await screen.findByRole("tab", { name: "Rings by name" }));
    const fieldSelect = await screen.findByLabelText("Ring field");
    expect(fieldSelect).toHaveValue("f1"); // the only field with "ring" in its name
    expect(within(fieldSelect).queryByRole("option", { name: "Cost Center" })).not.toBeInTheDocument(); // no value list
    await userEvent.selectOptions(screen.getByLabelText("Ring"), "Ring 2");
    expect(screen.queryByLabelText("Characters to compare")).not.toBeInTheDocument(); // whole names only
    await userEvent.type(screen.getByLabelText("Devices"), "MCWDCAL2CKALAPODAS");
    await userEvent.click(screen.getByRole("button", { name: "Check list" }));
    const result = await screen.findByRole("region", { name: "Matched devices" });
    expect(within(result).getByRole("checkbox", { name: "Include MCWDCAL2CKALAPODAS" })).toBeChecked();
    expect(within(result).queryByRole("checkbox", { name: "Include MCWDCAL2CKALASRV" })).not.toBeInTheDocument();
    expect(within(result).getByText("Server: workstations only")).toBeInTheDocument();
    const checked = calls.find((c) => c.url === `${base}/custom-field-jobs/check-prefix/`);
    expect(JSON.parse(String(checked?.init?.body))).toEqual({ field: "f1", text: "MCWDCAL2CKALAPODAS" });
    await userEvent.click(screen.getByRole("button", { name: "Prepare ring change for 1 device" }));
    const created = calls.find((c) => c.method === "POST" && c.url === `${base}/custom-field-jobs/`);
    expect(JSON.parse(String(created?.init?.body))).toEqual({ field: "f1", value: "Ring 2", source: "selection", assets: ["a1"], origin: "name_prefix" });
  });
});
