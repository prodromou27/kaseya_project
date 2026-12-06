import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { customerA, historyBack, makeMe, mockFetch, page, renderApp } from "../test/utils";

const base = `/api/v1/customers/${customerA.id}`;
const exporter = { ...customerA, my_capabilities: ["customer.read", "customer.export"] };
const field = (key: string, label: string, type = "text", values: string[] = []) => ({
  key, label, type, values, operators: type === "enum" ? ["in", "not_in"] : ["contains", "equals"],
});
const SOURCES = [
  { key: "devices", label: "Devices", description: "One row per device.", note: "", default_columns: ["hostname"], device_based: true, time_field: "",
    fields: [field("hostname", "Device"), field("group", "Group"), field("last_seen", "Last seen", "date"),
      { key: "disk_free", label: "Disk free %", type: "number", values: [], operators: ["gt", "lt"] }] },
  { key: "subnets", label: "Subnets", description: "One row per subnet.", note: "", default_columns: ["cidr"], device_based: false, time_field: "",
    fields: [field("cidr", "Subnet")] },
  { key: "patch_errors", label: "Patch errors", description: "One row per failure.", note: "", default_columns: ["hostname"], device_based: true,
    time_field: "occurred_at", fields: [field("hostname", "Device"), field("code", "Error code"), field("occurred_at", "Occurred", "date")] },
];
const TEMPLATES = [
  { key: "stale_devices", title: "Stale devices", description: "Devices not seen.", formats: ["csv"], required_capabilities: ["customer.export"],
    columns: [], limitations: "", filters: {}, builder_preset: { source: "devices", title: "Devices not seen for 30 days" } },
];
const PREVIEW = {
  spec: {}, columns: [{ key: "group", label: "Group" }], count: 3, rows: [["G1"], ["G1"], ["G2"]], note: "",
  groups: [{ value: "G1", count: 2 }, { value: "G2", count: 1 }], groups_truncated: false, chart: "bar", group_label: "Group",
};
const DEFS = [
  { id: "d1", name: "Team rings", report_type: "custom", format: "csv", filters: { source: "devices" }, shared: true, is_mine: false, owner: "eng@example.test" },
  { id: "d2", name: "My devices", report_type: "custom", format: "csv", filters: { source: "devices" }, shared: false, is_mine: true, can_delete: true, owner: "me@example.test" },
];

function routes(extra: Record<string, unknown> = {}) {
  window.sessionStorage.setItem("okp.selectedCustomer", customerA.id);
  return mockFetch({
    "GET /api/v1/auth/me/": { body: makeMe() },
    "GET /api/v1/customers/": { body: page([exporter]) },
    "GET /api/v1/report-templates/": { body: TEMPLATES },
    "GET /api/v1/report-sources/": { body: SOURCES },
    "GET /api/v1/reports/inbox/": { body: [] },
    [`GET ${base}/reports/`]: { body: page([]) },
    [`GET ${base}/report-definitions/`]: { body: page(DEFS) },
    [`GET ${base}/report-schedules/`]: { body: page([]) },
    [`GET ${base}/assets/facets/`]: { body: { group: ["G1", "G2"], os: [], site: ["5"], sites: [{ site_external_id: "5", site_name: "HQ" }], device_type: [] } },
    [`GET ${base}/device-scopes/`]: { body: [] },
    [`POST ${base}/custom-reports/preview/`]: { body: PREVIEW },
    [`POST ${base}/report-definitions/`]: { status: 201, body: { id: "d3" } },
    ...extra,
  } as never);
}

const lastBody = (calls: { method: string; url: string; init?: RequestInit }[], url: string) =>
  JSON.parse(String([...calls].reverse().find((c) => c.method === "POST" && c.url === url)?.init?.body));

