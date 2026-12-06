import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { customerA, makeMe, mockFetch, page, renderApp } from "../test/utils";

const CAPS = ["customer.read", "customer.group_move.propose", "customer.custom_field.assign"];
const PAGES: [string, string][] = [
  ["By list", "/group-moves?tab=list"], ["By name", "/group-moves?tab=prefix"], ["By custom fields", "/group-moves?tab=placement"],
  ["Onboarding destinations", "/groups?view=list&purpose=onboarding"], ["Placement", "/placement"],
  ["History & jobs", "/group-moves?tab=results"], ["Onboarding check", "/onboarding"],
];

function routes(caps = CAPS) {
  window.sessionStorage.setItem("okp.selectedCustomer", customerA.id);
  return mockFetch({
    "GET /api/v1/auth/me/": { body: makeMe() },
    "GET /api/v1/customers/": { body: page([{ ...customerA, my_capabilities: caps }]) },
  } as never);
}

async function areaNav() {
  return screen.findByRole("navigation", { name: "Group moves pages" });
}

describe("group moves and rings areas (OPS-01)", () => {
  it("the group moves nav links every page and deep-links each tab", async () => {
    routes();
    renderApp("/group-moves?tab=prefix");
    const nav = await areaNav();
    for (const [name, href] of PAGES) expect(within(nav).getByRole("link", { name })).toHaveAttribute("href", href);
    expect(within(nav).getByRole("link", { name: "By name" })).toHaveAttribute("aria-current", "page");
    expect(within(nav).getByRole("link", { name: "By list" })).not.toHaveAttribute("aria-current");
  });

  it("History & jobs is the default group moves page", async () => {
    routes();
    renderApp("/group-moves");
    expect(within(await areaNav()).getByRole("link", { name: "History & jobs" })).toHaveAttribute("aria-current", "page");
  });

  it("a move page without the propose permission shows History & jobs as the current page", async () => {
    routes(["customer.read"]);
    renderApp("/group-moves?tab=list");
    const nav = await areaNav();
    expect(within(nav).queryByRole("link", { name: "By list" })).not.toBeInTheDocument();
    expect(within(nav).getByRole("link", { name: "History & jobs" })).toHaveAttribute("aria-current", "page");
  });

  it("the nav is on Placement and Onboarding check", async () => {
    routes();
    renderApp("/placement");
    expect(within(await areaNav()).getByRole("link", { name: "Placement" })).toHaveAttribute("aria-current", "page");
  });

  it("onboarding check carries the nav", async () => {
    routes();
    renderApp("/onboarding");
    expect(within(await areaNav()).getByRole("link", { name: "Onboarding check" })).toHaveAttribute("aria-current", "page");
  });

  it("the Rings page has the ring tools and opens a device search from the link", async () => {
    routes();
    renderApp("/rings?tab=assignments&search=BRPC5");
    expect(await screen.findByRole("heading", { name: "Rings" })).toBeInTheDocument();
    for (const name of ["Rings by name", "Device assignments", "Import list", "History"]) expect(screen.getByRole("tab", { name })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Device assignments" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("searchbox", { name: "Search" })).toHaveValue("BRPC5");
    expect(screen.queryByRole("tab", { name: "Field overview" })).not.toBeInTheDocument();
  });
});
