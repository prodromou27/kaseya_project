# Redesign stage 5: Users & permissions and customer delete — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Feature permissions (View / Act / Approve per area) with saved permission sets, user delete/anonymise, and permanent customer delete as a background job.

**Architecture:** Feature levels are a layer *over* the existing `Cap.*` checks: each (feature, level) grants a fixed set of capabilities, and every endpoint keeps its own check. Customer access stays membership-based. A user with a permission set gets the set's capabilities (plus per-user overrides) on every customer they are a member of; a user without one keeps their per-membership role (legacy). Customer delete purges every customer-owned row in a Celery job and leaves a hidden tombstone row so the append-only audit trail keeps its link.

**Tech Stack:** Django/DRF, Postgres (triggers), Celery, React/TS, Vitest, pytest.

**Spec:** `docs/superpowers/specs/2026-12-03-portal-redesign-design.md` §8.7.

## Product-owner decisions (2026-12-04) that override the spec text

- Customer access stays membership-based; permissions apply to every customer the user is a member of (not "all customers by default"). Isolation code and isolation tests are not changed.
- Levels are View / Act / Approve; View is the floor (no "None", no per-area read checks).
- Deleted customer: a hidden tombstone row (status `deleted`, code, name, deleted by/at) keeps the audit link; the audit append-only trigger is untouched.
- Group-move and lifecycle delete guards get a purge-only exception, valid only inside the delete job's transaction for that one customer (transaction-local setting `okp.purge_customer` = the customer id).

## Global Constraints

- Every endpoint keeps a server-side capability check; no permission is shown that the server does not enforce.
- Existing users keep exactly their current capabilities after migration (no silent increase or decrease).
- Users & permissions and customer delete: super administrators only. Every change audited; no secrets in audit metadata.
- Additive migrations with rollback notes in ADMIN_GUIDE; openapi regenerated; ruff; docs per task. Fixture tests are never called live.

## Feature → capability map (the contract; `apps/accounts/features.py`)

Every level includes the levels below it. View of any feature grants `customer.read`.

| Feature key | Label | Act adds | Approve adds |
|---|---|---|---|
| `patching` | Patching | `customer.patching.manage` | — |
| `devices` | Devices | `customer.devices.manage` | — |
| `sites` | Sites & groups | `customer.sites.manage` | — |
| `networks` | Networks | `customer.networks.manage` | — |
| `reports` | Reports | `customer.export` | `customer.audit.read` |
| `group_moves` | Group moves | `customer.group_move.propose` | `customer.group_move.approve` |
| `rings` | Rings | `customer.custom_field.assign` | `customer.custom_field.bulk_assign`, `customer.custom_field.approve` |
| `data_sync` | Data & sync | `customer.sync` | `customer.propose_mappings` |
| `settings` | Customer settings | — | `customer.manage_members` |

Dashboards are not in the map until stage 7 (nothing to enforce yet). The four `*.manage` capabilities replace `customer.manage_exceptions`:
patching = compliance baselines, expected patch policies; devices = health thresholds, custom-field allowlist, servers writes, software exceptions; sites = group settings (`CustomerGroupViewSet` POST); networks = expected subnets.

