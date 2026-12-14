# Implementation task backlog (agent-ready)

**Status (2026-11-13):** P0-01 and P0-03 to P0-08 are done (`d799241`). P1-01 to P1-09 (`23550d1`) and P2-01 to P2-06 (`c483a8f`) are done and fixture-tested; there has been **no live VSA X validation**. P0-02 has not been booted, and the gates P0-09, P1-10 and P2-07 are open. Evidence: [PHASE_ACCEPTANCE_P0.md](PHASE_ACCEPTANCE_P0.md), [PHASE_ACCEPTANCE_P1.md](PHASE_ACCEPTANCE_P1.md), [PHASE_ACCEPTANCE_P2.md](PHASE_ACCEPTANCE_P2.md). Update only after tested code is merged/reviewed.

**Convention:** `P<phase>-<task>` task ID; C=critical, H=high, M=medium. Finish dependencies and acceptance conditions before marking checked.

> **VSA Phase 1 (2026-11-13):** Current release tracking moved to `PHASE1_TASKS.md` and `VSA_PHASE1_CROSSWALK.md`. This register is kept unchanged as history. P3 (IT Glue) and P4 (Autotask) are deferred.

## P0 — Application foundation

- [x] **P0-01 [C] Repository & quality setup:** Create Django/React monorepo, lock files, Ruff/ESLint/TypeScript strict, pytest/Vitest/Playwright, CI. **AC:** clean clone runs basic checks. — *Done `d799241`: clean clone ran lint, typecheck, 146 backend and 23 frontend tests, and the build. CI workflows written, not yet run (no remote).*
- [ ] **P0-02 [C] Docker developer stack:** PostgreSQL, Redis, backend, frontend, proxy, worker; persistent volumes, health checks. **AC:** demo stack boots; no externally exposed DB/Redis. — *Implemented (Dockerfiles, compose.dev/prod, nginx), **not booted**: no Docker in the dev environment.*
- [x] **P0-03 [C] Core database and migrations:** User, Customer, Membership, Role, IntegrationInstance, CustomerSourceMapping, AuditEvent. **AC:** migrate/up/down on PostgreSQL. — *Done `d799241`: migrations up/down tested on PostgreSQL 16.2.*
- [x] **P0-04 [C] Identity and sessions:** secure bootstrap admin + OIDC integration contract/mocks, server-side sessions. **AC:** admin login; anonymous denied; secure cookies/CSRF tests. — *Done `d799241`: OIDC tested against a mock IdP only; real Entra UAT is P5-01.*
- [x] **P0-05 [C] Tenant authorization:** Scope all DRF endpoints and services, deny default customer. **AC:** IDOR tests for list/detail/search/export/job. — *Done `d799241`: IDOR tests for list/search/detail/nested/report/artifact/job/revocation, plus a mutation check.*
- [x] **P0-06 [H] Customer admin UI:** customer CRUD, grant/revoke permissions, mappings review (internal write only). **AC:** role matrix and audit verified. — *Done `d799241`.*
- [x] **P0-07 [H] Audit and errors:** structured audit/logging, redaction, API error standard, request IDs. **AC:** events and sensitive-data redaction tests. — *Done `d799241`: includes a PostgreSQL append-only trigger.*
- [x] **P0-08 [H] UI foundation:** navigation, customer selector, account status, empty/error/loading states, accessible table shell. **AC:** React tests/build. — *Done `d799241`.*
- [ ] **P0-09 [C] Foundation gate:** PostgreSQL backend tests, frontend checks, security negatives, Demo seeding, proof of boot. **AC:** signed phase record. — *Open: needs a Docker boot, a green CI run and owner sign-off. Non-container boot and 5 Playwright E2E tests passed.*

## P1 — VSA X inventory and software versions

- [x] **P1-01 [C] Documented VSA adapter:** Basic token auth; `GET /api/v3/assets`; `$top/$skip` and response normalization. **AC:** doc/fixture contract tests. — *Done `23550d1`: verified against the api.vsax.net docs; 50 contract tests; fixture-only, not live-tested.*
- [x] **P1-02 [C] Safe sync engine:** rate budget, 429, Retry-After, checkpoint, idempotency, stage/promote. **AC:** interrupted sync retains last good dataset. — *Done `23550d1`: checkpointed, atomic publication; interrupted/replay/changing-source tests.*
- [x] **P1-03 [C] Organization mapping & quarantine:** source IDs to approved customers. **AC:** unmapped assets never leak into other customer. — *Done `23550d1`: per-org filtered collection, quarantine, DB customer-consistency triggers.*
- [x] **P1-04 [H] Assets UI:** device list/detail, site/group/OS/last seen, search/filter/pagination, freshness. **AC:** UI/API tests. — *Done `23550d1`.*
- [x] **P1-05 [C] Installed software:** normalize `Name/Publisher/Version`; preserve provenance and histories. **AC:** fixtures and counts reconcile. — *Done `23550d1`: counts reconcile across generation, API and CSV.*
- [x] **P1-06 [C] Software catalog:** product/alias/channels/architecture/reference revisions, import preview/review. **AC:** approved revision stored immutably. — *Done `23550d1`: separate-reviewer approval; revisions immutable (ORM and DB trigger).*
- [x] **P1-07 [C] Comparator:** current/outdated/newer/unknown/unsupported/excluded + reason codes. **AC:** edge-case comparison tests. — *Done `23550d1`: 32 edge-case tests.*
- [x] **P1-08 [H] Compliance UI:** product distribution, customer/site filters, drilldown and catalog evidence. **AC:** metric reconciliation. — *Done `23550d1`: metric reconciliation test.*
- [x] **P1-09 [C] Scoped CSV:** report provenance and spreadsheet formula injection defense. **AC:** negative security tests. — *Done `23550d1`: RPT-01/RPT-03 with pinned snapshot and provenance; injection tests.*
- [ ] **P1-10 [C] MVP gate:** demo data, fixture completeness, read-only vendor allowlist, optional approved live pilot. **AC:** phase record. — *Open: demo data, fixture completeness and read-only allowlist are done; needs the P0 gate, sign-off and an optional approved live pilot.*

## P2 — Windows updates, reports, history

