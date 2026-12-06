import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { customerA, makeMe, mockFetch, page, renderApp } from "../test/utils";

const base = `/api/v1/customers/${customerA.id}`;
const ISSUES = {
  issues: [
    { key: "low_disk", label: "Low disk space", count: 4 },
    { key: "offline", label: "Offline or never seen", count: 2 },
    { key: "no_agent", label: "Agent not installed", count: 0 },
    { key: "no_group", label: "No agent group", count: 1 },
    { key: "missing_data", label: "Missing data", count: 3 },
  ],
  pending_reboot: null, note: "Pending reboot is not collected from VSA X, so it cannot be counted.", offline_days: 7,
};

function routes(issues: object = ISSUES) {
  window.sessionStorage.setItem("okp.selectedCustomer", customerA.id);
  return mockFetch({
    "GET /api/v1/auth/me/": { body: makeMe() },
    "GET /api/v1/customers/": { body: page([customerA]) },
    [`GET ${base}/assets/issues/`]: { body: issues },
    [`GET ${base}/assets/`]: { body: page([]) },
    [`GET ${base}/assets/facets/`]: { body: { group: [], os: [], site: [], device_type: [] } },
    [`GET ${base}/datasets/`]: { body: [] },
    [`GET ${base}/list-layouts/`]: { body: [] },
    [`GET ${base}/device-scopes/`]: { body: [] },
  } as never);
}

describe("devices area (DEV-02)", () => {
  it("the issues page shows each issue with its count and links to the filtered device list", async () => {
    routes();
    renderApp("/devices/issues");
    const low = await screen.findByRole("link", { name: /Low disk space/ });
    expect(low).toHaveAttribute("href", "/assets?issue=low_disk&offline_days=7");
    expect(low).toHaveTextContent("4");
    expect(screen.getByRole("link", { name: /Agent not installed/ })).toHaveTextContent("0");
    const reboot = screen.getByText("Pending reboot").closest("div");
    expect(reboot).toHaveTextContent("Not collected");
    expect(screen.getByText(/Pending reboot is not collected/)).toBeInTheDocument();
  });

  it("a low disk count of 0 with unreported disks does not read as healthy", async () => {
    routes({ ...ISSUES, issues: ISSUES.issues.map((i) => ({ ...i, count: i.key === "low_disk" ? 0 : i.count, not_reported: i.key === "low_disk" ? 3 : 0 })) });
    renderApp("/devices/issues");
    const low = await screen.findByRole("link", { name: /Low disk space/ });
    expect(low).toHaveTextContent("3 devices did not report disks");
    expect(low).not.toHaveTextContent("Nothing to do");
  });

  it("the devices area nav is on the device pages and marks the current one", async () => {
    routes();
    renderApp("/devices/issues");
    const nav = await screen.findByRole("navigation", { name: "Device pages" });
    expect(within(nav).getByRole("link", { name: "Issues" })).toHaveAttribute("aria-current", "page");
    for (const label of ["All devices", "Health", "Servers", "Changes", "Cleanup", "Notifications", "Scopes"]) {
      expect(within(nav).getByRole("link", { name: label })).toBeInTheDocument();
    }
  });

  it("devices without a site are filtered and named, not shown as a code", async () => {
    const { calls } = routes();
    renderApp("/assets?site=__none__");
    await waitFor(() => expect(calls.some((c) => c.url.startsWith(`${base}/assets/?`) && c.url.includes("site=__none__"))).toBe(true));
    expect(await screen.findByRole("button", { name: "Remove Site filter" })).toHaveTextContent("(no site)");
  });

  it("the device list sends the issue filter and shows a removable chip", async () => {
    const { calls } = routes();
    renderApp("/assets?issue=low_disk");
    await waitFor(() => expect(calls.some((c) => c.url.startsWith(`${base}/assets/?`) && c.url.includes("issue=low_disk"))).toBe(true));
    const nav = await screen.findByRole("navigation", { name: "Device pages" });
    expect(within(nav).getByRole("link", { name: "All devices" })).toHaveAttribute("aria-current", "page");
    const chip = await screen.findByRole("button", { name: "Remove Issue filter" });
    expect(chip).toHaveTextContent("Low disk space");
    await userEvent.click(chip);
    await waitFor(() => {
      const last = [...calls].reverse().find((c) => c.url.startsWith(`${base}/assets/?`))?.url ?? "";
      expect(last).not.toContain("issue=");
    });
  });
});
