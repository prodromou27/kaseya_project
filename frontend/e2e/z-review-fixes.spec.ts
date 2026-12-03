import { expect, test, type Page } from "@playwright/test";

async function login(page: Page) {
  await page.goto("/login");
  await page.getByLabel("Email").fill("demo.engineer.a@demo.invalid");
  await page.getByLabel("Password").fill(process.env.DEMO_USER_PASSWORD ?? "");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Dashboard", exact: true })).toBeVisible();
}

test("software saved views retain the installation tab through reload", async ({ page }) => {
  await login(page);
  await page.goto("/software?view=installations");
  await page.getByRole("combobox", { name: "Classification", exact: true }).selectOption("current");
  await page.getByText("Saved views", { exact: true }).click();
  await page.getByLabel("View name").fill(`Review software ${Date.now()}`);
  const [response] = await Promise.all([
    page.waitForResponse((r) => r.url().includes("/saved-views/") && r.request().method() === "POST"),
    page.getByRole("button", { name: "Save view", exact: true }).click(),
  ]);
  expect(response.status()).toBe(201);
  const saved = await response.json();
  await expect(page).toHaveURL(new RegExp(`saved_view=${saved.id}`));
  await page.reload();
  await expect(page.getByRole("tab", { name: "Installations", exact: true })).toHaveAttribute("aria-selected", "true");
  await expect(page.getByRole("combobox", { name: "Classification", exact: true })).toHaveValue("current");
});

test("a suggested move job and its results survive navigation and reload", async ({ page }) => {
  await login(page);
  const customer = (await (await page.request.get("/api/v1/customers/")).json()).results.find((c: { code: string }) => c.code === "DEMO-A");
  const base = `/api/v1/customers/${customer.id}`;
  const pending = (await (await page.request.get(`${base}/group-moves/?view=waiting&page_size=200`)).json()).results;
  const assets = (await (await page.request.get(`${base}/assets/?page_size=200`)).json()).results;
  const device = assets.find((a: { id: string }) => !pending.some((p: { asset: string }) => p.asset === a.id));
  const options = await (await page.request.get(`${base}/group-moves/options/?asset=${device.id}`)).json();
  const target = options.groups[0];
  await page.goto("/group-moves?tab=list");
  await page.getByLabel("Devices", { exact: true }).fill(device.hostname);
  await page.getByLabel("Move to group").selectOption(target.id);
  await page.getByRole("button", { name: "Check list", exact: true }).click();
  await expect(page.getByRole("region", { name: "List check" })).toContainText(device.hostname);
  await page.getByLabel("Reason (at least 10 characters)").fill("Fixture review of durable job");
  const [response] = await Promise.all([
    page.waitForResponse((r) => r.url().includes("/group-move-batches/") && r.request().method() === "POST"),
    page.getByRole("button", { name: "Suggest 1 move", exact: true }).click(),
  ]);
  expect(response.status()).toBe(202);
  await page.goto("/assets");
  await page.goto("/group-moves");
  await page.reload();
  await page.getByText("Persistent move jobs", { exact: true }).first().click();
  const jobs = page.getByRole("table", { name: "Persistent move jobs", exact: true });
  await expect(jobs).toContainText("completed");
  await jobs.getByRole("button", { name: "View job results" }).first().click();
  await expect(page.getByRole("table", { name: "Persistent move job devices" })).toContainText(device.hostname);
  await page.setViewportSize({ width: 1440, height: 960 });
  await page.screenshot({ path: "../backend/var/review-fixes/jobs-1440.png", fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  await expect.poll(async () => (await page.locator("#main").boundingBox())?.x).toBe(0);
  await expect.poll(() => page.evaluate<boolean>("document.documentElement.scrollWidth <= window.innerWidth")).toBe(true);
  await page.screenshot({ path: "../backend/var/review-fixes/jobs-390.png", fullPage: true });
});
