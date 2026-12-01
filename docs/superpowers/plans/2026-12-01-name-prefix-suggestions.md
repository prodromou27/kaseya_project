# Name-prefix suggestions (groups and rings) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Two new tabs, "Match by name" (Group moves) and "Rings by name" (Custom fields), that match a pasted/uploaded list by the first N (default 13) characters of the hostname and hand the ticked devices to the existing move and custom field job steps.

**Architecture:** One shared backend matcher (`matching.match_prefix`) producing the same item dicts as `matching.match`, one per matched device. Group side reuses `move_lists.check` (new `prefix_length` argument) behind a new `check-prefix` action; ring side gets a `check-prefix` action on the custom field job viewset and creates jobs through the existing `create` (`source: "selection"`, `assets`). Frontend: `MoveList` gains a `mode="prefix"` (tick column + characters input); a new `RingsByName` component on the Custom fields page.

**Tech Stack:** Django/DRF, pytest; React/TS, TanStack Query, vitest.

**Spec:** `docs/superpowers/specs/2026-12-01-name-prefix-suggestions-design.md`

## Global Constraints

- Compare length: integer 5–63, default **13**; anything else → 400 `{"prefix_length": "..."}`.
- Case-insensitive; the list line's hostname part is the text before the first `.`, trimmed.
- Line shorter than the length → exact hostname match only; none → status `too_short`.
- More than **10** devices for one line → those devices carry `many: true` and are not ticked by default.
- A device appears once (first line that matched it); a later line with the same key → `duplicate`.
- Current inventory of the selected customer and the target's integration only; never reveal other customers.
- Checks record nothing (no DB rows, no audit). Writes only via existing move/suggest/job endpoints.
- Permissions: group check = `Cap.CUSTOMER_PROPOSE_MOVE` (as `check_list`); ring check = same capability as job `create`.
- Before every commit: `ruff check apps tests`; regenerate `backend/openapi.yaml`; frontend tests from PowerShell.

## Review Focus

1. List line with a domain or different case (`mcwdcal2ckalapodas.dmrid.local`) → matches `MCWDCAL2CKALAPODAS` (Task 1 test).
2. Two different lines with the same first 13 characters → second is `duplicate`, devices not repeated (Task 1 test).
3. Inventory device with an empty hostname → never matched by any prefix (Task 1 test).
4. `prefix_length` 0, 200 or "abc" → 400 naming `prefix_length` (Task 2 test).
5. A device of customer B whose name shares the prefix → never in customer A's result (Task 2 test).

---

### Task 1: Prefix matcher

**Files:**
- Modify: `backend/apps/customfields/matching.py` (add after `match`)
- Test: `backend/tests/test_name_prefix_match.py` (create)

**Interfaces:**
- Produces: `match_prefix(customer, instance, records: list[InputRecord], length: int = 13, *, workstations_only: bool = True) -> list[dict]` — one dict per matched device, plus one dict per line without devices. Each dict has the keys of `match` items (`position`, `input_identifier`, `input_row`, `match_status`, `asset_id`, `device_external_id`, `hostname`, `site`, `group`, `match_note`) plus `key: str` and `many: bool`. `match_status` ∈ `matched | not_found | too_short | invalid | duplicate | unsupported` (`unsupported` = non-workstation when `workstations_only`).
- Produces: `PREFIX_MIN = 5`, `PREFIX_MAX = 63`, `PREFIX_MANY = 10`, `parse_prefix_length(value) -> int` (raises DRF `ValidationError({"prefix_length": "Compare 5 to 63 characters."})`; `None`/`""` → 13).

- [ ] **Step 1: Write failing tests** using `_rows`-backed inventory from the `demo` fixture (see `tests/test_move_list.py` for setup); create observations with hostnames `MCWDCAL2CKALAPODAS`, `MCWDCAL2CKALAXX`, `MCWDCAL2CKALB01`, and one with empty hostname:
  - `test_prefix_matches_all_devices_sharing_the_first_13_characters`: line `mcwdcal2ckalapodas.dmrid.local` → 2 dicts, both `matched`, `key == "mcwdcal2ckala"`, hostnames `{MCWDCAL2CKALAPODAS, MCWDCAL2CKALAXX}`.
  - `test_short_line_matches_only_the_exact_name`: with `length=20`, line `MCWDCAL2CKALB01` (15 chars) → exactly 1 device `MCWDCAL2CKALB01`; line `PC` → one dict `too_short`.
  - `test_same_key_twice_is_a_duplicate_line`: lines `MCWDCAL2CKALAPODAS`, `MCWDCAL2CKALAXX` → second line one dict `duplicate`, no device repeated.
  - `test_more_than_ten_devices_are_flagged_many`: 11 hosts `ABCDEFGHIJKLM01..11` → all `many is True`.
  - `test_empty_hostnames_never_match` and `test_parse_prefix_length` (`None→13`, `"8"→8`, `0`, `200`, `"abc"` raise).

