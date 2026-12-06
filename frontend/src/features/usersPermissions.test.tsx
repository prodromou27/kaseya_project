import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import type { PermissionSet, PortalUser } from "../lib/types";
import { customerA, makeMe, mockFetch, page, renderApp } from "../test/utils";

const TECH: PermissionSet = { id: "set-tech", name: "Technician", description: "Exports, syncs, proposes moves.", levels: { reports: "act", data_sync: "act", group_moves: "act", rings: "act" }, builtin: true, users: 1, inactive_users: 0, updated_at: "2026-12-04T00:00:00Z" };
const RO: PermissionSet = { id: "set-ro", name: "Read only", description: "Sees everything.", levels: {}, builtin: true, users: 0, inactive_users: 0, updated_at: "2026-12-04T00:00:00Z" };
const CUSTOM: PermissionSet = { id: "set-c", name: "Patch team", description: "", levels: { patching: "act" }, builtin: false, users: 2, inactive_users: 1, updated_at: "2026-12-04T00:00:00Z" };

const user = (over: Partial<PortalUser>): PortalUser => ({
  id: "u2", email: "tech@example.test", display_name: "Tess Tech", is_active: true, auth_source: "oidc", global_role: null,
  oidc_linked: true, last_login: null, permission_set: "set-tech", permission_overrides: {},
  effective_levels: { dashboards: "act", patching: "view", devices: "view", sites: "view", networks: "view", reports: "act", group_moves: "act", rings: "act", data_sync: "act", settings: "view" },
  customers: [{ id: customerA.id, code: "ACME", name: "Acme Ltd", role: "engineer" }], ...over,
});

const USERS: PortalUser[] = [
  user({}),
  user({ id: "u3", email: "legacy@example.test", display_name: "", permission_set: null, effective_levels: null, is_active: false, customers: [] }),
  user({ id: "user-1", email: "me@example.test", display_name: "Me", global_role: "super_admin", permission_set: null, effective_levels: null }),
];

function routes(extra: Record<string, unknown> = {}) {
  return mockFetch({
    "GET /api/v1/auth/me/": { body: makeMe({ is_super_admin: true, global_role: "super_admin" }) },
    "GET /api/v1/customers/": { body: page([customerA]) },
    "GET /api/v1/users/": { body: page(USERS) },
    "GET /api/v1/permission-sets/": { body: [CUSTOM, RO, TECH] },
    "PATCH /api/v1/users/u2/": (init?: RequestInit) => ({ body: { ...USERS[0], ...JSON.parse(String(init?.body)) } }),
    "PATCH /api/v1/users/u3/": (init?: RequestInit) => ({ body: { ...USERS[1], ...JSON.parse(String(init?.body)) } }),
    "POST /api/v1/users/u2/delete/": { body: { mode: "anonymised" } },
    "POST /api/v1/permission-sets/": (init?: RequestInit) => ({ status: 201, body: { ...CUSTOM, id: "set-new", ...JSON.parse(String(init?.body)) } }),
    "PATCH /api/v1/permission-sets/set-c/": (init?: RequestInit) => ({ body: { ...CUSTOM, ...JSON.parse(String(init?.body)) } }),
    "DELETE /api/v1/permission-sets/set-c/": { status: 400, body: { error: { code: "validation_error", message: "2 users use this set; move them to another set first.", details: {}, request_id: "r" } } },
    ...extra,
  } as never);
}

