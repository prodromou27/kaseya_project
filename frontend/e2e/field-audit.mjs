// Ad-hoc audit helper (not a test): opens each page (and each tab), tries every option of every <select> in the
// page's filter areas, and reports HTTP errors (>= 400), console errors, crashed pages and lists that end up
// showing an error. Usage: node e2e/field-audit.mjs <email> [customer label]
import { chromium } from "@playwright/test";

const [email, customerLabel] = process.argv.slice(2);
const PASSWORD = process.env.DEMO_USER_PASSWORD ?? "";
const BASE = process.env.E2E_BASE_URL ?? "http://localhost:5173";
const pages = [
  "/assets", "/device-health", "/device-scopes", "/servers", "/groups", "/changes", "/notifications", "/cleanup",
  "/windows-updates", "/patch-policies", "/software", "/lifecycle", "/compliance",
  "/custom-fields", "/group-moves", "/onboarding", "/automation", "/reports", "/all-customers", "/admin", "/",
];

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
page.setDefaultTimeout(3000); // a select that re-rendered away is skipped quickly instead of waiting 30 s
const problems = [];
let where = "";
let inflight = 0;
page.on("request", (r) => { if (r.url().includes("/api/")) inflight++; });
page.on("requestfinished", (r) => { if (r.url().includes("/api/")) inflight--; });
page.on("requestfailed", (r) => { if (r.url().includes("/api/")) inflight--; });
const report = (line) => { problems.push(line); console.log(line); };
page.on("response", (r) => {
  const url = r.url();
  if (url.includes("/api/") && r.status() >= 400 && r.status() !== 404) report(`${where}: HTTP ${r.status()} ${r.request().method()} ${url.replace(BASE, "")}`);
});
page.on("console", (m) => { if (m.type() === "error") report(`${where}: console ${m.text().slice(0, 200)}`); });
page.on("pageerror", (e) => report(`${where}: CRASH ${e.message.slice(0, 200)}`));

await page.goto(`${BASE}/login`);
await page.getByLabel("Email").fill(email);
await page.getByLabel("Password").fill(PASSWORD);
await page.getByRole("button", { name: "Sign in" }).click();
await page.getByRole("heading", { name: "Dashboard" }).waitFor({ timeout: 30000 });
if (customerLabel) {
  const select = page.locator("#customer-selector");
  const value = await select.locator("option", { hasText: customerLabel }).first().getAttribute("value");
  await select.selectOption(value);
}

// The dev server keeps a websocket open, so "networkidle" never comes: wait for the page's API calls instead.
async function settle() {
  await page.waitForTimeout(150);
  for (let i = 0; i < 40 && inflight > 0; i++) await page.waitForTimeout(100);
  await page.waitForTimeout(100);
}

async function trySelects(label) {
  const selects = page.locator("main select:visible");
  const n = await selects.count();
  for (let i = 0; i < n; i++) {
    const s = selects.nth(i);
    if (!(await s.isEnabled().catch(() => false))) continue;
    const name = (await s.getAttribute("aria-label")) || (await s.evaluate((el) => el.closest("label")?.textContent?.trim().slice(0, 40) || el.id || "select"));
    if (/rows per page|density|format|frequency|day|role|report$/i.test(name)) continue;
    const values = await s.locator("option").evaluateAll((os) => os.map((o) => o.value).slice(0, 6));
    for (const v of values) {
      where = `${label} [${name}=${v}]`;
      await s.selectOption(v).catch(() => {});
      await settle();
      const alert = await page.locator("main [role=alert]:visible").first().textContent().catch(() => null);
      if (alert && /error|fail|could not|not valid|invalid/i.test(alert)) report(`${where}: shows "${alert.trim().slice(0, 160)}"`);
    }
    if (values.length) await s.selectOption(values[0]).catch(() => {});
    await settle();
  }
}

for (const path of pages) {
  where = path;
  console.log(`# ${path}`);
  await page.goto(`${BASE}${path}`);
  await settle();
  for (const d of await page.locator("main details:not([open]) > summary:visible").all()) await d.click().catch(() => {});
  await trySelects(path);
  const tabs = await page.locator("main [role=tab]").allTextContents();
  for (const t of tabs.slice(1)) {
    where = `${path} tab ${t.trim()}`;
    await page.locator("main [role=tab]", { hasText: t.trim() }).first().click().catch(() => {});
    await settle();
    for (const d of await page.locator("main details:not([open]) > summary:visible").all()) await d.click().catch(() => {});
    await trySelects(`${path} tab ${t.trim()}`);
  }
}
console.log([...new Set(problems)].join("\n") || "no problems found");
await browser.close();
