# Redesign stage 7: Report builder and custom dashboards — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship the spec §8.6 report builder, covering every data set with device filters, grouping and a chart, plus saved reports that can be shared. Also ship the §8.1 custom dashboards: create, share and pin, with a widget catalogue that includes saved reports. Fixed reports are offered as builder templates where the builder can express them.

**Architecture:**
- **Builder.** The existing custom builder (`apps/reporting/custom.py`: allowlisted sources, fields and operators) is the single builder. It gains:
  - seven sources;
  - a hidden `asset_id` on device-based rows, so the FLT-02 device filters (`population.narrow_rows`) apply;
  - a time range;
  - grouping;
  - a chart choice.
- **Saved reports.** These stay `ReportDefinition` rows (`report_type="custom"`), plus a `shared` flag. A read-only `data` action feeds dashboard widgets.
- **Dashboards.** A new `apps/dashboards` app with one `Dashboard` model (widgets as validated JSON) and a new `dashboards` feature permission. Customer purge already discovers every model with a `customer` FK.

**Tech Stack:** Django/DRF, Postgres, React/TS/Vite/Tailwind 4, TanStack Query, Vitest, pytest.

**Spec:** `docs/superpowers/specs/2026-12-03-portal-redesign-design.md` §8.1 (custom dashboards), §8.6, §8.7 (Dashboards and Reports permissions), §10 stage 7.

## Global Constraints

- No vendor calls or new vendor fields: every source reads data the portal already stores, through the same read models as the pages.
- Customer scoping on every source, definition, dashboard, widget reference, export and audit event. A widget can never reference another customer's report.
- Builder specifications stay allowlisted end to end: no user string reaches SQL or a field name.
- A grouped count or chart never presents partial data as a total. A source that depends on per-device detail keeps its `note`.
- Permissions per spec §8.7:
  - Dashboards: View sees shared and pinned; Act creates, edits its own and shares; Approve pins.
  - Reports: export capability (Act) builds, saves and schedules.
  - Every endpoint keeps its `Cap` check.
- Charts follow the dataviz rules: one axis, a legend for 2+ series, a table view, `<title>` tooltips, and an icon plus label where status is shown.
- Every API change regenerates `backend/openapi.yaml`. Run `ruff check apps tests` before each commit. Update CHANGELOG, TASKS, USER_GUIDE and ADMIN_GUIDE per slice. Fixture tests are never called live.

## Review Focus

1. **Cross-customer references.** A dashboard of customer A referencing a report definition of customer B, or one that is private to another user, must be rejected (400). A shared dashboard must not show a private report widget to other users. Covered by DSH-01 `test_widget_references_scoped_and_shared`.
2. **Device filters on sources without devices.** Device filters on a source that has no devices (`subnets`, `scope_fields`, `policies`, `groups`) are rejected with 400, not silently ignored. Covered by RPB-02 `test_device_filters_only_on_device_sources`.
3. **Grouped counts.** A grouped count must equal the number of rows the same specification returns ungrouped, and rows with an empty value group under "(empty)". Covered by RPB-02 `test_group_counts_match_rows`.
4. **Permission edge cases.** A viewer (View only) can open shared and pinned dashboards and their report widgets, but cannot create, edit, pin or see another user's private dashboard. A non-owner cannot edit a shared one. Covered by DSH-01 `test_dashboard_permissions`.
5. **Old Reports URLs.** `/reports?tab=new|custom|history|scheduled|inbox` still land on the matching new tab. Covered by RPB-04 `reportsArea.test.tsx`.

---

### Task 1 (RPB-01): Builder sources for every data set

**Files:**
- Modify: `backend/apps/reporting/custom.py`. New loaders and `SOURCES` entries. `Source` gains:
  - `device_based: bool = True`;
  - `time_field: str = ""`.

  Every device-based loader row carries `asset_id` (string, never a column).
- Test: `backend/tests/test_report_builder_sources.py` (uses the `world`/`env` fixtures and the sync helpers from `test_patch_policies.py` / `test_vsa1_hierarchy_network.py`).

