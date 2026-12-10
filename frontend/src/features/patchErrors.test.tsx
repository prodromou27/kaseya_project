import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import type { PatchErrorCause, PatchErrorGroup, PatchErrorGroups } from "../lib/types";
import { customerA, makeMe, mockFetch, page, renderApp } from "../test/utils";

const base = `/api/v1/customers/${customerA.id}`;

const group = (over: Partial<PatchErrorGroup>): PatchErrorGroup => ({
  fingerprint: "code:0x80070643", code: "0x80070643", kind: "os", pattern: "installation of … failed with error 0x80070643",
  sample_message: "Installation of Security Update (KB5099999) failed with error 0x80070643",
  cause: { meaning: "ERROR_INSTALL_FAILURE: fatal error during installation.", likely_cause: "The installer failed.", fix: "Repair .NET Framework.", reference_url: "https://learn.microsoft.com/x" },
  failures: 5, devices: 3,
  sites: [{ site_external_id: "5", site_name: "Head office", devices: 2 }, { site_external_id: "6", site_name: "Branch", devices: 1 }],
  groups: [{ group_external_id: "51", group_name: "Workstations", devices: 3 }],
  kbs: ["KB5099999", "KB5099123"], first_seen: "2026-11-30T08:00:00Z", last_seen: "2026-12-03T09:00:00Z",
  trend: [{ day: "2026-12-02", failures: 1 }, { day: "2026-12-03", failures: 4 }],
  ...over,
});

const GROUPS: PatchErrorGroups = {
  days: 14, window_days: 30,
  groups: [
    group({}),
    group({ fingerprint: "code:0x8024ffff", code: "0x8024ffff", cause: null, failures: 1, devices: 1, kbs: [] }),
    group({ fingerprint: "msg:abcdef0123456789", code: "", kind: "third_party", cause: null, sample_message: "Third-party patch for Chrome could not be installed", pattern: "third-party patch for '…' could not be installed", failures: 2, devices: 2, kbs: [] }),
  ],
  coverage: { devices: 40, notifications_collected: 38, notifications: 120, notifications_enabled: true },
};

const CAUSES: PatchErrorCause[] = [
  { code: "0x80070643", meaning: "ERROR_INSTALL_FAILURE: fatal error during installation.", likely_cause: "The installer failed.", fix: "Repair .NET Framework.", reference_url: "https://learn.microsoft.com/x", seeded: true, updated_by: "", updated_at: "2026-12-04T00:00:00Z" },
];

function routes(opts: { superAdmin?: boolean; windowDays?: number; groups?: Partial<PatchErrorGroups> } = {}) {
  window.sessionStorage.setItem("okp.selectedCustomer", customerA.id);
  return mockFetch({
    "GET /api/v1/auth/me/": { body: makeMe(opts.superAdmin ? { is_super_admin: true } : {}) },
    "GET /api/v1/customers/": { body: page([customerA]) },
    [`GET ${base}/patch-failures/groups/`]: (_init?: RequestInit, url?: URL) => ({ body: { ...GROUPS, ...opts.groups, window_days: opts.windowDays ?? GROUPS.window_days, days: Number(url?.searchParams.get("days") ?? 14) } }),
    [`GET ${base}/patch-failures/`]: { body: page([{ id: "n1", asset: "a1", hostname: "PC1", kind: "os", priority: "elevated", occurred_at: "2026-12-03T09:00:00Z", occurred_raw: "", message: "failed with error 0x80070643", patch_policy: "" }]) },
    [`GET ${base}/assets/facets/`]: { body: { os: [] } },
    [`GET ${base}/datasets/`]: { body: [] },
    "GET /api/v1/patch-error-causes/": { body: CAUSES },
    "POST /api/v1/patch-error-causes/": (init?: RequestInit) => {
      const body = JSON.parse(String(init?.body));
      return body.code === "bad" ? { status: 400, body: { error: { code: "validation_error", message: "Invalid input.", details: { code: ["An error code such as 0x80070643 (8 hexadecimal digits)."] }, request_id: "r" } } } : { status: 201, body: { ...CAUSES[0], ...body } };
    },
    "PATCH /api/v1/patch-error-causes/0x80070643/": (init?: RequestInit) => ({ body: { ...CAUSES[0], ...JSON.parse(String(init?.body)), seeded: false } }),
    "DELETE /api/v1/patch-error-causes/0x80070643/": { status: 403, body: { error: { code: "permission_denied", message: "You do not have permission to perform this action.", request_id: "r" } } },
    "POST /api/v1/patch-error-causes/restore-built-in/": { body: { restored: 2 } },
  } as never);
}

