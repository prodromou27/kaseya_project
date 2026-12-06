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

from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from .models import IssueAck, IssueState

logger = logging.getLogger(__name__)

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
    "patch_errors:os": (
        "patching",
        "OS patch errors in the last 7 days",
        "/patching/errors?kind=os&days=7",
        "Review errors",
    ),
    "patch_errors:third_party": (
        "patching",
        "Third-party patch errors in the last 7 days",
        "/patching/errors?kind=third_party&days=7",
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
    "wrong_group": ("placement", "Devices in the wrong group", "/group-moves?tab=placement", "Plan moves"),
    "unexpected_subnet": (
        "placement",
        "Devices on an unexpected subnet",
        "/networks?tab=subnets&subnet_outside=true",
        "Review subnets",
    ),
    "stuck_onboarding": ("placement", "Devices stuck in onboarding", "/groups", "Open groups"),
}


def onboarding_stuck_days() -> int:
    from apps.core.models import PortalSettings  # OPS-02

    return PortalSettings.load().onboarding_stuck_days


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
    """Devices in an onboarding group for more than the configured days, counted from when they came into the group:
    after the newest retained snapshot that showed them elsewhere, or since first seen when none did."""
    from apps.integrations.models import DatasetGeneration
    from apps.inventory.models import AssetObservation, GroupSetting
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
        "asset_id", "generation__integration_instance_id", "group_external_id", "asset__created_at"
    )
    waiting = {a: (inst, group) for a, inst, group, created in rows if (inst, group) in onboarding and created < cutoff}
    if not waiting:
        return 0
    elsewhere = (
        AssetObservation.objects.filter(
            customer=customer,
            asset_id__in=list(waiting),
            generation__state__in=[DatasetGeneration.State.PUBLISHED, DatasetGeneration.State.SUPERSEDED],
            generation__created_at__gte=cutoff,
        )
        .exclude(group_external_id="")
        .values_list("asset_id", "generation__integration_instance_id", "group_external_id")
    )
    moved_in_recently = {a for a, inst, group in elsewhere if (inst, group) != waiting[a]}
    return len(waiting) - len(moved_in_recently)


CACHE_SECONDS = 300
# Bump when the cached figures change shape (v2: dashboard sites carry their source), so a deploy never serves old ones.
CACHE_SHAPE = "v2"


def snapshot_key(prefix: str, customer: Any) -> str:
    """A cache key that changes with the customer's current data (a new sync publishes new generations) and with
    ``invalidate``. Settings, rules and approvals edited between syncs show within ``CACHE_SECONDS``."""
    from apps.core.models import PortalSettings
    from apps.inventory.queries import current_generations

    gens = ",".join(sorted(str(g) for g in current_generations(customer.id).values_list("id", flat=True)))
    version = cache.get(f"okp:ops-version:{customer.id}", 0)
    cfg = PortalSettings.load()
    settings_part = f"{cfg.patch_target_pct}:{cfg.onboarding_stuck_days}"
    return f"okp:{prefix}:{CACHE_SHAPE}:{customer.id}:{version}:{settings_part}:{gens}"


def invalidate(customer: Any) -> None:
    """Forget cached dashboard figures for a customer (the next load recomputes them)."""
    key = f"okp:ops-version:{customer.id}"
    cache.set(key, cache.get(key, 0) + 1, None)


def cached_counts(customer: Any) -> dict[str, int]:
    key = snapshot_key("issues", customer)
    counts = cache.get(key)
    if counts is None:
        counts = _counts(customer)
        cache.set(key, counts, CACHE_SECONDS)
    return counts


def _locked_states(customer: Any) -> dict[str, IssueState]:
    return {s.key: s for s in IssueState.objects.select_for_update().filter(customer=customer)}


def sync_states(customer: Any) -> tuple[dict[str, int], dict[str, IssueState], list[str]]:
    """Bring the first-seen rows in line with the current counts: ``(counts, states, new keys)``."""
    from apps.customers.models import Customer

    counts = {k: n for k, n in cached_counts(customer).items() if n > 0}
    now = timezone.now()
    new: list[str] = []
    with transaction.atomic():
        # One request per customer at a time (the customer row is the lock), so first-seen rows are not raced or
        # deadlocked; the insert also tolerates a row another request created anyway.
        Customer.objects.select_for_update().filter(pk=customer.pk).exists()
        IssueState.objects.filter(customer=customer).exclude(key__in=list(counts)).delete()
        states = _locked_states(customer)
        missing = [
            IssueState(customer=customer, key=k, since=now, devices=n) for k, n in counts.items() if k not in states
        ]
        if missing:
            IssueState.objects.bulk_create(missing, ignore_conflicts=True)
            states = {s.key: s for s in IssueState.objects.filter(customer=customer)}
            # A row another request created at the same time is not new to us: its since date is not ours.
            new = [m.key for m in missing if states[m.key].since == now]
        for key, n in counts.items():
            state = states[key]
            if state.devices != n:
                state.devices = n
                state.save(update_fields=["devices", "updated_at"])
    return counts, states, new


def compute(customer: Any, user: Any) -> list[Issue]:
    """The customer's current issues, with since dates and this user's acknowledgement state."""
    counts, states, _new = sync_states(customer)
    now = timezone.now()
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
    devices = state.devices if state else cached_counts(customer).get(key, 0)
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