**Interfaces:**
- **Produces new source keys**, with their read models and `time_field` where one exists:
  - `patch_status`: one row per device, from `policy_status.device_facts`. Fields: hostname, site, group, patch_state, policy, update_data, missing_critical, missing_important, up_to_date, last_install, failures_7d, offline_7d.
  - `patch_errors`: one row per failure notification, from `failures.failures` / `error_groups` fingerprint and cause. Fields: hostname, group, occurred_at, code, cause title, KB, message. `time_field="occurred_at"`.
  - `policies`: one row per policy-status group, from `policy_status.summarize`. Fields: policy, verdict, devices, missing_critical, failed_devices_7d. `device_based=False`.
  - `custom_fields`: one row per device and approved custom field, from the custom-field values the device page reads. Fields: hostname, group, field, value, collected_at.
  - `groups`: one row per group, from `hierarchy.hierarchy`. Fields: organization, site, group, devices, offline, low_disk, patch_failed, compliant_pct, wrong_placement. `device_based=False`.
  - `alerts`: one row per computed issue, from `alerts.issues.compute(customer, user=None)` or the counts behind it. Fields: alert, category, devices, since. `device_based=False`.
  - `changes`: one row per change item between the previous and current complete snapshot, from `inventory.changes.diff`. Fields: hostname, kind, from, to. Empty when there are fewer than two snapshots.
- **Existing sources:**
  - `device_based=False` for `subnets`, `scope_fields` and `compliance`; `compliance` keeps hostname but has no asset id.
  - The rest get `asset_id`.
  - `os_updates.time_field="installed_at"` is **not** set, because that value is raw vendor text. Only true datetimes qualify.
- `catalog()` entries gain `device_based` and `time_field`.

- [ ] **Step 1: failing tests**
  - `test_catalog_lists_every_data_set`: the catalog keys ⊇ {devices, health, patch_status, os_updates, patch_errors, policies, software, third_party, compliance, custom_fields, groups, subnets, scope_fields, alerts, changes, script_values}.
  - `test_new_sources_rows_scoped`: for each new source, the rows after a fixture sync for A contain A's hostnames and none of B's.
  - `test_patch_errors_rows_have_code_and_cause`.
  - `test_device_rows_carry_asset_id_not_as_column`: `asset_id` is not in any source's fields.
- [ ] **Step 2:** Run, and expect FAIL (unknown sources).
- [ ] **Step 3:** Implement the loaders, reusing the named read models. No new queries over another customer's tables without `customer=`.
- [ ] **Step 4:** Run, and expect PASS. Also run `tests/test_custom_reports.py`.
- [ ] **Step 5:** Docs (CHANGELOG, TASKS). Regenerate openapi if the catalog serializer changes. Run ruff. Commit `feat(reports): builder sources for every data set (RPB-01)`.

### Task 2 (RPB-02): Device filters, time range, grouping and chart in the specification

**Files:**
- Modify: `apps/reporting/custom.py` (`clean_spec`, `execute`, new `grouped(spec, rows)`).
- Modify: `apps/reporting/registry.py` (`CustomReportFilters` new fields; `_custom_rows` / `_custom_columns` output grouped rows when `group_by` is set).
- Modify: `apps/reporting/views.py` (`preview` passes the customer for device filters; the response gains `groups` and `chart`).
- Test: `tests/test_report_builder_spec.py`.

**Interfaces:**
- **New spec keys:**
  - `device_filters`: dict of FLT-02 parameter strings. Validated with `population.asset_ids(customer, device_filters)` at execute time; 400 names the key. Rejected (400) when the source is not `device_based`.
  - `days`: int 1–365 or null. Only allowed when the source has a `time_field`. Keeps rows whose `time_field` is within N days.
  - `group_by`: a field key of the source, or "".
  - `chart`: `table|bar|line|donut`, default `table`. `bar|line|donut` require `group_by`. `line` requires a `date` group field, grouped by day (`YYYY-MM-DD`).
- `clean_spec(spec)` stays customer-free. `execute(customer, spec, pins)` applies device filters through `population.narrow_rows(customer, spec["device_filters"], rows)`.
- `grouped(spec, rows) -> list[dict]` returns `[{"value": str, "count": int}]`:
  - `None`/"" → `"(empty)"`, bools → yes/no, dates → day;
  - sorted by count desc then value, except for a `line` chart, which is sorted by value asc;
  - at most 50 groups; the rest are summed into `"Other"`, and the response carries `groups_truncated: true`.
- Export with `group_by`:
  - columns are `(<field label>, "Rows")`;
  - rows are the groups;
  - the title gets " — grouped by <label>".
