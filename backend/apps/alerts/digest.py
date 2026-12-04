"""NTF-02: a daily email digest of a user's unread-in-email status updates (titles and links only, never report data).

Sent through the portal SMTP settings (TLS required, certificates verified). When email is off nothing changes, so
the updates go out in the first digest after it is switched on. A send error leaves them for the next run.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from apps.audit.services import record_event

from .models import Alert, NotificationPreference

logger = logging.getLogger(__name__)
DUE_AFTER = timedelta(hours=23)  # daily, with slack for the hourly beat
MAX_LINES = 50


def _readable(user: Any) -> set[Any] | None:
    from apps.accounts.roles import Cap
    from apps.accounts.scope import accessible_customer_ids

    return accessible_customer_ids(user, Cap.CUSTOMER_READ)


def _body(rows: list[Alert]) -> str:
    base = (getattr(settings, "PORTAL_PUBLIC_URL", "") or "").rstrip("/")
    lines = ["New status updates in the portal:", ""]
    for a in rows[:MAX_LINES]:
        link = f"{base}{a.link}" if a.link else ""
        lines.append(f"- [{a.customer.code}] {a.title}" + (f"\n  {link}" if link else ""))
    if len(rows) > MAX_LINES:
        lines.append(f"... and {len(rows) - MAX_LINES} more. Open the bell in the portal to see them all.")
    lines += ["", "You receive this because you chose the daily email digest. Change it under Alerts -> What I follow."]
    return "\n".join(lines)


def send_digests(now: datetime | None = None) -> int:
    """Email every user who is due; returns how many were emailed."""
    from apps.core import email

    from . import notify_views

    if not notify_views.email_available():
        return 0
    now = now or timezone.now()
    due = (
        NotificationPreference.objects.filter(email_digest=True, user__is_active=True)
        .filter(Q(last_digest_at__isnull=True) | Q(last_digest_at__lte=now - DUE_AFTER))
        .select_related("user")
    )
    sent = 0
    for pref in due:
        user = pref.user
        readable = _readable(user)
        rows = Alert.objects.filter(user=user, emailed_at__isnull=True, read_at__isnull=True).select_related("customer")
        if readable is not None:
            rows = rows.filter(customer_id__in=readable)
        batch = list(rows.order_by("created_at"))
        if not batch:
            continue
        try:
            email.send_portal_email([user.email], f"Portal updates: {len(batch)} new", _body(batch))
        except Exception as exc:  # retried next run; the body is not logged
            logger.warning("notification_digest_failed", extra={"user_id": str(user.pk), "error": type(exc).__name__})
            continue
        Alert.objects.filter(pk__in=[a.pk for a in batch]).update(emailed_at=now)
        pref.last_digest_at = now
        pref.save(update_fields=["last_digest_at", "updated_at"])
        record_event(
            action="notification.digest_sent",
            outcome="success",
            actor_label="system:digest",
            target_type="user",
            target_id=str(user.pk),
            metadata={"updates": len(batch)},
        )
        sent += 1
    return sent
