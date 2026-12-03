# Redesign stage 1: data & sync foundation (+ SMTP settings) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every sync reads per-device details for all due devices, syncs run at fixed times (2–3 a day) plus Sync now, every coverage gap is visible instead of hidden, and administrators can save SMTP settings.

**Architecture:**
- The per-sync device caps become **per-hour, per-endpoint allowances** that are counted across sync runs, so a normal sync reads every due device.
- Sync schedules gain **fixed local times**.
- A new customer-scoped **data-coverage** API reports, per detail kind, how many devices were read, carried forward, failed or never read. Existing pages show it through one `CoverageNote` component, and Admin gets a **Data coverage** tab (the "numbers check").
- **SMTP settings** are a singleton row with a Fernet-encrypted password, an admin API, a test send, and an Admin tab.

**Tech Stack:** Django 5 / DRF / drf-spectacular, Celery beat, Postgres; React 19 + TS + TanStack Query + Tailwind 4; pytest, vitest.

**Spec:** [docs/superpowers/specs/2026-12-03-portal-redesign-design.md](../specs/2026-12-03-portal-redesign-design.md) §7 and §11 (stage 1 of §10).

## Global Constraints

- VSA X stays read-only; no new endpoints or fields. The documented limit is 3,600 requests/hour per token+endpoint, and the portal stays below it (allowance cap 3,000/hour).
- Never log or store secrets, tokens or auth headers. The SMTP password is write-only, Fernet-encrypted, and never returned by any API or written to the audit log.
- TLS is never disabled. SMTP security is `starttls` or `ssl` only, with certificate verification on.
- Customer scoping on every record, queryset and audit event. Coverage is customer-scoped (`CustomerScopedMixin`, `Cap.CUSTOMER_READ`). SMTP is system-level (`IsSystemAdmin`).
- Fixture tests only. Never describe them as live.
- Before each commit, from `backend/`: `ruff format` the changed files, then `.venv/Scripts/python.exe -m ruff check apps tests`.
- After any API change, regenerate `backend/openapi.yaml` with `POSTGRES_HOST=127.0.0.1 POSTGRES_PORT=55432 .venv/Scripts/python.exe manage.py spectacular --file openapi.yaml --validate --fail-on-warn`.
- Backend tests: `POSTGRES_HOST=127.0.0.1 POSTGRES_PORT=55432 .venv/Scripts/python.exe -m pytest -q -p no:cacheprovider <files>` from `backend/`. Never run two pytest sessions at once.
- Frontend tests from PowerShell in `frontend/`: `npx vitest run <file>`, `npx tsc -b --noEmit`, `npx eslint src`.
- Update `docs/CHANGELOG.md`, `docs/TASKS.md`, `docs/USER_GUIDE.md` and `docs/ADMIN_GUIDE.md` in the task that changes behaviour.
- Commit messages end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Commit and push to `main` after each task.
- No new dependencies. Django's `django.core.mail` SMTP backend is used for email.

## Review Focus

1. **Two syncs within the same hour** (a scheduled sync followed by Sync now) must not together exceed the hourly allowance of an endpoint. The second run reads only what is left. *Test:* Task 1 `test_allowance_is_shared_by_runs_in_the_same_hour`.
2. **Schedule times across midnight and DST:** with times 06:00/13:00/19:00 (Asia/Nicosia), a dispatch at 20:00 local schedules 06:00 the next day, and the last Sunday of March still yields 06:00 local. *Test:* Task 2 `test_next_slot_wraps_to_tomorrow` and `test_next_slot_keeps_local_time_across_dst`.
3. **A customer with no approved custom field names** must show custom fields as "not enabled", not "0 of 961 read". *Test:* Task 3 `test_coverage_marks_disabled_kinds`.
4. **The SMTP password is blank on update** (an admin edits only the host): the stored password is kept and never echoed back. *Test:* Task 5 `test_blank_password_keeps_the_stored_one`.
5. **SMTP test fails** (bad host or refused): the API returns 400 with a plain reason and no password or stack trace, and the failure is audited. *Test:* Task 5 `test_send_test_reports_failure_without_secrets`.