describe("an empty patch errors page says why (NOT-EMPTY)", () => {
  const empty = (coverage: Partial<PatchErrorGroups["coverage"]>) => ({ groups: [], coverage: { ...GROUPS.coverage, ...coverage } });

  it("says VSA X sent notifications but none about a failed patch", async () => {
    routes({ groups: empty({ notifications: 33, notifications_collected: 997, devices: 997 }) });
    renderApp("/patching/errors");
    const note = await screen.findByRole("status", { name: "No patch failures reported" });
    expect(note).toHaveTextContent(/VSA X sent 33 notifications for 997 devices in the last 14 days, none about a failed patch/);
    expect(note).toHaveTextContent(/notification settings/);
  });

  it("says when notifications are not read at all", async () => {
    routes({ groups: empty({ notifications_enabled: false, notifications_collected: 0, notifications: 0 }) });
    renderApp("/patching/errors");
    expect(await screen.findByRole("status", { name: "Patch errors cannot be shown" })).toHaveTextContent(/Notifications per hour/);
  });

  it("says when no notifications were read yet", async () => {
    routes({ groups: empty({ notifications_collected: 0, notifications: 0 }) });
    renderApp("/patching/errors");
    expect(await screen.findByRole("status", { name: "No notifications read yet" })).toHaveTextContent(/next sync/);
  });

  it("keeps the short message when filters hide every error", async () => {
    routes({ groups: empty({}) });
    renderApp("/patching/errors?kind=os");
    expect(await screen.findByText("No patch errors match.")).toBeInTheDocument();
  });
});

