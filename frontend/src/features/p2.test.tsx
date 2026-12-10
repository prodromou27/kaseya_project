import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { niceScale, shortDay, tickIndexes, TrendChart } from "../components/TrendChart";
import type { OsUpdateSummary, ReportTemplate, TrendResponse } from "../lib/types";
import { customerA, makeMe, mockFetch, page, renderApp } from "../test/utils";

const exporter = { ...customerA, my_capabilities: ["customer.read", "customer.export", "customer.sync"] };
const base = `/api/v1/customers/${customerA.id}`;

const osSummary: OsUpdateSummary = {
  as_of: ["2026-11-12T09:00:00Z"], generation_ids: ["g1"], data_basis: ["fixture"], devices_total: 10,
  available_section: { collected: 6, not_collected: 2, not_supported: 2, not_requested: 0, failed: 0, carried_forward: 0 },
  devices_reporting_updates: 6, devices_with_available_updates: 4, devices_with_zero_available: 2,
  devices_by_severity: { Critical: 3, Important: 1 }, devices_with_other_severity: 0,
  installed_section: { collected: 3, not_collected: 0, not_supported: 2, not_requested: 5, failed: 0, carried_forward: 0 },
  top_available_updates: [{ os_update_id: "u1", kb_article: "5099001", title: "DEMO update", severity: "Critical", devices: 3 }],
  freshness_note: "The VSA X API does not document a per-device update-scan timestamp.",
  scope_note: "Operating-system updates reported by VSA X only. Not third-party application patches.",
};

const templates: ReportTemplate[] = [
  { key: "asset_inventory", title: "Asset inventory (RPT-01)", description: "Devices.", formats: ["csv", "xlsx", "pdf"],
    required_capabilities: ["customer.export", "customer.read"], columns: [], limitations: "",
    filters: { os: { type: "CharField", required: false } } },
  { key: "customer_audit_log", title: "Customer audit log", description: "", formats: ["csv"],
    required_capabilities: ["customer.export", "customer.audit.read"], columns: [], limitations: "", filters: {} },
];

function routes(extra: Record<string, unknown> = {}) {
  window.sessionStorage.setItem("okp.selectedCustomer", customerA.id);
  return mockFetch({
    "GET /api/v1/auth/me/": { body: makeMe() },
    "GET /api/v1/customers/": { body: page([exporter]) },
    [`GET ${base}/datasets/`]: { body: [] },
    [`GET ${base}/os-updates/summary/`]: { body: osSummary },
    [`GET ${base}/os-updates/`]: { body: page([]) },
    [`GET ${base}/reports/`]: { body: page([]) },
    [`GET ${base}/trends/`]: { body: { days: 90, points: [], method: "m" } satisfies TrendResponse },
    "GET /api/v1/report-templates/": { body: templates },
    ...extra,
  } as never);
}

describe("windows updates", () => {
  it("never presents devices without update data as zero", async () => {
    routes();
    renderApp("/windows-updates");
    expect(await screen.findByText("Devices with available updates")).toBeInTheDocument();
    expect(screen.getByText("of 6 devices that reported the AvailableUpdates section")).toBeInTheDocument();
    expect(screen.getByText("only devices that returned an empty list")).toBeInTheDocument();
    expect(screen.getByText(/2 not collected · 2 non-Windows — never counted as zero/)).toBeInTheDocument();
    expect(screen.getByText(/Not third-party application patches/)).toBeInTheDocument();
    expect(screen.getByText(/does not document a per-device update-scan timestamp/)).toBeInTheDocument();
  });

  it("filters update records by KB from the top-updates table", async () => {
    const { calls } = routes();
    renderApp("/windows-updates");
    await userEvent.click(await screen.findByRole("tab", { name: "Common updates" }));
    await userEvent.click(await screen.findByRole("button", { name: "KB5099001" }));
    expect(calls.some((c) => c.url.includes("/os-updates/?") && c.url.includes("kb=5099001"))).toBe(true);
  });
});

