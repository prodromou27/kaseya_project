# Name-prefix suggestions: groups and rings (design)

Date: 2026-12-01. Status: draft for product owner approval.

## Intent

Device names in the customer's VSA X tenant share a meaningful start: the first 13 characters identify the device
(for example `MCWDCAL2CKALAPODAS` → `MCWDCAL2CKALA`). The operator has lists of names from other sources that do not
always match the VSA X hostname exactly. They want to paste such a list, have the portal find every VSA X device whose
name starts with the same 13 characters, and then:

* **Groups:** move those devices to a group chosen from a dropdown (the customer's VSA X groups already collected).
* **Rings:** set the ring, which in this tenant is a **custom field** (for example *PatchRing* with values `Ring 1`,
  `Ring 2`, ...), chosen from a dropdown.

These are different tasks, so they are **two separate pages**. "Move a list" stays as it is (exact matching).

## Goals

* Paste or upload a list (TXT, CSV, Excel, as Move a list) and see, per line, every device whose name starts with the
  line's first 13 characters, with what would happen to it.
* Tick or untick the matched devices, then act with the steps that already exist: the one-step group move and the
  custom field job (preview, apply, read back).
* Same customer scoping, permissions and audit as today.

## Non-goals

* No new way of writing to VSA X: no direct group or custom field writes outside the existing paths.
* Not changing VSA X scopes (the API cannot write them; scopes such as *_Ring0* stay read-only).
* No fuzzy matching beyond "starts with the same N characters" (no edit distance, no guessing).
* Not changing Move a list.

## Anti-goals (would be a failure even if it works)

* A short or broad line silently selecting many devices and moving them all.
* Any device of another customer or another VSA organisation appearing or being acted on.
* Ring changes that skip the read-back confirmation, or moves that skip the "answered OK but did not apply" stop.

## Constraints

* Customer-scoped queries only (current inventory of the selected customer, same integration as the target).
* Group moves: the existing `move_execution` availability rules, one-step move for administrators, suggestions for
  engineers, stop on the first "answered OK but not applied" (F5 "Request Rejected" in this tenant).
* Rings: the existing custom field job: workstations only, preview reads the current value, an administrator applies,
  values are read back. Updating an existing ring uses `PUT .../updateAssigned`, which this tenant's F5 firewall
  currently rejects; first assignments (`POST`) work. The page says so via the existing job messages.

## Approaches considered

1. **New pages on the existing move and custom field steps** (chosen by the product owner, 2026-12-01). A shared
   prefix matcher feeds Move a list's check/move steps and the custom field job creation (`assets` selection).
   Trade-off: two new pages, but every write path, audit event, permission and firewall check stays as it is; ring
   changes go through the job's preview/apply step.
2. Separate tools with their own writes. Quicker ring changes, but duplicates the write paths that needed the most
   hardening and would skip read-back. Rejected.
3. (Not offered) A "first 13 characters" option inside Move a list: the product owner wants separate pages.

## Design

### Shared: prefix matcher (backend)

`apps/customfields/matching.py` gains `match_prefix(customer, instance, records, length=13)`:

* Uses the same inventory index as `match` (`_rows`: current observations of this customer and integration).
* For each input line: take the hostname part (text before the first `.`), trim, case-insensitive. If the line has at
  least `length` characters, its first `length` characters are the key and every device whose hostname starts with that
  key matches. If the line is shorter, only an exact hostname match counts (status `too_short` when none).
* Line statuses: `matched` (1+ devices), `not_found`, `too_short`, `invalid`, `duplicate` (same key listed twice: the
  second line is reported, its devices are not repeated), `many` (more than 10 devices: shown, **not ticked**).
* A device matched by two different lines appears once (under the first line).
* Never returns devices of another customer; other-customer existence is not revealed (same rule as `match`).

### Page 1: Group moves → "Match by name"

* New tab on the Group moves page next to "Move a list", same permission (`check_list` → `CUSTOMER_PROPOSE_MOVE`).
* Inputs: list (paste or upload), **Move to group** dropdown (the existing `destinations`), characters to compare
  (number, default **13**).
* API: `POST /customers/{id}/group-moves/check-prefix/` (multipart or JSON, like `check-list`). Returns the same row
  shape as `check-list` plus `key` (the compared characters) and `line` per device; statuses as Move a list
  (*move*, *already in the group*, *other organisation*, *stale*, ...) plus the matcher's `not_found`, `too_short`,
  `many`. Nothing is recorded by the check.
* UI: rows grouped by input line (line, key, then its devices with current group and result). Devices with result
  *move* are ticked except under a `many` line. The same result filters, search and CSV download as Move a list.
* Action: exactly Move a list's existing controls and endpoint for the ticked devices (administrators: "Move N devices
  to <group> in VSA X now"; engineers: record suggestions with a reason).

### Page 2: Custom fields → "Rings by name"

* New tab on the Custom fields page (where ring values are set today), same permission as creating a custom field job.
* Inputs: list (paste or upload), **Field** dropdown (editable fields that have a value list; preselects a field
  whose name contains "ring" when there is exactly one), **Ring** dropdown (that field's value list), characters to
  compare (default **13**).
* API: `POST /customers/{id}/custom-field-jobs/check-prefix/` returns lines and their devices (hostname, site, group,
  workstation or why not). Servers and non-workstations are shown as *excluded* and never ticked. The current ring is
  not shown here (the job preview reads it live).
* Action: "Prepare ring change for N devices" creates a normal custom field job with the ticked `assets`, the field
  and the value (existing `create` with source selection), then opens that job: preview (Assign / Update / Already
  correct), apply by an administrator, read back, results download. Nothing new in the write path.

### Audit

Checks are not recorded (as Move a list). Moves and jobs are audited exactly as today; the job and move records note
`source: name-prefix` in their metadata so the origin is visible.

## Decided by the product owner

* Comparison on the **first 13 characters** of the name.
* The list has device names only; the group (or ring) is picked from a dropdown.
* Separate pages for groups and rings.
* Ring = a VSA X **custom field** value.
* Build on the existing move and custom field steps (approach 1).

## Builder's calls (to confirm while reading)

* Characters to compare is editable, default 13 (cheap; covers other naming schemes).
* Lines shorter than the compare length match only an exact hostname.
* More than 10 devices for one line → shown but not ticked.
* Placement: "Match by name" tab under Group moves; "Rings by name" tab under Custom fields.
* The ring field is chosen on the page (preselected when one field's name contains "ring").

## Left to the builder

Exact component split (reuse MoveList's table/filters/execution pieces), file names, tests (backend: matcher edge cases,
scoping, permissions, other-organisation; frontend: tick defaults, job creation body), docs (USER_GUIDE, CHANGELOG,
TASKS, OpenAPI).
