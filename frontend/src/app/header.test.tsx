import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it } from "vitest";

import type { DataCoverage, KindCoverage } from "../lib/types";
import { customerA, makeMe, mockFetch, page, renderApp } from "../test/utils";

const base = `/api/v1/customers/${customerA.id}`;
const kind = (over: Partial<KindCoverage> = {}): KindCoverage => ({
  enabled: true, read: 961, carried_forward: 0, failed: 0, never_read: 0, oldest_read_at: null, complete: true, ...over,
});
const hoursAgo = (h: number) => new Date(Date.now() - h * 3_600_000).toISOString();

function coverage(over: Partial<DataCoverage> = {}): DataCoverage {
  return {
    devices: 961,
    last_sync: { state: "completed", trigger: "schedule", started_at: hoursAgo(2.1), ended_at: hoursAgo(2) },
    next_sync_at: null,
    kinds: { installed_updates: kind(), applied_policies: kind(), notifications: kind(), custom_fields: kind({ enabled: false, read: 0, complete: false }) },
    complete: true,
    ...over,
  };
}

const syncer = { ...customerA, my_capabilities: [...customerA.my_capabilities, "customer.sync"] };

function routes({ cov = coverage(), customer = customerA, select = true, extra = {} }: {
  cov?: DataCoverage; customer?: typeof customerA; select?: boolean; extra?: Record<string, unknown>;
} = {}) {
  if (select) window.sessionStorage.setItem("okp.selectedCustomer", customer.id);
  return mockFetch({
    "GET /api/v1/auth/me/": { body: makeMe() },
    "GET /api/v1/customers/": { body: page([customer]) },
    [`GET ${base}/data-coverage/`]: { body: cov },
    "POST /api/v1/auth/logout/": { status: 204 },
    ...extra,
  } as never);
}

afterEach(() => {
  window.sessionStorage.clear();
  delete document.documentElement.dataset.theme;
  window.localStorage.removeItem("okp.theme");
});

