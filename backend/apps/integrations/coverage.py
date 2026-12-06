"""DSF-03: how complete a customer's per-device details are, per detail kind.

Every total in the portal (patch policies, installed updates, notifications, custom fields) only counts devices whose
detail was read. This summary says, for the current data, how many devices were read, carried forward from an
earlier sync, failed, or never read, so pages can say so instead of showing silently partial numbers.
"""

from __future__ import annotations

from typing import Any

from django.db.models import Count, Min, Q

from apps.inventory import details
from apps.inventory.models import DeviceDetailFetch
from apps.inventory.queries import current_generations, current_observations
from apps.patching.models import AppliedPolicyObservation, PatchObservation, UpdateStatus

from .models import SyncRun, SyncSchedule

# A call was answered for these (a section absent or a non-Windows device is still an answer).
_ANSWERED = [UpdateStatus.COLLECTED, UpdateStatus.NOT_COLLECTED, UpdateStatus.NOT_SUPPORTED]


def _count(qs: Any, status_field: str, at_field: str, answered: list[str], devices: int) -> dict[str, Any]:
    agg = qs.aggregate(
        read=Count("pk", filter=Q(**{f"{status_field}__in": answered})),
        carried_forward=Count("pk", filter=Q(**{status_field: "carried_forward"})),
        failed=Count("pk", filter=Q(**{status_field: "failed"})),
        oldest=Min(at_field, filter=Q(**{f"{status_field}__in": [*answered, "carried_forward"]})),
    )
    never = max(0, devices - agg["read"] - agg["carried_forward"] - agg["failed"])
    return {
        "read": agg["read"],
        "carried_forward": agg["carried_forward"],
        "failed": agg["failed"],
        "never_read": never,
        "oldest_read_at": agg["oldest"],
        "complete": never == 0 and agg["failed"] == 0,
    }


def summary(customer: Any) -> dict[str, Any]:
    gens = list(current_generations(customer.id))
    devices = current_observations(customer.id).count()
    instances = [g.integration_instance for g in gens]

    def budget_on(field: str) -> bool:
        return any(getattr(i, field) > 0 for i in instances)

    def expected(field: str) -> int:
        """Devices from the sources that read this kind: a source with it switched off is not missing anything."""
        on = [g for g in gens if getattr(g.integration_instance, field) > 0]
        if not on or len(on) == len(gens):
            return devices  # off everywhere: shown as not read
        return current_observations(customer.id).filter(generation__in=on).count()

    kinds: dict[str, dict[str, Any]] = {
        "installed_updates": {
            "enabled": budget_on("installed_updates_budget"),
            **_count(
                PatchObservation.objects.filter(customer_id=customer.id, generation__in=gens),
                "installed_status",
                "installed_collected_at",
                _ANSWERED,
                expected("installed_updates_budget"),
            ),
        },
        "applied_policies": {
            "enabled": budget_on("applied_policies_budget"),
            **_count(
                AppliedPolicyObservation.objects.filter(customer_id=customer.id, generation__in=gens),
                "status",
                "collected_at",
                _ANSWERED,
                expected("applied_policies_budget"),
            ),
        },
    }
    fetches = DeviceDetailFetch.objects.filter(customer_id=customer.id, generation__in=gens)
    for kind, field, extra in (
        ("notifications", "notifications_budget", True),
        ("custom_fields", "custom_fields_budget", bool(details.approved_field_keys(customer.id))),
    ):
        kinds[kind] = {
            "enabled": budget_on(field) and extra,
            **_count(fetches.filter(kind=kind), "status", "collected_at", ["collected"], expected(field)),
        }

    last = SyncRun.objects.filter(customer_id=customer.id).order_by("-created_at").first()
    nxt = (
        SyncSchedule.objects.filter(mapping__customer_id=customer.id, mapping__mapping_status="approved", enabled=True)
        .order_by("next_run_at")
        .values_list("next_run_at", flat=True)
        .first()
    )
    return {
        "devices": devices,
        "last_sync": (
            {"state": last.state, "trigger": last.trigger, "started_at": last.started_at, "ended_at": last.ended_at}
            if last
            else None
        ),
        "next_sync_at": nxt,
        "kinds": kinds,
        "complete": all(k["complete"] for k in kinds.values() if k["enabled"]),
    }
