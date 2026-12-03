import type { Page } from "@playwright/test";

/** Workflow links are always discoverable; open the mobile navigation and the parent menu item when necessary. */
export async function openNav(page: Page, label: string): Promise<void> {
  const nav = page.getByRole("navigation", { name: "Main" });
  const link = nav.getByRole("link", { name: label, exact: true });
  const menu = page.getByRole("button", { name: "Menu", exact: true });
  if (!(await nav.isVisible()) && (await menu.isVisible())) await menu.click();
  if (!(await link.count())) {
    // FRM-02: pages under a closed menu item are not rendered; open the item whose page list holds the label.
    // Opening one item relabels its toggle "Hide …", so always take the first remaining "Show …" toggle.
    const closed = nav.getByRole("button", { name: /^Show .* pages$/ });
    while (!(await link.count()) && (await closed.count())) await closed.first().click();
  }
  await link.click();
}

/** Expand every folded "About this view" note on the page (explanations are collapsed by default). */
export async function showNotes(page: Page): Promise<void> {
  for (const summary of await page.locator("main details:not([open]) > summary").all()) { // not the menu groups
    if (await summary.isVisible()) await summary.click();
  }
}

/** FRM-03: Sign out lives in the Account menu in the header. */
export async function signOut(page: Page): Promise<void> {
  await page.getByRole("button", { name: "Account", exact: true }).click();
  await page.getByRole("menuitem", { name: "Sign out" }).click();
}
