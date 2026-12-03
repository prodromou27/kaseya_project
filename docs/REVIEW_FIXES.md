# REV-01 — review corrections, 3 December 2026

This slice addresses the seven findings in the current implementation review. Validation uses synthetic customer data and fixture transports. No customer credentials, live vendor writes, or deployment were used.

## Behavior

| Finding | Correction | Regression proof |
| --- | --- | --- |
| A proposal could execute against a changed live source group | Reserve the device across proposals, persist the attempt, then GET its current VSA group before sending. An unreadable or changed group blocks the PUT. An unresolved execution blocks another proposal for that device. | `test_review_move_safety.py`: unavailable/changed source and overlapping proposals |
| Fresh inventory could conceal old carried-forward custom fields | Use the original custom-field collection timestamp. Missing/expired evidence is `stale_fields`, displayed as **old field evidence**, and excluded from placement proposals. Recheck at batch admission and execution. | Missing/30-day-old fields in a fresh published generation |
| Bulk mapping saved unreviewed suggestions and hidden rows | Suggestions remain hints until explicitly selected. **Save chosen mappings on this page** includes only selected visible rows. Partial failure retains unsaved choices. | 301-row mapping regression in `placementMoves.test.tsx` |
| A software saved layout replaced the active tab parameter | Keep `view=installations` for the tab; use `saved_view` for layout identity. Existing valid tab URLs still work. | Unit regression and reload browser scenario |
| Bulk moves stopped when the browser left the page | Persist customer-scoped jobs and ordered device results; process through Celery. All bulk move/suggest/review/verify controls submit one job. **Group moves → Persistent move jobs** restores progress, paginated results, and cancellation after navigation/reload. | Persistence, permissions, cancellation, dispatch-after-commit, replay, interrupted-worker and browser tests |
| An old download remained under a different filter population | Bind the generated report to customer, report type, filters, format, and options. A late response retains the original request identity. | Population-change and delayed-response unit regressions |
| Placement used the first source's write availability for every device | Calculate availability per integration and expose it on each row. Direct move selection excludes unavailable rows and shows the reason; suggestions remain available under existing permissions. | Mixed-source regression in `test_review_move_safety.py` |

The browser accessibility gate also identified low-contrast sidebar section labels, dashboard role text, report format labels and the search shortcut. These colors were corrected, and the shared secondary-text token now meets contrast requirements on white and canvas surfaces. The customer selector retains its accessible name on mobile; the Reports link within policy help is underlined. Existing browser assertions were updated to the current Settings areas, hierarchy table, policy tab, and **Download Excel** label, including an exact role selector for the Drift filter. Accessibility assertions now collect findings across every page before failing, without dropping any rules.

The synthetic notification generator had fixed November dates that had aged past its 14-day retention window. Its recent examples now use the current UTC day as their reference; the deliberately old event stays old. This changes only fixture data, keeping browser redaction/retention checks meaningful as time passes.

## Safety and execution

Jobs accept at most 5,000 distinct devices and validate the entire submitted set before commit. Customer and mode permissions are checked before creation; the worker reloads the principal and rechecks permissions for each device. Existing move approval, source mapping, feature flags, freshness, and write-token controls remain in force. Cross-customer identifiers are refused.

Cancellation finishes the current device and prevents the next one from starting. Per-device failures remain visible even if a job completes. Unknown outcomes, interrupted operations, rate limiting, and an accepted-but-not-applied result stop the remaining devices. Neither ambiguous writes nor claimed jobs are replayed automatically. A periodic dispatcher retries only unclaimed queued jobs; a job with no heartbeat for 15 minutes is marked interrupted for manual verification. The existing `sync_vsa` worker queue and Celery beat must run for production processing. Eager tasks in this validation exercise do not establish broker/worker reliability.

The preflight GET and subsequent PUT are separate vendor operations. Another administrator can still change VSA between them; this is not an atomic vendor compare-and-set. Existing post-write verification continues to distinguish succeeded, failed, and unknown outcomes. No vendor endpoint or request schema was added. Existing repository-documented VSA contracts are fixture-tested here; they were not independently reverified against current vendor documentation or live-tested in this slice.

Custom-field freshness follows the configured refresh bound: the smaller of `DETAIL_REFRESH_HOURS_CUSTOM_FIELDS` and `DETAIL_REFRESH_MAX_HOURS`, with a one-hour minimum (both default to 168 hours). Republishing a snapshot does not reset field age.

## Schema and rollout

`inventory/0022_durable_move_batches.py` adds `GroupMoveBatch` and `GroupMoveBatchItem`, their indexes and uniqueness constraints. It does not rewrite existing inventory, mapping, proposal, or audit rows. Historical relations are protected against deletion.

Apply migration 0022 before starting the new API/worker/frontend. Deploy the worker and beat configuration with the API so queued jobs can execute. A broker outage leaves committed intent queued with `waiting_for_worker`; the dispatcher can deliver it later.

For rollback, stop new submissions, cancel queued jobs, and drain running jobs before reverting application processes. Retain the additive tables and history. Reversing 0022 deletes batch history and is suitable only when that history is empty or explicitly backed up and approved for removal.

On a separate fixture database, the `0022 → 0021 → 0022` round trip preserved 2 customers, 5 users, 130 devices, 1 proposal, and 3 audit events. The first interactive proof harness failed; the corrected noninteractive script stopped on errors and passed. See the retained migration evidence.

## Validation

Final gate results and command evidence are recorded in [the evidence directory](evidence/rev-01/README.md). The full backend suite passed **930 tests**, with **16** passing permission/move-safety checks. The frontend passed **187 tests in 48 files**. Ruff checked the backend and verified formatting of **295 files**; Django checks, migration drift and OpenAPI validation passed. Frontend type checking, lint and the production build passed. The full browser run passed **52 functional scenarios**; its two accessibility failures were investigated separately. The final **two accessibility scenarios passed**, covering all 22 pages and login at desktop and phone widths. These totals distinguish separate runs rather than claiming one green full browser run.

The final targeted notification/move-safety run passed **34 tests**, including the added rate-limit case: one rejected attempt, no resend and no next-device write. No production implementation changed after the passing full backend run except the fixture notification timestamps; final targeted coverage includes that change.

Initial checks exposed and corrected two stale frontend API expectations, a permission-order regression in the new batch endpoint, outdated browser selectors, expired demo notification dates, and accessibility defects. The first full backend run was **929 passed, 1 failed**. Browser full runs progressed from **43 passed, 11 failed**, to **50 passed, 4 failed**, to **52 passed, 2 failed**. An all-page accessibility rerun isolated two remaining pages before their corrections. These failed runs are recorded rather than treated as successful validation. The final targeted backend run includes the demo timestamp change made during the full backend run and an additional batch rate-limit regression; the last UI changes were presentation-only and received the final type/lint/build and browser accessibility gates.

Production gates remain: real broker/worker validation, authorized live VSA pilot and move verification, host boot/deployment evidence, vault configuration, backup/restore drill, and owner acceptance. Entra was dropped in DEC-03; this slice does not reinstate it. Mail delivery and IT Glue/Autotask gates remain as tracked in TASKS.md. The next unblocked planned product slice is LIST-03 guided reconciliation; broader list and navigation redesign remains separate work.
