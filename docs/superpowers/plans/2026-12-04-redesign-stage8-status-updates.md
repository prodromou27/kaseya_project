# Stage 8: Status updates Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The bell lists new alerts, finished and failed syncs, finished jobs and approvals waiting; each user chooses what they follow; a daily email digest when SMTP is set up.

**Architecture:** The existing per-user `alerts.Alert` rows (OPS-04 watch alerts) become the bell's feed. A new `apps/alerts/notify.py` turns audit events the portal already records (`record_event`) into `Alert` rows for the users who follow that kind and may see the customer, so every job type is covered from one place without touching each job. New computed issues are raised after a sync publishes. A per-user `NotificationPreference` holds the followed kinds and the digest choice; a Celery beat task sends the digest through `apps.core.email.send_portal_email`.

**Tech Stack:** Django/DRF, Celery beat, React/TS, TanStack Query.

**Spec:** docs/superpowers/specs/2026-12-03-portal-redesign-design.md §8.8, §11.1

## Global Constraints

- Customer scoping on every record, queryset, export, job and audit event: a notification is only created for a user with `customer.read` on its customer, and the list keeps filtering by readable customers.
- No secrets, tokens or auth headers in notifications, emails or logs. TLS for SMTP is already enforced by `send_portal_email`.
- Scheduled reports stay in-portal only (DEC-09): emails carry titles and links, never report files or rows.
- Fixture-based tests are never described as live testing. VSA X stays read-only (nothing here calls VSA X).
- Every API change regenerates `backend/openapi.yaml`; `ruff check apps tests` before each commit; CHANGELOG, TASKS, USER_GUIDE, ADMIN_GUIDE updated per slice; migrations additive with rollback in ADMIN_GUIDE.

## Review Focus

1. **A user who lost access** to a customer (membership removed, customer disabled) gets no new notifications for it and does not see old ones (the list filters by readable customers). Test in NTF-01 `test_no_notification_without_access`.
2. **Approvals go only to people who can approve** (group-move approve / custom-field approve capability) and never to the requester. Test `test_approval_recipients`.
3. **A notification failure never breaks the action** that recorded the audit event (sync publish, job finish). Test `test_notify_errors_do_not_break_audit`.
4. **The digest never sends when SMTP is off**, sends each notification at most once, and leaves out customers the user can no longer read. Tests in NTF-02.
5. **A sync that keeps failing** does not flood the bell: one failed-sync notification per customer per user until a sync succeeds again. Test `test_repeated_sync_failure_notified_once`.

---

### Task 1 (NTF-01): Follow preferences and notifications from events

**Files:**
- Modify: `backend/apps/alerts/models.py` (`NotificationPreference`; `Alert.emailed_at`), migration `alerts 00NN_notifications`.
- Create: `backend/apps/alerts/notify.py`, `backend/apps/alerts/notify_views.py`.
- Modify: `backend/apps/audit/services.py` (`record_event` calls `notify.on_event(event)` inside `try/except`, logged), `backend/apps/integrations/sync.py` (after `evaluate_customer`: `notify.new_issues(customer)`), `backend/apps/alerts/issues.py` (extract `sync_states(customer) -> list[str]` new keys from `compute`), `backend/apps/alerts/urls.py`.
- Test: `backend/tests/test_notifications.py`.

**Interfaces:**
- `KINDS = ("new_issues", "sync_completed", "sync_failed", "job_finished", "approval_waiting", "report_delivered")`; `DEFAULT_FOLLOWS = {"sync_failed", "job_finished", "approval_waiting", "report_delivered"}`.
- `NotificationPreference(user 1:1, follows: list[str], email_digest: bool=False, last_digest_at)`.
- `recipients(customer, kind, cap=None, only=None, exclude=None) -> list[User]`: active members of the customer and super admins, with `customer.read` (and `cap`), following `kind`.
- Event mapping in `on_event`: `sync.completed` → sync_completed (readers; only when the previous run of that customer failed also clears the failure latch); `sync.failed`/`sync.paused` → sync_failed (once until the next success); `report.generated` success with an actor → job_finished to the actor; `custom_field.execution_finished` → job_finished to the job's creator; `group_move.execute_<state>` (not `started`) → job_finished to the actor; `onboarding.run_completed` → job_finished to the actor; `group_move.proposed` → approval_waiting to `customer.group_move.approve` holders except the actor; `custom_field.confirmed` with `approval_required` and not `self_approved` → approval_waiting to `customer.custom_field.approve` holders except the actor; scheduled delivery (`report.schedule_delivered`, added in `execute_slot`) → report_delivered to the allowed recipients.
- API: `GET/PATCH /api/v1/notification-preferences/` → `{follows, email_digest, email_available, kinds: [{key, label, description}]}`; unknown kinds 400.

- [ ] Step 1: failing tests: sync failure notifies a follower reader once (and again after a success then failure); no notification without access; approvals to approvers only, not the requester; job finished to the requester; preferences default/patch/unknown kind 400; new issues after a sync for followers; notify error does not break `record_event`.
- [ ] Step 2: run, expect FAIL. Step 3: implement. Step 4: run, PASS; openapi; ruff.
- [ ] Step 5: commit `feat(alerts): follow status updates from syncs, jobs and approvals (NTF-01)`.

### Task 2 (NTF-02): Daily email digest

**Files:** `backend/apps/alerts/digest.py`, `backend/apps/alerts/tasks.py`, `backend/config/settings.py` (`PORTAL_PUBLIC_URL`, beat `send-notification-digests` hourly), test `backend/tests/test_notification_digest.py`.

**Interfaces:** `send_digests(now=None) -> int` (users emailed). A user is due when `email_digest` and `last_digest_at` is None or ≥ 23 h ago and they have unemailed notifications for readable customers. One email: subject "Portal updates: N new", one line per notification (customer code, title, absolute link from `PORTAL_PUBLIC_URL` or the path). Marks `emailed_at`, sets `last_digest_at`, audits `notification.digest_sent` (count only). SMTP off → returns 0 and changes nothing. A send error leaves the rows unemailed (retried next run) and is logged without the message body.

- [ ] Steps: failing tests (sends once; skips when SMTP off; leaves out unreadable customers; not due within 23 h; error keeps rows) → implement → pass → commit `feat(alerts): daily email digest of status updates (NTF-02)`.

### Task 3 (NTF-03): Bell and "What I follow"

**Files:** `frontend/src/features/alerts/AlertsPage.tsx` (bell becomes a button with a popover: latest 8 updates, unread marked, *Mark all as read*, *See all*; page tabs *Updates*, *What I follow*, *My watches*), `frontend/src/lib/types.ts`, test `frontend/src/features/statusUpdates.test.tsx`; docs.

- [ ] Steps: failing tests (bell shows unread count and lists updates; opening one marks it read and selects its customer; follow checkboxes PATCH; digest checkbox disabled with a note when email is unavailable) → implement → tsc, eslint, header/nav tests → USER_GUIDE "Status updates", ADMIN_GUIDE, CHANGELOG, TASKS → full suites → commit `feat(ux): status updates bell and follow settings (NTF-03)` and push.

## Not in this stage

- Immediate (per-event) emails and report attachments by email (DEC-09 keeps reports in-portal).
- Per-customer follow choices (follows apply to every customer the user can read).