describe("users & permissions (USR-05)", () => {
  it("lists users with their set, customers and status", async () => {
    routes();
    renderApp("/admin?tab=users");
    const table = await screen.findByRole("table", { name: "Portal users" });
    const tess = within(table).getByRole("row", { name: /tech@example.test/ });
    expect(tess).toHaveTextContent("Tess Tech");
    expect(tess).toHaveTextContent("Technician");
    expect(tess).toHaveTextContent("ACME");
    expect(tess).toHaveTextContent("Active");
    const legacy = within(table).getByRole("row", { name: /legacy@example.test/ });
    expect(legacy).toHaveTextContent("Per-customer roles");
    expect(legacy).toHaveTextContent("Disabled");
    expect(legacy).toHaveTextContent("No customers");
    const me = within(table).getByRole("row", { name: /me@example.test/ });
    expect(me).toHaveTextContent("Super administrator");
    expect(within(me).queryByRole("button", { name: /Delete/ })).not.toBeInTheDocument();
  });

  it("edits a user's set and a single feature, showing the change from the set", async () => {
    const { calls } = routes();
    renderApp("/admin?tab=users");
    await userEvent.click(await screen.findByRole("button", { name: "Edit tech@example.test" }));
    const form = screen.getByRole("form", { name: "Permissions for tech@example.test" });
    expect(within(form).getByLabelText("Permission set")).toHaveValue("set-tech");
    await userEvent.click(within(form).getByRole("radio", { name: "Patching: Act" }));
    expect(within(form).getByRole("row", { name: /Patching/ })).toHaveTextContent("changed from set");
    await userEvent.click(within(form).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(calls.some((c) => c.method === "PATCH" && c.url === "/api/v1/users/u2/")).toBe(true));
    const body = JSON.parse(String(calls.find((c) => c.method === "PATCH")?.init?.body));
    expect(body).toEqual({ permission_set: "set-tech", permission_overrides: { patching: "act" } });
  });

  it("choosing per-customer roles hides the matrix and clears overrides", async () => {
    const { calls } = routes();
    renderApp("/admin?tab=users");
    await userEvent.click(await screen.findByRole("button", { name: "Edit tech@example.test" }));
    const form = screen.getByRole("form", { name: "Permissions for tech@example.test" });
    await userEvent.selectOptions(within(form).getByLabelText("Permission set"), "");
    expect(within(form).queryByRole("radio", { name: "Patching: Act" })).not.toBeInTheDocument();
    expect(form).toHaveTextContent("role on each customer membership");
    await userEvent.click(within(form).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(calls.some((c) => c.method === "PATCH")).toBe(true));
    expect(JSON.parse(String(calls.find((c) => c.method === "PATCH")?.init?.body))).toEqual({ permission_set: null, permission_overrides: {} });
  });

  it("enables a disabled user", async () => {
    const { calls } = routes();
    renderApp("/admin?tab=users");
    await userEvent.click(await screen.findByRole("button", { name: "Enable legacy@example.test" }));
    await waitFor(() => expect(calls.some((c) => c.method === "PATCH" && c.url === "/api/v1/users/u3/")).toBe(true));
    expect(JSON.parse(String(calls.find((c) => c.method === "PATCH")?.init?.body))).toEqual({ is_active: true });
  });

  it("deletes a user after typing the email and reports what happened", async () => {
    const { calls } = routes();
    renderApp("/admin?tab=users");
    await userEvent.click(await screen.findByRole("button", { name: "Delete tech@example.test" }));
    const form = screen.getByRole("form", { name: "Delete tech@example.test" });
    const confirm = within(form).getByRole("button", { name: "Delete user" });
    expect(confirm).toBeDisabled();
    await userEvent.type(within(form).getByLabelText(/Type the email/), "tech@example.test");
    expect(confirm).toBeEnabled();
    await userEvent.click(confirm);
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url === "/api/v1/users/u2/delete/")).toBe(true));
    expect(await screen.findByRole("status")).toHaveTextContent(/anonymised/i);
  });

  it("lists, creates and edits permission sets and shows a refused delete", async () => {
    const { calls } = routes();
    renderApp("/admin?tab=permission-sets");
    const table = await screen.findByRole("table", { name: "Permission sets" });
    expect(within(table).getByRole("row", { name: /Technician/ })).toHaveTextContent("Built-in");
    expect(within(table).getByRole("row", { name: /Patch team/ })).toHaveTextContent("2");
    expect(within(within(table).getByRole("row", { name: /Technician/ })).queryByRole("button", { name: /Delete/ })).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "New permission set" }));
    const create = screen.getByRole("form", { name: "New permission set" });
    await userEvent.type(within(create).getByLabelText("Name"), "Network team");
    await userEvent.click(within(create).getByRole("radio", { name: "Networks: Act" }));
    await userEvent.click(within(create).getByRole("button", { name: "Create" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url === "/api/v1/permission-sets/")).toBe(true));
    expect(JSON.parse(String(calls.find((c) => c.method === "POST")?.init?.body))).toEqual({ name: "Network team", description: "", levels: { networks: "act" } });

    await userEvent.click(within(table).getByRole("button", { name: "Edit Patch team" }));
    const edit = screen.getByRole("form", { name: "Edit Patch team" });
    await userEvent.click(within(edit).getByRole("radio", { name: "Devices: Act" }));
    await userEvent.click(within(edit).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(calls.some((c) => c.method === "PATCH" && c.url === "/api/v1/permission-sets/set-c/")).toBe(true));
    expect(JSON.parse(String(calls.find((c) => c.method === "PATCH")?.init?.body)).levels).toEqual({ patching: "act", devices: "act" });

    await userEvent.click(within(table).getByRole("button", { name: "Delete Patch team" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("2 users use this set");
  });

  it("counts inactive users of a set separately", async () => {
    routes();
    renderApp("/admin?tab=permission-sets");
    const table = await screen.findByRole("table", { name: "Permission sets" });
    expect(within(table).getByRole("row", { name: /Patch team/ })).toHaveTextContent("2 (+1 inactive)");
    expect(within(table).getByRole("row", { name: /Technician/ })).not.toHaveTextContent("inactive");
  });

  it("lists users beyond the first page", async () => {
    const extraUser = user({ id: "u9", email: "late@example.test", display_name: "Late Page" });
    routes({
      "GET /api/v1/users/": (_init: unknown, url: URL) => url.searchParams.get("page") === "2"
        ? { body: { count: 4, next: null, previous: "p1", results: [extraUser] } }
        : { body: { count: 4, next: "p2", previous: null, results: USERS } },
    });
    renderApp("/admin?tab=users");
    const table = await screen.findByRole("table", { name: "Portal users" });
    expect(await within(table).findByText("Late Page")).toBeInTheDocument();
    expect(within(table).getByText("Tess Tech")).toBeInTheDocument();
  });
});