describe("reports", () => {
  it("offers only templates the user may run, with their formats", async () => {
    const { calls } = routes({
      [`POST ${base}/reports/`]: { status: 202, body: { id: "r1" } },
      "GET /api/v1/reports/r1/": { body: { id: "r1", state: "completed", download_available: true, format: "pdf", row_count: 12, error_code: "" } },
    });
    renderApp("/reports");
    const report = await screen.findByLabelText("Report");
    expect(within(report).getAllByRole("option").map((o) => o.textContent)).toEqual(["Asset inventory (RPT-01)"]);
    const format = screen.getByLabelText("Format");
    expect(within(format).getAllByRole("option").map((o) => o.textContent)).toEqual(["CSV", "Excel", "PDF"]);
    await userEvent.selectOptions(format, "pdf");
    await userEvent.type(screen.getByLabelText("Operating system"), "Windows 11");
    await userEvent.click(screen.getByRole("button", { name: "Generate" }));
    const post = calls.find((c) => c.method === "POST");
    expect(JSON.parse(String(post?.init?.body))).toEqual({ report_type: "asset_inventory", format: "pdf", filters: { os: "Windows 11" }, options: {} });
    // The file is offered right here when it is ready; no trip to the History tab.
    expect(await screen.findByRole("link", { name: "Download PDF" })).toHaveAttribute("href", "/api/v1/reports/r1/download/");
  });

  it("shows every report as a card grouped by subject; a card selects the report", async () => {
    routes({
      "GET /api/v1/report-templates/": { body: [
        ...templates,
        { key: "patch_policy_status", title: "Patch policy status", description: "Every policy with its verdict.", formats: ["xlsx", "pdf"],
          required_capabilities: ["customer.export"], columns: [], limitations: "", filters: {} },
      ] },
    });
    renderApp("/reports");
    const gallery = await screen.findByRole("region", { name: "Choose a report" });
    expect(within(gallery).getByRole("heading", { name: "Devices" })).toBeInTheDocument();
    expect(within(gallery).getByRole("heading", { name: "Patching" })).toBeInTheDocument();
    // The internal report code is left out of the card title.
    expect(within(gallery).getByRole("button", { name: /^Asset inventory Devices\./ })).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(within(gallery).getByRole("button", { name: /^Patch policy status/ }));
    expect(screen.getByLabelText("Report")).toHaveValue("patch_policy_status");
    expect(screen.getByLabelText("Report")).toHaveFocus(); // RPT-FOCUS: the form below is where the choice continues
    // CSV is not offered for this report, so the format moves to the first one it has.
    expect(screen.getByLabelText("Format")).toHaveValue("xlsx");
  });

  it("saves and schedules the current report in one step", async () => {
    const { calls } = routes({
      [`POST ${base}/report-definitions/`]: { status: 201, body: { id: "d1" } },
      [`POST ${base}/report-schedules/`]: { status: 201, body: { id: "s1" } },
    });
    renderApp("/reports");
    await screen.findByLabelText("Report");
    await userEvent.click(screen.getByText("Send this report regularly"));
    await userEvent.selectOptions(screen.getByLabelText("Frequency"), "monthly");
    await userEvent.clear(screen.getByLabelText("Day of month"));
    await userEvent.type(screen.getByLabelText("Day of month"), "3");
    await userEvent.type(screen.getByLabelText("Recipients"), "a@example.test, b@example.test");
    await userEvent.click(screen.getByRole("button", { name: "Save and schedule" }));
    expect(await screen.findByText(/Saved\. Manage it under Saved reports/)).toBeInTheDocument();
    const def = calls.find((c) => c.url === `${base}/report-definitions/`);
    expect(JSON.parse(String(def?.init?.body))).toMatchObject({ name: "Asset inventory (RPT-01) (ACME)", report_type: "asset_inventory", format: "csv" });
    const sched = calls.find((c) => c.url === `${base}/report-schedules/`);
    expect(JSON.parse(String(sched?.init?.body))).toMatchObject({ definition: "d1", frequency: "monthly", day_of_month: 3, weekday: null, time_of_day: "07:00", recipients: ["a@example.test", "b@example.test"] });
  });
});