Built-in sets (exactly today's roles): **Read only** = all View (viewer); **Technician** = reports/data_sync/group_moves/rings Act, rest View (engineer); **Customer administrator** = every feature Approve (admin role). Plus **Senior technician** = Technician with group_moves and rings Approve.

## Review Focus

1. A user's capabilities after migration equal their capabilities before, for every role and `can_export` combination — USR-02 `test_migration_preserves_capabilities`.
2. A permission set never grants access to a customer the user is not a member of — USR-02 `test_set_applies_only_to_member_customers`.
3. Customer purge removes rows of every model with a customer FK for that customer and none for another customer — USR-04 `test_purge_removes_every_customer_owned_row`.
4. The group-move guard still blocks deletes outside the purge, and the purge flag for customer A does not allow deleting customer B's rows — USR-04 `test_guard_exception_is_purge_and_customer_only`.
5. Deleting yourself, the last super administrator, or a non-archived customer, or confirming with the wrong code, is refused — USR-03/USR-04 tests.

---

### Task 1 (USR-01): Split "manage exceptions" into four feature capabilities

**Files:** `apps/accounts/roles.py`; the viewsets listed above (`compliance/views.py`, `patching/policy_views.py`, `inventory/health_views.py`, `inventory/details_views.py`, `servers/views.py`, `software/views.py`, `inventory/views.py` CustomerGroupViewSet, `inventory/network_views.py`); frontend `lib/types.ts` CAP and every `CAP.manageExceptions` use. Test: `tests/test_feature_caps.py`.

- [ ] Failing test `test_each_settings_write_needs_its_feature_cap`: for each of the four areas, a membership whose capabilities contain only that area's cap can write there and gets 404/403 on another area's write (use a test-only role or patch `CustomerMembership.capabilities`). `test_admin_role_has_all_four` and `test_engineer_has_none`.
- [ ] Run → FAIL. Implement: add `CUSTOMER_PATCHING_MANAGE`, `CUSTOMER_DEVICES_MANAGE`, `CUSTOMER_SITES_MANAGE`, `CUSTOMER_NETWORKS_MANAGE`; super_admin and admin roles get all four; remove `CUSTOMER_MANAGE_EXCEPTIONS`; replace each use with the area's cap.
- [ ] Run new test + `test_idor_sweep`, `test_auth`, and the area tests (compliance, policies, health, servers, software, network, groups) → PASS. Frontend: replace the capability name; tsc; affected vitest.
- [ ] Commit `refactor(auth): per-area settings capabilities (USR-01)`.

### Task 2 (USR-02): Features, permission sets and effective capabilities

**Files:** create `apps/accounts/features.py`; models `PermissionSet(id, name unique ≤80, description ≤300, levels JSON {feature: "view"|"act"|"approve"}, builtin bool, created_at, updated_at, updated_by)`; `User.permission_set` FK PROTECT null, `User.permission_overrides` JSON default {}; migration `accounts 000N` (schema + seed four sets + assign: a user whose active memberships all have one role, and for viewers the same `can_export`, gets the matching set — viewer with export gets Read only + override reports=act; anyone else stays legacy); `customers/models.py` `CustomerMembership.capabilities`; `scope.membership_capabilities` (select_related user__permission_set). Test: `tests/test_permission_sets.py`.

**Interfaces:**
- `features.FEATURES: list[tuple[key, label]]`, `LEVELS = ("view","act","approve")`, `capabilities(levels: dict[str,str]) -> frozenset[str]`, `effective_levels(user) -> dict[str,str] | None` (None = legacy), `validate_levels(levels) -> dict` (unknown feature/level → ValueError), `BUILTIN_SETS: dict[name, levels]`.
- `CustomerMembership.capabilities`: `features.capabilities(effective_levels(user))` when not None, else role caps (+ `can_export`).

- [ ] Failing tests: `test_builtin_sets_equal_roles` (Read only == viewer caps, Technician == engineer caps, Customer administrator == admin role caps); `test_overrides_raise_and_lower`; `test_set_applies_only_to_member_customers`; `test_migration_preserves_capabilities` (build users of each role mix before migrating forward with `MigrationExecutor`, compare caps per customer before/after); `test_unknown_feature_rejected`.
- [ ] Implement → PASS; run idor sweep, auth, scope tests.
- [ ] Commit `feat(auth): feature permission sets (USR-02)`.

### Task 3 (USR-03): Users & permissions API, user delete/anonymise

**Files:** `apps/accounts/serializers.py`, `views.py`, `urls.py`; `User.deleted_at` (migration); test `tests/test_users_admin.py`.

**Interfaces:**
- `/api/v1/permission-sets/` CRUD (IsSystemAdmin). Delete refused (400) while users use it; built-ins can be edited, not deleted. Audited `permission_set.created|updated|deleted` (name, changed features).
- `/api/v1/users/` gains `permission_set` (id|null), `permission_overrides`, read-only `effective_levels` (null = legacy) and `customers` ([{id, code, name, role}] active memberships). PATCH audited `user.updated` with changed keys. Deleted users are excluded from the list.
- `POST /api/v1/users/{id}/delete/`: refuses self and the last active super admin (400). Tries a hard delete in a savepoint; on `ProtectedError`/`IntegrityError` anonymises: email `deleted-<id>@deleted.invalid`, display name `Deleted user #<first 8 of id>`, `is_active=False`, unusable password, OIDC issuer/subject null, preferences {}, `permission_set` null, overrides {}, memberships deactivated with `revoked_at`, `deleted_at=now`. Audited `user.deleted` with `{"mode": "removed"|"anonymised"}` (no email). Response `{mode}`.

- [ ] Failing tests: set CRUD + audit + in-use refusal; user PATCH set/overrides changes effective caps; list hides deleted; delete without history removes the row; delete with history anonymises and keeps audit events (actor FK intact); self/last-admin refusal; non-super-admin 403 on all.
- [ ] Implement → PASS; openapi; ruff; auth/idor sweeps.
- [ ] Commit `feat(auth): users & permissions API and user delete (USR-03)`.

### Task 4 (USR-04): Customer delete (purge job and tombstone)

**Files:** `Customer.Status.DELETED` + `deleted_at`, `deleted_by`; `CustomerDeletion(id, customer, requested_by, state queued|running|done|failed, step, done_models, total_models, error, created_at, finished_at)`; migration with trigger replacements for `inventory_guard_group_move` and `software_lifecycle_immutable` allowing DELETE only when `current_setting('okp.purge_customer', true) = OLD.customer_id::text` (reverse restores the originals); `apps/customers/purge.py`, Celery task in `apps/customers/tasks.py`; endpoints `POST /customers/{id}/delete/` `{confirm_code}` and `GET /customers/{id}/deletion/`; scope: deleted customers are never returned (404 for everyone, excluded from every list including super admin). Test `tests/test_customer_delete.py`.

**Interfaces:**
- `purge.customer_models() -> list[Model]`: every concrete model with a FK to `customers.Customer`, except `AuditEvent` and `CustomerDeletion`.
- `purge.purge(deletion_id) -> None`: inside one transaction per pass, `SET LOCAL okp.purge_customer = '<id>'`; delete rows of each model filtered on its customer FK, retrying models blocked by `ProtectedError` on later passes (max passes = number of models); also deletes stored files of the customer's report downloads/exports; updates progress; finally tombstones the customer (status deleted, deleted_at/by, notes cleared) and records `customer.deleted` (`{code, name}`). On failure: state failed with the error class name; data already removed stays removed (documented).
- Request: super admin only; customer must be `archived`; `confirm_code` must equal its code (case-sensitive) else 400; one deletion at a time per customer; audited `customer.delete_requested`.

- [ ] Failing tests: `test_purge_removes_every_customer_owned_row` (sync fixture data into A and B, add a group move, report run, schedule, mapping; purge A; for every model in `customer_models()` no rows for A; B's counts unchanged; audit events for A still present; tombstone hidden from lists and 404 for super admin); `test_delete_requires_archived_and_code`; `test_guard_exception_is_purge_and_customer_only` (raw DELETE of a group move outside purge fails; with flag for A, deleting B's row fails); `test_non_super_admin_cannot_delete`; progress endpoint.
- [ ] Implement → PASS; migrations/restore-check tests; openapi; ruff.
- [ ] Commit `feat(customers): permanent customer delete with tombstone (USR-04)`.

### Task 5 (USR-05): Users & permissions screens

**Files:** `frontend/src/features/admin/UsersPanel.tsx` (moved out of AdminPage and rebuilt), `PermissionSetsPanel.tsx`, `PermissionMatrix.tsx`; AdminPage People & access tabs `users`, `permission-sets`; nav "Users & permissions" matches both; `lib/types.ts`. Test `src/features/usersPermissions.test.tsx`.

- [ ] Failing tests: users table (name, email, permission set or "Per-customer roles", customers, status); edit user: choose set, adjust a feature in the matrix (shows "changed from set"), save PATCH body; disable/enable; delete with typed confirmation shows "removed" or "anonymised"; permission sets: list, create, edit matrix, delete refused message shown; every control labelled; status with icon + text.
- [ ] Implement → PASS; tsc; eslint.
- [ ] Commit `feat(ux): users and permission sets screens (USR-05)`.

### Task 6 (USR-06): Customer delete screen

**Files:** Customers page / customer detail: "Delete permanently" for archived customers (super admin), dialog requiring the code typed, progress view polling `deletion/` until done/failed. Test `src/features/customerDelete.test.tsx`.

- [ ] Failing tests: button only for archived + super admin; confirm disabled until the code matches; POST body; progress then "Deleted" and the customer leaves the list; failure message shown.
- [ ] Implement → PASS; tsc; eslint. Docs: USER_GUIDE (permissions, delete), ADMIN_GUIDE (migrations, rollback, mapping table, purge behaviour), CHANGELOG, TASKS.
- [ ] Commit `feat(ux): permanent customer delete (USR-06)`.