- [ ] **Step 2: Run** `pytest tests/test_name_prefix_match.py -q` → FAIL (`match_prefix` missing).

- [ ] **Step 3: Implement** in `matching.py`: build `rows = _rows(customer.id, instance.id)` once; skip rows with empty `host`; per record take `rec.ids.get("hostname") or rec.ids.get("fqdn") or rec.raw`, split at `.`, strip, casefold; invalid via `_valid("hostname", ...)`; key = first `length` chars or the whole name when shorter (then exact `host ==` comparison). Reuse `_set_device` for each device (passes `workstations_only`, handles `seen_assets` dedupe → `duplicate`). Set `many = len(found) > PREFIX_MANY` on each device dict.

- [ ] **Step 4: Run** the test file → PASS.

- [ ] **Step 5: Commit** `feat(matching): name-prefix matcher (NPS-01)`.

### Task 2: Group "check-prefix" endpoint

**Files:**
- Modify: `backend/apps/inventory/move_lists.py` (`check`, `_FROM_MATCH`, `SKIP_NOTES`)
- Modify: `backend/apps/inventory/move_views.py` (new action next to `check_list`; add `"check_prefix": Cap.CUSTOMER_PROPOSE_MOVE` to the capability map)
- Test: `backend/tests/test_move_list.py` (append)

**Interfaces:**
- Consumes: `matching.match_prefix`, `matching.parse_prefix_length`.
- Produces: `check(customer, user, target_id, records, *, prefix_length: int | None = None)`; when set, rows also carry `key` and `many`, and the response has `"prefix_length"`. New `SKIP_NOTES["too_short"] = "Shorter than the characters compared and no device has exactly this name - skipped"`; `_FROM_MATCH["too_short"] = "too_short"`. Prefix-mode `not_found` maps to `not_in_vsa` as today.
- Produces: `POST /api/v1/customers/{id}/group-moves/check-prefix/` — body as `check-list` plus `prefix_length`.

- [ ] **Step 1: Failing tests:** `test_check_prefix_lists_every_device_with_the_same_start` (engineer; two devices sharing 13 chars, one already in target → rows `move` and `already_there`, both with same `key`; `GroupMoveRequest` and `AuditEvent` counts unchanged); `test_check_prefix_rejects_bad_length` (0, 200, "abc" → 400 with `prefix_length`); `test_check_prefix_never_shows_other_customers` (customer B device with same prefix absent); `test_check_prefix_viewer_forbidden` (viewer → 403/404).
- [ ] **Step 2: Run** → FAIL (404 route).
- [ ] **Step 3: Implement**: in `check`, choose `match_prefix(..., length=prefix_length, workstations_only=False)` vs `match`; copy `key`/`many` into rows. Action mirrors `check_list` and parses `prefix_length` with `parse_prefix_length`.
- [ ] **Step 4: Run** `pytest tests/test_move_list.py tests/test_name_prefix_match.py -q` → PASS.
- [ ] **Step 5: Commit** `feat(group-moves): check a list by name prefix (NPS-01)`.

### Task 3: Ring "check-prefix" endpoint and job origin

**Files:**
- Modify: `backend/apps/customfields/views.py` (job viewset: new action `check_prefix`; `create` passes `origin`)
- Modify: `backend/apps/customfields/jobs.py` (`create(..., origin: str = "")` → audit metadata `origin` when set)
- Test: `backend/tests/test_name_prefix_match.py` (append)

**Interfaces:**
- Consumes: `match_prefix(..., workstations_only=True)`, `self._field(...)` for the field's integration.
- Produces: `POST /api/v1/customers/{id}/custom-field-jobs/check-prefix/` body `{field, text | file, prefix_length}` → `{"prefix_length": int, "rows": [{line, input, key, status, note, asset_id, hostname, site, group, many}]}` with `status` ∈ `matched | excluded | not_found | too_short | invalid | duplicate` (`unsupported` → `excluded`, note from matcher). Records nothing.
- Produces: job `create` accepts `origin: "name_prefix"` (only that value kept; anything else ignored) and the `custom_field.job_created` audit metadata includes `"origin": "name_prefix"`.