---

### Task 1: Per-hour detail allowances instead of per-sync caps

**Files:**
- Create: `backend/apps/integrations/allowance.py`
- Modify: `backend/apps/integrations/sync.py` (the four `remaining = max(0, … - run.…_requested)` lines at ~478, ~510, ~568, ~591)
- Modify: `backend/apps/integrations/models.py:84-103` (the four `*_budget` fields: help_text "per hour", default 3000)
- Modify: `backend/apps/integrations/connect.py:30` (`DEFAULT_BUDGET = 3000`)
- Create: migration `backend/apps/integrations/migrations/00xx_hourly_detail_allowance.py` (alter fields + data migration)
- Modify: `frontend/src/features/admin/EditIntegrationForm.tsx:72` and the other three budget labels: "… / sync" → "… per hour"
- Test: `backend/tests/test_detail_allowance.py`

**Interfaces:**
- Produces: `allowance.remaining(run: SyncRun, kind: str) -> int`, where `kind` is one of `"installed_updates" | "applied_policies" | "notifications" | "custom_fields"`. Also `allowance.KIND_FIELDS: dict[str, tuple[str, str]]` (kind → (budget field on IntegrationInstance, counter field on SyncRun)).

- [ ] **Step 1: Write the failing tests** in `backend/tests/test_detail_allowance.py`. Use the existing `world` fixture and create `SyncRun` rows directly.

```python
def test_allowance_is_shared_by_runs_in_the_same_hour(world): ...
    # instance.custom_fields_budget = 100; an earlier run of the same instance started 20 min ago with
    # custom_fields_requested=70; current run started now with 10 -> remaining(current, "custom_fields") == 20
def test_runs_older_than_an_hour_do_not_count(world): ...
    # earlier run started 61 min ago with 100 requested -> remaining == 100 - current run's own count
def test_zero_budget_disables_the_kind(world): ...
    # budget 0 -> remaining == 0
def test_all_due_devices_are_read_in_one_sync(world, synced): ...
    # with default budgets (3000) and fixture devices, after one sync every current device has a
    # collected AppliedPolicyObservation (none left "not_requested")
def test_migration_raises_small_budgets(): ...
    # call the data-migration function on an instance with budget 100 -> 3000; 0 stays 0
```

- [ ] **Step 2: Run them.** `pytest tests/test_detail_allowance.py`. Expected: FAIL (`apps.integrations.allowance` missing).
- [ ] **Step 3: Implement `remaining(run, kind) -> int`** in `allowance.py`: the instance budget minus the sum of the kind's `SyncRun` counter over runs of the same `integration_instance` with `started_at >= now - 1h` (this includes the current run), never below 0. Replace the four `remaining = …` lines in `sync.py` with `allowance.remaining(run, "<kind>")`. Set the model defaults and `DEFAULT_BUDGET` to 3000 and the help_texts to "Max per-device … calls per hour for this VSA X endpoint (0 = disabled). Documented limit 3,600/hour; keep ≤ 3,000." Write a migration that alters the fields and runs `RunPython(raise_small_budgets, migrations.RunPython.noop)`: every budget between 1 and 2999 becomes 3000; 0 stays 0. Rename the four frontend labels.
- [ ] **Step 4: Run** `pytest tests/test_detail_allowance.py tests/test_sync.py tests/test_patch_policies.py tests/test_patch_policy_status.py`. Expected: PASS. If an existing test asserts per-sync budget behaviour, update its expectation to the hourly rule and note it in the commit body.
- [ ] **Step 5: Regenerate openapi** (help_text changes) and run ruff. Update ADMIN_GUIDE: "budgets are now per hour per endpoint; existing values 1–2999 were raised to 3000 by migration; set 0 to disable". Add a CHANGELOG entry `DSF-01`. Commit `feat(sync): read all due devices each sync, hourly per-endpoint allowance (DSF-01)` and push.

---

