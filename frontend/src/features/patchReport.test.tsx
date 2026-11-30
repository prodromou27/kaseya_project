import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { customerA, makeMe, mockFetch, page, renderApp } from "../test/utils";

const base = `/api/v1/customers/${customerA.id}`;
const caps = { ...customerA, my_capabilities: ["customer.read", "customer.export"] };

describe("patch status report (PRP-01)", () => {
  it("creates the report for the chosen site and device role", async () => {
    window.sessionStorage.setItem("okp.selectedCustomer", customerA.id);
    const { calls } = mockFetch({
      "GET /api/v1/auth/me/": { body: makeMe() },
      "GET /api/v1/customers/": { body: page([caps]) },
      [`GET ${base}/patch-policies/summary/`]: { body: {} },
      [`GET ${base}/assets/facets/`]: { body: {
        sites: [{ generation__integration_instance_id: "i1", site_external_id: "2001", site_name: "HQ" }],
        groups: [{ generation__integration_instance_id: "i1", group_external_id: "20011", group_name: "Workstations", site_name: "HQ" }],
      } },
      [`POST ${base}/reports/`]: { status: 202, body: { id: "r1", state: "queued" } },
      "GET /api/v1/reports/r1/": { body: { id: "r1", state: "completed" } },
    } as never);
    renderApp("/patch-policies?tab=report");
    const report = await screen.findByRole("region", { name: "Patch status report" });
    const site = within(report).getByLabelText("Site");
    await within(site).findByRole("option", { name: "HQ" });
    await userEvent.selectOptions(site, "i1:2001");
    await userEvent.selectOptions(within(report).getByLabelText("Devices"), "workstation");
    await userEvent.click(within(report).getByRole("button", { name: "Create report" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url === `${base}/reports/`)).toBe(true));
    const body = JSON.parse(String(calls.find((c) => c.method === "POST" && c.url === `${base}/reports/`)?.init?.body));
    expect(body.report_type).toBe("patch_status");
    expect(body.filters).toEqual({ site: "2001", instance: "i1", role: "workstation" });
  });
});