describe("reports area (RPB-04)", () => {
  it.each([
    ["/reports?tab=custom", "Report builder", "Build your own"],
    ["/reports?tab=new", "Report builder", "Templates"],
    ["/reports?tab=history", "Downloads", null],
    ["/reports?tab=inbox", "Downloads", null],
    ["/reports?tab=scheduled", "Schedules", null],
    ["/reports?tab=saved", "Saved reports", null],
    ["/reports?tab=foo", "Report builder", "Templates"],
  ])("old and new tab URL %s opens %s", async (url, current, mode) => {
    routes();
    renderApp(url);
    const nav = await screen.findByRole("navigation", { name: "Report pages" });
    expect(within(nav).getByRole("link", { name: current })).toHaveAttribute("aria-current", "page");
    if (mode) expect(await screen.findByRole("tab", { name: mode })).toHaveAttribute("aria-selected", "true");
  });

  it("the builder sends device filters, grouping and the chart, and draws the chart with a table view", async () => {
    const { calls } = routes();
    renderApp("/reports?tab=builder&mode=custom");
    await screen.findByRole("radiogroup", { name: "Data source" });
    await userEvent.selectOptions(await screen.findByLabelText("Site"), "5");
    await userEvent.selectOptions(screen.getByLabelText("Group by"), "group");
    await userEvent.selectOptions(screen.getByLabelText("Chart"), "bar");
    await userEvent.click(screen.getByRole("button", { name: "Preview" }));
    const body = lastBody(calls, `${base}/custom-reports/preview/`);
    expect(body).toMatchObject({ source: "devices", device_filters: { site: "5" }, group_by: "group", chart: "bar" });
    const chart = await screen.findByRole("figure", { name: "Rows by Group" });
    expect(within(chart).getByRole("img", { name: /G1: 2/ })).toBeInTheDocument();
    await userEvent.click(within(chart).getByRole("button", { name: "Show as table" }));
    const table = within(chart).getByRole("table", { name: "Rows by Group" });
    expect(within(table).getByRole("cell", { name: "G2" })).toBeInTheDocument();
  });

  it("hides device filters for data without devices and the time range without a date", async () => {
    routes();
    renderApp("/reports?tab=builder&mode=custom");
    await screen.findByLabelText("Site");
    expect(screen.queryByLabelText("Time range")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("radio", { name: /Subnets/ }));
    expect(screen.queryByLabelText("Site")).not.toBeInTheDocument();
    expect(screen.getByText(/no devices to filter/i)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("radio", { name: /Patch errors/ }));
    expect(screen.getByLabelText("Time range")).toBeInTheDocument();
  });

  it("saves a report shared with the team", async () => {
    const { calls } = routes();
    renderApp("/reports?tab=builder&mode=custom");
    await screen.findByRole("radiogroup", { name: "Data source" });
    await userEvent.type(screen.getByLabelText("Report name"), "Fleet");
    await userEvent.click(screen.getByLabelText("Share with the team"));
    await userEvent.click(screen.getByRole("button", { name: "Save report" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url === `${base}/report-definitions/`)).toBe(true));
    expect(lastBody(calls, `${base}/report-definitions/`)).toMatchObject({ name: "Fleet", report_type: "custom", shared: true, filters: { source: "devices" } });
    expect(await screen.findByText(/Saved\./)).toBeInTheDocument();
  });

  it("the saved reports page marks shared and own reports", async () => {
    routes();
    renderApp("/reports?tab=saved");
    const table = await screen.findByRole("table", { name: "Saved reports" });
    const team = within(table).getByRole("row", { name: /Team rings/ });
    expect(team).toHaveTextContent("Shared");
    expect(within(team).queryByRole("button", { name: /Delete/ })).not.toBeInTheDocument();
    const mine = within(table).getByRole("row", { name: /My devices/ });
    expect(mine).toHaveTextContent("Private");
    expect(within(mine).getByRole("button", { name: "Delete My devices" })).toBeInTheDocument();
  });

  it("a report whose owner left can be deleted, not shared, when the API allows it", async () => {
    routes({ [`GET ${base}/report-definitions/`]: { body: page([{ ...DEFS[0], is_mine: false, can_delete: true, name: "Old rings" }]) } });
    renderApp("/reports?tab=saved");
    const row = within(await screen.findByRole("table", { name: "Saved reports" })).getByRole("row", { name: /Old rings/ });
    expect(within(row).getByRole("button", { name: "Delete Old rings" })).toBeInTheDocument();
    expect(within(row).queryByRole("button", { name: /sharing|Share/ })).not.toBeInTheDocument();
  });

  it("a fixed report offers no sharing", async () => {
    routes({ [`GET ${base}/report-definitions/`]: { body: page([{ ...DEFS[1], report_type: "assets", name: "Fixed one" }]) } });
    renderApp("/reports?tab=saved");
    const row = within(await screen.findByRole("table", { name: "Saved reports" })).getByRole("row", { name: /Fixed one/ });
    expect(within(row).queryByRole("button", { name: /Share/ })).not.toBeInTheDocument();
    expect(within(row).getByRole("button", { name: "Delete Fixed one" })).toBeInTheDocument();
  });

  it("keeps the builder's unsaved work when you look at another Reports page and come back", async () => {
    routes();
    renderApp("/reports?tab=builder&mode=custom");
    await screen.findByRole("radiogroup", { name: "Data source" });
    await userEvent.click(screen.getByRole("radio", { name: /Patch errors/ }));
    await userEvent.type(screen.getByLabelText("Report title (optional)"), "Weekly failures");
    await userEvent.click(within(screen.getByRole("navigation", { name: "Report pages" })).getByRole("link", { name: "Saved reports" }));
    await screen.findByRole("table", { name: "Saved reports" });
    await historyBack();
    expect(await screen.findByLabelText("Report title (optional)")).toHaveValue("Weekly failures");
    expect(screen.getByRole("radio", { name: /Patch errors/ })).toHaveAttribute("aria-checked", "true");
    await userEvent.click(screen.getByRole("button", { name: "Start over" }));
    expect(screen.getByLabelText("Report title (optional)")).toHaveValue("");
  });

  it("a line chart falls back to bars when grouping moves off a date", async () => {
    routes();
    renderApp("/reports?tab=builder&mode=custom");
    await userEvent.selectOptions(await screen.findByLabelText("Group by"), "last_seen");
    await userEvent.selectOptions(screen.getByLabelText("Chart"), "line");
    await userEvent.selectOptions(screen.getByLabelText("Group by"), "group");
    expect(screen.getByLabelText("Chart")).toHaveValue("bar");
  });

  it("a number filter can be cleared, accepts decimals and sends a number", async () => {
    const { calls } = routes();
    renderApp("/reports?tab=builder&mode=custom");
    await screen.findByRole("radiogroup", { name: "Data source" });
    await userEvent.click(screen.getByRole("button", { name: "Add filter" }));
    await userEvent.selectOptions(screen.getByLabelText("Field"), "disk_free");
    await userEvent.type(screen.getByLabelText("Value"), "7");
    await userEvent.clear(screen.getByLabelText("Value"));
    expect(screen.getByLabelText("Value")).toHaveValue(null); // empty, not 0
    await userEvent.type(screen.getByLabelText("Value"), "12.5");
    expect(screen.getByLabelText("Value")).toHaveValue(12.5);
    await userEvent.click(screen.getByRole("button", { name: "Preview" }));
    expect(lastBody(calls, `${base}/custom-reports/preview/`).conditions).toEqual([{ field: "disk_free", op: "gt", value: 12.5 }]);
  });

  it("says when the preview no longer matches the settings", async () => {
    routes();
    renderApp("/reports?tab=builder&mode=custom");
    await screen.findByRole("radiogroup", { name: "Data source" });
    await userEvent.click(screen.getByRole("button", { name: "Preview" }));
    await screen.findByRole("region", { name: "Preview" });
    expect(screen.queryByText(/settings changed since this preview/)).not.toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Report title (optional)"), "X");
    expect(screen.getByText(/settings changed since this preview/)).toBeInTheDocument();
  });

  it("a template the builder can express opens the builder prefilled", async () => {
    const { calls } = routes();
    renderApp("/reports");
    await userEvent.click(await screen.findByRole("button", { name: "Open in the report builder" }));
    expect(await screen.findByRole("tab", { name: "Build your own" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByLabelText("Report title (optional)")).toHaveValue("Devices not seen for 30 days");
    await userEvent.click(screen.getByRole("button", { name: "Preview" }));
    expect(lastBody(calls, `${base}/custom-reports/preview/`)).toMatchObject({ source: "devices", title: "Devices not seen for 30 days" });
  });
});
