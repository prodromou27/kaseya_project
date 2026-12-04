# Redesign stage 4: Patching area Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Patching area (Overview · Errors · Pending, plus the existing Policies, Windows updates and Third-party screens under it) with patch errors grouped by cause and an editable cause library.

**Architecture:** Three read models in `apps/patching` (error groups, overview, pending) built on the data the portal already holds (device notifications, OS update rows, applied policies, health rows, custom fields). One new global reference table, `PatchErrorCause`, seeded with documented Windows Update codes and editable by super administrators. A new `/patching` route family in the frontend reuses the stage 2 frame (KpiTile, Widget, StatusIcon) and the FLT-02 device filter bar.

**Tech Stack:** Django/DRF, Postgres, React/TS/Vite/Tailwind 4, TanStack Query, Vitest, pytest.

**Spec:** `docs/superpowers/specs/2026-12-03-portal-redesign-design.md` (§8.2, §10 stage 4, §12).

## Global Constraints

- VSA X stays read-only. Use only documented endpoints and fields; this stage adds no vendor calls.
- Customer scoping on every record, queryset, export, job and audit event. `PatchErrorCause` is global reference data (no customer data in it); everything else is customer-scoped through `CustomerScopedMixin`.
- Status colours only for meaning, always with an icon and a label (spec §6). Charts: one axis, a table view, hover tooltips.
- Every number that depends on per-device detail carries its coverage ("of N read"); never show a partial count as a total (§7.1).
- Fixture-based tests are never described as live testing.
- Every API change regenerates `backend/openapi.yaml`; `ruff check apps tests` passes before each commit; CHANGELOG, TASKS, USER_GUIDE and ADMIN_GUIDE are updated per task.
- Migrations additive; rollback noted in ADMIN_GUIDE.
- Error-code meanings in the seed come from Microsoft's published Windows Update and system error code references; the seed records the reference URL. "Likely cause" and "fix" are marked as general guidance.

## Review Focus

1. The same error with different device names, dates, numbers or code case (`0X80070643` vs `0x80070643`) must land in one group — PAT-02 `test_fingerprint_normalizes_names_dates_numbers_and_case`.
2. A device with no OS update data must never count as up to date, and compliance is `null` (not 0 %) with no reporting device — PAT-03 `test_overview_not_reporting_is_not_up_to_date`.
3. A viewer or a customer administrator must not edit the global cause library (403), and an invalid code is a 400 — PAT-01 `test_cause_library_write_requires_super_admin`, `test_cause_code_validated`.
4. Device filters naming another customer's site or device must not leak or widen results in error groups, overview and pending — PAT-02/03/04 `test_*_device_filters_scoped`.
5. Drill-down from a message-fingerprint group (no code) must return exactly that group's failures — PAT-02 `test_failure_list_filters_by_fingerprint`.

---

### Task 1 (PAT-01): Cause library

**Files:**
- Modify: `backend/apps/patching/models.py` (add `PatchErrorCause`)
- Create: `backend/apps/patching/cause_seed.py`, migration `patching/0005_patch_error_cause.py` (schema + RunPython seed, reverse = noop for data)
- Create: `backend/apps/patching/cause_views.py`; Modify: `backend/apps/patching/urls.py`
- Test: `backend/tests/test_patch_error_causes.py`

**Interfaces:**
- Produces: `PatchErrorCause(code: str unique "0x" + 8 lowercase hex, meaning ≤255, likely_cause ≤1000, fix ≤1000, reference_url URL blank-able, seeded: bool, updated_by FK User null, updated_at)`.
- Produces: `cause_seed.SEED: list[dict]` and `cause_seed.normalize_code(raw: str) -> str | None` (returns lowercase `0x` + 8 hex or None).
- Produces API: `GET /api/v1/patch-error-causes/` (any signed-in user, unpaginated list ordered by code), `POST`, `PATCH /{code}/`, `DELETE /{code}/` (IsSystemAdmin), audited `patch_cause.created|updated|deleted` with metadata `{code}` only.

- [ ] **Step 1: Write failing tests** — `test_seed_present` (at least 25 rows; `0x80070643` meaning contains "installation"; every seed row has a `reference_url` starting `https://learn.microsoft.com/`), `test_cause_library_write_requires_super_admin` (viewer and customer admin get 403 on POST/PATCH/DELETE; GET is 200 for a viewer), `test_cause_code_validated` (`"80070643"` → stored `0x80070643`; `"0X80070643"` normalized; `"0x123"` → 400; duplicate → 400), `test_cause_edit_audited` (PATCH sets `seeded` False, `updated_by`, audit event `patch_cause.updated`), `test_seed_does_not_overwrite_edits` (edit a seeded row, re-run the seed function, the edit stays).
- [ ] **Step 2: Run** `pytest tests/test_patch_error_causes.py` — Expected: FAIL (model missing).
- [ ] **Step 3: Implement** model, seed (insert only codes not present), serializer validating and normalizing `code`, viewset with `lookup_field="code"`.
- [ ] **Step 4: Run** tests — Expected: PASS. Regenerate openapi; ruff.
- [ ] **Step 5: Commit** `feat(patching): patch error cause library (PAT-01)` with docs (ADMIN_GUIDE: editing the library, rollback of migration 0005).