describe("customized reports (RPT-02)", () => {
  it("sends the title, cover page, left-out parts and Word format, and keeps them for schedules", async () => {
    const patch: ReportTemplate = {
      key: "patch_status", title: "Patch status by device", description: "", formats: ["csv", "xlsx", "pdf", "docx"],
      required_capabilities: ["customer.export", "customer.read"], columns: ["device_id", "hostname", "patch_status"],
      sections: ["Scope", "Summary by status", "Installed updates"], limitations: "", filters: {},
    };
    const { calls } = routes({
      "GET /api/v1/report-templates/": { body: [patch] },
      [`POST ${base}/reports/`]: { status: 202, body: { id: "r1" } },
      "GET /api/v1/reports/r1/": { body: { id: "r1", state: "completed", download_available: true, format: "docx", row_count: 3, error_code: "" } },
      [`POST ${base}/report-definitions/`]: { status: 201, body: { id: "d1" } },
    });
    renderApp("/reports");
    await userEvent.selectOptions(await screen.findByLabelText("Format"), "docx");
    await userEvent.click(screen.getByText("Customize"));
    await userEvent.type(screen.getByLabelText("Title (optional)"), "Ring 0 - November");
    await userEvent.click(screen.getByRole("checkbox", { name: "Cover page" }));
    await userEvent.click(screen.getByRole("checkbox", { name: "Installed updates" }));
    await userEvent.click(screen.getByRole("button", { name: "Generate" }));
    const post = calls.find((c) => c.method === "POST" && c.url === `${base}/reports/`);
    expect(JSON.parse(String(post?.init?.body))).toEqual({
      report_type: "patch_status", format: "docx", filters: {},
      options: { title: "Ring 0 - November", cover: true, exclude_sections: ["Installed updates"] },
    });
    expect(await screen.findByRole("link", { name: "Download Word" })).toBeInTheDocument();
    await userEvent.click(screen.getByText("Send this report regularly"));
    await userEvent.click(screen.getByRole("button", { name: "Save without schedule" }));
    await waitFor(() => expect(calls.some((c) => c.url === `${base}/report-definitions/`)).toBe(true));
    const def = calls.find((c) => c.url === `${base}/report-definitions/`);
    expect(JSON.parse(String(def?.init?.body)).options).toEqual({ title: "Ring 0 - November", cover: true, exclude_sections: ["Installed updates"] });
  });
});

describe("trend chart axis", () => {
  it("rounds the axis just above the largest value, in four steps", () => {
    expect(niceScale(130)).toEqual({ max: 160, ticks: [0, 40, 80, 120, 160] });
    expect(niceScale(51)).toEqual({ max: 60, ticks: [0, 15, 30, 45, 60] });
    expect(niceScale(3).max).toBe(4);
    expect(niceScale(0).max).toBe(4);
  });
  it("labels evenly spaced days, first and last included", () => {
    expect(tickIndexes(7, 4)).toEqual([0, 2, 4, 6]);
    expect(tickIndexes(2, 6)).toEqual([0, 1]);
    expect(shortDay("2026-11-24")).toBe("24 Nov");
    expect(shortDay("week 3")).toBe("week 3");
  });
});

describe("trend chart", () => {
  const props = {
    title: "Devices over time",
    unit: "devices",
    xLabels: ["2026-11-10", "2026-11-11", "2026-11-12"],
    series: [
      { key: "a", label: "In inventory", values: [10, 12, 12] },
      { key: "b", label: "With outdated", values: [4, null, 3] },
    ],
  };

  it("has a legend, direct end labels and an accessible table view", async () => {
    render(<TrendChart {...props} />);
    expect(screen.getByRole("list", { name: "Legend" })).toHaveTextContent("In inventoryWith outdated");
    expect(screen.getByText("In inventory: 12")).toBeInTheDocument();
    expect(screen.getByText("With outdated: 3")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Show table" }));
    const table = screen.getByRole("table", { name: "Devices over time" });
    expect(within(table).getAllByRole("row")).toHaveLength(4);
    expect(within(table).getByText("n/a")).toBeInTheDocument(); // gaps are shown, never interpolated
  });

  it("takes every colour from the theme, so the dark theme applies", () => {
    const { container } = render(<TrendChart {...props} />);
    const svg = container.querySelector("svg");
    expect(svg).not.toBeNull();
    expect(svg?.outerHTML).not.toMatch(/#[0-9a-f]{3,6}\b/i);
    expect(svg?.querySelector("polyline")?.getAttribute("style")).toContain("var(--color-chart-1)");
  });
});
