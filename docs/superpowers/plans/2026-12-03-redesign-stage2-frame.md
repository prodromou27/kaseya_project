# Redesign stage 2: new frame and design system Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every page gets the approved frame:
- a navy sidebar with the new 5 + 3 + 3 menu and "Search everything";
- a header with a breadcrumb, freshness/coverage, Sync now, the customer switch, a light/dark toggle, the bell and a user menu;
- design tokens with a dark theme saved per user;
- shared CommandBar, Widget, KpiTile and StatusIcon components.

**Architecture:**
- **Shell:** the existing `AppShell` is rebuilt in place. The new sidebar items point at today's pages: each main item lists the old pages it will replace as sub-links, so nothing becomes unreachable. Areas get rebuilt in later stages.
- **Theming:** CSS variables in `index.css`. In dark mode the neutral and status palettes are remapped under `html[data-theme="dark"]`, so existing pages switch theme without being rewritten.
- **Per-user setting:** the theme is saved through a new `PATCH /auth/me/preferences/`.

**Tech Stack:** React 19 + TS + Tailwind 4 + TanStack Query; Django/DRF for the preference endpoint; vitest, pytest.

**Spec:** [docs/superpowers/specs/2026-12-03-portal-redesign-design.md](../specs/2026-12-03-portal-redesign-design.md) §5, §6, §10 stage 2. The approved mockup: [assets/2026-12-03-portal-redesign-dashboard.html](../specs/assets/2026-12-03-portal-redesign-dashboard.html) (Sync now moves from the command bar to the header).

## Global Constraints

- **No new npm or Python dependencies.**
- **Look (spec §6):**
  - Segoe UI with an Inter fallback, and tabular figures.
  - Actions and links use `#0f6cbd`.
  - Status colours are used only for meaning: green fine, amber warning, red failing, blue informational, grey unknown. They always come with an icon and a label.
  - Radii are 4–6 px, with thin borders and minimal shadows.
- **The navy sidebar is the same in both themes.** Themes are light and dark from the same tokens, saved per user.
- **Every existing URL keeps working.** No page is removed in this stage, and old pages stay reachable from the new menu.
- **Customer scoping is unchanged.**
  - Freshness and Sync now use the existing customer-scoped APIs (`/customers/{id}/data-coverage/`, `/customers/{id}/sync-runs/`).
  - Sync now is shown only with the `customer.sync` capability.
- **Anti-goal:** a number must never be shown as a total when it is partial. The freshness text says "812 of 961 read" whenever any switched-on kind is incomplete.
- **Accessibility:** keyboard reachable, visible focus, and contrast AA in both themes. Icon-only buttons have an `aria-label`.
- **Tooling:**
  - Frontend tests run from PowerShell in `frontend/`: `npx vitest run <file>`, `npx tsc -b --noEmit`, `npx eslint src`.
  - Never rewrite files with PowerShell `Set-Content`; it causes mojibake. Use the Edit/Write tools or Python with UTF-8.
  - Backend: `ruff check apps tests` and an OpenAPI regeneration after the API change.
- **Commits:**
  - Commit and push each task to main.
  - Commit messages end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
  - Update CHANGELOG, TASKS, USER_GUIDE and ADMIN_GUIDE per task (`FRM-01`…`FRM-04`).

## Review Focus

1. **A user with no customers, or before the customer list loads:** the header must not crash. Freshness and Sync now are hidden. *Test:* Task 3 `header without a selected customer shows no freshness or Sync now`.
2. **Dark theme on an old page:** text on tinted notices (amber, red, sky, emerald 50/100 backgrounds) stays readable. *Test:* Task 1 `dark tokens remap tinted backgrounds and their text` (CSS variable assertions).
3. **Saving the theme fails** (offline or 500): the theme still switches locally and is kept in localStorage. No error blocks the page. *Test:* Task 1 `theme toggle still switches when saving fails`.
4. **A forged or unknown theme value** sent to the API is refused with 400, and an unknown value stored in localStorage falls back to light. *Tests:* Task 1 `test_preferences_reject_unknown_theme`, `unknown stored theme falls back to light`.
5. **A user without Settings access:** the Administration section shows only what they may open (no Users & permissions, Data & sync or Settings for non-super-admins). *Test:* Task 2 `non-admins do not see administration items`.

