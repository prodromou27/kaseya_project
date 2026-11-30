import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { customerA, makeMe, mockFetch, page, renderApp } from "../test/utils";

const base = `/api/v1/customers/${customerA.id}`;
const summary = {
  days: 14, window_days: 14, failures: 3, devices_affected: 2,
  by_kind: { os: 2, third_party: 1 }, devices_by_kind: { os: 1, third_party: 1 },
  by_day: [{ day: "2026-11-29", os: 1, third_party: 0 }, { day: "2026-11-30", os: 1, third_party: 1 }],
  top_devices: [{ asset_id: "a1", hostname: "WS-001", failures: 2, patch_policy: "WS weekly" }],
  top_messages: [{ kind: "os", message: "Cumulative Update (KB5099123) failed with error 0x80070643 on '…'", count: 2 }],
  by_policy: [{ patch_policy: "WS weekly", devices: 1 }, { patch_policy: "", devices: 1 }],
  coverage: { devices: 10, notifications_collected: 8 },
  note: "Patch failures are VSA X notifications…",
};
const row = (id: string, kind: "os" | "third_party", hostname: string) => ({
  id, asset: "a1", hostname, kind, priority: "elevated", occurred_at: "2026-11-30T08:00:00Z", occurred_raw: "",
  message: kind === "os" ? "KB5099123 failed" : "Chrome patch could not be installed", patch_policy: "WS weekly",
});

function routes() {
  window.sessionStorage.setItem("okp.selectedCustomer", customerA.id);
  return mockFetch({
    "GET /api/v1/auth/me/": { body: makeMe() },
    "GET /api/v1/customers/": { body: page([customerA]) },
    [`GET ${base}/patch-policies/summary/`]: { body: {} },
    [`GET ${base}/patch-failures/summary/`]: { body: summary },
    [`GET ${base}/patch-failures/`]: (_init: unknown, url: URL) => ({
      body: url.searchParams.get("kind") === "os" ? page([row("n1", "os", "WS-001")]) : page([row("n1", "os", "WS-001"), row("n2", "third_party", "WS-002")]),
    }),
    [`GET ${base}/saved-views/`]: { body: page([]) },
  } as never);
}

describe("patch failures (PFL-01)", () => {
  it("shows status, chart and top lists, and filters the failure list by type", async () => {
    const { calls } = routes();
    renderApp("/patch-policies?tab=failures");
    expect(await screen.findByText("OS patch failures")).toBeInTheDocument();
    expect(screen.getByText("8/10")).toBeInTheDocument(); // notification coverage
    expect(screen.getByRole("region", { name: "Devices with the most patch failures" })).toHaveTextContent("WS-001");
    expect(screen.getByRole("region", { name: "Most common failure messages" })).toHaveTextContent("0x80070643");
    const table = await screen.findByRole("table", { name: "Patch failures" });
    expect(within(table).getByText("WS-002")).toBeInTheDocument();
    await userEvent.click(within(screen.getByRole("group", { name: "Patch type" })).getByRole("button", { name: "OS" }));
    await waitFor(() => expect(calls.some((c) => c.url.includes("/patch-failures/?") && c.url.includes("kind=os"))).toBe(true));
    await waitFor(() => expect(within(screen.getByRole("table", { name: "Patch failures" })).queryByText("WS-002")).toBeNull());
    expect(screen.getByRole("link", { name: "Open these devices in Devices" })).toHaveAttribute("href", "/assets?patch_failure=os");
  });
});
