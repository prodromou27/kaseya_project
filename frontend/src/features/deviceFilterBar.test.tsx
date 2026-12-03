import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { customerA, makeMe, mockFetch, page, renderApp } from "../test/utils";

const base = `/api/v1/customers/${customerA.id}`;
const src = { generation__integration_instance_id: "i1", generation__integration_instance__name: "VSA X" };
const summary = { as_of: [], generation_ids: [], data_basis: ["fixture"], devices_total: 2,
  available_section: { collected: 2, not_collected: 0, not_supported: 0, failed: 0, carried_forward: 0, not_requested: 0 },
  installed_section: { collected: 0, not_collected: 0, not_supported: 0, failed: 0, carried_forward: 0, not_requested: 2 },
  devices_reporting_updates: 2, devices_with_available_updates: 1, devices_with_zero_available: 1,
  devices_by_severity: {}, top_available_updates: [], freshness_note: "", scope_note: "" };

function setup() {
  window.sessionStorage.setItem("okp.selectedCustomer", customerA.id);
  return mockFetch({
    "GET /api/v1/auth/me/": { body: makeMe() }, "GET /api/v1/customers/": { body: page([customerA]) },
    [`GET ${base}/datasets/`]: { body: [] }, [`GET ${base}/os-updates/summary/`]: { body: summary },
    [`GET ${base}/saved-views/`]: { body: page([]) },
    [`GET ${base}/assets/facets/`]: { body: {
      os: ["Windows 11"], group: [], site: [], device_type: [], patch_policy: ["Servers"],
      sites: [{ ...src, site_external_id: "s1", site_name: "Nicosia" }],
      groups: [{ ...src, group_external_id: "g1", group_name: "Finance", site_name: "Nicosia" }],
    } },
    [`GET ${base}/os-updates/devices/`]: { body: page([]) },
    [`GET ${base}/os-updates/`]: { body: page([]) },
  });
}

const last = (calls: { method: string; url: string }[], path: string) =>
  new URL(calls.filter((c) => c.method === "GET" && c.url.startsWith(`${base}${path}?`)).at(-1)?.url ?? "", "http://x").searchParams;

describe("one device filter bar on every device list (FLT-02)", () => {
  it("sends site, group, OS and policy filters with the Devices page names, as removable chips", async () => {
    const { calls } = setup();
    renderApp("/windows-updates?view=coverage");
    const bar = await screen.findByRole("region", { name: "Device filters" });
    const site = within(bar).getByLabelText("Site");
    await within(site).findByRole("option", { name: "Nicosia" });
    await userEvent.selectOptions(site, "i1:s1");
    await userEvent.selectOptions(within(bar).getByLabelText("Group"), "i1:g1");
    await userEvent.selectOptions(within(bar).getByLabelText("OS"), "Windows 11");
    await userEvent.selectOptions(within(bar).getByLabelText("Patch policy"), "__none__");
    await waitFor(() => expect(last(calls, "/os-updates/devices/").get("patch_policy")).toBe("__none__"));
    const q = last(calls, "/os-updates/devices/");
    expect(Object.fromEntries(["site", "group_id", "instance", "os"].map((k) => [k, q.get(k)]))).toEqual({ site: "s1", group_id: "g1", instance: "i1", os: "Windows 11" });
    const chips = within(bar).getByLabelText("Active device filters");
    expect(chips).toHaveTextContent("Site: Nicosia");
    expect(chips).toHaveTextContent("Group: Finance");
    expect(chips).toHaveTextContent("Patch policy: none / not reported");
    await userEvent.click(within(chips).getByRole("button", { name: "Remove Group filter" }));
    await waitFor(() => expect(last(calls, "/os-updates/devices/").get("group_id")).toBeNull());
    await userEvent.click(within(bar).getByRole("button", { name: "Clear device filters" }));
    await waitFor(() => expect(last(calls, "/os-updates/devices/").get("os")).toBeNull());
    expect(last(calls, "/os-updates/devices/").get("patch_policy")).toBeNull();
  });

  it("a shared link opens the list already narrowed", async () => {
    const { calls } = setup();
    renderApp("/windows-updates?role=server&offline=true&offline_days=30");
    await screen.findByRole("region", { name: "Device filters" });
    await waitFor(() => expect(last(calls, "/os-updates/").get("role")).toBe("server"));
    expect(last(calls, "/os-updates/").get("offline_days")).toBe("30");
    expect(screen.getByLabelText("Active device filters")).toHaveTextContent("Last seen: Over 30 days / never");
  });
});
