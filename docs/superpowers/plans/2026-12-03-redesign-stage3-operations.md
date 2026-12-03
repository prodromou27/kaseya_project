# Redesign Stage 3: Operations Dashboard and Alerts Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship the default Operations dashboard of spec §8.1: KPI tiles, computed alerts (with acknowledge and snooze per user), update status, top patch errors and sites needing attention. Every number links to the devices behind it.

**Architecture:**
- The backend computes "issues" per customer from data the portal already holds:
  - health rows: `inventory.health.device_rows`;
  - patch failures: `patching.failures`;
  - the placement plan: `inventory.placement.plan`;
  - subnets: `inventory.subnets`;
  - onboarding groups: `GroupSetting.is_onboarding`.
- It remembers when each issue was first seen. It never writes to VSA X.
- One summary endpoint feeds the dashboard. The frontend rebuilds the selected-customer dashboard from the stage 2 `Widget`, `KpiTile`, `StatusIcon` and `CommandBar`.

**Tech Stack:** Django/DRF, PostgreSQL, React 19 + TanStack Query, Tailwind 4. Charts are hand-built SVG: there is no chart dependency, and none is added.

**Spec:** `docs/superpowers/specs/2026-12-03-portal-redesign-design.md` (§8.1 Dashboards, §6 Look, §10 stage 3).

## Global Constraints

- **VSA X:**
  - VSA X stays read-only. Use only data already collected.
  - Never invent vendor fields. There is no documented pending-reboot field, so that alert is **not** built.
- **Customer scoping:**
  - Every issue, acknowledgement, endpoint and audit event is scoped to one customer.
  - An endpoint needs `customer.read` on that customer.
  - Acknowledging or snoozing is per user and audited.
- **Defaults** (spec §12: editable in Settings):
  - patch compliance target 95%;
  - low disk = the customer's health disk *critical* state (thresholds unchanged);
  - not seen = the health *offline/stale/never_seen* states;
  - stuck in onboarding = in an onboarding group for more than 14 days.
- **Dataviz rules (§6):**
  - one axis;
  - a legend for 2+ series;
  - a table view next to each chart;
  - tooltips (`<title>`);
  - status colours always with an icon and a label.
- **API changes:**
  - Every API change regenerates `backend/openapi.yaml` (`--validate --fail-on-warn`).
  - `ruff check apps tests` passes before each commit.
- **Docs:** CHANGELOG, TASKS, USER_GUIDE and ADMIN_GUIDE are updated per slice. Migrations are additive, with rollback noted in ADMIN_GUIDE.
- Fixture tests are never described as live testing.

## Review Focus

1. **A customer with no devices or no current data:**
   - the summary returns zeros and empty lists, never a 500;
   - the dashboard shows "No devices yet".
2. **A customer without a placement rule, without approved subnets or without onboarding groups:**
   - those alerts are simply absent;
   - the issues endpoint must not raise the placement `ValidationError`.
3. **Another customer's issue key:**
   - acknowledging it through a customer the user can read must not touch the other customer (keys are stored with the customer);
   - a user without `customer.read` gets 404/403.
4. **A snooze that expires:**
   - the alert comes back after `until`;
   - an acknowledged alert comes back when its device count grows (the acknowledgement stores the count).
5. **An issue that disappears and comes back:** its *since* date restarts. An old *since* is not reused.

---

### Task 1: Computed issues, first-seen dates, acknowledge and snooze (OPS-01)

**Files:**
- Create: `backend/apps/alerts/issues.py`, `backend/apps/alerts/issue_views.py`, migration `alerts 000N_issue_state_ack` (N = next).
- Modify:
  - `backend/apps/alerts/models.py`: add `IssueState` and `IssueAck`;
  - `backend/apps/alerts/urls.py`: nested routes.
- Test: `backend/tests/test_issues.py`

**Interfaces:**
- Models:
  - `IssueState(customer FK, key CharField(64), since DateTimeField, devices int, updated_at)`, unique `(customer, key)`;
  - `IssueAck(user FK, customer FK, key, state "acknowledged"|"snoozed", until DateTimeField null, devices_at_ack int, created_at)`, unique `(user, customer, key)`.
- `compute(customer, user) -> list[Issue]` where `Issue = TypedDict(key, category "patching"|"health"|"placement", title, devices, since (iso), link, action_label, acknowledged bool, snoozed_until str|None)`. It does the following:
  - upserts `IssueState` for each issue with `devices > 0`;
  - deletes the states whose issue is now absent, so *since* restarts.
