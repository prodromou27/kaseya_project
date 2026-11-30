"""RET-01: prune the bulk per-device telemetry of old dataset snapshots (admin-configurable retention).

What is pruned, per snapshot (``DatasetGeneration``) older than the retention window: the heavy per-device rows
(asset observations and their disks/security/adapters/detail fetches, software installations, compliance evaluations
and results, patch observations, OS updates, applied-policy observations). The lightweight snapshot row is kept and
marked ``pruned_at``, and the org/site/group nodes, sync-run history, group-move and onboarding records all stay.

Never pruned: the current snapshot of any scope, a snapshot a report pinned (``ReportRun.as_of_generation_ids``), and
anything newer than the window. Retention 0 = keep everything.

Deletion order respects the PROTECT chains (software/patch/applied-policy reference the asset observation; compliance
results cascade from the evaluation; disks/security/adapters/detail cascade from the asset observation).
"""

from __future__ import annotations

import re
from datetime import timedelta
from typing import Any

from django.db import transaction
from django.utils import timezone

_UUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")


def pinned_generation_ids() -> set[str]:
    """Snapshot ids any report pinned (``ReportRun.as_of_generation_ids``), so a reproduced report keeps its data.

    That field holds a dict such as ``{"generations": [uuid, ...], "evaluations": [...], "inventory_filter_at": ts}``;
    only the UUID-shaped values are snapshot ids (the timestamp and empty lists are ignored).
    """
    from apps.reporting.models import ReportRun

    pinned: set[str] = set()
    for value in ReportRun.objects.exclude(as_of_generation_ids={}).values_list("as_of_generation_ids", flat=True):
        candidates = value.values() if isinstance(value, dict) else [value]
        for item in candidates:
            for one in item if isinstance(item, list) else [item]:
                if isinstance(one, str) and _UUID.match(one):
                    pinned.add(one)
    return pinned


def prunable_generations(retention_days: int) -> Any:
    """Published/superseded snapshots older than the window, not current, not pinned, not already pruned."""
    from .models import DatasetGeneration

    if retention_days <= 0:
        return DatasetGeneration.objects.none()
    cutoff = timezone.now() - timedelta(days=retention_days)
    qs = DatasetGeneration.objects.filter(
        pruned_at__isnull=True,
        is_current=False,
        published_at__lt=cutoff,
        state__in=["published", "superseded"],
    ).exclude(id__in=pinned_generation_ids())
    return qs


def prune_generation_data(generation_ids: list[Any]) -> None:
    """Delete the bulk per-device rows for these snapshots, in PROTECT-safe order. Caller sets ``pruned_at``."""
    from apps.inventory.models import AssetObservation
    from apps.patching.models import AppliedPolicyObservation, DeviceOsUpdate, PatchObservation
    from apps.software.models import ComplianceEvaluation, SoftwareInstallation

    ids = list(generation_ids)
    if not ids:
        return
    # Compliance first: its results cascade away and they PROTECT-reference the software installations below.
    ComplianceEvaluation.objects.filter(generation_id__in=ids).delete()  # cascades ComplianceResult
    # Then the rows that PROTECT-reference the asset observation. OS updates reference the patch observation, so they
    # go before it.
    SoftwareInstallation.objects.filter(generation_id__in=ids).delete()
    DeviceOsUpdate.objects.filter(generation_id__in=ids).delete()
    PatchObservation.objects.filter(generation_id__in=ids).delete()
    AppliedPolicyObservation.objects.filter(generation_id__in=ids).delete()
    # Finally the asset observations themselves (cascades disks, security, adapters/ips, detail fetches).
    AssetObservation.objects.filter(generation_id__in=ids).delete()


def run_retention(*, batch: int = 200) -> dict[str, int]:
    """Prune snapshots past the configured window. Returns {'policy_days', 'pruned'}."""
    from .models import RetentionPolicy

    policy = RetentionPolicy.get()
    days = policy.generation_retention_days
    pruned = 0
    if days > 0:
        ids = list(prunable_generations(days).values_list("id", flat=True)[:batch])
        for start in range(0, len(ids), 50):
            chunk = ids[start : start + 50]
            with transaction.atomic():
                prune_generation_data(chunk)
                from .models import DatasetGeneration

                DatasetGeneration.objects.filter(id__in=chunk).update(pruned_at=timezone.now())
            pruned += len(chunk)
    RetentionPolicy.objects.filter(id=1).update(last_run_at=timezone.now(), last_pruned_count=pruned)
    return {"policy_days": days, "pruned": pruned}
