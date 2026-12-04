# Redesign stage 6: Devices, Sites & groups, Networks, Placement, Rings, Group moves — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Restyle and consolidate the device, site/group, network and operations pages into the spec §5 areas, add the missing data (device issues, hierarchy health, placement evidence), and retire the old menu entries.

**Architecture:** Same pattern as stage 4: each area gets an area nav (tabs as links, like `PatchingNav`) at the top of every page that belongs to it; existing pages keep their URLs where they already fit, new URLs redirect from the old ones. Backend gains three read-only additions (device issue filters + counts, hierarchy health counts, placement evidence per device); every new query goes through `get_customer_or_404`/current observations, so customer scoping is unchanged.

**Tech Stack:** Django/DRF, Postgres, React/TS/Vite/Tailwind 4, TanStack Query/Table, Vitest, pytest.

**Spec:** `docs/superpowers/specs/2026-12-03-portal-redesign-design.md` §5, §8.3–8.5, §10 stage 6.

## Global Constraints

- Read-only: no new vendor calls, no new vendor endpoints or fields; an "Open in VSA X" link only if the console URL is documented — otherwise it is shown as not available (never invented).
- Every customer-owned query scoped through the existing helpers; counts link to the devices behind them (the same filter the device list accepts).
- Status uses icon + label, never colour alone; every control labelled; old URLs keep working (redirect or same page).
- Every API change regenerates `backend/openapi.yaml`; `ruff check apps tests` before commit; CHANGELOG, TASKS, USER_GUIDE, ADMIN_GUIDE per slice. Fixture tests are never called live.

## Review Focus

1. A hierarchy health count equals the number of devices the linked device-list filter returns (same definition, same customer, same stale days) — SIT-01 `test_counts_match_device_filters`.
2. Issue filters and counts never include another customer's devices — DEV-01 `test_issue_counts_scoped`.
3. Placement evidence for one device never cites another customer's groups or subnets — PLC-01 `test_evidence_scoped`.
4. Every old URL in the menu before this stage still lands on a working page — RET-01 `oldUrls.test.tsx`.
5. A device with no disks / no update data / no policy shows "Not reported", not zero or healthy — DEV-01/03 tests.

---

### Task 1 (DEV-01): Device issue filters and counts

**Files:** `apps/inventory/filters.py` (`AssetFilters.issue`), `apps/inventory/views.py` (`issues` action on the asset viewset), test `tests/test_device_issues.py`.

**Interfaces:**
- `issue` filter: `low_disk` (system disk free % below the approved threshold, `health.effective_thresholds`), `offline` (same as `offline=true` with `offline_days`), `no_agent` (`is_agent_installed` false), `no_group` (no `group_external_id` or group not in the current hierarchy), `missing_data` (software not collected or no update data). Unknown → 400.
- `GET /customers/{id}/assets/issues/?offline_days=` → `{issues: [{key, label, count}], pending_reboot: null, note}`; `pending_reboot` is null because no reboot flag is collected.

