"""NTF-01: status updates for the bell, from audit events the portal already records and from new computed issues.

Each update is an ``Alert`` row for one user and one customer. It is only created for users who follow its kind and
may read the customer (approvals: who may approve, never the requester). Nothing is sent to or read from VSA X.
"""

from __future__ import annotations

import logging
from typing import Any

from apps.accounts.roles import Cap

from .models import Alert, NotificationPreference, SyncFailureLatch

logger = logging.getLogger(__name__)

KINDS = ("new_issues", "sync_completed", "sync_failed", "job_finished", "approval_waiting", "report_delivered")
DEFAULT_FOLLOWS = frozenset({"sync_failed", "job_finished", "approval_waiting", "report_delivered"})
KIND_INFO: dict[str, tuple[str, str]] = {
    "new_issues": ("New alerts", "A dashboard alert appears for a customer (for example low disk space)."),
    "sync_completed": ("Finished syncs", "A data sync from VSA X finished."),
    "sync_failed": ("Failed syncs", "A data sync failed or paused (once, until a sync succeeds again)."),
    "job_finished": ("My finished jobs", "A report, group move, custom field change or onboarding check you started."),
    "approval_waiting": ("Approvals waiting", "A group move or custom field change waits for your approval."),
    "report_delivered": ("Scheduled reports", "A scheduled report you receive is ready."),
}


def follows(user: Any) -> set[str]:
    pref = NotificationPreference.objects.filter(user=user).first()
    return set(pref.follows) if pref is not None else set(DEFAULT_FOLLOWS)


def recipients(
    customer: Any, kind: str, *, cap: str = Cap.CUSTOMER_READ, only: list[Any] | None = None, exclude: Any = None
) -> list[Any]:
    """Users who follow ``kind`` and hold ``cap`` (and read access) on the customer."""
    from django.contrib.auth import get_user_model
    from django.db.models import Q

    from apps.accounts.scope import capabilities_for_customer

    User = get_user_model()
    if only is not None:
        users = User.objects.filter(pk__in=[getattr(u, "pk", u) for u in only if u is not None], is_active=True)
    else:
        users = User.objects.filter(
            Q(memberships__customer=customer, memberships__is_active=True) | Q(global_role__isnull=False),
            is_active=True,
        ).distinct()
    if exclude is not None:
        users = users.exclude(pk=getattr(exclude, "pk", exclude))
    prefs = {p.user_id: set(p.follows) for p in NotificationPreference.objects.filter(user__in=users)}
    out = []
    for user in users.select_related("global_role"):
        if kind not in prefs.get(user.pk, DEFAULT_FOLLOWS):
            continue
        caps = capabilities_for_customer(user, customer.pk)
        if Cap.CUSTOMER_READ in caps and cap in caps:
            out.append(user)
    return out


def send(kind: str, customer: Any, users: list[Any], title: str, body: str = "", link: str = "") -> int:
    Alert.objects.bulk_create(
        Alert(user=u, customer=customer, kind=kind, title=title[:200], body=body[:2000], link=link[:300]) for u in users
    )
    return len(users)


def _actor_only(event: Any) -> list[Any] | None:
    return [event.actor] if event.actor_id else None


_ACTIONS = frozenset(
    {
        "sync.completed",
        "sync.failed",
        "sync.paused",
        "report.generated",
        "custom_field.execution_finished",
        "onboarding.run_completed",
        "group_move.proposed",
        "custom_field.confirmed",
    }
)


def _uuid(value: Any) -> Any:
    import uuid

    try:
        return uuid.UUID(str(value))
    except ValueError:
        return None