- [x] **P2-01 [H] OS update collection:** VSA `Updates`, `AvailableUpdates`, `InstalledUpdates`, missing-data states. **AC:** correct OS classification and provenance. — *Done `c483a8f`: Updates/AvailableUpdates from the list endpoint; InstalledUpdates per device (budgeted, rotated, labelled carry-forward); fixture-only.*
- [x] **P2-02 [H] Patch views:** KB, severity where present, devices, scan freshness and unknown counts. **AC:** no false zeros. — *Done `c483a8f`: explicit not-collected/non-Windows states; no false zeros (tests + E2E).*
- [x] **P2-03 [C] Report schema/permissions:** templates, saved views, report runs, customer scope. **AC:** cross-tenant filters denied. — *Done `c483a8f`: templates, saved views, definitions; cross-tenant filters rejected.*
- [x] **P2-04 [H] XLSX/PDF:** professional layouts, data basis, streaming/private artifact storage. **AC:** valid files and matching row counts. — *Done `c483a8f`: string-typed XLSX, escaped PDF, identical row sets; private storage.*
- [x] **P2-05 [H] Scheduling:** Celery Beat, idempotent jobs, timezone and recipient controls. **AC:** duplicate suppression and revoke access tests. — *Done `c483a8f`: Beat dispatcher, DB-unique slots, re-authorisation, in-portal delivery only.*
- [x] **P2-06 [H] Historical snapshots:** pinned generations, catalog revision identity, trend charts. **AC:** old reports reproducible. — *Done `c483a8f`: pinned regeneration reproduces rows; trend endpoint and chart.*
- [ ] **P2-07 [C] Reporting gate:** all RPT-01–06 cases, negative export and retention tests. **AC:** phase record. — *Open: needs the P0/P1 gates, a live pilot and reporting-owner review (DEC-08/09).*

## P3 — IT Glue connector

- [ ] **P3-01 [H] Auth/region connector:** x-api-key JSON:API, US/EU/AU base URLs, paging and 429. **AC:** fixtures and auth failure tests.
- [ ] **P3-02 [C] Safe datasets:** organizations/configurations allowlist; passwords/secret endpoints prohibited. **AC:** forbidden routes fail closed.
- [ ] **P3-03 [H] Device/config matching:** reviewed serial/hostname/source identifiers and confidence. **AC:** ambiguous matches remain unlinked.
- [ ] **P3-04 [H] Reconciliation UI/report:** mismatched/missing devices, approved source links, exports. **AC:** tenant and quality tests.
- [ ] **P3-05 [C] IT Glue gate:** approved source count and restricted-data tests. **AC:** phase record.

## P4 — Autotask PSA connector

- [ ] **P4-01 [H] Restricted API user/zone:** headers, zoneInformation discovery, required permissions. **AC:** fixture and approved zone tests.
- [ ] **P4-02 [H] Company/ticket paging:** source company mapping, query caps/ID traversal, idempotent sync. **AC:** >500 records tested.
- [ ] **P4-03 [C] Sensitive-field minimization:** no costs/sensitive UDFs by default, redaction. **AC:** blocked fields tests.
- [ ] **P4-04 [H] Ticket UI/analytics:** status/priority/date, source links, verified device associations. **AC:** tenant leak negatives.
- [ ] **P4-05 [C] Autotask gate:** source counts and permission evidence. **AC:** phase record.

## P5 — Production-readiness and release