describe("header (FRM-03)", () => {
  it("breadcrumb shows section, item and page", async () => {
    routes();
    renderApp("/patch-policies");
    const crumb = await screen.findByRole("navigation", { name: "Breadcrumb" });
    expect(crumb).toHaveTextContent("Main/Patching/Patch policies");
    expect(within(crumb).getByRole("link", { name: "Patching" })).toHaveAttribute("href", "/patching");
  });

  it("freshness says all devices read when complete", async () => {
    routes();
    renderApp("/reports");
    expect(await screen.findByText("All 961 devices read · 2 h ago")).toBeInTheDocument();
  });

  it("freshness shows the partial count when incomplete", async () => {
    routes({ cov: coverage({ complete: false, kinds: { ...coverage().kinds, applied_policies: kind({ read: 800, carried_forward: 12, never_read: 149, complete: false }) } }) });
    renderApp("/reports");
    expect(await screen.findByText("812 of 961 read · 2 h ago")).toBeInTheDocument();
  });

  it("freshness does not say all 0 devices were read", async () => {
    routes({ cov: coverage({ devices: 0 }) });
    renderApp("/reports");
    expect(await screen.findByText("No devices yet · 2 h ago")).toBeInTheDocument();
    expect(screen.queryByText(/All 0/)).not.toBeInTheDocument();
  });

  it("freshness says never synced", async () => {
    routes({ cov: coverage({ last_sync: null, complete: false }) });
    renderApp("/reports");
    expect(await screen.findByText(/Never synced/)).toBeInTheDocument();
  });

  it("Sync now posts a sync run and is hidden without the capability", async () => {
    const { calls } = routes({ customer: syncer, extra: { [`POST ${base}/sync-runs/`]: { status: 201, body: {} } } });
    const { unmount } = renderApp("/reports");
    await userEvent.click(await screen.findByRole("button", { name: "Sync now" }));
    expect(await screen.findByRole("button", { name: "Sync started" })).toBeDisabled();
    expect(calls.some((c) => c.method === "POST" && c.url === `${base}/sync-runs/`)).toBe(true);
    unmount();
    routes();
    renderApp("/reports");
    await screen.findByText(/devices read/);
    expect(screen.queryByRole("button", { name: "Sync now" })).not.toBeInTheDocument();
  });

  it("Sync now shows why it failed", async () => {
    routes({ customer: syncer, extra: { [`POST ${base}/sync-runs/`]: { status: 409, body: { error: { code: "conflict", message: "A sync is already running.", request_id: "r" } } } } });
    renderApp("/reports");
    await userEvent.click(await screen.findByRole("button", { name: "Sync now" }));
    expect(await within(screen.getByRole("banner")).findByRole("alert")).toHaveTextContent("A sync is already running.");
  });

  it("header without a selected customer shows no freshness or Sync now", async () => {
    const { calls } = routes({ customer: syncer, select: false });
    renderApp("/reports");
    await screen.findByRole("navigation", { name: "Breadcrumb" });
    expect(screen.queryByText(/devices read|Never synced/)).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Sync now" })).not.toBeInTheDocument();
    expect(calls.some((c) => c.url.includes("data-coverage"))).toBe(false);
  });

  it("Sync now is offered again once the started sync has finished", async () => {
    let posted = false;
    const done = () => coverage({ last_sync: { state: "completed", trigger: "manual", started_at: hoursAgo(-0.001), ended_at: hoursAgo(-0.002) } });
    const { calls } = routes({
      customer: syncer,
      extra: {
        [`GET ${base}/data-coverage/`]: () => ({ body: posted ? done() : coverage() }),
        [`POST ${base}/sync-runs/`]: () => { posted = true; return { status: 201, body: {} }; },
      },
    });
    renderApp("/reports");
    await userEvent.click(await screen.findByRole("button", { name: "Sync now" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Sync now" })).toBeEnabled());
    expect(screen.getByText(/All 961 devices read · just now/)).toBeInTheDocument();
    expect(calls.filter((c) => c.method === "POST").length).toBe(1);
  });

  it("user menu signs out", async () => {
    const { calls } = routes();
    renderApp("/reports");
    const account = await screen.findByRole("button", { name: "Account" });
    expect(account).toHaveAttribute("aria-expanded", "false");
    await userEvent.click(account);
    const menu = screen.getByRole("menu", { name: "Account" });
    expect(menu).toHaveTextContent("Eng One");
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
    await userEvent.click(account);
    await userEvent.click(within(screen.getByRole("menu")).getByRole("menuitem", { name: "Sign out" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url === "/api/v1/auth/logout/")).toBe(true));
  });

  it("user menu names the role on the selected customer and works with the keyboard", async () => {
    const viewer = makeMe({ memberships: [{ customer: { id: customerA.id, code: "ACME", name: "Acme Ltd" }, role: "viewer", capabilities: [] }] });
    routes({ extra: { "GET /api/v1/auth/me/": { body: viewer } } });
    renderApp("/reports");
    const account = await screen.findByRole("button", { name: "Account" });
    account.focus();
    await userEvent.keyboard("{Enter}");
    const menu = screen.getByRole("menu", { name: "Account" });
    expect(menu).toHaveTextContent("Viewer · Local account");
    expect(menu).not.toHaveTextContent("Engineer");
    const signOut = within(menu).getByRole("menuitem", { name: "Sign out" });
    await waitFor(() => expect(signOut).toHaveFocus()); // focus moves into the menu
    await userEvent.keyboard("{ArrowDown}");
    expect(signOut).toHaveFocus(); // one item: arrows stay on it
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
    expect(account).toHaveFocus(); // and back to the button
  });

  it("theme toggle switches the theme", async () => {
    routes();
    renderApp("/reports");
    await userEvent.click(await screen.findByRole("button", { name: "Switch to dark theme" }));
    expect(screen.getByRole("button", { name: "Switch to light theme" })).toBeInTheDocument();
  });

  it("page titles no longer repeat the menu section", async () => {
    routes();
    renderApp("/reports");
    const title = await screen.findByRole("heading", { level: 1 });
    expect(title.previousElementSibling).toBeNull();
  });
  it("freshness says the last sync failed or is running instead of claiming fresh data", async () => {
    routes({ cov: coverage({ last_sync: { state: "failed", trigger: "schedule", started_at: hoursAgo(0.2), ended_at: hoursAgo(0.1) } }) });
    const { unmount } = renderApp("/reports");
    expect(await screen.findByText("Last sync failed · 6 min ago")).toBeInTheDocument();
    expect(screen.queryByText(/devices read/)).not.toBeInTheDocument();
    unmount();
    routes({ cov: coverage({ last_sync: { state: "running", trigger: "manual", started_at: hoursAgo(0.05), ended_at: null } }) });
    renderApp("/reports");
    expect(await screen.findByText("Syncing now")).toBeInTheDocument();
  });
});
