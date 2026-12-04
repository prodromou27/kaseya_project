"""NTF-02: daily email digest of status updates. Email sending is replaced by a stub - NOT live SMTP."""

from __future__ import annotations

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.alerts import digest
from apps.alerts.models import Alert, NotificationPreference
from apps.audit.models import AuditEvent
from apps.core import email
from apps.core.models import SmtpSettings

pytestmark = pytest.mark.django_db


@pytest.fixture
def outbox(monkeypatch):
    sent: list[tuple[list[str], str, str]] = []
    monkeypatch.setattr(email, "send_portal_email", lambda to, subject, body: sent.append((to, subject, body)))
    return sent


def smtp_on():
    SmtpSettings.objects.update_or_create(
        pk=1, defaults={"enabled": True, "host": "smtp.example.test", "from_address": "portal@example.test"}
    )


def update(world, user, title="Sync failed for ACME", customer=None):
    return Alert.objects.create(
        user=user, customer=customer or world.customer_a, kind="sync_failed", title=title, link="/"
    )


def digest_on(user):
    NotificationPreference.objects.update_or_create(
        user=user, defaults={"follows": ["sync_failed"], "email_digest": True}
    )


def test_sends_once_and_marks_emailed(world, outbox, settings):
    settings.PORTAL_PUBLIC_URL = "https://portal.example.test"
    smtp_on()
    digest_on(world.viewer_a)
    a = update(world, world.viewer_a)
    assert digest.send_digests() == 1
    ((to, subject, body),) = outbox
    assert to == [world.viewer_a.email] and subject == "Portal updates: 1 new"
    assert "ACME" in body and "Sync failed for ACME" in body and "https://portal.example.test/" in body
    a.refresh_from_db()
    assert a.emailed_at is not None
    assert AuditEvent.objects.filter(action="notification.digest_sent").count() == 1
    # Nothing new, and not due again within a day.
    update(world, world.viewer_a, "Second")
    assert digest.send_digests() == 0
    later = timezone.now() + timedelta(hours=24)
    assert digest.send_digests(now=later) == 1 and len(outbox) == 2 and "Second" in outbox[1][2]
    assert "Sync failed for ACME" not in outbox[1][2]


def test_skips_when_smtp_off(world, outbox):
    digest_on(world.viewer_a)
    a = update(world, world.viewer_a)
    assert digest.send_digests() == 0 and not outbox
    a.refresh_from_db()
    assert a.emailed_at is None


def test_only_users_who_chose_the_digest(world, outbox):
    smtp_on()
    update(world, world.viewer_a)
    assert digest.send_digests() == 0 and not outbox


def test_leaves_out_unreadable_customers(world, outbox):
    from apps.customers.models import CustomerMembership

    smtp_on()
    digest_on(world.viewer_a)
    update(world, world.viewer_a)
    CustomerMembership.objects.filter(user=world.viewer_a).update(is_active=False)
    assert digest.send_digests() == 0 and not outbox


def test_send_error_keeps_updates(world, monkeypatch):
    def fail(to, subject, body):
        raise OSError("connection refused")

    monkeypatch.setattr(email, "send_portal_email", fail)
    smtp_on()
    digest_on(world.viewer_a)
    a = update(world, world.viewer_a)
    assert digest.send_digests() == 0
    a.refresh_from_db()
    assert a.emailed_at is None
    assert NotificationPreference.objects.get(user=world.viewer_a).last_digest_at is None


def test_user_without_email_is_skipped(world, outbox):
    smtp_on()
    world.viewer_a.email = ""
    world.viewer_a.save(update_fields=["email"])
    digest_on(world.viewer_a)
    update(world, world.viewer_a)
    assert digest.send_digests() == 0 and not outbox


def test_unfollowed_kinds_left_out(world, outbox):
    smtp_on()
    digest_on(world.viewer_a)  # follows sync_failed only
    update(world, world.viewer_a)
    Alert.objects.create(user=world.viewer_a, customer=world.customer_a, kind="sync_completed", title="Done", link="/")
    assert digest.send_digests() == 1
    assert "Done" not in outbox[0][2] and outbox[0][1] == "Portal updates: 1 new"