- [ ] **Step 1: Failing tests:** `test_ring_check_prefix_excludes_servers` (a server sharing the prefix → `excluded`, never `matched`); `test_ring_job_from_prefix_records_origin` (create with `source: "selection"`, `assets` from the check, `origin: "name_prefix"` → 201, audit metadata origin); `test_ring_check_prefix_needs_assign_capability` (viewer → 403/404).
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** (text via `matching.from_text`, file via `move_lists.records_from`-equivalent: reuse `records_from` from `apps.inventory.move_lists`).
- [ ] **Step 4: Run** → PASS; `ruff check apps tests`; regenerate `openapi.yaml`.
- [ ] **Step 5: Commit** `feat(custom-fields): check a list by name prefix for rings (NPS-01)`.

### Task 4: "Match by name" tab (Group moves)

**Files:**
- Modify: `frontend/src/features/groups/MoveList.tsx` (prop `mode?: "exact" | "prefix"`)
- Modify: `frontend/src/features/groups/GroupMovesPage.tsx:375` (tab `{ id: "prefix", label: "Match by name", content: <MoveList customer={customer} mode="prefix" /> }`, same `canList` gate)
- Test: `frontend/src/features/moveList.test.tsx` (append)

**Interfaces:**
- Consumes: `check-prefix` response (Task 2); existing `moveNow`, suggestion POST, results/stop logic unchanged.
- Produces: in prefix mode — "Characters to compare" number input (5–63, default 13) sent as `prefix_length`; a table column "Key"; a tick checkbox per `move` row, default ticked unless `many`; `movable` = ticked rows; button text uses the ticked count; "Download move script" hidden in prefix mode (it re-checks by exact list).

- [ ] **Step 1: Failing test** `"matches by the first characters and moves only ticked devices"`: mock `check-prefix` with 3 `move` rows (one `many: true`); expect `POST .../check-prefix/` body `{text, target_group, prefix_length: 13}`; the `many` row is unticked; untick one more; confirm and move → exactly one `move-now` call.
- [ ] **Step 2: Run** `npx vitest run src/features/moveList.test.tsx` (PowerShell) → FAIL.
- [ ] **Step 3: Implement**; exact mode renders exactly as before (existing tests unchanged).
- [ ] **Step 4: Run** the test file, `npx tsc -b --noEmit`, `npx eslint` on changed files → PASS.
- [ ] **Step 5: Commit** `feat(group-moves): Match by name tab (NPS-01)`.

### Task 5: "Rings by name" tab (Custom fields)

**Files:**
- Create: `frontend/src/features/customfields/RingsByName.tsx`
- Modify: `frontend/src/features/customfields/CustomFieldsPage.tsx` (tab `{ id: "rings", label: "Rings by name", content: <RingsByName customer={customer} onJob={open} /> }` inside the `canAssign` block)
- Test: `frontend/src/features/customFields.test.tsx` (append)

**Interfaces:**
- Consumes: the field list query `FillEmpty` uses (editable `Text` fields with `allowed_values`); `check-prefix` (Task 3); job `create`.
- Produces: `RingsByName({ customer, onJob }: { customer: Customer; onJob: (id: string) => void })`. Field dropdown lists editable fields with a non-empty value list, preselects the only one whose name contains "ring" (case-insensitive); Ring dropdown = that field's `allowed_values`; list textarea or file; characters (default 13); table grouped by line with ticks (`matched` ticked unless `many`; `excluded` disabled); "Prepare ring change for N devices" → `POST custom-field-jobs/ {field, value, source: "selection", assets, origin: "name_prefix"}` then `onJob(job.id)`. Static help text under the button: "The next step shows each device's current ring (Assign / Update / Already correct) before anything is changed."

- [ ] **Step 1: Failing test** `"rings by name prepares a custom field job for the ticked devices"`: field `PatchRing` with values `Ring 1`, `Ring 2` preselected; check returns 2 matched + 1 excluded; choose `Ring 2`; press prepare → job POST body equals `{field: "f1", value: "Ring 2", source: "selection", assets: ["a1", "a2"], origin: "name_prefix"}`.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** test, typecheck, lint → PASS.
- [ ] **Step 5: Commit** `feat(custom-fields): Rings by name tab (NPS-01)`.

### Task 6: Docs, full checks, push

**Files:** `docs/USER_GUIDE.md` (new section "Match by name and Rings by name (NPS-01)" after "Moving devices to another group"), `docs/CHANGELOG.md`, `docs/TASKS.md` (NPS-01 entry), `backend/openapi.yaml`.

- [ ] **Step 1:** Write the docs (what the 13 characters mean, short lines, >10 matches unticked, servers excluded, ring changes go through the job and the firewall note).
- [ ] **Step 2:** Full backend suite (no F/E), frontend `npx vitest run` (PowerShell), `ruff check apps tests`, schema regenerated and unchanged on a second run.
- [ ] **Step 3: Commit and push** `docs: name-prefix suggestions (NPS-01)`; check `gh run list --limit 2`.
