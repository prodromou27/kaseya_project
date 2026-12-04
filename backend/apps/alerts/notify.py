"""NTF-01: status updates for the bell, from audit events the portal already records and from new computed issues.

Each update is an ``Alert`` row for one user and one customer. It is only created for users who follow its kind and
may read the customer (approvals: who may approve, never the requester). Nothing is sent to or read from VSA X.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import timedelta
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


# While a group-move batch runs, its per-device events are not announced one by one; the batch's end is summarised.
_QUIET: ContextVar[bool] = ContextVar("okp_notify_quiet", default=False)
_BATCH_ITEM_ACTIONS = ("group_move.proposed", "group_move.execute_")
# A dashboard alert that disappears and comes back within this time is not announced again.
REPEAT_AFTER = timedelta(days=7)


@contextmanager
def quiet() -> Iterator[None]:
    token = _QUIET.set(True)
    try:
        yield
    finally:
        _QUIET.reset(token)


def follows(user: Any) -> set[str]:
    pref = NotificationPreference.objects.filter(user=user).first()
    return set(pref.follows) if pref is not None else set(DEFAULT_FOLLOWS)


def recipients(
    customer: Any,
    kind: str,
    *,
    cap: str = Cap.CUSTOMER_READ,
    only: list[Any] | None = None,
    exclude: list[Any] | None = None,
) -> list[Any]:
    """Users who follow ``kind`` and hold ``cap`` (and read access) on the customer."""
    from django.contrib.auth import get_user_model
    from django.db.models import Q

    from apps.accounts.scope import customer_capabilities_for_users

    User = get_user_model()
    if only is not None:
        users = User.objects.filter(pk__in=[getattr(u, "pk", u) for u in only if u is not None], is_active=True)
    else:
        users = User.objects.filter(
            Q(memberships__customer=customer, memberships__is_active=True) | Q(global_role__isnull=False),
            is_active=True,
        ).distinct()
    skip = [getattr(u, "pk", u) for u in exclude or [] if u is not None]
    if skip:
        users = users.exclude(pk__in=skip)
    candidates = list(users.select_related("global_role", "permission_set"))
    prefs = {
        p.user_id: set(p.follows) for p in NotificationPreference.objects.filter(user__in=[u.pk for u in candidates])
    }
    followers = [u for u in candidates if kind in prefs.get(u.pk, DEFAULT_FOLLOWS)]
    caps = customer_capabilities_for_users(followers, customer.pk)  # one query, not one per user
    return [u for u in followers if Cap.CUSTOMER_READ in caps.get(u.pk, ()) and cap in caps.get(u.pk, ())]


def send(kind: str, customer: Any, users: list[Any], title: str, body: str = "", link: str = "") -> int:
    Alert.objects.bulk_create(
        Alert(user=u, customer=customer, kind=kind, title=title[:200], body=body[:2000], link=link[:300]) for u in users
    )
    return len(users)


def _actor_only(event: Any) -> list[Any] | None:
    return [event.actor] if event.actor_id else None


_BATCH_END = ("group_move.batch_completed", "group_move.batch_failed", "group_move.batch_cancelled")
_ACTIONS = frozenset(
    {
        *_BATCH_END,
        "sync.completed",
        "sync.failed",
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


def _job_creator(target_id: Any) -> Any:
    from apps.customfields.models import AssignmentJob

    job_id = _uuid(target_id)
    return AssignmentJob.objects.filter(pk=job_id).values_list("created_by_id", flat=True).first() if job_id else None


def on_event(event: Any) -> int:
    """Turn one audit event into status updates (0 when it is not one)."""
    action = event.action
    relevant = action in _ACTIONS or (
        action.startswith("group_move.execute_") and action != "group_move.execute_started"
    )
    if not relevant or event.customer_id is None:
        return 0
    if _QUIET.get() and action.startswith(_BATCH_ITEM_ACTIONS):
        return 0
    customer = event.customer
    code = customer.code
    meta = event.metadata or {}
    source = str(meta.get("mapping") or "")  # one customer can have several VSA X sources
    if action == "sync.completed":
        SyncFailureLatch.objects.filter(customer=customer, source=source).delete()
        return send(
            "sync_completed", customer, recipients(customer, "sync_completed"), f"Sync finished for {code}", link="/"
        )
    if action == "sync.failed":  # a pause (rate limit) resumes by itself and is not announced
        _latch, created = SyncFailureLatch.objects.get_or_create(customer=customer, source=source)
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
    if action in _BATCH_END:
        return _batch_finished(event, customer)
    if action == "custom_field.execution_finished":
        creator = _job_creator(event.target_id)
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
        if meta.get("direct"):  # "Move now": approved and sent in the same step, nothing waits
            return 0
        users = recipients(customer, "approval_waiting", cap=Cap.CUSTOMER_APPROVE_MOVE, exclude=[event.actor_id])
        return send(
            "approval_waiting", customer, users, f"A group move waits for approval ({code})", link="/group-moves"
        )
    if action == "custom_field.confirmed" and meta.get("approval_required") and not meta.get("self_approved"):
        # Neither the person who confirmed nor the job's creator may approve it.
        exclude = [event.actor_id, _job_creator(event.target_id)]
        users = recipients(customer, "approval_waiting", cap=Cap.CUSTOMER_CF_APPROVE, exclude=exclude)
        return send(
            "approval_waiting",
            customer,
            users,
            f"A custom field change waits for approval ({code})",
            link="/custom-fields",
        )
    return 0


def _batch_counts(batch: Any) -> dict[str, int]:
    from apps.inventory.models import GroupMoveRequest

    items = batch.items.all()
    waiting = GroupMoveRequest.objects.filter(
        pk__in=items.exclude(proposal=None).values("proposal_id"), state="pending"
    ).count()
    succeeded = items.filter(state="succeeded").count()
    total = items.count()
    return {"waiting": waiting, "succeeded": succeeded, "other": total - succeeded, "total": total}


def _batch_finished(event: Any, customer: Any) -> int:
    """One update for a whole batch: approvers are told how many suggestions wait; the requester how it went."""
    from apps.inventory.models import GroupMoveBatch

    batch = GroupMoveBatch.objects.filter(pk=_uuid(event.target_id), customer=customer).first()
    if batch is None:
        return 0
    counts = _batch_counts(batch)
    code = customer.code
    if batch.mode == "suggest":
        n = counts["waiting"]
        if not n:
            return 0
        users = recipients(customer, "approval_waiting", cap=Cap.CUSTOMER_APPROVE_MOVE, exclude=[batch.requested_by_id])
        title = f"{n} group move{'s wait' if n != 1 else ' waits'} for approval ({code})"
        return send("approval_waiting", customer, users, title, link="/group-moves")
    stopped = event.action != "group_move.batch_completed"
    title = (
        f"Your batch of group moves {'stopped' if stopped else 'finished'}: "
        f"{counts['succeeded']} of {counts['total']} moved ({code})"
    )
    users = recipients(customer, "job_finished", only=[batch.requested_by_id])
    return send("job_finished", customer, users, title, link="/group-moves")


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
    """After a sync: one update per dashboard alert not announced yet, for followers who can read the customer."""
    from django.db import transaction
    from django.utils import timezone

    from .issues import DEFINITIONS, sync_states
    from .models import IssueState

    counts, _states, _new = sync_states(customer)
    with transaction.atomic():
        fresh = list(
            IssueState.objects.select_for_update()
            .filter(customer=customer, notified_at__isnull=True, key__in=[k for k in counts if k in DEFINITIONS])
            .order_by("key")
        )
        if not fresh:
            return 0
        now = timezone.now()
        IssueState.objects.filter(pk__in=[s.pk for s in fresh]).update(notified_at=now)
        # An alert that went away and came back within REPEAT_AFTER was already announced: not news.
        recent = set(
            Alert.objects.filter(kind="new_issues", customer=customer, created_at__gte=now - REPEAT_AFTER).values_list(
                "title", flat=True
            )
        )
        prefix = f"New alert for {customer.code}: "
        fresh = [s for s in fresh if not any(t.startswith(prefix + DEFINITIONS[s.key][1] + " (") for t in recent)]
        if not fresh:
            return 0
        users = recipients(customer, "new_issues")
        for state in fresh:
            _cat, title, link, _action = DEFINITIONS[state.key]
            n = counts[state.key]
            plural = "s" if n != 1 else ""
            send(
                "new_issues", customer, users, f"New alert for {customer.code}: {title} ({n} device{plural})", link=link
            )
    return len(fresh)
