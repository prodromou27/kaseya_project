import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { customerA, makeMe, mockFetch, page, renderApp } from "../test/utils";

const base = `/api/v1/customers/${customerA.id}`;
const READ = ["customer.read", "customer.export"];
const MANAGE = [...READ, "customer.dashboards.manage"];
const PIN = [...MANAGE, "customer.dashboards.pin"];

const dash = (over: Record<string, unknown>) => ({
  id: "x", name: "X", visibility: "private", pinned: false, widgets: [], filters: {}, is_mine: true, can_edit: true, can_delete: true,
  owner_name: "Me", created_at: "2026-12-04T00:00:00Z", updated_at: "2026-12-04T00:00:00Z", ...over,
});
const LIST = [
  dash({ id: "p1", name: "Team board", visibility: "shared", pinned: true, is_mine: false, can_edit: false, can_delete: false, owner_name: "Ann" }),
  dash({ id: "m1", name: "My board" }),
  dash({ id: "s1", name: "Ann's patching", visibility: "shared", is_mine: false, can_edit: false, can_delete: false, owner_name: "Ann" }),
];
const BOARD = dash({
  id: "b1", name: "Patch board", visibility: "shared",
  widgets: [
    { id: "w1", type: "kpi", size: "s", title: "", config: { metric: "devices" } },
    { id: "w2", type: "report", size: "m", title: "", config: { definition: "d1" } },
  ],
  filters: { device_filters: { site: "5" }, days: 30 },
});
const SUMMARY = {
  kpis: { devices: 12, online: 10, offline: 2, patch_compliance_pct: 90, patch_target_pct: 95, failed_patch_devices: 1, new_devices_30d: 3 },
  update_status: { os: { compliant: 1, missing_critical: 0, missing_other: 0, not_reporting: 0 }, third_party: { current: 1, outdated: 0, unknown: 0 } },
  compliance_trend: [], top_errors: [], sites: [],
};
const REPORT_DATA = {
  name: "Errors by code", columns: [{ key: "code", label: "Error code" }], count: 3, rows: [["0x1"], ["0x1"], ["0x2"]], note: "",
  groups: [{ value: "0x1", count: 2 }, { value: "0x2", count: 1 }], groups_truncated: false, chart: "bar", group_label: "Error code",
  filters_applied: { devices: true, days: true }, as_of: null, data_basis: "",
};
const DEFS = [{ id: "d1", name: "Errors by code", report_type: "custom", format: "csv", filters: { source: "patch_errors" }, shared: true, is_mine: true, owner: "me" }];

function routes(caps: string[], extra: Record<string, unknown> = {}) {
  window.sessionStorage.setItem("okp.selectedCustomer", customerA.id);
  return mockFetch({
    "GET /api/v1/auth/me/": { body: makeMe() },
    "GET /api/v1/customers/": { body: page([{ ...customerA, my_capabilities: caps }]) },
    [`GET ${base}/dashboards/`]: { body: LIST },
    [`POST ${base}/dashboards/`]: { status: 201, body: dash({ id: "n1", name: "Fresh" }) },
    [`GET ${base}/dashboards/b1/`]: { body: BOARD },
    [`PATCH ${base}/dashboards/b1/`]: { body: BOARD },
    [`POST ${base}/dashboards/b1/pin/`]: { body: { ...BOARD, pinned: true } },
    [`GET ${base}/dashboards/n1/`]: { body: dash({ id: "n1", name: "Fresh" }) },
    [`GET ${base}/operations-summary/`]: { body: SUMMARY },
    [`GET ${base}/report-definitions/`]: { body: page(DEFS) },
    [`GET ${base}/report-definitions/d1/data/`]: { body: REPORT_DATA },
    [`GET ${base}/assets/facets/`]: { body: { group: ["G1"], os: [], sites: [{ site_external_id: "5", site_name: "HQ" }] } },
    ...extra,
  } as never);
}

const bodyOf = (calls: { method: string; url: string; init?: RequestInit }[], method: string, url: string) =>
  JSON.parse(String([...calls].reverse().find((c) => c.method === method && c.url === url)?.init?.body));