describe("patch errors by cause (PAT-06)", () => {
  it("a group shows the code, meaning, cause and fix, devices, sites, KBs and dates", async () => {
    routes();
    renderApp("/patching/errors");
    const card = await screen.findByRole("article", { name: /0x80070643/ });
    expect(card).toHaveTextContent("ERROR_INSTALL_FAILURE");
    expect(card).toHaveTextContent("The installer failed.");
    expect(card).toHaveTextContent("Repair .NET Framework.");
    expect(within(card).getByRole("link", { name: /Microsoft reference/ })).toHaveAttribute("href", "https://learn.microsoft.com/x");
    expect(card).toHaveTextContent("3 devices");
    expect(card).toHaveTextContent("5 failures");
    expect(card).toHaveTextContent("Head office (2)");
    expect(card).toHaveTextContent("Workstations (3)");
    expect(card).toHaveTextContent("KB5099999");
    expect(card).toHaveTextContent("2026-11-30");
    expect(card).toHaveTextContent("2026-12-03");
    expect(within(card).getByRole("img", { name: /Failures per day/ })).toBeInTheDocument();
    expect(screen.getByText(/38 of 40 devices/)).toBeInTheDocument();
  });

  it("filters go to the URL and the request", async () => {
    const { calls } = routes();
    renderApp("/patching/errors");
    await screen.findByRole("article", { name: /0x80070643/ });
    await userEvent.selectOptions(screen.getByLabelText("Type"), "os");
    await userEvent.type(screen.getByLabelText("KB"), "KB5099999");
    await userEvent.type(screen.getByLabelText("Error code"), "0x80070643");
    await waitFor(() => {
      const last = [...calls].reverse().find((c) => c.url.startsWith(`${base}/patch-failures/groups/`))?.url ?? "";
      expect(last).toContain("kind=os");
      expect(last).toContain("kb=KB5099999");
      expect(last).toContain("code=0x80070643");
    });
  });

  it("show failures lists the group's failures and links each device to its history", async () => {
    const { calls } = routes();
    renderApp("/patching/errors");
    const card = await screen.findByRole("article", { name: /0x80070643/ });
    await userEvent.click(within(card).getByRole("button", { name: "Show failures" }));
    await waitFor(() => expect(calls.some((c) => c.url.startsWith(`${base}/patch-failures/?`) && c.url.includes("fingerprint=code%3A0x80070643"))).toBe(true));
    const list = await within(card).findByRole("table", { name: "Failures of this error" });
    expect(within(list).getByRole("link", { name: "PC1" })).toHaveAttribute("href", "/patching/errors?asset=a1");
  });

  it("show failures keeps the page's filters and pages through the group", async () => {
    const { calls } = routes();
    renderApp("/patching/errors?kind=os&site=5&kb=KB5099999&days=7");
    const card = await screen.findByRole("article", { name: /0x80070643/ });
    await userEvent.click(within(card).getByRole("button", { name: "Show failures" }));
    await waitFor(() => expect(calls.some((c) => c.url.startsWith(`${base}/patch-failures/?`) && c.url.includes("fingerprint="))).toBe(true));
    const req = calls.find((c) => c.url.startsWith(`${base}/patch-failures/?`) && c.url.includes("fingerprint="))?.url ?? "";
    for (const part of ["kind=os", "site=5", "kb=KB5099999", "days=7"]) expect(req).toContain(part);
    // A device's link keeps the period, so its history shows the same days as the group.
    const list = await within(card).findByRole("table", { name: "Failures of this error" });
    expect(within(list).getByRole("link", { name: "PC1" })).toHaveAttribute("href", "/patching/errors?asset=a1&days=7");
  });

  it("the period offers only what the notification window holds", async () => {
    routes({ windowDays: 14 });
    renderApp("/patching/errors");
    await screen.findByRole("article", { name: /0x80070643/ });
    const period = screen.getByLabelText("Period");
    const options = within(period).getAllByRole("option").map((o) => o.textContent);
    expect(options).toEqual(["Last day", "Last 7 days", "Last 14 days"]);
  });

  it("a group without a cause says so and offers super admins to add one", async () => {
    routes({ superAdmin: true });
    renderApp("/patching/errors");
    const card = await screen.findByRole("article", { name: /0x8024ffff/ });
    expect(card).toHaveTextContent("No cause recorded for this code.");
    expect(within(card).getByRole("link", { name: "Add a cause" })).toHaveAttribute("href", "/admin?tab=patch-causes&code=0x8024ffff");
    const noCode = screen.getByRole("article", { name: /Third-party patch for/ });
    expect(noCode).toHaveTextContent("No error code in the message");
  });

  it("viewers do not get the add-a-cause link", async () => {
    routes();
    renderApp("/patching/errors");
    const card = await screen.findByRole("article", { name: /0x8024ffff/ });
    expect(within(card).queryByRole("link", { name: "Add a cause" })).not.toBeInTheDocument();
  });

  it("the cause library lists, edits and adds causes and shows server errors", async () => {
    const { calls } = routes({ superAdmin: true });
    renderApp("/admin?tab=patch-causes&code=0x8024ffff");
    const table = await screen.findByRole("table", { name: "Patch error causes" });
    expect(within(table).getByRole("row", { name: /0x80070643/ })).toHaveTextContent("ERROR_INSTALL_FAILURE");
    // The link from an error group opens the add form with the code filled in.
    const add = screen.getByRole("form", { name: "Add a cause" });
    expect(within(add).getByLabelText("Error code")).toHaveValue("0x8024ffff");
    await userEvent.type(within(add).getByLabelText("Meaning"), "Test meaning");
    await userEvent.click(within(add).getByRole("button", { name: "Add" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url === "/api/v1/patch-error-causes/")).toBe(true));
    expect(JSON.parse(String(calls.find((c) => c.method === "POST")?.init?.body))).toMatchObject({ code: "0x8024ffff", meaning: "Test meaning" });

    await userEvent.click(within(table).getByRole("button", { name: "Edit 0x80070643" }));
    const edit = screen.getByRole("form", { name: "Edit 0x80070643" });
    const fix = within(edit).getByLabelText("Fix");
    await userEvent.clear(fix);
    await userEvent.type(fix, "Our fix.");
    await userEvent.click(within(edit).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(calls.some((c) => c.method === "PATCH")).toBe(true));
    expect(JSON.parse(String(calls.find((c) => c.method === "PATCH")?.init?.body))).toMatchObject({ fix: "Our fix." });

    const add2 = screen.getByRole("form", { name: "Add a cause" });
    await userEvent.clear(within(add2).getByLabelText("Error code"));
    await userEvent.type(within(add2).getByLabelText("Error code"), "bad");
    await userEvent.type(within(add2).getByLabelText("Meaning"), "x");
    await userEvent.click(within(add2).getByRole("button", { name: "Add" }));
    expect(await within(add2).findByRole("alert")).toHaveTextContent("8 hexadecimal digits");
  });

  it("the cause library says when a delete failed, moves focus with editing and restores built-in causes", async () => {
    const { calls } = routes({ superAdmin: true });
    renderApp("/admin?tab=patch-causes");
    const table = await screen.findByRole("table", { name: "Patch error causes" });
    await userEvent.click(within(table).getByRole("button", { name: "Delete 0x80070643" }));
    await userEvent.click(within(screen.getByRole("alertdialog", { name: "Delete the cause for 0x80070643?" })).getByRole("button", { name: "Delete cause" }));
    expect(await within(table).findByRole("alert")).toHaveTextContent("Could not delete");

    const editButton = within(table).getByRole("button", { name: "Edit 0x80070643" });
    await userEvent.click(editButton);
    const edit = screen.getByRole("form", { name: "Edit 0x80070643" });
    expect(within(edit).getByLabelText("Meaning")).toHaveFocus();
    await userEvent.click(within(edit).getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(within(table).getByRole("button", { name: "Edit 0x80070643" })).toHaveFocus());

    await userEvent.click(screen.getByRole("button", { name: "Restore deleted built-in causes" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url === "/api/v1/patch-error-causes/restore-built-in/")).toBe(true));
    expect(await screen.findByText("2 built-in causes restored.")).toBeInTheDocument();
  });
});