- Preview response: `{spec, columns, count, rows, note, groups (or null), chart}`.

- [ ] **Step 1: failing tests**
  - `test_device_filters_narrow_rows` (`site=` keeps only that site's devices).
  - `test_device_filters_only_on_device_sources` (subnets plus `device_filters` → 400).
  - `test_invalid_device_filter_400`.
  - `test_days_needs_time_field`.
  - `test_group_counts_match_rows`: the sum of counts equals the ungrouped count; empty values become "(empty)".
  - `test_chart_requires_group_by`.
  - `test_line_groups_by_day_ascending`.
  - `test_grouped_export_csv` (CSV has the grouped columns).
  - `test_preview_scoped`: engineer B → 404 on A.
- [ ] **Step 2:** Run, and expect FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run the PASS checks, plus `test_custom_reports.py` and `test_reports.py`.
- [ ] **Step 5:** Regenerate openapi; docs; ruff. Commit `feat(reports): device filters, grouping and charts in the builder (RPB-02)`.

### Task 3 (RPB-03): Saved reports (private or shared), widget data and builder templates

**Files:**
- Modify: `apps/reporting/models.py` (`ReportDefinition.shared = BooleanField(default=False)`) and an additive migration.
- Modify: `apps/reporting/views.py` (`CustomerReportDefinitionViewSet`).
- Modify: `apps/reporting/views.py` `ReportTemplatesView` (`builder_presets`).
- Test: `tests/test_saved_reports.py`.

**Interfaces:**
- **Definitions list** (export cap): the caller's own definitions plus definitions with `shared=True` of the same customer. Each row carries `shared` and `is_mine`.
- **Changes:** update and delete are owner only; anyone else gets 404 for private definitions and 403 for shared ones. Create and update accept `shared`. Changing `shared` is audited as `report_definition.shared` / `report_definition.unshared`, with the definition id and no filters content.
- **`GET /customers/{id}/report-definitions/{def}/data/`:**
  - Cap: `CUSTOMER_READ`.
  - Allowed only when the definition is custom (`report_type == "custom"`) and is the caller's own or shared; otherwise 404.
  - Query params: optional device filters and `days`, which override the saved ones (same validation as RPB-02).
  - Returns the preview payload (≤ 100 rows) plus `name` and `as_of`.
  - Writes no run and no file.
  - When a definition can only be read via `data`, the list endpoint still needs the export cap; `data` is used by dashboards.
- **`report-templates/` response** gains `builder_presets: [{key, label, description, spec}]` for the fixed types the builder can express:
  - `asset_inventory` → devices with its default columns;
  - `stale_devices` → devices with `days_since_seen gte 30`;
  - `os_update_status` → os_updates `state in [available]`;
  - `patch_failures` → patch_errors;
  - `software_inventory` → software;
  - `network_subnets` → subnets;
  - `patch_policy_coverage` → patch_status grouped by policy with a donut chart.

  The keys must exist in the fixed registry. Use the registry's real keys and drop any that do not exist (ledger a ruling).

- [ ] **Step 1: failing tests**
  - `test_shared_definition_visible_to_other_exporter`.
  - `test_private_definition_hidden`.
  - `test_only_owner_edits_or_deletes`.
  - `test_share_audited`.
  - `test_data_action_viewer_can_read_shared_custom`: a viewer gets 200 for shared, 404 for private, and 404 for a fixed type.
  - `test_data_overrides_filters`.
  - `test_data_scoped` (B → 404).
  - `test_builder_presets_are_valid_specs`: each preset passes `clean_spec` and its key is a registry type.
- [ ] **Step 2:** Run, and expect FAIL.
- [ ] **Step 3:** Implement and migrate. Rollback goes in ADMIN_GUIDE.
- [ ] **Step 4:** Run, and expect PASS. Also run the reports suites and `test_idor_sweep.py`. A new route that the sweep flags is classified the way existing read routes are. Never add it to `VIEWER_PERSONAL_WRITE_ROUTES`.
- [ ] **Step 5:** openapi, docs (ADMIN_GUIDE migration), ruff. Commit `feat(reports): shared saved reports, widget data and builder templates (RPB-03)`.

### Task 4 (RPB-04): Reports area: builder with filters, grouping and chart; saved; schedules; downloads

**Files:**
- `frontend/src/features/reports/ReportsPage.tsx`:
  - tabs `builder` (template gallery: builder presets first, then fixed reports; then the builder), `saved`, `schedules`, `downloads` (run history plus delivered to me);
  - old ids map `new|custom → builder`, `history|inbox → downloads`, `scheduled → schedules`.
- `CustomReportBuilder.tsx`:
  - `DeviceFilters` (from `inventory/DeviceFilters.tsx`), only for device-based sources;
  - time range select (7, 30 or 90 days, or all), only when there is a `time_field`;
  - Group by select;
  - Chart select;
  - **Save report** (name plus "Share with the team" checkbox, `POST report-definitions/` with `report_type:"custom"`, format csv).
- New `frontend/src/features/reports/ReportChart.tsx`: `ReportChart({groups, chart, label})`:
  - SVG bar (horizontal), line (one axis) and donut;
  - a legend for the donut;
  - `<title>` on each mark;
  - a "Show as table" toggle rendering a `DataTable` of value/count.
- `nav.tsx`: Reports children are Report builder `/reports`, Saved reports `/reports?tab=saved`, Schedules `/reports?tab=schedules` and Downloads `/reports?tab=downloads`.
- Types.
- Test: `src/features/reportsArea.test.tsx`.

- [ ] **Step 1: failing tests**
  - Old tab URLs land on the new tabs.
  - The builder sends `device_filters`, `group_by` and `chart` in the preview body.
  - The chart renders an accessible figure with a "Show as table" toggle that shows the counts.
  - Device filters are hidden for a non-device source.
  - Save sends `shared`.
  - The Saved tab lists "Shared" and "Mine" badges.
  - A preset opens the builder prefilled.
- [ ] **Step 2:** Run (PowerShell vitest), and expect FAIL.
- [ ] **Step 3:** Implement. Update the existing report tests that used the old tab names in the same commit, and say so in the ledger.
- [ ] **Step 4:** Run PASS; tsc; eslint; run the related report test files.
- [ ] **Step 5:** USER_GUIDE "Reports" rewritten, CHANGELOG, TASKS. Commit `feat(ux): reports area with builder charts and saved reports (RPB-04)`.

### Task 5 (DSH-01): Custom dashboards backend and dashboards permission

**Files:**
- Create: `backend/apps/dashboards/` with `apps.py`, `models.py`, `widgets.py` (validation), `views.py`, `urls.py` and migrations. Register it in settings and the API urls.
- Modify:
  - `apps/accounts/roles.py`: new caps `CUSTOMER_DASHBOARDS_MANAGE = "customer.dashboards.manage"` and `CUSTOMER_DASHBOARDS_PIN = "customer.dashboards.pin"`. Engineer gets manage; customer admin and super admin get both.
  - `apps/accounts/features.py`: feature `("dashboards", "Dashboards")`, first in `FEATURES`; ACT → manage, APPROVE → pin; `_TECH["dashboards"] = ACT`.
  - Frontend `CAP` constants.
- Test: `tests/test_dashboards.py`. Update any test that asserts the exact feature list or role capability sets, and ledger it.

**Interfaces:**
- **`Dashboard` model:** `id` UUID; `customer` FK PROTECT; `owner` FK PROTECT; `name` (≤ 120); `visibility` (`private|shared`); `pinned` bool; `widgets` JSON list; `filters` JSON; `created_at`/`updated_at`.
- **`widgets.clean(customer, owner, visibility, widgets) -> list[dict]`.** Allows at most 24 widgets. Each widget is `{id: str ≤ 40, type, size: s|m|l, title ≤ 80, config}`.
  - `kpi`: `config.metric` is one of `devices|patch_compliance|failed_patches|onboarded_30d` (the Operations summary KPIs).
  - `alerts`: config `{category: all|patching|health|placement}`.
  - `update_status`, `top_errors`, `sites`: config `{}` (the Operations widgets).
  - `report`: `config.definition` must be a `ReportDefinition` of the **same customer** with `report_type="custom"` that is owned by `owner` or shared. For a shared dashboard it must be `shared=True`. Anything else is a 400 naming the widget.
- **`filters`:** `{device_filters: {site_id?, group_id?, os?}, days: int|null}`. These are validated like RPB-02 and applied to report widgets only. The UI says so.
- **Routes** under `/customers/{id}/dashboards/`:
  - **`list`**, `CUSTOMER_READ`: own, shared and pinned. Each row has `is_mine`, `can_edit`, `pinned`, `visibility` and `owner_name`. Pinned rows come first.
  - **`retrieve`**, `CUSTOMER_READ`: own, shared or pinned; otherwise 404.
  - **`create`**, `CUSTOMER_DASHBOARDS_MANAGE`.
  - **`update`/`partial_update`/`destroy`**, MANAGE and owner only. A non-owner gets 404 for private and 403 for shared. Setting `pinned` is not allowed here.
  - **`POST {id}/pin/` and `{id}/unpin/`**, `CUSTOMER_DASHBOARDS_PIN`. Only a shared dashboard can be pinned (400 otherwise). Making a pinned dashboard private unpins it.
- **Audit:** `dashboard.created|updated|deleted|pinned|unpinned`, with customer, target id and name. Never widget configs.

- [ ] **Step 1: failing tests**
  - `test_create_and_list_visibility`.
  - `test_dashboard_permissions`, covering viewer, engineer, admin, a non-owner and B.
  - `test_widget_validation`: unknown type or metric, more than 24 widgets, bad size.
  - `test_widget_references_scoped_and_shared`: B's definition, another user's private definition, and a private definition on a shared dashboard all give 400.
  - `test_pin_requires_shared_and_cap`.
  - `test_audit_events`.
  - `test_feature_levels_grant_caps`.
  - `test_customer_purge_removes_dashboards`, using the existing purge test helper.
- [ ] **Step 2:** Run, and expect FAIL.
- [ ] **Step 3:** Implement and migrate.
- [ ] **Step 4:** Run, and expect PASS. Also run `test_idor_sweep.py`, the permission and feature tests, and the purge tests.
- [ ] **Step 5:** openapi; docs (ADMIN_GUIDE: new feature, caps, migration rollback); ruff. Commit `feat(dashboards): custom dashboards and dashboards permission (DSH-01)`.

### Task 6 (DSH-02): Dashboards area UI

**Files:**
- `frontend/src/features/dashboard/DashboardsListPage.tsx` (`/dashboards`): sections Pinned, My dashboards and Shared with the team. **New dashboard** appears only with `CAP.dashboardsManage`.
- `CustomDashboardPage.tsx` (`/dashboards/:id`):
  - **View mode:** widgets in a 12-column grid (s=4, m=6, l=12 columns), each a `Widget`.
  - **Edit mode** (only when `can_edit`):
    - name;
    - visibility;
    - add a widget from the catalogue (a dialog listing KPI metrics, Alerts, Update status, Top patch errors, Sites needing attention, and Saved report, picked from shared and own custom definitions);
    - size;
    - move up or down;
    - remove;
    - Save.
  - Pin and Unpin with `CAP.dashboardsPin`.
  - Dashboard filters bar (site, group, time range), labelled "Applies to report widgets".
- `widgets/` renderers reuse the Operations components (`KpiTiles` data, `AlertsWidget`, `UpdateStatusWidget`, top errors, sites) and `ReportChart` or a `DataTable` for `report`, from `report-definitions/{id}/data/`.
- `nav.tsx`: Dashboards children are Operations `/` and Dashboards `/dashboards`. All customers is kept.
- Routes. `lib/types.ts`.
- Test: `src/features/customDashboards.test.tsx`. Add an e2e accessibility page entry for `/dashboards`.

- [ ] **Step 1: failing tests**
  - The list shows the three sections, and New is hidden without the cap.
  - Creating sends the name and widgets.
  - The view renders a KPI widget and a report widget (chart plus table toggle) using the data endpoint with the dashboard filters.
  - Edit is hidden when `can_edit` is false.
  - Pin is shown only with the cap.
  - Move up reorders the `PUT` body.
  - The menu marks Dashboards as current on `/dashboards/:id`.
- [ ] **Step 2:** Run, and expect FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run, and expect PASS; tsc; eslint; run the nav and oldUrls tests.
- [ ] **Step 5:** USER_GUIDE "Dashboards", CHANGELOG, TASKS (stage 7 ticked). Run the full backend suite once in the background, and the full frontend suite. Commit `feat(ux): custom dashboards (DSH-02)` and push.

## Not in this stage

- Free-form drag-resize (ordering and three sizes instead).
- PDF chart rendering: exports contain the grouped table.
- Deleting the fixed report code paths: existing definitions and schedules reference them.
- Status updates and email (stage 8).