describe("custom dashboards (DSH-02)", () => {
  it("lists pinned, own and shared dashboards; New needs the dashboards permission", async () => {
    routes(READ);
    renderApp("/dashboards");
    const pinned = await screen.findByRole("region", { name: "Pinned" });
    expect(within(pinned).getByRole("link", { name: "Team board" })).toHaveAttribute("href", "/dashboards/p1");
    expect(within(screen.getByRole("region", { name: "My dashboards" })).getByRole("link", { name: "My board" })).toBeInTheDocument();
    expect(within(screen.getByRole("region", { name: "Shared with the team" })).getByRole("link", { name: "Ann's patching" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "New dashboard" })).not.toBeInTheDocument();
  });

  it("creates a dashboard with a name and starter widgets", async () => {
    const { calls } = routes(MANAGE);
    renderApp("/dashboards");
    await userEvent.click(await screen.findByRole("button", { name: "New dashboard" }));
    await userEvent.type(screen.getByLabelText("Dashboard name"), "Fresh");
    await userEvent.click(screen.getByRole("button", { name: "Create dashboard" }));
    await screen.findByRole("heading", { name: "Fresh" });
    const body = bodyOf(calls, "POST", `${base}/dashboards/`);
    expect(body.name).toBe("Fresh");
    expect(body.visibility).toBe("private");
    expect(body.widgets.map((w: { type: string }) => w.type)).toContain("kpi");
  });

  it("renders a KPI and a report widget using the dashboard filters", async () => {
    const { calls } = routes(READ);
    renderApp("/dashboards/b1");
    expect(await screen.findByRole("heading", { name: "Patch board" })).toBeInTheDocument();
    expect(await screen.findByText("12")).toBeInTheDocument(); // Devices KPI
    const chart = await screen.findByRole("figure", { name: "Rows by Error code" });
    await userEvent.click(within(chart).getByRole("button", { name: "Show as table" }));
    expect(within(chart).getByRole("table", { name: "Rows by Error code" })).toBeInTheDocument();
    const dataCall = calls.find((c) => c.url.startsWith(`${base}/report-definitions/d1/data/`));
    expect(dataCall?.url).toContain("site=5");
    expect(dataCall?.url).toContain("days=30");
    expect(screen.getByRole("group", { name: "Dashboard filters" })).toHaveTextContent("Applies to report widgets");
  });

  it("hides editing when the dashboard cannot be edited, and pin without the permission", async () => {
    routes(MANAGE, { [`GET ${base}/dashboards/b1/`]: { body: { ...BOARD, can_edit: false, is_mine: false } } });
    renderApp("/dashboards/b1");
    await screen.findByRole("heading", { name: "Patch board" });
    expect(screen.queryByRole("button", { name: "Edit dashboard" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Pin for everyone" })).not.toBeInTheDocument();
  });

  it("pins a shared dashboard with the pin permission", async () => {
    const { calls } = routes(PIN);
    renderApp("/dashboards/b1");
    await userEvent.click(await screen.findByRole("button", { name: "Pin for everyone" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url === `${base}/dashboards/b1/pin/`)).toBe(true));
  });

  it("moves a widget up and saves the new order", async () => {
    const { calls } = routes(MANAGE);
    renderApp("/dashboards/b1");
    await userEvent.click(await screen.findByRole("button", { name: "Edit dashboard" }));
    await userEvent.click(screen.getByRole("button", { name: "Move Errors by code up" }));
    await userEvent.click(screen.getByRole("button", { name: "Save dashboard" }));
    await waitFor(() => expect(calls.some((c) => c.method === "PATCH")).toBe(true));
    const body = bodyOf(calls, "PATCH", `${base}/dashboards/b1/`);
    expect(body.widgets.map((w: { id: string }) => w.id)).toEqual(["w2", "w1"]);
    expect(body.filters).toEqual({ device_filters: { site: "5" }, days: 30 });
  });

  it("adds a widget from the catalogue", async () => {
    const { calls } = routes(MANAGE);
    renderApp("/dashboards/b1");
    await userEvent.click(await screen.findByRole("button", { name: "Edit dashboard" }));
    await userEvent.click(screen.getByRole("button", { name: "Add a widget" }));
    const catalogue = screen.getByRole("region", { name: "Widget catalogue" });
    await userEvent.click(within(catalogue).getByRole("button", { name: "Add Sites needing attention" }));
    await userEvent.click(screen.getByRole("button", { name: "Save dashboard" }));
    await waitFor(() => expect(calls.some((c) => c.method === "PATCH")).toBe(true));
    const body = bodyOf(calls, "PATCH", `${base}/dashboards/b1/`);
    expect(body.widgets.map((w: { type: string }) => w.type)).toEqual(["kpi", "report", "sites"]);
  });

  it("renames a widget, and the board shows the new title", async () => {
    const { calls } = routes(MANAGE);
    renderApp("/dashboards/b1");
    await userEvent.click(await screen.findByRole("button", { name: "Edit dashboard" }));
    expect(screen.queryByLabelText(/Title of Devices/)).not.toBeInTheDocument(); // key figures keep their label
    await userEvent.type(screen.getByLabelText("Title of Errors by code"), "Patch failures");
    await userEvent.click(screen.getByRole("button", { name: "Save dashboard" }));
    await waitFor(() => expect(calls.some((c) => c.method === "PATCH")).toBe(true));
    expect(bodyOf(calls, "PATCH", `${base}/dashboards/b1/`).widgets[1].title).toBe("Patch failures");
  });

  it("shows a widget's own title", async () => {
    routes(READ, { [`GET ${base}/dashboards/b1/`]: { body: { ...BOARD, widgets: [
      { id: "w2", type: "report", size: "m", title: "Patch failures", config: { definition: "d1" } },
      { id: "w3", type: "sites", size: "m", title: "Problem sites", config: {} },
    ] } } });
    renderApp("/dashboards/b1");
    expect(await screen.findByRole("heading", { name: "Patch failures" })).toBeInTheDocument();
    expect(await screen.findByRole("heading", { name: "Problem sites" })).toBeInTheDocument();
  });

  it("a report widget whose report is gone says so", async () => {
    routes(READ, { [`GET ${base}/report-definitions/d1/data/`]: { status: 404, body: { error: { code: "not_found", message: "Not found.", request_id: "r", details: {} } } } });
    renderApp("/dashboards/b1");
    expect(await screen.findByText("This saved report is no longer available. Remove the widget.")).toBeInTheDocument();
  });

  it("an approver can delete a dashboard whose owner left", async () => {
    const { calls } = routes(PIN, {
      [`GET ${base}/dashboards/b1/`]: { body: { ...BOARD, is_mine: false, can_edit: false, can_delete: true } },
      [`DELETE ${base}/dashboards/b1/`]: { status: 204, body: null },
    });
    renderApp("/dashboards/b1");
    await userEvent.click(await screen.findByRole("button", { name: "Delete dashboard" }));
    expect(calls.some((c) => c.method === "DELETE")).toBe(false); // asked first
    await userEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Delete dashboard" }));
    await waitFor(() => expect(calls.some((c) => c.method === "DELETE" && c.url === `${base}/dashboards/b1/`)).toBe(true));
  });

  it("no delete without the API's permission", async () => {
    routes(MANAGE, { [`GET ${base}/dashboards/b1/`]: { body: { ...BOARD, is_mine: false, can_edit: false, can_delete: false } } });
    renderApp("/dashboards/b1");
    await screen.findByRole("heading", { name: "Patch board" });
    expect(screen.queryByRole("button", { name: "Delete dashboard" })).not.toBeInTheDocument();
  });

  it("marks Dashboards as the current menu page on a dashboard", async () => {
    routes(READ);
    renderApp("/dashboards/b1");
    const nav = await screen.findByRole("navigation", { name: "Main" });
    await waitFor(() => expect(within(nav).getByRole("link", { name: "Custom dashboards" })).toHaveAttribute("aria-current", "page"));
  });
});