### Task 2 (PAT-02): Errors grouped by cause

**Files:**
- Modify: `backend/apps/patching/failures.py` (add `fingerprint`, `extract_kbs`)
- Create: `backend/apps/patching/error_groups.py`
- Modify: `backend/apps/patching/failure_views.py` (action `groups`, list param `fingerprint`, `kb`, `code`)
- Test: `backend/tests/test_patch_error_groups.py`

**Interfaces:**
- Consumes: `PatchErrorCause`, `cause_seed.normalize_code`.
- Produces: `failures.fingerprint(message: str) -> tuple[str, str]` → `(fingerprint, code)`; fingerprint is `code:0x…` when the message has a `0x8xxxxxxx` code (first one, lowercased), else `msg:` + first 16 hex of sha1 of the normalized message; code `""` then.
  Normalization: quoted text removed, `KB\d+` → `KB#`, dates (`\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}`) and times (`\d{1,2}:\d{2}(:\d{2})?`) removed, other digit runs → `#`, lowercase, whitespace collapsed.
- Produces: `failures.extract_kbs(message) -> list[str]` (uppercase `KB1234567`, unique, ordered).
- Produces: `error_groups.groups(customer_id, *, days: int, kind="", kb="", code="", q="", asset_ids=None, device_scope=None, asset=None) -> dict` returning `{days, window_days, groups: [...], coverage: {devices, notifications_collected}}`; each group: `fingerprint, code, kind, pattern (normalized text, ≤200), sample_message, cause ({meaning, likely_cause, fix, reference_url} | null), failures, devices, sites [{site_external_id, site_name, devices}], groups [{group_external_id, group_name, devices}], kbs (≤10), first_seen, last_seen, trend [{day, failures}] one per day of the window`. Sorted by devices desc, then failures desc.
- Produces API: `GET customers/{id}/patch-failures/groups/?days&kind&kb&code&q&asset&device_scope` + FLT-02 params; `GET customers/{id}/patch-failures/?fingerprint=…` (also `kb`, `code`).

