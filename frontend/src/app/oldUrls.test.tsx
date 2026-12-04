import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { customerA, makeMe, mockFetch, page, renderApp } from "../test/utils";
import { breadcrumbFor, NAV_ITEMS } from "./nav";

const superAdmin = makeMe({ is_super_admin: true, global_capabilities: ["system.manage", "system.cross_customer", "system.audit.read"] });

/** Every menu URL before stage 6 -> where it lands now and the menu item that must be highlighted. */
const OLD: [string, string, string][] = [
  ["/", "/", "Dashboards"], ["/all-customers", "/all-customers", "Dashboards"], ["/reports", "/reports", "Reports"],
  ["/patching", "/patching", "Patching"], ["/patching/errors", "/patching/errors", "Patching"], ["/patching/pending", "/patching/pending", "Patching"],
  ["/patch-policies", "/patch-policies", "Patching"], ["/windows-updates", "/windows-updates", "Patching"], ["/software", "/software", "Patching"],
  ["/compliance", "/compliance", "Patching"], ["/lifecycle", "/lifecycle", "Patching"],
  ["/assets", "/assets", "Devices"], ["/device-health", "/device-health", "Devices"], ["/servers", "/servers", "Devices"],
  ["/device-scopes", "/device-scopes", "Devices"], ["/notifications", "/notifications", "Devices"], ["/changes", "/changes", "Devices"],
  ["/cleanup", "/cleanup", "Devices"], ["/groups", "/groups", "Sites & groups"], ["/groups?view=subnets", "/networks", "Networks"],
  ["/group-moves", "/group-moves", "Group moves"], ["/onboarding", "/onboarding", "Group moves"], ["/custom-fields", "/custom-fields", "Rings"],
  ["/automation", "/automation", "Automation"], ["/customers", "/customers", "Customers"],
  ["/admin?tab=users", "/admin?tab=users", "Users & permissions"], ["/admin?tab=integrations", "/admin?tab=integrations", "Data & sync"],
  ["/admin?tab=email", "/admin?tab=email", "Settings"],
];

describe("old URLs after stage 6 (RET-01)", () => {
  it.each(OLD)("%s still opens a page under its area", async (url, lands, item) => {
    window.sessionStorage.setItem("okp.selectedCustomer", customerA.id);
    mockFetch({ "GET /api/v1/auth/me/": { body: superAdmin }, "GET /api/v1/customers/": { body: page([customerA]) } } as never);
    renderApp(url);
    const nav = await screen.findByRole("navigation", { name: "Main" });
    await waitFor(() => expect(screen.getAllByRole("heading", { level: 1 }).length).toBeGreaterThan(0));
    expect(screen.queryByRole("heading", { name: "Page not found" })).not.toBeInTheDocument();
    const [path, query = ""] = lands.split("?");
    expect(breadcrumbFor(path ?? lands, query ? `?${query}` : "")?.item).toBe(item);
    await waitFor(() => expect(within(nav).getAllByRole("link").some((a) => a.getAttribute("aria-current") === "page")).toBe(true));
  });

  it("the new area pages are in the menu", () => {
    const targets = NAV_ITEMS.map((i) => i.to);
    for (const to of ["/devices/issues", "/networks", "/placement", "/rings", "/custom-fields"]) expect(targets).toContain(to);
    expect(targets).not.toContain("/groups?view=subnets");
  });
});