---

### Task 1: Design tokens, dark theme, theme saved per user (FRM-01)

**Files:**
- Modify: `backend/apps/accounts/models.py` (`User.preferences = models.JSONField(default=dict, blank=True)`), migration `accounts 00xx_user_preferences`
- Modify: `backend/apps/accounts/serializers.py` (`me_payload` adds `"preferences": {"theme": user.preferences.get("theme", "light")}`)
- Modify: `backend/apps/accounts/views.py` + `urls.py`: `PATCH /api/v1/auth/me/preferences/` with body `{"theme": "light"|"dark"}`, returning the full me payload. Any signed-in user may call it, only for themselves. Not audited (a cosmetic setting).
- Modify: `frontend/src/index.css`:
  - tokens: `--color-action: #0f6cbd`, `--color-canvas`, `--color-surface`, `--color-ink`, `--color-line`, `--color-nav: #0b1f3a`;
  - `font-variant-numeric: tabular-nums` on tables and figures;
  - an `html[data-theme="dark"]` block that remaps `--color-slate-50…950`, `--color-white` surfaces (via `.bg-white`), and the `50/100/200/700/800/900` steps of sky, amber, red and emerald.
- Create: `frontend/src/lib/theme.tsx` (`ThemeProvider`, `useTheme(): { theme: "light" | "dark"; setTheme(t): void }`)
- Modify: `frontend/src/app/App.tsx` (wrap the routed app in `ThemeProvider` inside `RequireAuth`), `frontend/src/lib/types.ts` (`Me.preferences`)
- Test: `backend/tests/test_preferences.py`, `frontend/src/features/theme.test.tsx`

**Interfaces:**
- Produces: `useTheme()` and the `ThemeToggle` used by Task 3's header. `ThemeProvider` sets `document.documentElement.dataset.theme`.
- Theme order: the server preference wins; before `me` loads, use localStorage `okp.theme`; otherwise `"light"`.

- [ ] **Step 1: Failing tests.**
  - Backend:
    - `test_preferences_saved_per_user` (PATCH dark → me shows dark; another user still light);
    - `test_preferences_reject_unknown_theme` (`"neon"` → 400);
    - `test_preferences_require_login` (anon → 401/403).
  - Frontend:
    - `applies the saved theme to the page` (me.preferences.theme = "dark" → `document.documentElement.dataset.theme === "dark"`);
    - `theme toggle still switches when saving fails` (PATCH 500 → still dark, localStorage `okp.theme` = "dark");
    - `unknown stored theme falls back to light`;
    - `dark tokens remap tinted backgrounds and their text`: read `index.css` as text and assert that the dark block defines `--color-amber-50`, `--color-amber-900`, `--color-sky-50`, `--color-red-50` and `--color-slate-900`.
- [ ] **Step 2: Run** and expect them to FAIL.
- [ ] **Step 3: Implement** as listed in Files.
- [ ] **Step 4: Run** the new tests plus `npx vitest run src/app/App.test.tsx`, then tsc, eslint, `pytest tests/test_preferences.py tests/test_auth.py`, OpenAPI and ruff. Expected: PASS.
- [ ] **Step 5:** Docs (USER_GUIDE: the theme toggle; ADMIN_GUIDE: migration). Commit `feat(ux): design tokens and per-user dark theme (FRM-01)` and push.

---

### Task 2: New menu and Search everything (FRM-02)

**Files:**
- Rewrite: `frontend/src/app/nav.tsx`. Keep `NavItem`, `isHere`, `sectionFor`, and export `NAV_GROUPS` / `NAV_ITEMS` (for compatibility). Each top item may have `children: NavItem[]`.
- Modify: `frontend/src/app/AppShell.tsx` (`MainNav` renders sections with their items. An item whose children include the current page is expanded and its children shown. The rail mode is kept.)
- Create: `frontend/src/app/SearchEverything.tsx`: the sidebar search box (label "Search everything"). It lists matching **pages** (from the nav) and **devices** (the existing `/assets/lookup/`, moved from the header `DeviceSearch`). ⌘K/Ctrl-K focuses it. Groups, sites, KBs and error codes come in later stages, when their lookups exist.
- Test: `frontend/src/app/nav.test.tsx`; update `src/app/App.test.tsx` and any test using the old labels.

