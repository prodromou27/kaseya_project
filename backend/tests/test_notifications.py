"""NTF-01: status updates (bell) from syncs, jobs, approvals and new issues. Fixture-based - NOT live."""

from __future__ import annotations

import pytest

from apps.alerts import notify
from apps.alerts.models import Alert, NotificationPreference
from apps.audit.services import record_event

pytestmark = pytest.mark.django_db
PREFS = "/api/v1/notification-preferences/"


def follow(user, *kinds):
    NotificationPreference.objects.update_or_create(user=user, defaults={"follows": list(kinds)})


def titles(user, kind=None):
    qs = Alert.objects.filter(user=user)
    if kind:
        qs = qs.filter(kind=kind)
    return list(qs.values_list("title", flat=True))


def sync_event(world, action, customer=None):
    record_event(
        action=action,
        outcome="failure" if action != "sync.completed" else "success",
        actor_label="system:sync",
        customer=customer or world.customer_a,
        target_type="sync_run",
        target_id="r1",
        metadata={"error_code": "vendor_unavailable"},
    )


def test_sync_failure_notifies_followers_with_access(world):
    follow(world.viewer_a, "sync_failed")
    sync_event(world, "sync.failed")
    assert titles(world.viewer_a, "sync_failed") == ["Sync failed for ACME"]
    # Defaults include sync_failed: the engineer of A is told too; B's engineer and the outsider are not.
    assert titles(world.engineer_a, "sync_failed")
    assert not titles(world.engineer_b) and not titles(world.outsider)
    alert = Alert.objects.get(user=world.viewer_a)
    assert alert.customer_id == world.customer_a.id and alert.link == "/"


def test_repeated_sync_failure_notified_once(world):
    follow(world.viewer_a, "sync_failed")
    sync_event(world, "sync.failed")
    sync_event(world, "sync.paused")
    assert len(titles(world.viewer_a)) == 1
    sync_event(world, "sync.completed")  # not followed, but it re-arms the failure notice
    sync_event(world, "sync.failed")
    assert len(titles(world.viewer_a, "sync_failed")) == 2


def test_sync_completed_only_for_followers(world):
    follow(world.viewer_a, "sync_completed")
    sync_event(world, "sync.completed")
    assert titles(world.viewer_a) == ["Sync finished for ACME"]
    assert not titles(world.engineer_a)  # not followed by default


def test_no_notification_without_access(world):
    from apps.customers.models import CustomerMembership

    follow(world.viewer_a, "sync_failed")
    CustomerMembership.objects.filter(user=world.viewer_a).update(is_active=False)
    sync_event(world, "sync.failed")
    assert not titles(world.viewer_a)


def test_old_notifications_hidden_after_access_removed(world):
    from apps.customers.models import CustomerMembership

    follow(world.viewer_a, "sync_failed")
    sync_event(world, "sync.failed")
    client = world.client(world.viewer_a)
    assert client.get("/api/v1/alerts/").json()["count"] == 1
    CustomerMembership.objects.filter(user=world.viewer_a).update(is_active=False)
    assert world.client(world.viewer_a).get("/api/v1/alerts/").json()["count"] == 0


def test_approval_recipients(world):
    record_event(
        action="group_move.proposed",
        outcome="success",
        actor=world.engineer_a,
        customer=world.customer_a,
        target_type="group_move_request",
        target_id="p1",
        metadata={},
    )
    assert titles(world.admin_a, "approval_waiting") == ["A group move waits for approval (ACME)"]
    assert not titles(world.engineer_a)  # the requester, and engineers cannot approve
    assert not titles(world.viewer_a)
    record_event(
        action="custom_field.confirmed",
        outcome="success",
        actor=world.engineer_a,
        customer=world.customer_a,
        target_type="custom_field_job",
        target_id="j1",
        metadata={"approval_required": True, "self_approved": False},
    )
    assert len(titles(world.admin_a, "approval_waiting")) == 2
    record_event(
        action="custom_field.confirmed",
        outcome="success",
        actor=world.admin_a,
        customer=world.customer_a,
        target_type="custom_field_job",
        target_id="j2",
        metadata={"approval_required": True, "self_approved": True},
    )
    assert len(titles(world.admin_a, "approval_waiting")) == 2  # nothing waits