### Task 2: Fixed-time sync schedules (2–3 a day)

**Files:**
- Create: `backend/apps/integrations/schedule_times.py`
- Modify: `backend/apps/integrations/models.py:309-326` (`SyncSchedule.times = models.JSONField(default=list, blank=True)`)
- Modify: `backend/config/settings.py` (`PORTAL_TIME_ZONE = env("PORTAL_TIME_ZONE", "Asia/Nicosia")`, plus `DEFAULT_SYNC_TIMES = ["06:00", "13:00", "19:00"]`)
- Modify: `backend/apps/reporting/scheduling.py:147-165` (`dispatch_due_sync_schedules` uses times when set)
- Modify: `backend/apps/integrations/views.py` (SyncScheduleSerializer: `times` field + validation; `perform_create` / `perform_update` compute `next_run_at` from times)
- Create: migration (add field; data migration sets `times = DEFAULT_SYNC_TIMES` on every schedule whose `times` is empty)
- Modify: `frontend/src/features/admin/SyncSchedulesPanel.tsx` (edit times: up to 6 `HH:MM` inputs, add/remove; the interval is shown only when times is empty)
- Test: `backend/tests/test_sync_times.py`, `frontend/src/features/syncSchedules.test.tsx` (extend)

**Interfaces:**
- Produces: `schedule_times.next_slot(times: list[str], after: datetime, tz: str = settings.PORTAL_TIME_ZONE) -> datetime` (aware UTC). Also `schedule_times.validate(times: list[str]) -> list[str]`, which returns the times sorted and de-duplicated and raises `ValidationError` on a bad value, an empty list, or more than 6 entries.

- [ ] **Step 1: Write failing tests.**

```python
def test_next_slot_same_day(): # after 10:00 Nicosia, times 06:00/13:00/19:00 -> 13:00 Nicosia same day
def test_next_slot_wraps_to_tomorrow(): # after 20:00 Nicosia -> 06:00 next day
def test_next_slot_keeps_local_time_across_dst(): # after 2027-03-27 20:00 Nicosia -> 2027-03-28 06:00 Nicosia (UTC+3)
def test_validate_rejects_bad_times(): # "25:00", "6pm", [], 7 entries -> ValidationError; ["13:00","06:00","06:00"] -> ["06:00","13:00"]
def test_dispatch_uses_times(world): # schedule with times, next_run_at in the past -> after dispatch, next_run_at == next_slot(times, now)
def test_migration_sets_default_times(): # schedule with times [] -> DEFAULT_SYNC_TIMES
def test_api_saves_times_and_audits(world): # super admin PATCH {"times": ["07:00","18:00"]} -> 200, next_run_at == next_slot, audit metadata has times
```

- [ ] **Step 2: Run them.** Expected: FAIL (module/field missing).
- [ ] **Step 3: Implement** with `zoneinfo.ZoneInfo`. To find the next slot, build local candidates for today and tomorrow and pick the first after `after`. In `dispatch_due_sync_schedules`, when `locked.times` is set, use `next_slot(locked.times, now)`; otherwise keep the interval logic unchanged. In `SyncScheduleSerializer`, add `times` (validated) and put it in the audit metadata. Frontend: in the panel, list the times as chips with remove buttons, plus an "Add time" input of type `time`; save via the existing PATCH.
- [ ] **Step 4: Run** `pytest tests/test_sync_times.py tests/test_sync.py tests/test_sync_setup.py` and `npx vitest run src/features/syncSchedules.test.tsx`. Expected: PASS.
- [ ] **Step 5: Regenerate openapi**, run ruff, run tsc/eslint. Update ADMIN_GUIDE: the times, `PORTAL_TIME_ZONE`, and that existing schedules got the default times. Update USER_GUIDE (Sync schedules). CHANGELOG `DSF-02`. Commit `feat(sync): fixed daily sync times (DSF-02)` and push.

---

### Task 3: Data-coverage API