- Issue keys and rules (all for the customer's current data):
  - `patch_errors:<os|third_party>`: devices with patch failures in the last 7 days (`failures.summary(customer.id, 7)["devices_by_kind"]`). Category patching. Link `/patch-failures?kind=<kind>`. Action "Review errors".
  - `low_disk`: health rows with `disk == "critical"`. Category health. Link `/device-health?disk=critical`. Action "Open devices".
  - `not_seen`: rows with `connectivity in {offline, stale, never_seen}`. Category health. Link `/device-health?connectivity=offline,stale,never_seen`. Action "Open devices".
  - `no_group`: rows with empty `group_external_id`. Category placement. Link `/assets?group=__none__` (use the existing no-group filter value if one exists; otherwise `/groups`, ruled in the ledger). Action "Open devices".
  - `wrong_group`: `placement.plan(customer, suggestions=False)["to_move"]`. Absent when there is no `PlacementRule`. Category placement. Link `/group-moves?view=placement`. Action "Plan moves".
  - `unexpected_subnet`: `subnets.summary(subnets.collect(customer.id))["devices_outside_expected"]`. Category placement. Link `/groups?view=subnets`. Action "Review subnets".
  - `stuck_onboarding`: current observations whose group has `GroupSetting.is_onboarding` and whose `Asset.created_at` is older than `PortalSettings.onboarding_stuck_days` (Task 2; until then 14). Category placement. Link `/groups`. Action "Open groups".
- An ack hides an issue while either:
  - `state == acknowledged` and `devices <= devices_at_ack`; or
  - `state == snoozed` and `until > now`.
  
  Hidden issues are returned with `acknowledged: true` (or with `snoozed_until`). The client filters them.
- Routes (under `customers/{customer_pk}/`):
  - `GET issues/`: requires `customer.read`; returns `{"issues": [...], "computed_at"}`.
  - `POST issues/acknowledge/` with body `{key}`.
  - `POST issues/snooze/` with body `{key, days: 1..30}`.
  - `POST issues/restore/` with body `{key}`: deletes the ack.
  - Each POST is audited (`issue.acknowledged`, `issue.snoozed`, `issue.restored`, with customer and key). An unknown key returns 400.

- [ ] **Step 1: Failing tests:**
  - `test_issues_from_health_rows`: low_disk and not_seen counts, links;
  - `test_patch_error_issue_from_notifications`;
  - `test_placement_issue_absent_without_rule`;
  - `test_since_kept_while_present_and_restarts_after_gone`;
  - `test_acknowledge_hides_until_count_grows`;
  - `test_snooze_expires`;
  - `test_ack_is_per_user_and_customer_scoped`: the other customer's key is untouched, and a user without access gets 404;
  - `test_issue_actions_are_audited`;
  - `test_no_devices_returns_empty`.
- [ ] **Step 2: Run** `pytest tests/test_issues.py`. Expected: FAIL (module missing).
- [ ] **Step 3: Implement** the models, migration, `issues.py`, views and routes. Reuse the existing customer permission helper used by `patching/failure_views.py`.
- [ ] **Step 4: Run** the tests, then ruff, then regenerate openapi. Expected: PASS, no warnings.
- [ ] **Step 5:** Docs:
  - CHANGELOG OPS-01;
  - ADMIN_GUIDE: the migration and its rollback (`migrate alerts <previous>`);
  - TASKS.
  
  Commit `feat(alerts): computed issues with acknowledge and snooze (OPS-01)` and push.

### Task 2: Operations summary and dashboard settings (OPS-02)

**Files:**
- Create: `backend/apps/alerts/operations.py` and `backend/apps/alerts/operations_views.py`.
- Modify:
  - `backend/apps/core/models.py`: add `PortalSettings`, a singleton (pk=1) with `patch_target_pct` (default 95, 50..100) and `onboarding_stuck_days` (default 14, 1..365); plus a migration;
  - `apps/core/smtp_views.py`, or a new `settings_views.py`: `GET/PATCH /api/v1/system/portal-settings/` (super admin, audited);
  - `config/api_urls.py`.
- Test: `backend/tests/test_operations_summary.py`

**Interfaces:**
- `GET /customers/{id}/operations-summary/` (`customer.read`) returns:
  ```
  {
    kpis: { devices, online, offline, patch_compliance_pct|null, patch_target_pct, failed_patch_devices, new_devices_30d },
    update_status: {
      os: { compliant, missing_critical, missing_other, not_reporting },
      third_party: { current, outdated, unknown }
    },
    compliance_trend: [ { day, pct|null } ]   # up to 30 points from the trends source
    top_errors: [ { kind, message, count } ]  # failures.summary(…, 7)["top_messages"][:5]
    sites: [ { site_external_id, site_name, devices, low_disk, not_seen, no_group, issues } ]
              # only sites with issues > 0, sorted by issues desc, max 10
  }
  ```
- Definitions:
  - patch compliance = devices reporting updates with zero available ÷ devices reporting, from `patching.queries.summary`. It is null when nobody reports.
  - Trend points use the same formula on `TrendPoint.os_updates`: `(reporting - with_available) / reporting`.
  - online = connectivity `online`; offline = offline + stale + never_seen.
  - `new_devices_30d` = active assets with `created_at` in the last 30 days.
  - `missing_critical` = `devices_by_severity.Critical`; `missing_other` = devices with available updates minus critical.
  - third_party uses the software summary totals that `KpiTiles` already reads: current, outdated, unknown/not comparable.
- `issues.compute` reads `PortalSettings.onboarding_stuck_days`.

- [ ] **Step 1: Failing tests:**
  - `test_summary_kpis`;
  - `test_compliance_null_when_no_reporting`;
  - `test_sites_needing_attention_sorted_and_scoped`;
  - `test_summary_requires_customer_read`;
  - `test_portal_settings_super_admin_only_and_validated`;
  - `test_empty_customer_summary`.
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the tests, ruff and openapi. Expected: PASS.
- [ ] **Step 5:** Docs (CHANGELOG, ADMIN_GUIDE migration and the settings, TASKS). Commit `feat(dashboard): operations summary and portal settings (OPS-02)` and push.

### Task 3: Operations dashboard (OPS-03)

**Files:**
- Create:
  - `frontend/src/features/dashboard/OperationsDashboard.tsx`: the selected-customer view;
  - `frontend/src/features/dashboard/AlertsWidget.tsx`;
  - `frontend/src/features/dashboard/UpdateStatusWidget.tsx`: a donut (SVG, with a legend and a table) plus the compliance trend line (SVG, one axis, a dashed target line, `<title>` tooltips, and the table view behind "Show as table");
  - `frontend/src/features/dashboard/SitesWidget.tsx`;
  - `frontend/src/features/dashboard/TopErrorsWidget.tsx`.
- Modify:
  - `DashboardPage.tsx`: with a customer selected it renders `OperationsDashboard`, then the existing `Trends` and `RecentReports`; `KpiTiles` and `AttentionPanels` are no longer used here;
  - `lib/types.ts`;
  - Settings → Portal: a "Dashboard & alerts" tab with the two settings (super admin).
- Test: `frontend/src/features/operationsDashboard.test.tsx`, and update `dashboard.test.tsx`.

**Interfaces:**
- KPI tiles (`KpiTile`):
  - Devices: value `devices`, hint "{online} online · {offline} offline", to `/assets`;
  - Patch compliance: `{pct}%`, hint "target {target}%", status ok when ≥ target, else warn, to `/windows-updates?state=available`;
  - Failed patches: devices, hint "last 7 days", to `/patch-failures`;
  - New in 30 days, to `/assets`.
- Alerts widget:
  - tabs All / Patching / Health / Placement (`role="tablist"`);
  - each row shows: StatusIcon, title, "{n} devices", "since {date}", an action link, and a ⋯ menu with Acknowledge and "Snooze 7 days";
  - acknowledged or snoozed issues are hidden behind a "Show {n} hidden" toggle, with a Restore option;
  - a mutation success invalidates `["issues", customerId]`.
- Sites widget: a table of site, devices and issues; each site links to `/assets?site={site_external_id}`.
- Top errors widget: message, kind, count; "View details" goes to `/patch-failures`.

- [ ] **Step 1: Failing tests:**
  - `kpi tiles link to their devices`;
  - `patch compliance below target shows a warning icon`;
  - `alerts tabs filter by category`;
  - `acknowledge posts and hides the alert`;
  - `snooze posts 7 days`;
  - `charts have a table view`;
  - `no devices shows the empty state`;
  - `sites link to their devices`.
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement.** Keep accessible names that `dashboard.test.tsx` and e2e rely on where the content remains. Where content is removed (the old figure tiles), update those tests in the same commit and say so in the ledger.
- [ ] **Step 4: Run** the full `npx vitest run`, tsc and eslint. Expected: PASS.
- [ ] **Step 5:** Docs (USER_GUIDE "2. Dashboard" rewritten; CHANGELOG; TASKS, with stage 3 ticked). Run the full backend suite once. Commit `feat(ux): operations dashboard with alerts and update status (OPS-03)` and push.

---

**Not in this stage:**
- Custom dashboards and the widget catalogue (stage 7).
- Errors grouped by cause with the cause library (stage 4; Top patch errors here groups by message pattern).
- Pending reboot (no documented field).
- The all-customers alert view across customers (the existing All customers table stays).
- Status-update emails (stage 8).