def test_job_finished_to_requester(world):
    record_event(
        action="report.generated",
        outcome="success",
        actor=world.engineer_a,
        customer=world.customer_a,
        target_type="report_run",
        target_id="r9",
        metadata={"rows": 3, "report_type": "stale_devices"},
    )
    assert titles(world.engineer_a, "job_finished") == ["Your report is ready (ACME)"]
    assert not titles(world.admin_a)
    record_event(
        action="group_move.execute_failed",
        outcome="failure",
        actor=world.engineer_a,
        customer=world.customer_a,
        target_type="group_move_request",
        target_id="p1",
        metadata={},
    )
    assert "A group move did not complete (ACME)" in titles(world.engineer_a, "job_finished")
    record_event(
        action="group_move.execute_started",
        outcome="success",
        actor=world.engineer_a,
        customer=world.customer_a,
        target_type="group_move_request",
        target_id="p1",
        metadata={},
    )
    assert len(titles(world.engineer_a, "job_finished")) == 2


def test_unfollowed_kind_not_created(world):
    follow(world.engineer_a)  # follows nothing
    record_event(
        action="report.generated",
        outcome="success",
        actor=world.engineer_a,
        customer=world.customer_a,
        target_type="report_run",
        target_id="r9",
        metadata={},
    )
    assert not titles(world.engineer_a)


def test_new_issues_after_sync(world, monkeypatch):
    from apps.alerts import issues

    follow(world.viewer_a, "new_issues")
    monkeypatch.setattr(issues, "cached_counts", lambda customer: {"low_disk": 3, "no_group": 0})
    assert notify.new_issues(world.customer_a) == 1
    assert titles(world.viewer_a, "new_issues") == ["New alert for ACME: Low disk space (3 devices)"]
    assert notify.new_issues(world.customer_a) == 0  # already known: no repeat
    assert not titles(world.engineer_a)


def test_notify_errors_do_not_break_audit(world, monkeypatch):
    def boom(event):
        raise RuntimeError("x")

    monkeypatch.setattr(notify, "on_event", boom)
    event = record_event(action="sync.failed", outcome="failure", customer=world.customer_a)
    assert event.pk


def test_preferences_api(world):
    client = world.client(world.viewer_a)
    body = client.get(PREFS).json()
    assert set(body["follows"]) == set(notify.DEFAULT_FOLLOWS)
    assert body["email_digest"] is False and body["email_available"] is False
    assert {k["key"] for k in body["kinds"]} == set(notify.KINDS)
    resp = client.patch(PREFS, {"follows": ["sync_completed"], "email_digest": True}, format="json")
    assert resp.status_code == 200 and resp.json()["follows"] == ["sync_completed"]
    assert NotificationPreference.objects.get(user=world.viewer_a).email_digest is True
    assert client.patch(PREFS, {"follows": ["nope"]}, format="json").status_code == 400
    from rest_framework.test import APIClient

    assert APIClient().get(PREFS).status_code in (401, 403)


# --- final review fixes ---------------------------------------------------------------------------------------------


def test_direct_move_is_not_an_approval(world):
    record_event(
        action="group_move.proposed",
        outcome="success",
        actor=world.engineer_a,
        customer=world.customer_a,
        target_type="group_move_request",
        target_id="p1",
        metadata={"direct": True},
    )
    assert not titles(world.admin_a, "approval_waiting")


def test_failure_latch_is_per_source(world):
    follow(world.viewer_a, "sync_failed")

    def ev(action, mapping):
        record_event(
            action=action,
            outcome="failure",
            customer=world.customer_a,
            target_type="sync_run",
            target_id="r",
            metadata={"mapping": mapping},
        )

    ev("sync.failed", "m1")
    ev("sync.completed", "m2")  # another source of the same customer succeeds
    ev("sync.failed", "m1")
    assert len(titles(world.viewer_a, "sync_failed")) == 1
    ev("sync.failed", "m2")  # a different source failing is news
    assert len(titles(world.viewer_a, "sync_failed")) == 2


def test_pause_is_not_announced(world):
    follow(world.viewer_a, "sync_failed")
    sync_event(world, "sync.paused")
    assert not titles(world.viewer_a)


def test_new_issue_announced_even_after_dashboard_view(world, monkeypatch):
    from apps.alerts import issues

    follow(world.viewer_a, "new_issues")
    monkeypatch.setattr(issues, "cached_counts", lambda customer: {"low_disk": 3})
    issues.compute(world.customer_a, world.viewer_a)  # someone opens the dashboard first
    assert notify.new_issues(world.customer_a) == 1
    assert notify.new_issues(world.customer_a) == 0