**Files:**
- Create: `backend/apps/integrations/coverage.py`, `backend/apps/integrations/coverage_views.py`
- Modify: `backend/apps/integrations/urls.py` (customer route `data-coverage`), following how other customer routes are registered (see `backend/apps/inventory/urls.py`)
- Test: `backend/tests/test_data_coverage.py`

**Interfaces:**
- Produces: `coverage.summary(customer) -> dict`, exposed as `GET /api/v1/customers/{id}/data-coverage/`:

```json
{"devices": 961,
 "last_sync": {"state": "completed", "ended_at": "…", "requested_by": "…|system"} | null,
 "next_sync_at": "…" | null,
 "kinds": {"installed_updates|applied_policies|notifications|custom_fields":
   {"enabled": true, "read": 940, "carried_forward": 12, "failed": 3, "never_read": 6,
    "oldest_read_at": "…" | null, "complete": false}},
 "complete": false}
```

- **Definitions:**
  - `read` = devices whose current-generation row is collected;
  - `carried_forward` = devices with a carried-forward row;
  - `failed` = devices with a failed row;
  - `never_read` = devices − read − carried_forward − failed;
  - `complete` = `never_read == 0 and failed == 0`.
  - `enabled` = the instance budget > 0, and for `custom_fields` also at least one approved field name (`details.approved_field_keys`). Disabled kinds report `enabled: false` and are left out of the top-level `complete`.
  - **Sources:** `PatchObservation.installed_status`, `AppliedPolicyObservation.status`, `DeviceDetailFetch.status` (kind = notifications | custom_fields), for current observations (`apps.inventory.queries.current_observations`).
  - `oldest_read_at` = the minimum of `installed_collected_at` / `collected_at` over read and carried-forward rows.

- [ ] **Step 1: Write failing tests:**
  - `test_coverage_counts_each_kind(world, synced)`: totals add up to `devices`, and the fixture-collected kinds give `read > 0`.
  - `test_coverage_marks_disabled_kinds(world, synced)`: no approved names → `custom_fields.enabled is False`, and the top-level `complete` ignores it.
  - `test_coverage_counts_never_read(world, synced)`: delete one device's applied-policy row → `never_read == 1`, `complete is False`.
  - `test_coverage_is_customer_scoped(world)`: `engineer_b` gets 404 for customer A; `viewer_a` gets 200.
  - `test_next_sync_at_comes_from_the_schedule(world)`.
- [ ] **Step 2: Run.** Expected: FAIL (404 / import error).
- [ ] **Step 3: Implement** `summary` with one aggregate query per kind (Count with filters) over current observations, and a `ViewSet` with `CustomerScopedMixin` and `customer_capability = Cap.CUSTOMER_READ`, `@extend_schema(responses={200: OpenApiTypes.OBJECT})`. `last_sync` is the customer's latest `SyncRun`; `next_sync_at` is the earliest enabled `SyncSchedule.next_run_at` among the customer's approved mappings.
- [ ] **Step 4: Run** `pytest tests/test_data_coverage.py tests/test_auth.py`. Expected: PASS (the auth test checks the new route rejects anonymous requests).
- [ ] **Step 5: Regenerate openapi**, run ruff. CHANGELOG `DSF-03`. Commit `feat(sync): data-coverage API per detail kind (DSF-03)` and push.

---

### Task 4: Coverage shown on pages + Admin "Data coverage" (numbers check)

