import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import type { PatchInstalls, PendingTrend } from "../lib/types";
import { customerA, makeMe, mockFetch, page, renderApp } from "../test/utils";

const base = `/api/v1/customers/${customerA.id}`;

const TREND: PendingTrend = {
  days: 30, by: "policy",
  groups: [{ group: "Ring 2", devices: 459 }, { group: "Ring 1", devices: 398 }, { group: "Ring 0", devices: 41 }, { group: "(no policy)", devices: 3 }],
  points: [
    { day: "2026-12-12", groups: [{ group: "Ring 2", reporting: 450, pending: 300 }, { group: "Ring 1", reporting: 390, pending: 100 }, { group: "Ring 0", reporting: 41, pending: 5 }, { group: "(no policy)", reporting: 3, pending: 3 }] },
    { day: "2026-12-14", groups: [{ group: "Ring 2", reporting: 452, pending: 120 }, { group: "Ring 1", reporting: 392, pending: 102 }, { group: "Ring 0", reporting: 41, pending: 5 }, { group: "(no policy)", reporting: 3, pending: 1 }] },
  ],
};

const INSTALLS: PatchInstalls = {
  days: 30, first_day: "2026-11-15", devices: 2, count: 3,
  per_day: [{ day: "2026-12-13", installs: 2, devices: 1 }, { day: "2026-12-14", installs: 1, devices: 1 }],
  results: [
    { asset_id: "a1", hostname: "PC1", installed_at: "2026-12-14T00:30:00", kb_article: "5099001", title: "Cumulative Update", severity: "Critical", category: "", installed_by_agent: true },
    { asset_id: "a2", hostname: "PC2", installed_at: "2026-12-13T11:00:00", kb_article: "", title: "Driver", severity: "", category: "", installed_by_agent: null },
  ],
};

function routes() {
  window.sessionStorage.setItem("okp.selectedCustomer", customerA.id);
  return mockFetch({
    "GET /api/v1/auth/me/": { body: makeMe() },
    "GET /api/v1/customers/": { body: page([customerA]) },
    [`GET ${base}/patch-pending-trend/`]: { body: TREND },
    [`GET ${base}/patch-installs/`]: { body: INSTALLS },
    [`GET ${base}/assets/facets/`]: { body: { os: [] } },
    [`GET ${base}/datasets/`]: { body: [] },
    [`GET ${base}/saved-views/`]: { body: page([]) },
  } as never);
}

describe("patch history (PST-02)", () => {
  it("shows pending updates per policy over time and the updates installed per day", async () => {
    const { calls } = routes();
    renderApp("/patching/history");
    const byPolicy = await screen.findByRole("table", { name: "Pending updates by patch policy" });
    expect(screen.getByText("The chart shows the 3 largest groups; the table lists all 4.")).toBeInTheDocument();
    expect(within(byPolicy).getByRole("row", { name: /Ring 2/ })).toHaveTextContent("-180");
    expect(within(byPolicy).getByRole("row", { name: /Ring 1/ })).toHaveTextContent("+2");
    expect(within(byPolicy).getByRole("row", { name: /no policy/ })).toHaveTextContent("-2");

    expect(await screen.findByText("3 updates installed in the last 30 days, from VSA X's installed-update lists.")).toBeInTheDocument();
    const installs = screen.getByRole("table", { name: "Installed updates" });
    expect(within(installs).getByRole("row", { name: /PC1/ })).toHaveTextContent("2026-12-14 00:30:00");
    expect(within(installs).getByRole("row", { name: /PC1/ })).toHaveTextContent("KB5099001");
    expect(within(installs).getByRole("link", { name: "PC1" })).toHaveAttribute("href", "/assets/a1?tab=patching");
    expect(screen.getByRole("link", { name: "Export CSV" }).getAttribute("href")).toMatch(/patch-installs\/\?.*type=csv/);

    await userEvent.click(screen.getByRole("button", { name: "Show installs as a table" }));
    expect(screen.getByRole("table", { name: "Updates installed per day" })).toHaveTextContent("2026-12-13");

    await userEvent.selectOptions(screen.getByLabelText("Group pending by"), "ring");
    await waitFor(() => expect(calls.some((c) => c.url.includes("/patch-pending-trend/") && c.url.includes("by=ring"))).toBe(true));
    await userEvent.selectOptions(screen.getByLabelText("Period"), "7");
    await waitFor(() => expect(calls.some((c) => c.url.includes("/patch-installs/") && c.url.includes("days=7"))).toBe(true));
  });
});