def on_event(event: Any) -> int:
    """Turn one audit event into status updates (0 when it is not one)."""
    action = event.action
    relevant = action in _ACTIONS or (
        action.startswith("group_move.execute_") and action != "group_move.execute_started"
    )
    if not relevant or event.customer_id is None:
        return 0
    customer = event.customer
    code = customer.code
    meta = event.metadata or {}
    if action == "sync.completed":
        SyncFailureLatch.objects.filter(customer=customer).delete()
        return send(
            "sync_completed", customer, recipients(customer, "sync_completed"), f"Sync finished for {code}", link="/"
        )
    if action in ("sync.failed", "sync.paused"):
        _latch, created = SyncFailureLatch.objects.get_or_create(customer=customer)
        if not created:
            return 0
        return send(
            "sync_failed",
            customer,
            recipients(customer, "sync_failed"),
            f"Sync failed for {code}",
            "The data shown may be out of date. An administrator can see the reason under Data & sync.",
            "/",
        )
    if action == "report.generated":
        return _report_generated(event, customer)
    if action == "custom_field.execution_finished":
        from apps.customfields.models import AssignmentJob

        job_id = _uuid(event.target_id)
        creator = (
            AssignmentJob.objects.filter(pk=job_id).values_list("created_by_id", flat=True).first() if job_id else None
        )
        if creator is None:
            return 0
        failed = meta.get("state") != "completed"
        title = f"A custom field change {'did not complete' if failed else 'finished'} ({code})"
        return send(
            "job_finished", customer, recipients(customer, "job_finished", only=[creator]), title, link="/custom-fields"
        )
    if action.startswith("group_move.execute_"):
        ok = action == "group_move.execute_succeeded"
        title = f"A group move {'finished' if ok else 'did not complete'} ({code})"
        users = recipients(customer, "job_finished", only=_actor_only(event) or [])
        return send("job_finished", customer, users, title, link="/group-moves")
    if action == "onboarding.run_completed":
        users = recipients(customer, "job_finished", only=_actor_only(event) or [])
        return send(
            "job_finished",
            customer,
            users,
            f"Your onboarding check finished ({code})",
            link=f"/onboarding/{event.target_id}",
        )
    if action == "group_move.proposed":
        users = recipients(customer, "approval_waiting", cap=Cap.CUSTOMER_APPROVE_MOVE, exclude=event.actor_id)
        return send(
            "approval_waiting", customer, users, f"A group move waits for approval ({code})", link="/group-moves"
        )
    if action == "custom_field.confirmed" and meta.get("approval_required") and not meta.get("self_approved"):
        users = recipients(customer, "approval_waiting", cap=Cap.CUSTOMER_CF_APPROVE, exclude=event.actor_id)
        return send(
            "approval_waiting",
            customer,
            users,
            f"A custom field change waits for approval ({code})",
            link="/custom-fields",
        )
    return 0


def _report_generated(event: Any, customer: Any) -> int:
    from apps.reporting.models import ScheduledExecution

    if event.outcome != "success":
        users = recipients(customer, "job_finished", only=_actor_only(event) or [])
        return send(
            "job_finished",
            customer,
            users,
            f"Your report could not be generated ({customer.code})",
            link="/reports?tab=downloads",
        )
    run_id = _uuid(event.target_id)
    execution = ScheduledExecution.objects.filter(report_run_id=run_id).first() if run_id else None
    if execution is not None:
        users = recipients(customer, "report_delivered", only=list(execution.delivered_to))
        return send(
            "report_delivered",
            customer,
            users,
            f"A scheduled report is ready ({customer.code})",
            link="/reports?tab=downloads",
        )
    users = recipients(customer, "job_finished", only=_actor_only(event) or [])
    return send(
        "job_finished", customer, users, f"Your report is ready ({customer.code})", link="/reports?tab=downloads"
    )


def new_issues(customer: Any) -> int:
    """After a sync: one update per dashboard alert that appeared, for followers who can read the customer."""
    from .issues import DEFINITIONS, sync_states

    counts, _states, new = sync_states(customer)
    users = recipients(customer, "new_issues") if new else []
    sent = 0
    for key in new:
        if key in DEFINITIONS:
            _cat, title, link, _action = DEFINITIONS[key]
            n = counts[key]
            sent += 1
            send(
                "new_issues",
                customer,
                users,
                f"New alert for {customer.code}: {title} ({n} device{'s' if n != 1 else ''})",
                link=link,
            )
    return sent
