from __future__ import annotations

from celery import shared_task


@shared_task(name="apps.alerts.tasks.send_notification_digests", acks_late=True, max_retries=0)
def send_notification_digests() -> int:
    from .digest import send_digests

    return send_digests()
