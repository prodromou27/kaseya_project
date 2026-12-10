import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { currentUrl, customerA, makeMe, mockFetch, page, renderApp } from "../test/utils";
import { breadcrumbFor, NAV_ITEMS } from "./nav";

const OLD_ROUTES = [
  "/", "/all-customers", "/reports", "/assets", "/device-health", "/servers", "/device-scopes", "/groups", "/changes",
  "/notifications", "/cleanup", "/windows-updates", "/patch-policies", "/software", "/lifecycle", "/compliance",
  "/custom-fields", "/group-moves", "/onboarding", "/automation", "/customers",
];

const superAdmin = makeMe({ is_super_admin: true, global_capabilities: ["system.manage", "system.cross_customer", "system.audit.read"] });

function routes(me = makeMe(), extra: Record<string, unknown> = {}) {
  window.sessionStorage.setItem("okp.selectedCustomer", customerA.id);
  return mockFetch({
    "GET /api/v1/auth/me/": { body: me },
    "GET /api/v1/customers/": { body: page([customerA]) },
    ...extra,
  } as never);
}

describe("main menu", () => {
  it("shows the new sections and items", async () => {
    routes(superAdmin);
    renderApp("/reports");
    const nav = await screen.findByRole("navigation", { name: "Main" });
    for (const section of ["Main", "Operations", "Administration"]) {
      expect(within(nav).getByRole("heading", { name: section })).toBeInTheDocument();
    }
    for (const label of ["Dashboards", "Patching", "Devices", "Sites & groups", "Reports", "Group moves", "Rings", "Networks",
      "Users & permissions", "Data & sync", "Settings"]) {
      expect(within(nav).getByRole("link", { name: label })).toBeInTheDocument();
    }
  });

  it("every old page stays reachable", () => {
    const targets = new Set(NAV_ITEMS.map((i) => i.to.split("?")[0]));
    for (const route of OLD_ROUTES) expect(targets, route).toContain(route);
    expect(NAV_ITEMS.map((i) => i.to)).toContain("/admin?tab=integrations");
  });

  it("opens the current item's pages and lets you open others", async () => {
    routes();
    renderApp("/patch-policies");
    const nav = await screen.findByRole("navigation", { name: "Main" });
    expect(within(nav).getByRole("link", { name: "Patch policies" })).toHaveAttribute("aria-current", "page");
    expect(within(nav).queryByRole("link", { name: "Device health" })).not.toBeInTheDocument(); // Devices is closed
    await userEvent.click(within(nav).getByRole("button", { name: "Show Devices pages" }));
    expect(within(nav).getByRole("link", { name: "Device health" })).toHaveAttribute("href", "/device-health");
  });

  it("non-admins do not see administration items", async () => {
    routes();
    renderApp("/");
    const nav = await screen.findByRole("navigation", { name: "Main" });
    expect(within(nav).getByRole("link", { name: "Customers" })).toBeInTheDocument();
    for (const label of ["Users & permissions", "Data & sync", "Settings"]) {
      expect(within(nav).queryByRole("link", { name: label })).not.toBeInTheDocument();
    }
  });

  it("Search everything finds pages and devices", async () => {
    const hit = { asset_id: "a1", hostname: "PC1", customer_id: customerA.id, customer_code: "ACME", customer_name: "Acme Ltd",
      site: "HQ", group: "Office", os: "Windows 11", last_seen_online: null };
    const { calls } = routes(makeMe(), { "GET /api/v1/assets/lookup/": { body: { results: [hit] } } });
    renderApp("/");
    const box = await screen.findByRole("combobox", { name: "Search everything" });
    await userEvent.type(box, "polic");
    const results = await screen.findByRole("listbox", { name: "Search results" });
    expect(within(results).getByRole("option", { name: /Patch policies/ })).toBeInTheDocument();
    await userEvent.clear(box);
    await userEvent.type(box, "PC1");
    const device = await within(screen.getByRole("listbox", { name: "Search results" })).findByRole("option", { name: /PC1/ });
    await userEvent.click(device);
    await waitFor(() => expect(calls.some((c) => c.url.startsWith("/api/v1/assets/a1/"))).toBe(true));
  });

  it("Enter right after typing never opens a result of the earlier text", async () => {
    const hit = { asset_id: "a1", hostname: "PC1", customer_id: customerA.id, customer_code: "ACME", customer_name: "Acme Ltd",
      site: "HQ", group: "Office", os: "Windows 11", last_seen_online: null };
    routes(makeMe(), {
      "GET /api/v1/assets/lookup/": (_: unknown, url: URL) => ({ body: { results: url.searchParams.get("q") === "PC1" ? [hit] : [] } }),
    });
    renderApp("/");
    const box = await screen.findByRole("combobox", { name: "Search everything" });
    await userEvent.type(box, "PC1");
    await within(screen.getByRole("listbox", { name: "Search results" })).findByRole("option", { name: /PC1/ });
    await userEvent.type(box, "9{Enter}"); // the results still on screen are for "PC1"
    await new Promise((r) => setTimeout(r, 400));
    expect(currentUrl()).toBe("/");
  });

  it("breadcrumbFor places pages under their section and item", () => {
    expect(breadcrumbFor("/patch-policies")).toMatchObject({ section: "Main", item: "Patching", page: "Patch policies" });
    expect(breadcrumbFor("/")).toMatchObject({ section: "Main", item: "Dashboards", page: "Operations" });
    expect(breadcrumbFor("/networks")).toMatchObject({ section: "Operations", item: "Networks" });
    expect(breadcrumbFor("/groups")).toMatchObject({ section: "Main", item: "Sites & groups" });
    expect(breadcrumbFor("/admin", "?tab=data-coverage")).toMatchObject({ section: "Administration", item: "Data & sync" });
    expect(breadcrumbFor("/admin", "?tab=branding")).toMatchObject({ section: "Administration", item: "Settings" });
    expect(breadcrumbFor("/assets/123")).toMatchObject({ section: "Main", item: "Devices", page: "All devices" });
    // NAV-QUERY: the bare page is the first child, a ?tab= link only matches its own tab.
    expect(breadcrumbFor("/reports")).toMatchObject({ item: "Reports", page: "Report builder" });
    expect(breadcrumbFor("/reports", "?tab=downloads")).toMatchObject({ item: "Reports", page: "Downloads" });
    expect(breadcrumbFor("/reports", "?tab=schedules")).toMatchObject({ item: "Reports", page: "Schedules" });
  });
  it("only the current page is marked current", async () => {
    routes(superAdmin);
    renderApp("/admin?tab=data-coverage");
    const nav = await screen.findByRole("navigation", { name: "Main" });
    const current = within(nav).getAllByRole("link").filter((a) => a.getAttribute("aria-current") === "page");
    expect(current.map((a) => a.textContent)).toEqual(["Data & sync"]);
  });

  it("marks the exact page, not its parent path, as current (RET-01)", async () => {
    routes();
    renderApp("/patching/errors");
    const nav = await screen.findByRole("navigation", { name: "Main" });
    await waitFor(() => {
      const current = within(nav).getAllByRole("link").filter((a) => a.getAttribute("aria-current") === "page");
      expect(current.map((a) => a.textContent)).toEqual(["Errors"]);
    });
  });

  it("the current page's item stays open even if it was closed before", async () => {
    window.localStorage.setItem("okp.navOpen", JSON.stringify({ Patching: false }));
    routes();
    renderApp("/patch-policies");
    const nav = await screen.findByRole("navigation", { name: "Main" });
    expect(within(nav).getByRole("link", { name: "Patch policies" })).toBeInTheDocument();
    window.localStorage.removeItem("okp.navOpen");
  });

  it("in the collapsed menu, opening an item's pages or Ctrl+K expands the menu", async () => {
    window.localStorage.setItem("okp.navRail", "1");
    routes();
    renderApp("/reports");
    const nav = await screen.findByRole("navigation", { name: "Main" });
    await userEvent.click(within(nav).getByRole("button", { name: "Show Devices pages" }));
    expect(within(nav).getByRole("link", { name: "Device health" })).toBeInTheDocument();
    expect(within(nav).getByRole("button", { name: "Collapse menu" })).toHaveAttribute("aria-pressed", "false");
    await userEvent.click(within(nav).getByRole("button", { name: "Collapse menu" }));
    await userEvent.keyboard("{Control>}k{/Control}");
    await waitFor(() => expect(screen.getByRole("combobox", { name: "Search everything" })).toHaveFocus());
    expect(within(nav).getByRole("button", { name: "Collapse menu" })).toHaveAttribute("aria-pressed", "false");
    window.localStorage.removeItem("okp.navRail");
  });
});