- [ ] **Step 1: Failing tests** — `test_fingerprint_normalizes_names_dates_numbers_and_case`, `test_groups_by_code_with_cause` (two devices, same code, different KBs → one group, devices 2, kbs both, cause meaning from seed, trend length == days, first/last seen), `test_groups_without_code_by_message`, `test_groups_sites_and_groups`, `test_groups_filters_kind_kb_code`, `test_failure_list_filters_by_fingerprint`, `test_groups_device_filters_scoped` (`site=` of customer B gives zero groups for A; customer B's user 404s on A).
- [ ] **Step 2: Run** — Expected: FAIL.
- [ ] **Step 3: Implement**; one pass in Python over the window's rows (window ≤ `NOTIFICATION_WINDOW_DAYS`); group names via `GroupNode` of the current generations; `fingerprint=` filter = ids of window rows whose fingerprint matches.
- [ ] **Step 4: Run** — PASS; openapi; ruff.
- [ ] **Step 5: Commit** `feat(patching): patch errors grouped by cause (PAT-02)`.

### Task 3 (PAT-03): Patching overview and ring setting

**Files:**
- Create: `backend/apps/patching/overview.py`, view `PatchingOverviewViewSet` in `backend/apps/patching/overview_views.py`; Modify `urls.py`
- Modify: `backend/apps/core/models.py` (`PortalSettings.ring_field_name` CharField 120 blank), migration `core/0003`, `settings_views.py` serializer field
- Modify: `backend/apps/alerts/operations.py` (rename `_trend` → `compliance_trend`, reused)
- Test: `backend/tests/test_patching_overview.py`

**Interfaces:**
- Produces: `overview.overview(customer, *, asset_ids=None) -> dict`:
  `{kpis: {devices, reporting, up_to_date, pending, failed, not_reporting, compliance_pct, target_pct, reboot_required: None}, reboot_note, trend: [{day, pct}], breakdown: {site: [...], group: [...], policy: [...], ring: [...]}, ring_field: str}`.
  Per device, one status: `failed` (patch failure notification in last 7 days) > `pending` (available_count > 0) > `up_to_date` (collected, 0 available) > `not_reporting`. `compliance_pct` = devices reporting with 0 available / devices reporting (the dashboard formula, so both pages agree), `null` with none reporting. Breakdown row: `{key, label, devices, up_to_date, pending, failed, not_reporting, compliance_pct}`, sorted by compliance asc (null last) then label. Ring = value of the device's `DeviceCustomField` whose name equals `ring_field_name` (case-insensitive); `"(no value)"` row for devices without it; `ring: []` when the setting is blank.
- Produces API: `GET customers/{id}/patching-overview/` + FLT-02 params. `system/portal-settings/` gains `ring_field_name`.

- [ ] **Step 1: Failing tests** — `test_overview_statuses_and_compliance`, `test_overview_not_reporting_is_not_up_to_date`, `test_overview_breakdowns_site_group_policy`, `test_overview_ring_breakdown_uses_setting`, `test_overview_device_filters_scoped`, `test_portal_settings_ring_field` (PATCH saves, audited).
- [ ] **Step 2: Run** — FAIL. **Step 3: Implement.** **Step 4: Run** — PASS; openapi; ruff; re-run `tests/test_operations_summary.py`.
- [ ] **Step 5: Commit** `feat(patching): patching overview with breakdowns (PAT-03)`.

### Task 4 (PAT-04): Pending updates per device

**Files:**
- Modify: `backend/apps/patching/views.py` (action `pending` on `CustomerOsUpdateViewSet`), `queries.py` (`pending_by_device`)
- Test: `backend/tests/test_pending_updates.py`

**Interfaces:**
- Produces: `queries.pending_by_device(customer_id, *, severity="", asset_ids=None) -> list[dict]`, rows `{asset_id, hostname, site_name, group_external_id, available, critical, important, oldest_release (ISO date | ""), age_days (int | None), kbs (≤5, newest first)}` for devices with ≥1 available update; sorted critical desc, age desc, hostname.
- Produces API: `GET customers/{id}/os-updates/pending/?severity&page` + FLT-02 (paginated like other lists; `reboot_pending` is not in the API — VSA X documents no field the portal collects).

- [ ] **Step 1: Failing tests** — `test_pending_rows_age_severity_kbs`, `test_pending_excludes_zero_available`, `test_pending_severity_filter`, `test_pending_device_filters_scoped`.
- [ ] **Step 2–4:** FAIL → implement → PASS; openapi; ruff.
- [ ] **Step 5: Commit** `feat(patching): pending updates per device (PAT-04)`.

### Task 5 (PAT-05): Patching area frame, Overview and Pending pages

**Files:**
- Create: `frontend/src/features/patching/PatchingOverviewPage.tsx`, `PendingUpdatesPage.tsx`, `patchingNav.tsx` (shared sub-nav)
- Create: `frontend/src/components/TrendChart.tsx` (moved from `UpdateStatusWidget.tsx`, reused)
- Modify: `frontend/src/app/App.tsx` (routes `patching`, `patching/errors`, `patching/pending`), `frontend/src/app/nav.tsx` (Patching → `/patching`, children Overview, Errors, Pending, Policies, Windows updates, Third-party `/software?tab=third-party`), `frontend/src/lib/types.ts`, `features/admin/PortalSettingsPanel.tsx` (ring field)
- Modify links: `backend/apps/alerts/issues.py` patch_errors link → `/patching/errors?kind=…&days=7`; dashboard Failed patches tile and Top errors → `/patching/errors?days=7`; old `/patch-policies?tab=failures` redirects to `/patching/errors` keeping query.
- Test: `frontend/src/features/patchingArea.test.tsx`

- [ ] **Step 1: Failing tests** — overview KPI tiles (Compliance with "Below target" icon, Up to date, Pending, Failed, Reboot required shows "—" with "Not available from VSA X"), breakdown switch Site/Group/Ring/Policy with table and links to `/patching/pending?site=…`, Ring hidden with a hint when no ring field is set, trend has a table view; pending table rows with age and KBs, severity filter in the URL; nav shows Patching pages; `/patch-policies?tab=failures&kind=os` lands on `/patching/errors?kind=os`.
- [ ] **Step 2–4:** FAIL → implement → PASS; `tsc -b --noEmit`; eslint; update existing tests for moved links (nav, dashboard, operationsDashboard, patchFailures).
- [ ] **Step 5: Commit** `feat(ux): patching overview and pending pages (PAT-05)`.

### Task 6 (PAT-06): Errors page and cause library editor

**Files:**
- Create: `frontend/src/features/patching/PatchErrorsPage.tsx`, `frontend/src/features/admin/PatchCausesPanel.tsx`
- Modify: `AdminPage` Settings group (tab `patch-causes`), `nav.tsx` Settings match, `types.ts`
- Test: `frontend/src/features/patchErrors.test.tsx`

- [ ] **Step 1: Failing tests** — groups render code, meaning, likely cause and fix, device/site/group counts, KBs, first/last seen, trend sparkline with an accessible label; filters (kind, days, KB, code, device filter bar) go to the URL and the request; "Show failures" lists the group's failures via `fingerprint=`; a device link filters to that device (`asset=`); a group without a cause shows "No cause recorded" and, for super admins, "Add a cause" linking to the library with the code; the library panel lists, edits (PATCH) and adds (POST) causes and shows server validation errors.
- [ ] **Step 2–4:** FAIL → implement → PASS; tsc; eslint.
- [ ] **Step 5: Commit** `feat(ux): patch errors by cause and cause library editor (PAT-06)`; docs (USER_GUIDE Patching area, TASKS PAT-01..06, CHANGELOG).