- [x] **P5-01 [C] Entra SSO/MFA:** ~~production identity policy~~ — *Not required (product owner, 2026-11-15, DEC-03). Local accounts with password policy, throttling, session timeout and audit are the production sign-in.*
- [ ] **P5-02 [C] Secrets and connector egress:** vault/rotation, SSRF/TLS allowlist. **AC:** verified egress and redaction tests.
- [ ] **P5-03 [C] Encrypted off-host backup:** scheduled backups, keys and report artifacts. **AC:** recoverability and retention evidence.
- [ ] **P5-04 [C] Isolated restore test:** verify full functionality, roles, audit and pinned snapshots. **AC:** successful signed restore record.
- [ ] **P5-05 [H] Logs/monitoring:** sync failures, queue lag, source 429, stale data, mass export, audit forwarding. **AC:** alert simulation. — *PARTIAL (2026-11-15): in-portal System status (Settings → System status, `GET /api/v1/system/status/`, super admin) reports worker/broker, queue lag and stuck runs, 24 h sync failures by cause incl. 429, stale sources, export volume per user and failed sign-ins; dashboard banner on errors. Tested by simulated conditions. **Pending:** external alert delivery and audit-log forwarding (needs the operator's monitoring target).*
- [ ] **P5-06 [H] Performance/load:** representative 100k assets, millions of observations, large exports, rate budget. **AC:** measured/approved SLOs. — *PARTIAL (2026-11-16): `benchmark_inventory --related` measures 100k devices with 2.3 M related observation rows (software, OS updates, patch status/policy, servers) and large report exports; servers list 49.6→1.9 s, patch-policy summary 39.5→4.0 s, scorecard 141→10.5 s, servers all-devices 74→6 s, 100k-row CSV/XLSX exports 12/36 s. Proposed SLOs in `CODEX_PERFORMANCE.md`. **Pending:** owner approval of SLOs, concurrency and target-host measurement, live sync throughput.*
- [ ] **P5-07 [C] Security review:** OWASP/tenant leaks, dependency scan, secret scan, data-processing approval. **AC:** no unresolved critical findings. — *PARTIAL (2026-11-16): focused local review of all features since the first review, recorded in `CODEX_SECURITY_REVIEW.md`: 2 findings fixed (credential references could name server secrets - low; semgrep blocker), no critical/high; pip-audit, bandit, npm audit, semgrep clean; history pattern scan clean. Gitleaks now runs in CI (`security.yml`, `secrets` job). **Pending:** independent sandboxed audit (CX-11) and data-processing approval.*
- [ ] **P5-08 [C] Pilot customer:** VSA UI comparisons, report accuracy, IT Glue/PSA safe validation. **AC:** approved evidence.
- [ ] **P5-09 [C] Production gate:** administrator handbook, rollback, monitoring, backup restore and owner sign-off. **AC:** production go/no-go signed.

## Evidence register template

For each checked task add a short entry under a future `docs/PHASE_ACCEPTANCE_<phase>.md` with task ID, commit hash, exact commands, tests result, source-fixture/live status and reviewer.

## Codex remediation delivery - 2026-11-14

The historical P0-P5 checkboxes above remain acceptance history. Current VSA-only remediation work is tracked in CODEX_REMEDIATION_BACKLOG.md; evidence and files are in CODEX_VERIFICATION.md and CODEX_CHANGED_FILES.txt.

- [x] **CX-00** Independent implementation/UI baseline and prioritized audit.
- [x] **CX-01** Shared inventory/list/export filters, selected-device scope, URL state and column chooser.
- [x] **CX-02** Workflow navigation, scope/search, responsive shared controls and recovery boundary.
- [x] **CX-03** Current customer dashboard aggregates, exact drilldowns, source health and visible failures.
- [x] **CX-04** Persistent software/Windows filters, pagination, device links and honest export population.
- [x] **CX-05** Reconciliation progress and preview validation feedback; existing end-to-end comparison/workbook verified.
- [x] **CX-06** Grouped device investigation, persistent tabs/return filters, responsive layout and provenance.
- [x] **CX-07** Source-qualified hierarchy/group identity, ambiguous-ID refusal and pinned R10 network exports.
- [x] **CX-08** Bounded 100k normalized-inventory query benchmark and health-summary optimization; broader production load stays gated.
- [x] **CX-09** Internal immutable group-change proposals and independent review; vendor execution absent.
- [ ] **CX-10** Approved target environment, Docker/AlmaLinux health, real SSO/MFA, secrets/restore and representative live pilot.
- [ ] **CX-11** Independent security audit in the required isolated environment; local scans passed.

Final local evidence: **585 PostgreSQL tests**, **74 frontend tests**, **36-test full browser pass** including the network-export browser test, **34 desktop/mobile screens** with no overflow/JavaScript errors, clean lint/type/schema/build checks. No production deployment or new live vendor validation. First unchecked historical task remains **P0-02 / VSA0-02**, requiring Docker. Remaining UI refinements are explicitly recorded in the remediation backlog.


## Onboarding agent groups - CIDR-01

- [x] **CIDR-01** Treat onboarding groups as legitimate temporary installation destinations; allow administrators to mark group purpose and propose source-qualified group subnets; show evidence-based destination suggestions without executing a move.

Plan/dependencies: reuse current approved mapping/snapshot queries, ExpectedSubnet review lifecycle, group network screen and existing device Operations proposal UI. Add persistent source-qualified purpose settings and nullable source identity for legacy subnet rules; qualify new rules; test role/customer/source isolation, ambiguous overlaps and absent evidence; regenerate schema and run affected backend/frontend/browser checks. P0-02/VSA0-02 remains externally blocked by Docker. No new vendor endpoints or credentials are required.

Result: implemented and fixture-verified. Full PostgreSQL suite 589 passed; full frontend suite 78 passed; dedicated administrator-to-independent-reviewer browser workflow passed. Vendor writes remain absent. See ONBOARDING_GROUPS.md for controls, exact checks and evidence.


## LIST-01 - simplify device lists and group navigation

- [x] **LIST-01** User-prioritized device/group usability and persistent named list layouts.

Plan: extend existing customer/owner-scoped SavedView with validated presentation (columns, density, page size); retain filter-only compatibility. Simplify device toolbar, debounce server search, expose active removable filters, source-qualified site/group options and sortable table headers. Improve shared table paging/empty/update feedback and controlled layouts. Add searchable group list with scoped device links and onboarding purpose, retaining hierarchy. Dependencies: existing scoped inventory/facets/hierarchy, SavedView API/RBAC, bounded pagination and read-only fixtures. Validate backend ownership/IDOR/layout input and UI keyboard/layout/search/paging/navigation with desktop/mobile browser evidence. First unchecked historical gate remains P0-02/VSA0-02 (Docker unavailable).

LIST-01 result: source commit fae7e6f; 603 PostgreSQL tests, 85 frontend tests, 40/40 full browser scenarios, migration rollback/forward compatibility, schema/types/lint/build passed. Before/after and actual failures corrected: LIST_USABILITY.md. Fixture-only; production/live gates remain open.

## LIST-02 - software and Windows-update investigation

- [x] **LIST-02** Separate overview/investigation/admin workflows, complete update-coverage paging, and keep searched exports accurate.

Plan/dependencies: reuse LIST-01 tables, URL state and debounce; split software overview/installations/exceptions and Windows records/collection coverage/common updates into accessible tabs. Add software/device/version and update-title/device searches through shared scoped query helpers used by live lists and pinned exports. Fix the 200-device coverage truncation, add a separately labelled coverage report, preserve unknown/failed/unsupported evidence and read-only vendor access. No new vendor field or schema migration is needed. Validate list/report parity, >200-row coverage, cross-customer denial, pinned replay, UI keyboard/loading/errors/paging and browser workflows. Stop when this bounded slice passes checks; further saved layouts and reconciliation remain separately tracked. Historical P0-02 Docker acceptance stays open.

Result: implementation 7a6df23; full backend suite 614 passed; final feature rerun 11 passed after restoring coverage device type; 89 frontend tests and all 43 browser scenarios passed. Ruff/types/lint/build/schema/migration-drift checks passed. Evidence, corrected failures and rollout limits: INTELLIGENCE_LISTS.md. Fixture-only; no deployment/live claim. Next product slice: LIST-03 guided Excel reconciliation.


## CIDR-02 - visible onboarding placement suggestions

- [x] **CIDR-02** Show per-device destination hints on the onboarding group itself; prioritize network evidence and use naming only as weaker evidence.

Plan/dependencies: reuse current approved source snapshots, existing group settings/subnet review and manual move proposal. Add a paginated customer/source/group-scoped read endpoint and group UI. Rank approved destination CIDRs, then valid subnets observed on existing destination peers, then explicit group/peer hostname naming tokens. Explain each basis and ambiguity; exclude current/inactive/onboarding/foreign destinations; reject stale or revoked evidence. No schema or vendor API change. Validate ranking, missing/malformed evidence, boundaries, paging, query count and UI/manual workflow. Historical Docker/live/production gates remain open.

Result: implementation 32a8407; 624 full backend tests, final 22-case backend rerun, 94 frontend tests and 43/43 full browser scenarios passed. Final desktop/phone captures have no JavaScript errors or page overflow. Identically named destinations now show site/stable group ID. No migration required. Actual commands, corrected failures and screenshots: ONBOARDING_SUGGESTIONS.md. Fixture-only; production/live gates remain open. Next product work remains LIST-03.


## Customer reporting and management (beyond VSA X) - 2026-11-15

Scope (operator direction): the portal exists to report on and manage each customer better than VSA X alone. All
modules below are read-only toward VSA X, customer-scoped, audited where they change portal-owned data, and
fixture-verified only (no live VSA X validation).

- [x] **OPS-01** `vsa_probe` read-only command: which VSA X sections return data (field names/counts only). Commit d8a955e.
- [x] **SYNC-FIX** Device crawl restarts (fresh staged generation, counters and quarantine reset) up to `CRAWL_RESTARTS`=2 times on `source_changed_during_crawl`; audited `sync.crawl_restarted`; plain-language Data sources text for it and `count_mismatch` (`test_sync.py`, `appFrame.test.tsx`).
- [x] **CONFIRM-01** One in-app confirmation window (`components/ConfirmDialog.tsx`, `useConfirm`) replaces all 15 `window.confirm` calls; typed name for Remove credentials and Revoke mapping (`confirmDialog.test.tsx`, updated `credential`, `connectorHosts`, `customDashboards`, `patchErrors` tests).
- [x] **NOT-EMPTY** Patch errors explains an empty result (notifications off / not read yet / N notifications, none about patches); Policy status shows the read age per row and Re-read now (sync permission, audited) (`test_patch_error_groups.py`, `test_patch_policy_status.py`, `patchErrors.test.tsx`, `policyStatus.test.tsx`).
- [x] **PST-01** Pending reboots and failing updates: read-only `PatchState.ps1` for VSA X, read through a `purpose=patch_state` script collector into `DevicePatchState`; Patching → Status page with CSV export; reboot counts on the Patching overview and Devices → Issues. Fixture-tested; not yet run in VSA X (needs the customer to add and schedule the script).
- [x] **PST-02** Patching → History: pending updates per day by current patch policy or ring from the daily snapshots (`GET /customers/{id}/patch-pending-trend/`), and installed updates per day from VSA X `InstalledAt` with list, search and audited CSV (`GET /customers/{id}/patch-installs/`). Device Patching tab shows *Restart and failed installs* (`patch-status/?asset=`). Patch state script format 2 reports failed attempts per update; *Show: same update failed twice*; watches "Restart pending for more than N days" and "The same update fails twice on a device" (migration `alerts 0006`). Django 5.2.20 for 7 CVEs that pip-audit reported on 5.2.19 (`test_patch_history.py`, `test_patch_state.py`, `patchHistory.test.tsx`, `patchStatus.test.tsx`, `devicePage.test.tsx`).
- [x] **HINT-01 / AGE-01** `components/InfoTip.tsx` replaces hover-only hints; `CoverageNote` always shows the oldest read age and is on Windows updates, Pending updates and Patch errors; tab rows wrap; nav matches `?tab=` links; report template focuses the form; Placement drops the empty Custom fields column. Pages screenshotted with fixture data first.
- [x] **POL-FRESH** Applied patch policies re-read after 24 h (was 7 days), so a policy applied to a scope in VSA X shows within a day (`test_patch_policies.py::test_policy_applied_later_shows_after_a_day`). Cause found from GV1's `patch_status_check` output: not-reported devices had been read before the ring policies were applied.
- [x] **POL-DIAG** `patch_status_check` explains per-policy device counts (read status, never-read devices, applied-policies allowance) for the "fewer devices than VSA X" report (`test_vsa_scopes.py`). Root cause on the live tenant still to be confirmed from its output.
- [x] **SW-RPT-01** Installed programs report (`installed_programs`, and one row per program with all versions in one cell `installed_programs_summary`): program, publisher, version, devices with the version and with the program; Microsoft and Windows components left out unless `include_microsoft`; search and device filters; snapshot-pinned, customer-scoped, export capability; Export installed programs on Software → Installed programs and in the Reports Software group (`test_installed_programs_report.py`, `p1.test.tsx`).
- [x] **FIX-01** Deferred review minors, first batch: Data coverage shows — for switched-off kinds and only expects devices of sources that read a kind; SMTP remove-password control, test-email throttle (`smtp_test`) and one message for network failures; email path text; `core.E001` time-zone check; SyncRun `(integration_instance, started_at)` index (migration `integrations 0021`); name matching rejects name-less file lines and uses a lookup; shared `useSyncNow` (resets when the sync finished) and `useMenu` (focus, arrow keys); account role from the selected customer; stale Search everything hits; `--color-chart-*` theme tokens with dark steps; order-independent catalog audit test; `os_slices` sums to devices; compliance trend runs and day labels; closed one-part ring; `site=__none__` device filter; dashboard sites keyed by source (`instance_id`, cache shape `v2`); stuck onboarding from the move into the group; distinct devices outside expected subnets; `useTabList` for the alert tabs; errors period limited to `window_days`; whole-number KB/code match (`names_kb_or_code`); trend from the first partial day; coverage with `asset`; `pending_order`; overview tile note; cause library `0x8` only, changed-field audit, `restore-built-in`, delete error and focus; last super administrator kept under concurrent delete/disable/demote (row locks); clearing a permission set clears adjustments; `inactive_users` on permission sets; all user pages listed; customer delete progress kept across navigation, retry after failure, no polling on errors; low-disk `not_reported` count and device patch-errors *Not reported*; `instance=` on device and expected-subnet site/group links; unexpected-subnet alert link; `issue=offline` keeps `offline_days` in `population.asset_ids`; ring link and Group moves current page by permission; placement subnet and name evidence symmetric with suggestions (`test_device_issues.py`, `test_device_filters.py`, `test_placement_compare.py`, `devicePage.test.tsx`, `networksArea.test.tsx`, `placement.test.tsx`, `operationsAreas.test.tsx`, `devicesArea.test.tsx`, `test_users_admin.py`, `usersPermissions.test.tsx`, `customerDelete.test.tsx`, `test_data_coverage.py`, `test_smtp_settings.py`, `test_core_checks.py`, `test_name_prefix_match.py`, `test_vsa_catalog_sync.py`, `dataCoverage.test.tsx`, `smtpSettings.test.tsx`, `header.test.tsx`, `nav.test.tsx`, `p2.test.tsx`, `test_issues.py`, `test_device_filters.py`, `test_operations_summary.py`, `test_subnets.py`, `operationsDashboard.test.tsx`, `devicesArea.test.tsx`, `patchErrors.test.tsx`, `charts.test.tsx`, `test_patch_error_groups.py`, `test_patch_error_causes.py`, `test_pending_updates.py`, `patchingArea.test.tsx`).
- [x] **NAV-02** URL state for Customers, All customers sort, Lifecycle, Device health trend, Onboarding runs/results, Installed programs, Third-party patching, Subnets; per-list page keys in `useUrlFilters` (`allCustomers.test.tsx`, `lifecycle.test.tsx`, `p1.test.tsx`, `health.test.tsx`, `networksArea.test.tsx`).
- [x] **NAV-01** Navigation review: device Back link to the opening page, list filters/page in the URL (Changes, Compliance, Notifications, Patch policies, Policy status, Servers, Placement), no history step per keystroke, builder draft/Start over/stale preview/line-chart and number fixes, mixed-type sort (`changes.test.tsx`, `devicePage.test.tsx`, `reportsArea.test.tsx`, `test_sort_tolerates_mixed_value_types`).
- [x] **DSH-03** Stage 7 review follow-ups: widget titles, missing report widgets, deleting a departed owner's dashboard or report, custom-only sharing (migration `reporting 0008`), "(others)" group, unknown Reports tab (`test_dashboards.py`, `test_saved_reports.py`, `test_report_builder_spec.py`, `customDashboards.test.tsx`, `reportsArea.test.tsx`, `ReportChart.test.tsx`).
- [x] **NTF-06** Batch summaries, 7-day repeat window for alerts, digest lock/email/follow filters, bell focus (`test_notifications.py`, `test_notification_digest.py`, `statusUpdates.test.tsx`).
- [x] **NTF-05** Status update recipients in a fixed number of queries (`test_recipients_query_count_does_not_grow_with_members`, `test_bulk_capabilities_match_single_user_check`).
- [x] **NTF-03** Bell panel and "What I follow" (`statusUpdates.test.tsx`). Stage 8 complete.
- [x] **NTF-02** Daily email digest (`test_notification_digest.py`).
- [x] **NTF-01** Status updates from audit events and new issues, follow preferences API (`test_notifications.py`).
- [x] **DSH-02** Custom dashboards UI: list, grid, edit mode, widget catalogue, filters, pin (`customDashboards.test.tsx`). Stage 7 complete.
- [x] **DSH-01** Custom dashboards API, widget validation, pinning, Dashboards permission feature (`test_dashboards.py`).
- [x] **RPB-04** Reports area pages, builder filters/grouping/chart UI, saved reports (`reportsArea.test.tsx`).
- [x] **RPB-03** Shared saved reports, widget data endpoint, builder presets (`test_saved_reports.py`).
- [x] **RPB-02** Builder device filters, time range, grouping and chart (`test_report_builder_spec.py`).
- [x] **RPB-01** Report builder data sets: patch status, patch errors, policies, device custom fields, sites & groups, alerts, inventory changes (`test_report_builder_sources.py`).
- [x] **POL-06** Devices per patch policy counted by policy ID (a renamed policy's devices that still report the old name are included in counts and in the Patch policy filters); `test_patch_policy_counts.py`.
- [x] **RET-01** Stage 6 menu consolidation; every pre-stage menu URL lands on a page in the right area (oldUrls test); menu marks the exact page as current.
- [x] **OPS-02** System status page/API for super admins (worker, queue lag, sync failures, stale data, exports, failed sign-ins); dashboard banner. Commit aa47613. *Open: external alert delivery and audit forwarding (needs a target).*
- [x] **CMP-01** Compliance baselines (11 rule kinds, pass/fail/unknown with reasons, score, rule and group breakdowns, admin editor). Commit 459e7a9.
- [x] **TPP-01** Third-party patch exposure: catalog version state x patch-policy rule coverage; never shown as deployed. Commit 11dd83d.
- [x] **NET-03** Subnet inventory with approved-subnet match, outside-scope review signal and one-click proposals (feeds CIDR-02 suggestions). Commit c0a4d27.
- [x] **RPT-07** Custom report builder (7 sources, columns, typed filters, preview, generate, save, schedule). Commit bde71fb.
- [x] **CRM-01** Customer workspace: Summary tab per customer (health, compliance, patching gaps, subnets, sources, recent reports), each number linked to its investigation.
- [x] **CRM-02** Monthly customer scorecard (all areas, 30-day comparison from retained snapshots), PDF from the customer Summary, schedulable. Commit b93c48b.
- [x] **CRM-03** Live-evaluated report figures (compliance, third-party, subnets, scorecard) are kept with the run; regeneration reproduces them. Commit 3125ec2.
- [x] **UX-07** Catalog quick-add from Installed programs; stale onboarding suggestions explained with Sync now (operator feedback). Commit e8e0385.
- [x] **CIDR-03** Destination plan (devices grouped by target group/site, ties and no-evidence lists, CSV move list) and leading-letter naming evidence. Operator feedback 2026-11-15.
- [x] **OPS-04** Stage 3 review fixes (concurrent loads, cached figures, per-day trend, third-party unknown, links).
- [x] **OPS-03** Cleanup centre (duplicates, stale/never seen, no group, onboarding leftovers, no agent, missing serial; CSV to-do list). Commit bbb95a2.
- [x] **OPS-04** Alerts & watchlists: per-user watches (new device, offline > N days, disk critical, program appears, compliance below), in-portal bell and Alerts page. *Open: email digest (DEC-09).* Commit 44cc735.
- [x] **CRM-05** All-customers overview: customers side by side (health, updates, software, compliance, freshness), sorting, CSV, drill-down. Commit 5f79092.
- [x] **AUT-01** Automation health: workflow results per customer device, task/workflow catalog, workflow-failure alerts. *Limitation: scheduled task runs are not listable read-only.*
- [x] **SCR-01** Script collectors: allowlisted script output variables per device, device tab, compliance rule, report source.
- [x] **CF-02** Organisation/site/group custom fields (allowlisted names only) on the customer page (organisation, each site and group) and in custom reports.
- [x] **GR-01** Patch global rules (count toward third-party coverage) and scopes (criteria, device count, used by).
- [x] **VSA5-EXEC** Approved group moves executed in VSA X (gated: feature flag off, separate write token, approval, read-back).
- [x] **SRV-01** Servers & owners (portal-only): servers detected from the OS name or marked by hand, owner groups with contact, per-server patching/upgrade needs, report per owner, email-owner summary.
- [x] **CFA-01** Audit of existing custom field reads, write pattern, inventory, RBAC and imports; API findings in `CUSTOM_FIELD_ASSIGNMENT_IMPLEMENTATION.md` (route inconsistency confirmed).
- [x] **CFA-02** Field discovery (`GET /customFields`), eligibility (device context, not read-only, not expired, not credential-like, portal-editable), Field overview.
- [x] **CFA-03** Device selection: filters, selection across pages, "all matching" resolved to a fixed list, workstations only.
- [x] **CFA-04** Paste and TXT/CSV/XLSX import with column mapping (optional value per device); exact matching engine (device ID → serial → FQDN → hostname) with ambiguity resolution.
- [x] **CFA-05** Live preview (device-level vs inherited via `/usage`), typed value validation, actions and summary, overwrite acknowledgement.
- [x] **CFA-06** Gated writer (ADR-031): documented assign/update only, three switches + validated route + separate token; `vsa_custom_field_validate`.
- [x] **MOV-02** Move a list of devices to one group: paste or upload (TXT/CSV/XLSX), choose the group, check (matched like custom field lists; devices not in VSA X, already in the group, other organisation, ambiguous, duplicate or stale are skipped; nothing recorded), then administrators move them one by one with the existing one-step move (stops on *accepted, not applied*), engineers suggest them (product owner, 2026-11-27). Live moves on the tenant still answer *accepted, not applied* - open.
- [x] **DIAG-01 / CFA-12** When VSA X answers OK to a write but does not apply it (proxy/WAF): show who answered (page title, proxy/WAF headers, cookie names - never the body), keep worker JSON logs, and let an administrator export a Python script to apply the remaining custom field writes from an allowlisted workstation (documented API, token from the environment, TLS on, idempotent) (product owner, 2026-11-27).
- [x] **LCY-02** Lifecycle: device count of each release opens its devices (2026-12-02).
- [x] **APR-01** Approve before pushing ring (custom field) or group changes: Approve, then Apply / Download python script / Discard (product owner 2026-12-03).
- [x] **NPS-04** Match by name (group moves) and Rings by name compare the whole name, to the last letter (product owner 2026-12-02).
- [x] **PPS-01** Patch policy status per policy (derived verdict, reasons, device drill-down, report) and **VER-01** installed VSA X version from `GET /environment` (2026-12-02).
- [x] **CFA-14** Custom field jobs: end instead of staying on Applying when VSA X is unreachable or an error occurs; stop sending updates after 3 not applied in a row; Discard in Waiting for you to apply; Stop job ends a running job at once (live report 2026-12-02).
- [x] **NPS-01** Match by name (Group moves) and Rings by name (Custom fields): list check on the first 13 characters of the name, then the existing move / custom field job steps (product owner, 2026-12-01). Open: try with a real list on the live tenant.
- [x] **SYN-02** Sync schedules can be edited in the portal (interval, on/off) and run now (2026-12-01).
- [x] **RPT-02** Customizable reports: Word export, company + customer logos, colour and footer, cover page, introduction, chosen parts and columns, kept by schedules (product owner, 2026-12-01; delivery stays in-portal). Open: check a branded PDF/Word with the real logos.
- [x] **SCP-02** Import VSA X device scopes read-only with their exact members (`GET /api/v3/scopes`, `GET /api/v3/devices?scopeId=` filtered to the customer's organisation) on every sync; shown with a VSA X badge, used by every Device scope filter (product owner, 2026-11-30). Open: live check that `scopeId` and `$filter` combine as documented and that `_Ring0` shows the same devices as VSA X (CRM-04).
- [x] **SCP-01** Device scopes mirroring VSA X scopes (e.g. `_Ring0`): tags (any/all), system type, name/description contains, custom field rules (any/all), sites/groups; live preview; patch status per scope; `device_scope` filter on Devices, Patch failures, Patch report and Reports (product owner, 2026-11-30). Open: confirm on the live tenant that a re-created scope selects the same devices as VSA X (section combination is assumed AND).
- [x] **PRP-01** Full patch status report per device scope (customer / site / group / any device filter or saved view): per-device installed, pending, failed, third-party outdated and overall status; scope, status summary and site/group totals; Excel detail sheets; schedulable (product owner, 2026-11-30). Open: verify on the live tenant together with the patching sections (CRM-04).
- [x] **PFL-01** Patch failures (OS / third-party) from VSA X notifications: status tiles, per-day chart, by-policy, top devices/messages, searchable list with saved views and export, Devices filter, schedulable report (product owner, 2026-11-30). Open: confirm the live VSA X failure-message wording against a real alert.
- [x] **RET-01** Data/history retention: admin-set period (default 90 days, 0 = keep all) that daily prunes the per-device telemetry of old snapshots (never the current or a report-pinned one); pruned snapshots drop out of trends; Settings -> Monitoring & data -> Data retention (product owner, 2026-11-30).
- [x] **CFV-01** Predefined custom field values: a super admin defines a Text field's allowed values (Field overview); value pickers then show a dropdown and the server accepts only those; empty keeps free text (product owner, 2026-11-30).
- [x] **MOV-03 / VIEW-01 / HLT-TREND** Group-move apply script for WAF-blocked moves (token never in the file); saved views as one-click "Quick views" chips on Devices, Software and Windows-updates lists (editor added to the latter two); device-health attention counts per day with a "Device health over time" chart (product owner, 2026-11-29).
- [x] **VP-01** Visual polish (Gentelella-inspired, sky accent kept): collapsible icon-rail sidebar with tooltips, ⌘K-to-search, layered card shadows, tinted KPI icon squares, uppercase table headers, segmented range control (product owner, 2026-11-29).
- [x] **UX-14** Groups & network -> Hierarchy redesigned as a foldable tree table with aligned count columns and links to the devices (product owner 2026-12-03).
- [x] **GMP-01** Group moves by custom fields: per-customer site field (e.g. Ministry) and group field (e.g. Department), exact normalized name matching plus a saved mapping table, devices without Department get the site's groups to choose from, every misplaced device proposed; Approve -> Apply / script (per-device groups) / Discard; engineers suggest (product owner 2026-12-03).
- [x] **GMP-02** Group moves by custom fields: map each site value + group value combination straight to an agent group (picker grouped by site), suggested groups (same name, initials, similar spelling, Greek/Latin, current placement of those devices) preselected with score and reason, bulk save; custom field read coverage shown (product owner 2026-12-03).
- [x] **FLT-02** One device filter bar on every device list: Device health, Windows updates (records and coverage), Third-party patching, Servers & owners and Patch failures accept the Devices page filters (same names, same validation, customer-scoped), with removable chips and shareable links; the matching exports honour them (product owner 2026-12-03).
- [x] **POL-05** Patch policy (and installed updates, notifications, custom fields) kept from the last sync when a device's call fails or VSA X stops answering during the sync; policy configuration carried forward too (reported 2026-12-03).
- [x] **UX-13** App-wide review, pass 2: Reports gallery grouped by subject, Devices download group, badges never wrap (product owner 2026-12-03).
- [x] **UX-12** App-wide review, pass 1: charts drawn at real width (readable on phones, rounded axis, dated ticks, cursor tooltip), dashboard tiles coloured by severity (red at 25% of devices or more) without truncated labels, Policy status reasons beside the policy, consistent table headers, menu regrouped with every group open (product owner 2026-12-03).
- [x] **UX-11** App frame redesign: one-row top bar (customer, device search, alerts, account, sign-out icon), breadcrumb strip removed and the menu section shown above every page title, sidebar icons and active marker, one-line data-source status unless a sync needs attention, device health as coloured states (product owner, 2026-11-26).
- [x] **FLT-01** More device filters: hardware & identity (role, manufacturer, model, OS version, agent version, domain, tag), software & patching (program installed / not installed, outdated software, missing OS updates, patch policy), up to three custom field rules; on Devices, Custom fields device picker, export and saved views (product owner, 2026-11-26).
- [x] **CFA-10** Placeholder custom field values: fill-empty-only jobs (`only_if_empty`; any device or inherited value is skipped, re-checked before each write); device filter by approved custom field (empty / value / other value / not read) on Devices, Device assignments, exports and saved views; written devices re-read on the next sync (product owner, 2026-11-25). Fixture-tested only; live VSA X writes remain unvalidated.
- [x] **UX-10** Dashboard redesign: one-screen customer dashboard (freshness bar, six compact figures with share bars, four equal panels, history beside recent reports, no repeated figures); customer Summary tab uses the same blocks; totals strip on All customers; device-health cards with distribution bars and folded empty categories (product owner, 2026-11-25).
- [x] **PERF-03** Overview rows cached by data version; bulk OS-update lookup and bulk carry-forward of installed updates and policies (2026-11-25). Not done: per-page batching of device inserts; retention of old generations (needs the product owner's history decision).
- [x] **UX-09** One authorization for administrators everywhere (settings saved = applied; custom field jobs self-approved), wording follows `one_step_approval` (product owner, 2026-11-24).
- [x] **PERF-02** Fix: carry forward notifications and approved custom fields for skipped devices (regression from PERF-01, 2026-11-24).
- [x] **UX-08** Group moves in one step for administrators (move-now; device page, onboarding plan, suggestions list); engineers suggest (product owner, 2026-11-24).
- [x] **OPS-08** 2xx move answers without the documented JSON whose read-back shows the old group are *not applied* (resendable); bulk move stops on the first; answer shape audited (live tenant, 2026-11-23). OPEN: cause on the tenant side (token permission or proxy/WAF).
- [x] **OPS-07** 2xx move answers without the documented JSON are accepted and confirmed by read-back; Sent, not confirmed view and bulk Verify (live tenant, 2026-11-23). Live evidence: PUT /devices/{id}/move returns 200 with a non-JSON body.
- [x] **OPS-06** Group move pre-send failures are *not sent* (retryable), verified not-moved moves can be sent again, outcome reasons shown (live incident, 2026-11-23).
- [x] **PERF-01** Sync details only when needed (freshness rules, Refresh details now), default pace 5/s with audited migration, 15 s busy retry (product owner, 2026-11-23). LIVE_VALIDATION_PENDING: LastSeenOnline semantics, real sync durations.
- [x] **OPS-05** Proxy re-resolves the backend after updates (fixes 502 / install stuck at "waiting for the portal to become ready"); install.sh restarts the proxy (2026-11-23).
- [x] **UX-07** Group moves switched on in the portal: VSA_GROUP_MOVE_EXECUTION_ENABLED defaults to true (emergency stop); approvals page shows the exact reason moving is unavailable (product owner, 2026-11-23).
- [x] **UX-06** Group moves follow REQUIRE_SECOND_APPROVER: a single administrator can select all suggested moves, approve and move them; approvals list opens on Waiting for decision, 200 per page (product owner, 2026-11-22).
- [x] **UX-05** Shorter menu: daily work and VSA X changes always visible, other groups folded (current page's group opens itself; Find a page searches all; every URL unchanged) (product owner, 2026-11-22).
- [x] **UX-04** Find a device from the header across all permitted customers (type-ahead, opens the device); dashboard shows every customer's health with none selected and the full customer summary with one selected (product owner, 2026-11-20).
- [x] **UX-03** Fewer steps for reports: download offered where the report was requested; save and schedule from the report form in one step (product owner, 2026-11-20).
- [x] **UX-02** Fewer steps for group moves: propose a whole destination at once, approve and move in one step, decide several proposals together (product owner, 2026-11-20).
- [x] **UX-01** Fewer steps for custom field changes: preview starts by itself, one confirmation, stale previews refresh on open, administrators get a *Waiting for you to apply* list (product owner, 2026-11-19).
- [x] **CFA-11** One token is enough: writes use the integration's API token unless an optional separate write token is set (product owner, 2026-11-18).
- [x] **CFA-10** Setup in the portal, admins apply: separate write token entered encrypted in Settings → Integrations (purpose-bound, write-only, audited, cleared on base URL change); test-workstation route validation in the portal; server variable becomes an emergency stop (default on); engineers prepare/preview, only administrators apply or retry.
- [x] **CFA-07** Celery execution: one device at a time, re-check before write, sent-once, 429 backoff, read-back with bounded retries, resume-safe, cancellation, duplicate protection, approval threshold.
- [x] **CFA-08** Audit per request/decision/device, history, CSV/XLSX report (six sheets, formula-neutralised), retry of failed devices, device page tab.
- [x] **CFA-09** Tests: 17 backend, 4 frontend, 1 browser scenario + accessibility. **Pending:** live validation on an authorised test workstation (route, Boolean/Date formats, inheritance) - not claimed.
- [x] **CAT-01** Reference versions from the VSA 10 Application Catalog: pasted table matched to installed programs, reviewed through the existing catalog import (no API endpoint exists; nothing fetched).
- [x] **CAT-02** Automatic daily update from the VSA application catalog page: version increases for approved products apply automatically (ADR-030); new products/decreases/warnings wait for approval; status and Check now in Settings.
- [x] **CAT-03** Catalog matching keeps version-series lines and bracketed editions apart (127 of 303 live entries were being skipped); coverage of the last check shown in Settings.
- [x] **SRV-02** Server owner follow-ups: monthly report schedule per owner, owner pick-list on Reports, Servers card on the customer summary, Servers section on the monthly scorecard.
- [ ] **CRM-04** Live validation of the new modules on the operator's tenant after `vsa_probe` confirms the needed sections (InstalledSoftware, LocalIpAddresses masks, appliedpolicies, patch policy SoftwareRules).

Still open from earlier phases (unchanged, external): VSA0-02/P0-02 host boot evidence, VSAP-01 vault (Entra dropped, DEC-03), VSAP-02 backup/restore drill on the host, VSAP-04 live pilot, VSAP-05 acceptance, VSA3-06 mail delivery (DEC-09), VSA5 group-move live validation (execution built, off by default), P3/P4 IT Glue/Autotask (out of Phase 1 scope, DEC-05).



## Redesign stage 1 - data & sync foundation (2026-12-03)

Plan: [superpowers/plans/2026-12-03-redesign-stage1-data-sync.md](superpowers/plans/2026-12-03-redesign-stage1-data-sync.md); spec §7, §11.

- [x] **DSF-01** Per-device detail limits are an hourly allowance per VSA X endpoint shared by all syncs; default and migrated limits 3,000/hour so one sync reads every due device.
- [x] **DSF-02** Fixed daily sync times (default 06:00, 13:00, 19:00 portal time) plus Sync now.
- [x] **DSF-03** Data-coverage API per detail kind (read, carried forward, failed, never read).
- [x] **DSF-04** Coverage note on pages and Administration → Data coverage (numbers check).
- [x] **DSF-05** SMTP settings: encrypted password, TLS required, audited test send.
- [x] **DSF-06** Administration → Email (SMTP) tab.

## Redesign stage 2 - frame and design system (2026-12-03)

Plan: [superpowers/plans/2026-12-03-redesign-stage2-frame.md](superpowers/plans/2026-12-03-redesign-stage2-frame.md); spec §5, §6.

- [x] **FRM-01** Design tokens; light/dark theme saved per user.
- [x] **FRM-02** New menu (Main / Operations / Administration) with old pages under it; Search everything.
- [x] **FRM-03** Header: breadcrumb, freshness/coverage, Sync now, customer switch, theme toggle, bell, account menu.
- [x] **FRM-04** Shared CommandBar, Widget, KpiTile, StatusIcon.
- [x] **FRM-05** Stage 2 review fixes (freshness after a failed sync, collapsed menu, current page, theme retry).

## Redesign stage 3 - operations dashboard and alerts (2026-12-03)

Plan: [superpowers/plans/2026-12-03-redesign-stage3-operations.md](superpowers/plans/2026-12-03-redesign-stage3-operations.md); spec §8.1.

- [x] **OPS-01** Computed issues (patch errors, low disk, not seen, no group, wrong group, unexpected subnet, stuck in onboarding) with since dates; acknowledge/snooze per user, audited.
- [x] **OPS-02** Operations summary API (KPIs, update status, compliance trend, top errors, sites needing attention) and portal settings (patch target, onboarding days).
- [x] **OPS-03** Operations dashboard: KPI tiles, Alerts widget, Update status, Top patch errors, Sites needing attention.

## Redesign stage 4 - patching area (2026-12-04)

Plan: [superpowers/plans/2026-12-04-redesign-stage4-patching.md](superpowers/plans/2026-12-04-redesign-stage4-patching.md); spec §8.2.

- [x] **PAT-01** Patch error cause library (30 seeded Windows Update / system codes with documented meanings; super administrators edit, audited).
- [x] **PAT-07** Stage 4 review fixes (failures of a group keep the page filters and page; product names kept and device names removed when grouping; 0x80070bc2 alone is not a failure; old failures tab opens All failures).
- [x] **PAT-06** Patching → Errors by cause (cause, fix, devices, sites, groups, KBs, first/last seen, trend; filters; failures per group; device history) and the cause library editor under Settings → Catalogs.
- [x] **PAT-05** Patching area pages: Overview (key figures, breakdown by site/group/ring/policy, trend) and Pending; Patching menu; old patch failures tab redirects to Patching → Errors; ring field in Settings.
- [x] **PAT-04** Pending updates per device API (counts by severity, oldest release and age, KBs; severity and device filters).
- [x] **PAT-03** Patching overview API: up to date / pending / failed / not reporting, compliance against target, 30-day trend, breakdown by site, group, policy and ring (ring custom field set in Settings).
- [x] **PAT-02** Patch errors grouped by cause: fingerprint (error code, else normalized message), cause, devices/sites/groups, KBs, first/last seen, trend; KB/code/fingerprint filters.

## REV-01 - current implementation review fixes (2026-12-03)

- [x] **REV-01** Resolve the seven source-review findings: live move preflight and per-device exclusion; custom-field freshness; explicit bulk mapping acceptance; software tab/saved-view separation; durable cancellable group batches; export scope identity; source-specific placement availability. Additive migration 0022; 930 full backend tests, 16 permission/safety checks, 34 final retention/safety checks, 187 frontend tests, 52 functional browser scenarios plus two final all-page accessibility scenarios. Type/lint/format/schema/build gates pass. Fixture-only; real worker/live/deployment gates remain open. See [REVIEW_FIXES.md](REVIEW_FIXES.md) and its retained evidence.

Plan/dependencies: preserve existing approved VSA write gates, audited move workflow and tenant scopes. Reuse Celery with persistent batch/item records and re-check permissions at execution; replace browser-owned move loops and expose recoverable progress/cancellation. Add a compatibility-safe migration for jobs, retain legacy software URLs, and distinguish stale field evidence using original collection time. Validate fixtures only: no live vendor calls or customer credentials. Stop after all seven defects and their regression gates pass; broad visual redesign stays separate. Historical deployment/live gates remain open.

## Redesign stage 5 - users and permissions (2026-12-04)

Plan: [superpowers/plans/2026-12-04-redesign-stage5-users.md](superpowers/plans/2026-12-04-redesign-stage5-users.md)

- [x] **USR-01** Per-area settings capabilities: `customer.manage_exceptions` split into patching, devices, sites and networks `*.manage` (same holders as before).
- [x] **USR-02** Feature levels and permission sets (built-in sets equal today's roles; per-user overrides; migration preserves every user's capabilities).
- [x] **USR-03** Users & permissions API: permission-set CRUD (audited, in-use/built-in delete refused), user set/overrides/effective levels/customers, user delete or anonymise (self and last super admin refused).
- [x] **USR-04** Permanent customer delete: archived + typed code, purge job (every customer-owned model, stored files), hidden tombstone, purge-only group-move guard exception, progress endpoint.
- [x] **USR-05** Users & permissions screens: users table (set, customers, status), per-user set and feature changes, disable/enable, delete with typed confirmation; permission sets list/create/edit/delete with the feature matrix.
- [x] **USR-06** Customer delete screen: archived + super admin only, typed code, progress until deleted or failed; user and admin guides.
- [x] **USR-07** Stage 5 review fixes (delegation checks the permission set; delete job: status frozen and re-checked, waits for running syncs, verification pass, single claim, stale jobs can be re-requested).

## Redesign stage 6 - devices, sites, networks and operations areas (2026-12-04)

Plan: [superpowers/plans/2026-12-04-redesign-stage6-areas.md](superpowers/plans/2026-12-04-redesign-stage6-areas.md)

- [x] **DEV-01** Device issue filters and counts (low disk, offline, no agent, no group, missing data; pending reboot not collected).
- [x] **DEV-02** Devices area nav on every device page; Issues page with counts linking to the filtered device list; issue chip.
- [x] **DEV-03** Device page Summary (status, site/group links, ring, policy, disk, network, last seen; Not reported), Patching tab with patch errors, Changes tab + Changes device search; Open in VSA X not available.
- [x] **SIT-01** Hierarchy health counts (offline, low disk, patch known/compliant/failed, wrong placement), same definitions as the device filters.
- [x] **SIT-02** Sites & groups: hierarchy first with linked health columns; group page patch status by ring and onboarding badge; Subnets tab moved to Networks.
- [x] **NET-01** Networks area: Subnets, Unexpected subnets, Expected subnets review (gated by networks permission); old subnets URL redirects.
- [x] **PLC-01** Placement evidence API (subnet > custom field > name; conflicts never auto-picked) and Placement page with Propose move / Assign ring.
- [x] **OPS-01** Group moves area nav (tabs as links) on Group moves, Placement, Onboarding check; Rings page reusing the custom-field tools.
