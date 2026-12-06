import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import type { ChangeDevice, ChangeSummary } from "../lib/types";
import { currentUrl, customerA, historyBack, makeMe, mockFetch, page, renderApp } from "../test/utils";

const base = `/api/v1/customers/${customerA.id}`;
const summary: ChangeSummary = {
  from: { id: "g1", published_at: "2026-11-12T09:00:00Z", data_basis: "fixture", devices: 4 },
  to: { id: "g2", published_at: "2026-11-13T09:00:00Z", data_basis: "fixture", devices: 4 },
  counts: { device_added: 1, device_removed: 1, hostname: 1, group: 1, site: 0, os: 0, agent_version: 1, agent_installed: 0, ip_addresses: 1, software: 1 },
  devices_compared: 3, not_compared: { ip_addresses: 1, software: 0 },
  note: "Changes are differences observed between two complete VSA X snapshots. No person is attributed.",
};
const device: ChangeDevice = {
  asset_id: "a1", external_id: "11-dev-001", hostname: "PC1-RENAMED", group_external_id: "51",
  changes: [{ kind: "hostname", from: "PC1", to: "PC1-RENAMED" }, { kind: "software", added: ["7-Zip 24.08"], removed: ["7-Zip 23.01"] }],
};

function routes(singleSnapshot = false) {
  window.sessionStorage.setItem("okp.selectedCustomer", customerA.id);
  return mockFetch({
    "GET /api/v1/auth/me/": { body: makeMe() },
    "GET /api/v1/customers/": { body: page([customerA]) },
    [`GET ${base}/changes/snapshots/`]: { body: [summary.to, ...(singleSnapshot ? [] : [summary.from])].map((snapshot) => ({ ...snapshot, instance: "Fixture VSA", row_count: snapshot.devices, is_current: snapshot.id === "g2" })) },
    [`GET ${base}/changes/`]: { body: summary },
    [`GET ${base}/changes/devices/`]: { body: page([device]) },
  } as never);
}

describe("inventory changes", () => {
  it("Back from a device restores the chosen kind and search", async () => {
    routes();
    renderApp("/changes");
    await userEvent.click(await screen.findByRole("button", { name: /Software changed/ }));
    await userEvent.type(screen.getByRole("searchbox", { name: /^Device/ }), "PC1");
    expect(currentUrl()).toBe("/changes?kind=software&q=PC1");
    await userEvent.click(await screen.findByRole("link", { name: "PC1-RENAMED" }));
    expect(currentUrl()).toBe("/assets/a1");
    await historyBack(); // one step: typing did not add history entries
    expect(currentUrl()).toBe("/changes?kind=software&q=PC1");
    expect(await screen.findByRole("button", { name: /Software changed/ })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("searchbox", { name: /^Device/ })).toHaveValue("PC1");
  });

  it("never offers a From snapshot that is not older than To", async () => {
    routes();
    renderApp("/changes");
    const from = await screen.findByLabelText("From snapshot");
    expect(within(from).getByRole("option", { name: /\(current\)/ })).toBeDisabled(); // To defaults to the current snapshot
    expect(within(from).getByRole("option", { name: /12 Nov|2026-11-12/ })).toBeEnabled();
    await userEvent.selectOptions(from, "g1");
    expect(within(screen.getByLabelText("To snapshot")).getByRole("option", { name: /12 Nov|2026-11-12/ })).toBeDisabled();
  });
  it("explains the missing comparison baseline without calling the comparison API", async () => {
    const { calls } = routes(true);
    renderApp("/changes");
    expect(await screen.findByText("A second complete snapshot is needed.")).toBeInTheDocument();
    expect(calls.some((call) => call.url.endsWith("/changes/"))).toBe(false);
  });
  it("shows the snapshot window, uncompared sections and observed differences", async () => {
    const { calls } = routes();
    renderApp("/changes");
    expect(await screen.findByText(/No person is attributed/)).toBeInTheDocument();
    expect(screen.getByText(/Not compared \(section missing in either snapshot\): IP addresses 1/)).toBeInTheDocument();
    const table = await screen.findByRole("table", { name: "Changed devices" });
    expect(table).toHaveTextContent("PC1 → PC1-RENAMED");
    expect(table).toHaveTextContent("+ 7-Zip 24.08");
    expect(screen.getByRole("button", { name: /Site changed/ })).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: /Software changed/ }));
    expect(calls.some((c) => c.url.includes("/changes/devices/") && c.url.includes("kind=software"))).toBe(true);
  });
  it("a device search from the URL is sent to the changed-devices list (DEV-03)", async () => {
    const { calls } = routes();
    renderApp("/changes?q=PC1");
    expect(await screen.findByLabelText("Device")).toHaveValue("PC1");
    await screen.findByText("PC1-RENAMED");
    expect(calls.some((c) => c.url.startsWith(`${base}/changes/devices/?`) && c.url.includes("q=PC1"))).toBe(true);
  });
});