**Interfaces:**
- **The new menu.** Every child is an existing route.
  - **Main:**
    - **Dashboards** `/` → Operations `/`, All customers `/all-customers`
    - **Patching** `/windows-updates` → Windows updates `/windows-updates`, Patch policies `/patch-policies`, Software & third-party `/software`, Compliance `/compliance`, Lifecycle `/lifecycle`
    - **Devices** `/assets` → All devices `/assets`, Device health `/device-health`, Servers & owners `/servers`, Device scopes `/device-scopes`, Notifications `/notifications`, Inventory changes `/changes`, Cleanup `/cleanup`
    - **Sites & groups** `/groups`
    - **Reports** `/reports`
  - **Operations:**
    - **Group moves** `/group-moves` → Group moves `/group-moves`, Onboarding check `/onboarding`
    - **Rings** `/custom-fields`
    - **Networks** `/groups?view=subnets` (the Subnets tab of Groups & network until stage 6)
    - **Automation** `/automation` (kept here until it has a new home)
  - **Administration:**
    - **Users & permissions** `/customers` (admin and members today)
    - **Data & sync** `/admin?tab=integrations`, super admin only
    - **Settings** `/admin?tab=email`, super admin only
- `NAV_ITEMS` is a flat list of every top item and child. `sectionFor(pathname)` returns the section label ("Main", "Operations", "Administration"). New: `breadcrumbFor(pathname, search): { section: string; item?: string; page?: string }`, used by Task 3.

- [ ] **Step 1: Failing tests** (nav.test.tsx):
  - `shows the new sections and items` (Dashboards, Patching, Devices, Sites & groups, Reports; Operations: Group moves, Rings, Networks; Administration items for a super admin);
  - `every old page stays reachable` (for each old route `/assets`, `/device-health`, …, `/automation`, a link with that `href` exists in the menu, children included);
  - `non-admins do not see administration items` (no Data & sync or Settings);
  - `Search everything finds pages and devices` (type "polic" → the option "Patch policies" is shown; type "PC1" → the device option is shown, and choosing it navigates to `/assets/<id>`);
  - `breadcrumbFor` unit cases (`/patch-policies` → `{section:"Main", item:"Patching", page:"Patch policies"}`, `/` → `{section:"Main", item:"Dashboards", page:"Operations"}`).
- [ ] **Step 2: Run** and expect them to FAIL.
- [ ] **Step 3: Implement.**
  - Remove `DeviceSearch` from the header; its behaviour now lives in `SearchEverything`.
  - Update `e2e/nav.ts` `openNav` so it also expands a parent item before clicking a child.
- [ ] **Step 4: Run** `npx vitest run` (full), then tsc and eslint. Expected: PASS. Update every test that relied on the old menu labels ("Dashboard" → "Dashboards", the "Find a page" box and so on).
- [ ] **Step 5:** Docs (USER_GUIDE: the new menu with an old → new table). Commit `feat(ux): new menu and Search everything (FRM-02)` and push.

---

### Task 3: Header: breadcrumb, freshness, Sync now, theme toggle, user menu (FRM-03)

**Files:**
- Create: `frontend/src/app/Header.tsx`: `Breadcrumb`, `Freshness`, `SyncNowButton`, `ThemeToggle`, `UserMenu`, and the existing `CustomerSelector` and `AlertBell` (moved in).
- Modify: `frontend/src/app/AppShell.tsx` (it uses `<Header />`), and `frontend/src/components/ui.tsx` `PageHeader` (it no longer renders the section line, because the breadcrumb shows it).
- Test: `frontend/src/app/header.test.tsx`

**Interfaces:**
- Consumes: `breadcrumbFor` (Task 2), `useTheme` (Task 1), `useDataCoverage(customerId)` (stage 1, `components/CoverageNote.tsx`).
- **`Freshness` text:**
  - `"All {devices} devices read · {age}"` when `coverage.complete`;
  - otherwise `"{min read+carried over the switched-on kinds} of {devices} read · {age}"`;
  - `age` is the time since `last_sync.ended_at`, written as "just now", "{n} min ago", "{n} h ago" or "{n} d ago";
  - `"Never synced"` when `last_sync` is null.
  - It links to `/admin?tab=data-coverage` for super admins; otherwise it is plain text with a `title` that lists each kind.