**Files:**
- Create: `frontend/src/components/CoverageNote.tsx`
- Create: `frontend/src/features/admin/DataCoveragePanel.tsx`
- Modify: `frontend/src/features/admin/AdminPage.tsx:406-411` (new tab `{ id: "data-coverage", label: "Data coverage" }`)
- Modify: the patch policy pages under `frontend/src/features/policies/` (the Policy status and Patch policies overview components) to render `<CoverageNote customer={customer} kind="applied_policies" />` above their counts
- Modify: `frontend/src/features/groups/PlacementMoves.tsx` (replace its local `Coverage` with `<CoverageNote kind="custom_fields" />`, keeping the plan's own `coverage` numbers in the placement test only if still used)
- Modify: `frontend/src/lib/types.ts` (type `DataCoverage`)
- Test: `frontend/src/features/dataCoverage.test.tsx`

**Interfaces:**
- Consumes: Task 3 `GET /customers/{id}/data-coverage/`.
- Produces: `CoverageNote({ customer: Customer; kind: "installed_updates" | "applied_policies" | "notifications" | "custom_fields" })`. It renders nothing when the kind is complete or disabled. Otherwise it shows an amber status line: `"Patch policies read for {read + carried_forward} of {devices} devices · {never_read} not read yet · {failed} failed. Totals are incomplete until the next sync finishes."`, followed by a **Sync now** button (shown only with the `customer.sync` capability) that posts to `/customers/{id}/sync-runs/`. Kind labels: Installed updates, Patch policies, Notifications, Custom fields.

- [ ] **Step 1: Write failing vitest tests:**
  - "shows how many devices were read when incomplete" (mock coverage with `never_read: 21`, then assert the text "read for 940 of 961 devices");
  - "renders nothing when complete";
  - "Data coverage tab lists every kind with read / carried forward / failed / never read and oldest read";
  - "Sync now posts sync-runs".
- [ ] **Step 2: Run** `npx vitest run src/features/dataCoverage.test.tsx`. Expected: FAIL.
- [ ] **Step 3: Implement.** `DataCoveragePanel` has a customer select (the existing customer list pattern in AdminPage). It shows a table with rows = kinds and columns Enabled, Read, Carried forward, Failed, Never read, Oldest read, Complete (✓/✕ icon + text); last sync and next sync above it; and a Sync now button.
- [ ] **Step 4: Run** that vitest file plus `src/features/placementMoves.test.tsx`, `src/features/policyStatus.test.tsx` and `src/features/policies.test.tsx`, then `npx tsc -b --noEmit` and `npx eslint src`. Expected: PASS.
- [ ] **Step 5:** Update USER_GUIDE ("Data coverage" and the coverage note). CHANGELOG `DSF-04`. TASKS: add DSF-01…05 under a new "Redesign stage 1" heading. Commit `feat(ux): show data coverage on pages and in Admin (DSF-04)` and push.

---

### Task 5: SMTP settings (backend)

**Files:**
- Create: `backend/apps/core/models.py` (`SmtpSettings`; core has no models yet), migration `backend/apps/core/migrations/0001_smtp_settings.py`
- Modify: `backend/apps/integrations/secrets.py` (add `encrypt_secret(purpose: str, value: str) -> str` and `decrypt_secret(purpose: str, ciphertext: str) -> str`; the plaintext JSON binds `purpose`)
- Create: `backend/apps/core/email.py`, `backend/apps/core/smtp_views.py`
- Modify: `backend/apps/core/urls.py` (route `system/smtp/`, plus `system/smtp/test/`)
- Test: `backend/tests/test_smtp_settings.py`

**Interfaces:**
- **Model:** `SmtpSettings` is a singleton (`pk=1`), with fields:
  - `enabled` (bool, default False);
  - `host` (CharField 253);
  - `port` (PositiveInteger, default 587, 1–65535);
  - `security` (choices `starttls`, `ssl`; default `starttls`);
  - `username` (CharField 254, blank);
  - `password_ciphertext` (TextField, blank, `editable=False`);
  - `from_address` (EmailField);
  - `updated_by` (FK user, SET_NULL);
  - `updated_at`.
- **API (super admin only, `IsSystemAdmin`):**
  - `GET /api/v1/system/smtp/` → `{enabled, host, port, security, username, from_address, has_password, updated_at, updated_by}`. The password is never included.
  - `PATCH /api/v1/system/smtp/` (same singleton pattern as `/report-branding/`) with the same fields plus an optional write-only `password`. A blank or missing password keeps the stored one; `"clear_password": true` removes it. Audit action `system.smtp_saved` with metadata = the changed field names only.
  - `POST /api/v1/system/smtp/test/` sends "Odyssey VSA test email" to `request.user.email` → `{sent: true}` or 400 `{detail: "<plain reason>"}`. Audit action `system.smtp_tested` with outcome success/failure and metadata `{reason}`, where the reason is the exception class name plus a short safe text with no password.
- **Produces:** `email.send_portal_email(to: list[str], subject: str, body: str) -> None`. It raises `EmailNotConfigured` when not enabled, and otherwise uses `django.core.mail.get_connection("django.core.mail.backends.smtp.EmailBackend", host=…, port=…, username=…, password=decrypt_secret("smtp", …), use_tls=security=="starttls", use_ssl=security=="ssl", timeout=15)`. Stage 8 uses this.

- [ ] **Step 1: Write failing tests:**
  - `test_only_super_admin_reads_and_saves(world)` (admin_a 403/404);
  - `test_save_encrypts_password_and_never_returns_it(world)` (the ciphertext ≠ plaintext and decrypts back; the GET body has no `password` key and contains no plaintext anywhere);
  - `test_blank_password_keeps_the_stored_one(world)`;
  - `test_security_must_be_tls(world)` (`"none"` → 400);
  - `test_send_test_uses_tls_and_reports_success(world, settings)` (patch `get_connection` to a locmem-like stub, then assert `use_tls` True and the recipient is the admin's email);
  - `test_send_test_reports_failure_without_secrets(world)` (the stub raises `smtplib.SMTPAuthenticationError`; expect 400, the response and audit metadata do not contain the password, and the audit outcome is `failure`);
  - `test_audit_metadata_never_contains_password(world)`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement** model, secrets helpers (reuse `_cipher()`), serializer with `password = CharField(write_only=True, required=False, allow_blank=True)`, views, and `send_portal_email`. Catch `(smtplib.SMTPException, OSError, ssl.SSLError)` in the test endpoint.
- [ ] **Step 4: Run** `pytest tests/test_smtp_settings.py tests/test_auth.py`. Expected: PASS.
- [ ] **Step 5: Regenerate openapi**, run ruff. ADMIN_GUIDE: SMTP section (TLS required, password encrypted with `CONNECTOR_ENCRYPTION_KEY`, the firewall must allow the relay). CHANGELOG `DSF-05`. Commit `feat(admin): SMTP settings with encrypted password and test send (DSF-05)` and push.

---

### Task 6: SMTP settings (frontend)

**Files:**
- Create: `frontend/src/features/admin/SmtpPanel.tsx`
- Modify: `frontend/src/features/admin/AdminPage.tsx` (tab `{ id: "email", label: "Email (SMTP)" }`, super admin only, like the other system tabs)
- Test: `frontend/src/features/smtpSettings.test.tsx`

**Interfaces:**
- Consumes: Task 5 API (GET / PATCH / POST test) via the existing `api.get`, `api.patch` and `api.post`. Follow `BrandingPanel.tsx` for the singleton form pattern.

- [ ] **Step 1: Write failing tests:**
  - "loads settings and shows 'Password saved' without revealing it";
  - "saving sends only changed fields and an empty password keeps the old one" (assert the body has no `password` key when the field is empty);
  - "Send test email shows success / the error reason".
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.** The form has fields Enabled, Host, Port, Security (STARTTLS / SSL-TLS), Username, Password (placeholder "Saved – leave empty to keep" when `has_password`), From address, plus Save and Send test email. The help text says TLS is required and the test goes to your own address.
- [ ] **Step 4: Run** the vitest file, then tsc and eslint. Expected: PASS.
- [ ] **Step 5:** USER_GUIDE/ADMIN_GUIDE (where to set email). Commit `feat(ux): Email (SMTP) settings tab (DSF-06)` and push. Then run the **full** backend suite and full vitest once, and record the results in the CHANGELOG entry.

---

**Out of scope for this plan (spec §7.2):** using global rules + scopes to read patch policy assignments in bulk. Those routes are not live-validated, and this plan only makes the per-device read complete. Investigate them separately with live access.