- [ ] Failing tests: each issue returns exactly the expected fixture devices; counts equal list counts; `test_issue_counts_scoped` (B's devices never counted); a device with no disk data is not `low_disk`; bad value 400.
- [ ] Implement → PASS; openapi; ruff. Commit `feat(devices): issue filters and counts (DEV-01)`.

### Task 2 (DEV-02): Devices area and Issues page

**Files:** `src/features/inventory/DevicesNav.tsx` (pages: All devices `/assets`, Issues `/devices/issues`, Health `/device-health`, Servers `/servers`, Changes `/changes`, Cleanup `/cleanup`, Notifications `/notifications`, Scopes `/device-scopes`), `DeviceIssuesPage.tsx`, `AssetsPage.tsx` (issue chip + `issue` filter), App route. Test `src/features/devicesArea.test.tsx`.

- [ ] Failing tests: Issues page shows one tile per issue with count, icon + label, linking to `/assets?issue=<key>`; pending reboot tile says "Not collected"; device list sends `issue`, shows a removable "Issue: Low disk" chip; area nav present on every device page with `aria-current`.
- [ ] Implement → PASS; tsc; eslint. Commit `feat(ux): devices area and issues (DEV-02)`.

### Task 3 (DEV-03): Device page summary, patching and changes

**Files:** `AssetDetailPage.tsx` (new first tab **Summary**: status, site/group links, ring (portal ring field), patch policy, disks, network, last seen; **Patching** tab: OS updates + this device's patch errors from `/patch-failures/?asset=`; **Changes** tab: `/changes/?asset=` if the API supports it, else link to Changes filtered), types. Test `src/features/devicePage.test.tsx`.

- [ ] Failing tests: Summary shows each item or "Not reported"; ring from `PortalSettings.ring_field_name` custom field value; Patching tab lists errors; "Open in VSA X" shown as not available with reason.
- [ ] Implement → PASS. Commit `feat(ux): device page summary (DEV-03)`.

### Task 4 (SIT-01): Hierarchy health counts

**Files:** `apps/inventory/hierarchy.py` (`NodeCounts` gains `low_disk`, `patch_failed` (failures in the last 7 days), `patch_compliant`, `patch_known`, `wrong_placement` (null when no placement rule is saved)), test `tests/test_hierarchy_health.py`.

- [ ] Failing tests: per group/site/org sums; `test_counts_match_device_filters` (low_disk ↔ `issue=low_disk&group_id`, offline ↔ `offline=true`, failed ↔ `patch_failure=any`); wrong placement from the placement plan; scoped.
- [ ] Implement → PASS; openapi; ruff. Commit `feat(groups): hierarchy health counts (SIT-01)`.

### Task 5 (SIT-02): Sites & groups area

**Files:** `GroupsPage.tsx` (hierarchy first, with health columns linking to `/assets?…`; Group list second; Subnets tab removed → Networks), `HierarchyTable.tsx`, `GroupNetworkPage.tsx` (group detail: devices link, patch status, ring breakdown, onboarding flag, subnets), `SitesNav.tsx`. Test `src/features/sitesArea.test.tsx`.

- [ ] Failing tests: hierarchy default view with compliance %, failed, low disk, offline, wrong placement (each a link with the right query); group detail shows patch status and onboarding flag; `/groups?view=subnets` redirects to `/networks`.
- [ ] Implement → PASS. Commit `feat(ux): sites and groups area (SIT-02)`.

### Task 6 (NET-01): Networks area

**Files:** `src/features/networks/NetworksPage.tsx` (`/networks`: tabs Subnets per site & group (`SubnetInventory`), Unexpected subnets (review-relevant statuses only), Expected subnets review (`ExpectedSubnets`)), route, test `src/features/networksArea.test.tsx`.

- [ ] Failing tests: three tabs, unexpected filter sent, review actions gated by `customer.networks.manage`.
- [ ] Implement → PASS. Commit `feat(ux): networks area (NET-01)`.

### Task 7 (PLC-01): Placement evidence

**Files:** backend `apps/inventory/placement_compare.py` + `placement_views.py` action `compare` (`GET /customers/{id}/placement/compare/?<device filters>&page=`): per device current group, custom-field suggestion (placement plan), subnet hint (group suggestions), name hint (name prefix match), suggested group + ring with reason, or "No suggestion"; frontend `src/features/groups/PlacementPage.tsx` (`/placement`, under Group moves) with "Propose move" (existing move step) and "Assign ring" (link to Rings). Tests `tests/test_placement_compare.py`, `src/features/placement.test.tsx`.

- [ ] Failing tests: evidence ordering (subnet > custom field > name, as `group_suggestions.NOTE`); `test_evidence_scoped`; conflicting evidence shown, never auto-picked; page renders reasons.
- [ ] Implement → PASS; openapi. Commit `feat(placement): placement evidence view (PLC-01)`.

### Task 8 (OPS-01): Group moves and Rings areas

**Files:** `GroupMovesNav.tsx` (By list, By name, By custom fields, Onboarding destinations, Placement, History & jobs, Onboarding check) used by `GroupMovesPage` (tabs become `?tab=` links), `PlacementPage`, `OnboardingPage`; `src/features/customfields/RingsPage.tsx` (`/rings`: ring tools — Rings by name, Device assignments, Import list, History) reusing CustomFieldsPage panels; `/custom-fields` stays for the general tool under Settings. Test `src/features/operationsAreas.test.tsx`.

- [ ] Failing tests: navs, deep links to each tab, Rings page panels.
- [ ] Implement → PASS. Commit `feat(ux): group moves and rings areas (OPS-01)`.

### Task 9 (RET-01): Menu consolidation and old URLs

**Files:** `nav.tsx` (Devices/Sites & groups/Networks/Group moves/Rings items point to the areas; children reduced to the area pages), `App.tsx` redirects, e2e accessibility list, docs (USER_GUIDE, ADMIN_GUIDE, CHANGELOG, TASKS). Test `src/app/oldUrls.test.tsx`.

- [ ] Failing test: every menu URL from before stage 6 renders a page (not "Not found") and highlights the right area.
- [ ] Implement → PASS; full vitest; tsc; eslint. Commit `feat(ux): stage 6 menu and retired pages (RET-01)`.
