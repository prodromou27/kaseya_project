import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { customerA, makeMe, mockFetch, page, renderApp } from "../test/utils";

const base = `/api/v1/customers/${customerA.id}`;
const caps = { ...customerA, my_capabilities: ["customer.read", "customer.export", "customer.sync"] };
const ring0 = {
  id: "s1", name: "_Ring0", description: "pilot devices", device_count: 3, source: "vsa", synced_at: "2026-11-30T09:00:00Z",
  vsa_criteria: [{ type: "Tag at least one matching", identifier: "Ring0", label: "Ring0" }, { type: "Organization", identifier: "", label: "" }], created_by: "a@x", updated_by: null, updated_at: "2026-11-30T10:00:00Z",
  criteria: { tags: ["Ring0"], tags_match_all: false, system_types: [], description_contains: [], custom_fields: [], custom_fields_match_all: true, sites: [], groups: [] },
};
const facets = { tag: ["Pilot", "Ring0"], sites: [], groups: [] };

describe("device scopes (SCP-01)", () => {
  it("shows the patch status of a scope with links filtered by it", async () => {
    window.sessionStorage.setItem("okp.selectedCustomer", customerA.id);
    mockFetch({
      "GET /api/v1/auth/me/": { body: makeMe() },
      "GET /api/v1/customers/": { body: page([caps]) },
      [`GET ${base}/device-scopes/`]: { body: [ring0] },
      [`GET ${base}/assets/facets/`]: { body: facets },
      [`GET ${base}/device-scopes/s1/patch-status/`]: { body: {
        scope: "_Ring0", devices: 3, by_status: { Failed: 1, Pending: 1, "Up to date": 1, "Not reported": 0 }, compliance_pct: 33,
        updates_pending: 4, pending_critical: 2, patch_failures: 1, third_party_outdated: 0,
        attention: [{ hostname: "PC4", status: "Failed", pending: 0, critical: 0, failures: 1, patch_policy: "Ring 0" }],
      } },
    } as never);
    renderApp("/device-scopes");
    const status = await screen.findByRole("region", { name: "Patch status of _Ring0" });
    expect(within(status).getByText("PC4")).toBeInTheDocument();
    expect(screen.getByText("Tag at least one matching: Ring0")).toBeInTheDocument();
    expect(screen.getByText("Organization: another customer's")).toBeInTheDocument();
    expect(screen.getByText(/From VSA X, members updated/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Edit" })).not.toBeInTheDocument(); // read-only
    expect(within(status).getByRole("link", { name: "Patch failures" })).toHaveAttribute("href", "/patch-policies?tab=failures&device_scope=s1");
    expect(within(status).getByRole("link", { name: "Open the devices" })).toHaveAttribute("href", "/assets?device_scope=s1");
  });

  it("creates a portal scope from the VSA-style sections with a live preview", async () => {
    window.sessionStorage.setItem("okp.selectedCustomer", customerA.id);
    const { calls } = mockFetch({
      "GET /api/v1/auth/me/": { body: makeMe() },
      "GET /api/v1/customers/": { body: page([caps]) },
      [`GET ${base}/device-scopes/`]: { body: [] },
      [`GET ${base}/assets/facets/`]: { body: facets },
      [`GET ${base}/custom-field-allowlist/`]: { body: [] },
      [`POST ${base}/device-scopes/preview/`]: { body: { device_count: 2, sample: ["PC1", "PC2"] } },
      [`POST ${base}/device-scopes/`]: { status: 201, body: { ...ring0, id: "s2", source: "portal" } },
    } as never);
    renderApp("/device-scopes");
    await userEvent.click(await screen.findByRole("button", { name: "New portal scope" }));
    const form = screen.getByRole("form", { name: "New portal scope" });
    await userEvent.type(within(form).getByLabelText("Name"), "_Ring0");
    await userEvent.click(within(form).getByRole("checkbox", { name: "Ring0" }));
    await userEvent.click(within(form).getByRole("checkbox", { name: "Windows workstation" }));
    expect(await within(form).findByText(/PC1, PC2/)).toBeInTheDocument();
    await userEvent.click(within(form).getByRole("button", { name: "Create scope" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url === `${base}/device-scopes/`)).toBe(true));
    const body = JSON.parse(String(calls.find((c) => c.method === "POST" && c.url === `${base}/device-scopes/`)?.init?.body));
    expect(body.name).toBe("_Ring0");
    expect(body.criteria).toMatchObject({ tags: ["Ring0"], system_types: ["windows_workstation"] });
  });

  it("filters the patch report by a device scope", async () => {
    window.sessionStorage.setItem("okp.selectedCustomer", customerA.id);
    const { calls } = mockFetch({
      "GET /api/v1/auth/me/": { body: makeMe() },
      "GET /api/v1/customers/": { body: page([caps]) },
      [`GET ${base}/patch-policies/summary/`]: { body: {} },
      [`GET ${base}/assets/facets/`]: { body: facets },
      [`GET ${base}/device-scopes/`]: { body: [ring0] },
      [`POST ${base}/reports/`]: { status: 202, body: { id: "r1", state: "queued" } },
      "GET /api/v1/reports/r1/": { body: { id: "r1", state: "completed" } },
    } as never);
    renderApp("/patch-policies?tab=report&device_scope=s1");
    const report = await screen.findByRole("region", { name: "Patch status report" });
    await within(report).findByRole("option", { name: "_Ring0 (3)" });
    expect(within(report).getByLabelText("Device scope")).toHaveValue("s1");
    await userEvent.click(within(report).getByRole("button", { name: "Create report" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url === `${base}/reports/`)).toBe(true));
    const body = JSON.parse(String(calls.find((c) => c.method === "POST" && c.url === `${base}/reports/`)?.init?.body));
    expect(body.filters).toEqual({ device_scope: "s1" });
  });
});