def test_cf_approval_not_sent_to_job_creator(world, monkeypatch):
    monkeypatch.setattr(notify, "_job_creator", lambda target_id: world.admin_a.pk)
    record_event(
        action="custom_field.confirmed",
        outcome="success",
        actor=world.engineer_a,
        customer=world.customer_a,
        target_type="custom_field_job",
        target_id="j1",
        metadata={"approval_required": True, "self_approved": False},
    )
    assert not titles(world.admin_a, "approval_waiting")


# --- recipients in a fixed number of queries ------------------------------------------------------------------------


def test_bulk_capabilities_match_single_user_check(world):
    from django.contrib.auth import get_user_model

    from apps.accounts.scope import capabilities_for_customer, customer_capabilities_for_users

    users = list(get_user_model().objects.all())
    for customer in (world.customer_a, world.customer_b):
        bulk = customer_capabilities_for_users(users, customer.pk)
        for u in users:
            fresh = get_user_model().objects.get(pk=u.pk)
            assert bulk.get(u.pk, frozenset()) == capabilities_for_customer(fresh, customer.pk), (u.email, customer)


def test_recipients_query_count_does_not_grow_with_members(world):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    from .factories import MembershipFactory, UserFactory, role

    def count():
        with CaptureQueriesContext(connection) as ctx:
            notify.recipients(world.customer_a, "sync_failed")
        return len(ctx.captured_queries)

    before = count()
    for i in range(15):
        MembershipFactory(
            customer=world.customer_a, user=UserFactory(email=f"extra{i}@example.test"), role=role("viewer")
        )
    after = count()
    assert after == before, (before, after)
    assert len(notify.recipients(world.customer_a, "sync_failed")) >= 15


# --- remaining review improvements ----------------------------------------------------------------------------------


def test_batch_items_are_quiet_and_summarised(world, monkeypatch):
    from apps.inventory.models import GroupMoveBatch

    from .factories import MembershipFactory, UserFactory, role

    batch = GroupMoveBatch.objects.create(
        customer=world.customer_a, requested_by=world.admin_a, mode="suggest", origin="manual", reason="tidy"
    )
    with notify.quiet():
        for i in range(3):
            record_event(
                action="group_move.proposed",
                outcome="success",
                actor=world.admin_a,
                customer=world.customer_a,
                target_type="group_move_request",
                target_id=f"p{i}",
                metadata={},
            )
            record_event(
                action="group_move.execute_succeeded",
                outcome="success",
                actor=world.admin_a,
                customer=world.customer_a,
                target_type="group_move_request",
                target_id=f"p{i}",
                metadata={},
            )
    assert not Alert.objects.exists()
    monkeypatch.setattr(notify, "_batch_counts", lambda b: {"waiting": 3, "succeeded": 0, "other": 0, "total": 3})
    approver = UserFactory(email="approver2@example.test")
    MembershipFactory(customer=world.customer_a, user=approver, role=role("admin"))
    record_event(
        action="group_move.batch_completed",
        outcome="success",
        actor=world.admin_a,
        customer=world.customer_a,
        target_type="group_move_batch",
        target_id=str(batch.id),
        metadata={},
    )
    assert titles(approver, "approval_waiting") == ["3 group moves wait for approval (ACME)"]
    assert not titles(world.admin_a, "approval_waiting")  # the requester
    batch.mode = "move"
    batch.save()
    monkeypatch.setattr(notify, "_batch_counts", lambda b: {"waiting": 0, "succeeded": 2, "other": 1, "total": 3})
    record_event(
        action="group_move.batch_failed",
        outcome="success",
        actor=world.admin_a,
        customer=world.customer_a,
        target_type="group_move_batch",
        target_id=str(batch.id),
        metadata={},
    )
    assert titles(world.admin_a, "job_finished") == ["Your batch of group moves stopped: 2 of 3 moved (ACME)"]


def test_returning_issue_not_announced_again_within_a_week(world, monkeypatch):
    from apps.alerts import issues

    follow(world.viewer_a, "new_issues")
    counts = {"low_disk": 3}
    monkeypatch.setattr(issues, "cached_counts", lambda customer: dict(counts))
    assert notify.new_issues(world.customer_a) == 1
    counts.clear()
    assert notify.new_issues(world.customer_a) == 0  # gone
    counts["low_disk"] = 2
    assert notify.new_issues(world.customer_a) == 0  # back the next day: not news
    assert len(titles(world.viewer_a, "new_issues")) == 1
