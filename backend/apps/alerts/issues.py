"""OPS-01: computed issues ("Alerts" on the Operations dashboard, spec §8.1).

Each issue is computed from data the portal already holds for one customer; nothing is read from or written to VSA X
here. Not built: pending reboot (VSA X documents no such field that the portal collects). The first time an issue is
seen is kept in ``IssueState``; when it disappears the row is deleted, so a returning issue starts a new date.
Acknowledge and snooze are per user and per customer (``IssueAck``).
"""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any, TypedDict

from django.db import transaction
from django.utils import timezone

from .models import IssueAck, IssueState

logger = logging.getLogger(__name__)

ONBOARDING_STUCK_DAYS = 14  # default; PortalSettings overrides it (OPS-02)
LOW_DISK_STATES = ("warning", "critical")  # below the warning threshold (default 15% free, spec §8.1)
NOT_SEEN_STATES = ("offline", "stale", "never_seen")


class Issue(TypedDict):
    key: str
    category: str
    title: str
    devices: int
    since: str
    link: str
    action_label: str
    acknowledged: bool
    snoozed_until: str | None


# key -> (category, title, link, action label)
DEFINITIONS: dict[str, tuple[str, str, str, str]] = {
    "patch_errors:os": ("patching", "OS patch errors in the last 7 days", "/patch-failures?kind=os", "Review errors"),
    "patch_errors:third_party": (
        "patching",
        "Third-party patch errors in the last 7 days",
        "/patch-failures?kind=third_party",
        "Review errors",
    ),
    "low_disk": ("health", "Low disk space", "/device-health?disk=warning,critical", "Open devices"),
    "not_seen": (
        "health",
        "Devices not seen recently",
        "/device-health?connectivity=offline,stale,never_seen",
        "Open devices",
    ),
    "no_group": ("placement", "Devices with no agent group", "/groups", "Open groups"),
    "wrong_group": ("placement", "Devices in the wrong group", "/group-moves?view=placement", "Plan moves"),
    "unexpected_subnet": ("placement", "Devices on an unexpected subnet", "/groups?view=subnets", "Review subnets"),
    "stuck_onboarding": ("placement", "Devices stuck in onboarding", "/groups", "Open groups"),
}


def onboarding_stuck_days() -> int:
    try:
        from apps.core.models import PortalSettings  # OPS-02

        return PortalSettings.load().onboarding_stuck_days
    except ImportError:  # before OPS-02 the default applies
        return ONBOARDING_STUCK_DAYS


def _counts(customer: Any) -> dict[str, int]:
    """Device count per issue key (0 or absent = no issue)."""
    from apps.inventory.health import device_rows
    from apps.patching import failures

    rows = device_rows(customer.id)
    if not rows:
        return {}
    counts: dict[str, int] = {
        "low_disk": sum(1 for r in rows if r["disk"] in LOW_DISK_STATES),
        "not_seen": sum(1 for r in rows if r["connectivity"] in NOT_SEEN_STATES),
        "no_group": sum(1 for r in rows if not r["group_external_id"]),
    }
    by_kind = failures.summary(customer.id, 7)["devices_by_kind"]
    for kind in failures.KINDS:
        counts[f"patch_errors:{kind}"] = by_kind.get(kind, 0)
    counts["wrong_group"] = _wrong_group(customer)
    counts["unexpected_subnet"] = _unexpected_subnet(customer)
    counts["stuck_onboarding"] = _stuck_onboarding(customer)
    return counts


def _wrong_group(customer: Any) -> int:
    from apps.inventory.models import PlacementRule
    from apps.inventory.placement import plan

    if not PlacementRule.objects.filter(customer=customer).exists():
        return 0
    return int(plan(customer, suggestions=False).get("to_move", 0))


def _unexpected_subnet(customer: Any) -> int:
    from apps.inventory import subnets
    from apps.inventory.models import ExpectedSubnet

    if not ExpectedSubnet.objects.filter(customer=customer).exists():
        return 0
    return int(subnets.summary(subnets.collect(customer.id))["devices_outside_expected"])


def _stuck_onboarding(customer: Any) -> int:
    from apps.inventory.models import GroupSetting
    from apps.inventory.queries import current_observations

    onboarding = set(
        GroupSetting.objects.filter(customer=customer, is_onboarding=True).values_list(
            "integration_instance_id", "group_external_id"
        )
    )
    if not onboarding:
        return 0
    cutoff = timezone.now() - timedelta(days=onboarding_stuck_days())
    rows = current_observations(customer.id).values_list(
        "generation__integration_instance_id", "group_external_id", "asset__created_at"
    )
    return sum(1 for inst, group, created in rows if (inst, group) in onboarding and created < cutoff)


def compute(customer: Any, user: Any) -> list[Issue]:
    """The customer's current issues, with since dates and this user's acknowledgement state."""
    counts = {k: n for k, n in _counts(customer).items() if n > 0}
    now = timezone.now()
    with transaction.atomic():
        IssueState.objects.filter(customer=customer).exclude(key__in=list(counts)).delete()
        states = {s.key: s for s in IssueState.objects.select_for_update().filter(customer=customer)}
        for key, n in counts.items():
            state = states.get(key)
            if state is None:
                states[key] = IssueState.objects.create(customer=customer, key=key, since=now, devices=n)
            elif state.devices != n:
                state.devices = n
                state.save(update_fields=["devices", "updated_at"])
    acks = {a.key: a for a in IssueAck.objects.filter(user=user, customer=customer)}
    out: list[Issue] = []
    for key in DEFINITIONS:
        if key not in counts:
            continue
        category, title, link, action = DEFINITIONS[key]
        ack = acks.get(key)
        acknowledged = bool(ack and ack.state == IssueAck.State.ACKNOWLEDGED and counts[key] <= ack.devices_at_ack)
        snoozed = ack.until if ack and ack.state == IssueAck.State.SNOOZED and ack.until and ack.until > now else None
        out.append(
            Issue(
                key=key,
                category=category,
                title=title,
                devices=counts[key],
                since=states[key].since.isoformat(),
                link=link,
                action_label=action,
                acknowledged=acknowledged,
                snoozed_until=snoozed.isoformat() if snoozed else None,
            )
        )
    return out


def acknowledge(customer: Any, user: Any, key: str) -> IssueAck:
    # The count shown when acknowledging; computed now if the issue was never listed (it reappears when it grows).
    state = IssueState.objects.filter(customer=customer, key=key).first()
    devices = state.devices if state else _counts(customer).get(key, 0)
    ack, _ = IssueAck.objects.update_or_create(
        user=user,
        customer=customer,
        key=key,
        defaults={"state": IssueAck.State.ACKNOWLEDGED, "until": None, "devices_at_ack": devices},
    )
    return ack


def snooze(customer: Any, user: Any, key: str, days: int) -> IssueAck:
    ack, _ = IssueAck.objects.update_or_create(
        user=user,
        customer=customer,
        key=key,
        defaults={"state": IssueAck.State.SNOOZED, "until": timezone.now() + timedelta(days=days), "devices_at_ack": 0},
    )
    return ack


def restore(customer: Any, user: Any, key: str) -> None:
    IssueAck.objects.filter(user=user, customer=customer, key=key).delete()