- **`SyncNowButton`:**
  - POSTs to `/customers/{id}/sync-runs/` (the CAP.sync capability, `customer.sync`);
  - says "Syncing…" while pending, then "Sync started";
  - on error it shows a `role="alert"` with `describeError`;
  - afterwards it invalidates `datasets` and `data-coverage`.
- **`UserMenu`:** a button with the initials and name. Its `aria-label` is "Account". It opens a menu with the name, the role and **Sign out** (the existing logout mutation). It closes on Escape or a click outside.
- **`ThemeToggle`:** a button with `aria-label` "Switch to dark theme" or "Switch to light theme".

- [ ] **Step 1: Failing tests:**
  - `breadcrumb shows section, item and page` (at `/patch-policies`: "Main / Patching / Patch policies");
  - `freshness says all devices read when complete` (coverage complete with 961 devices, ended 2 h ago → "All 961 devices read · 2 h ago");
  - `freshness shows the partial count when incomplete` (applied policies 812 read → "812 of 961 read");
  - `Sync now posts a sync run and is hidden without the capability`;
  - `header without a selected customer shows no freshness or Sync now`;
  - `user menu signs out`;
  - `theme toggle switches the theme` (the label flips).
- [ ] **Step 2: Run** and expect them to FAIL.
- [ ] **Step 3: Implement.** The header layout, left to right: menu button (mobile), breadcrumb, spacer, freshness, Sync now, customer switch, theme toggle, bell, user menu. It wraps on small screens.
- [ ] **Step 4: Run** the full `npx vitest run`, then tsc and eslint. Expected: PASS. Fix tests that used the header "Sign out" button directly, so they go through the Account menu.
- [ ] **Step 5:** Docs (USER_GUIDE "1. Signing in": the header). Commit `feat(ux): header with freshness, Sync now, theme and account menu (FRM-03)` and push.

---

### Task 4: Shared CommandBar, Widget, KpiTile, StatusIcon (FRM-04)

**Files:**
- Create: `frontend/src/components/frame.tsx` exporting:
  - `StatusIcon({ status: "ok" | "warn" | "fail" | "info" | "unknown"; label: string })`: a small circle with ✓ ! ✕ i ? and a visually hidden label (never colour alone);
  - `CommandBar({ children })`: a `role="toolbar"` row with `aria-label="Page commands"`;
  - `Widget({ title, menu?, detailsTo?, children })`: a section card with an `h2` title, an optional "⋯" menu (`aria-label` "{title} options") and a "View details" link when `detailsTo` is given;
  - `KpiTile({ label, value, hint?, status?, to? })`: tabular value, optional StatusIcon; the whole tile is a link when `to` is given.
- Modify: `components/CoverageNote.tsx` and `features/admin/DataCoveragePanel.tsx` to use `StatusIcon` (adopting the new components in places already restyled).
- Modify: `features/dashboard/DashboardPage.tsx`. Its header actions move into a `CommandBar`, and its figure tiles are rendered with `KpiTile` where they are plain number tiles. Any element a test or e2e relies on keeps its accessible name.
- Test: `frontend/src/components/frame.test.tsx`

- [ ] **Step 1: Failing tests:**
  - `StatusIcon always has a text label`;
  - `Widget renders title, options menu and View details link`;
  - `KpiTile links when given to`;
  - `CommandBar is a labelled toolbar`.
- [ ] **Step 2: Run** and expect them to FAIL.
- [ ] **Step 3: Implement**, then adopt the components in CoverageNote, DataCoveragePanel and the Dashboard.
- [ ] **Step 4: Run** the full `npx vitest run`, then tsc and eslint. Expected: PASS.
- [ ] **Step 5:** Docs (CHANGELOG FRM-04; TASKS stage 2 ticked). Run the full backend suite once and record the result. Commit `feat(ux): shared command bar, widgets, KPI tiles and status icons (FRM-04)` and push.

---

**Not in this stage:**
- **DataTable:** it already has server sorting, a column chooser, density and selection. Export per table comes with the report builder (stage 7).
- **Search for groups, sites, KBs and error codes:** stages 4 and 6.
- **Retiring old pages:** stage 6.
