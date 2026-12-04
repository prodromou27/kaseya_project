"""VSA3-04 applied patch policies: budgeted collection, carry-forward, definitions, expected-baseline drift.

Facts are kept apart (docs/VSA_DATA_DICTIONARY.md): a policy *assignment* or *configuration* is never evidence that a
patch was deployed (``PATCH_POLICY_PRESENT`` ≠ ``PATCH_DEPLOYMENT_SUCCEEDED``).
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Iterable
from typing import Any

from django.db import transaction
from django.db.models import F, Max, OuterRef, Q, Subquery
from django.utils import timezone

from apps.integrations.vsa.schema import PATCH_POLICY_TYPE, AppliedPolicyItem, PatchPolicyDefinitionData

from .models import (
    AppliedPolicy,
    AppliedPolicyObservation,
    ExpectedPatchPolicy,
    PatchPolicyDefinition,
    PatchPolicyState,
    UpdateStatus,
)

MAX_DEFINITIONS_PER_SYNC = 200


# ---------------------------------------------------------------------------------------------- collection


def ensure_observations(generation: Any) -> int:
    """One ``not_requested`` row per device of the generation (idempotent)."""
    from apps.inventory.models import AssetObservation

    existing = set(
        AppliedPolicyObservation.objects.filter(generation=generation).values_list("observation_id", flat=True)
    )
    rows = [
        AppliedPolicyObservation(
            observation_id=o.pk,
            customer_id=o.customer_id,
            asset_id=o.asset_id,
            generation_id=generation.pk,
            status=UpdateStatus.NOT_REQUESTED,
        )
        for o in AssetObservation.objects.filter(generation=generation).only("pk", "customer_id", "asset_id")
        if o.pk not in existing
    ]
    AppliedPolicyObservation.objects.bulk_create(rows, batch_size=1000)
    return len(rows)


def pending(generation: Any, limit: int) -> list[AppliedPolicyObservation]:
    """Devices due for a fetch (``freshness.only_due``): never-collected first, then least recently collected."""
    from apps.integrations.freshness import only_due

    if limit <= 0:
        return []
    last = (
        AppliedPolicyObservation.objects.filter(asset_id=OuterRef("asset_id"), status=UpdateStatus.COLLECTED)
        .exclude(generation_id=generation.id)
        .values("asset_id")
        .annotate(m=Max("collected_at"))
        .values("m")
    )
    qs = AppliedPolicyObservation.objects.filter(generation=generation, status=UpdateStatus.NOT_REQUESTED).annotate(
        last=Subquery(last)
    )
    return list(
        only_due(qs, "applied_policies")
        .select_related("asset")
        .order_by(F("last").asc(nulls_first=True), "asset__external_id")[:limit]
    )


def _derive(items: Iterable[AppliedPolicyItem]) -> tuple[str, str, str]:
    patch = [i for i in items if i.policy_type == PATCH_POLICY_TYPE]
    if not patch:
        return PatchPolicyState.NOT_REPORTED, "", ""
    first = patch[0]
    if first.explicit_none:
        return PatchPolicyState.EXPLICIT_NONE, "", first.policy_name
    return PatchPolicyState.ASSIGNED, first.policy_id, first.policy_name


def _write(po: AppliedPolicyObservation, items: Iterable[AppliedPolicyItem]) -> None:
    AppliedPolicy.objects.bulk_create(
        [
            AppliedPolicy(
                policy_observation=po,
                customer_id=po.customer_id,
                asset_id=po.asset_id,
                generation_id=po.generation_id,
                policy_type=i.policy_type,
                policy_id=i.policy_id,
                policy_name=i.policy_name,
                profiles=[{"id": p[0], "name": p[1], "category": p[2]} for p in i.profiles],
            )
            for i in items
        ]
    )


def record(po: AppliedPolicyObservation, items: tuple[AppliedPolicyItem, ...]) -> None:
    state, pid, name = _derive(items)
    with transaction.atomic():
        _write(po, items)
        po.status, po.collected_at = UpdateStatus.COLLECTED, timezone.now()
        po.patch_state, po.patch_policy_id, po.patch_policy_name = state, pid, name
        po.save(update_fields=["status", "collected_at", "patch_state", "patch_policy_id", "patch_policy_name"])


def record_failure(po: AppliedPolicyObservation) -> None:
    AppliedPolicyObservation.objects.filter(pk=po.pk).update(status=UpdateStatus.FAILED)


def carry_forward(generation: Any) -> int:
    """Devices not fetched this run, or whose fetch failed this run (POL-05), keep their last successful response
    (its timestamp is preserved). A device never collected successfully stays not requested / failed.

    PERF-03: done in bulk (a handful of queries per sync instead of several per device)."""
    waiting = {
        po.asset_id: po
        for po in AppliedPolicyObservation.objects.filter(
            generation=generation, status__in=(UpdateStatus.NOT_REQUESTED, UpdateStatus.FAILED)
        )
    }
    if not waiting:
        return 0
    previous = {
        p.asset_id: p
        for p in AppliedPolicyObservation.objects.filter(asset_id__in=list(waiting), status=UpdateStatus.COLLECTED)
        .exclude(generation_id=generation.id)
        .order_by("asset_id", "-collected_at", "-pk")
        .distinct("asset_id")
    }
    if not previous:
        return 0
    target = {p.pk: waiting[a] for a, p in previous.items()}
    rows = [
        AppliedPolicy(
            policy_observation=target[r.policy_observation_id],
            customer_id=target[r.policy_observation_id].customer_id,
            asset_id=target[r.policy_observation_id].asset_id,
            generation_id=generation.pk,
            policy_type=r.policy_type,
            policy_id=r.policy_id,
            policy_name=r.policy_name,
            profiles=r.profiles,
        )
        for r in AppliedPolicy.objects.filter(policy_observation_id__in=list(target)).iterator(chunk_size=5000)
    ]
    with transaction.atomic():
        AppliedPolicy.objects.bulk_create(rows, batch_size=2000)
        changed = []
        for asset_id, prev in previous.items():
            po = waiting[asset_id]
            po.status, po.collected_at = UpdateStatus.CARRIED_FORWARD, prev.collected_at
            po.patch_state, po.patch_policy_id, po.patch_policy_name = (
                prev.patch_state,
                prev.patch_policy_id,
                prev.patch_policy_name,
            )
            changed.append(po)
        AppliedPolicyObservation.objects.bulk_update(
            changed, ["status", "collected_at", "patch_state", "patch_policy_id", "patch_policy_name"], batch_size=1000
        )
    return len(changed)


def assigned_policy_q(generation_ids: Any, name: str) -> Q:
    """POL-06: ``AppliedPolicyObservation`` rows assigned to the policy called ``name`` in these generations.

    Matched by policy ID: after a rename in VSA X, devices not refetched keep the old name (carried forward) but are
    still on the same policy. ``name`` resolves to the IDs of every device row or collected definition with that name
    (case-insensitive). ``generation_ids`` (ids or a values queryset) belong to one customer, which keeps it scoped."""
    reported = AppliedPolicyObservation.objects.filter(
        generation_id__in=generation_ids, patch_state=PatchPolicyState.ASSIGNED, patch_policy_name__iexact=name
    ).values("patch_policy_id")
    defined = PatchPolicyDefinition.objects.filter(
        generation_id__in=generation_ids, status=PatchPolicyDefinition.Status.COLLECTED, name__iexact=name
    ).values("policy_id")
    return Q(patch_state=PatchPolicyState.ASSIGNED) & (Q(patch_policy_id__in=reported) | Q(patch_policy_id__in=defined))


def policy_names(customer_id: Any, generation_ids: Any) -> dict[str, str]:
    """POL-06: one display name per assigned policy ID: the collected definition's name, otherwise the name most
    devices report (ties: alphabetical)."""
    counts: dict[str, Counter[str]] = {}
    for pid, name in AppliedPolicyObservation.objects.filter(
        customer_id=customer_id, generation_id__in=generation_ids, patch_state=PatchPolicyState.ASSIGNED
    ).values_list("patch_policy_id", "patch_policy_name"):
        counts.setdefault(pid, Counter())[name] += 1
    out = {pid: sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))[0][0] for pid, c in counts.items()}
    for pid, name in PatchPolicyDefinition.objects.filter(
        customer_id=customer_id, generation_id__in=generation_ids, status=PatchPolicyDefinition.Status.COLLECTED
    ).values_list("policy_id", "name"):
        if name and pid in out:
            out[pid] = name
    return out


def referenced_policy_ids(generation: Any) -> list[str]:
    ids = (
        AppliedPolicy.objects.filter(generation=generation, policy_type=PATCH_POLICY_TYPE)
        .exclude(policy_id="")
        .values_list("policy_id", flat=True)
        .distinct()
    )
    return sorted(set(ids), key=lambda x: int(x))[:MAX_DEFINITIONS_PER_SYNC]


def carry_forward_definitions(generation: Any) -> int:
    """POL-05: a policy referenced by this generation's devices whose configuration was not collected this sync
    (VSA X stopped answering, or the call failed) keeps its last collected configuration. A policy never collected
    stays as it is (missing or failed)."""
    have = set(
        PatchPolicyDefinition.objects.filter(
            generation=generation, status=PatchPolicyDefinition.Status.COLLECTED
        ).values_list("policy_id", flat=True)
    )
    wanted = [pid for pid in referenced_policy_ids(generation) if pid not in have]
    if not wanted:
        return 0
    previous = (
        PatchPolicyDefinition.objects.filter(
            customer_id=generation.customer_id, policy_id__in=wanted, status=PatchPolicyDefinition.Status.COLLECTED
        )
        .exclude(generation_id=generation.id)
        .order_by("policy_id", "-fetched_at", "-pk")
        .distinct("policy_id")
    )
    n = 0
    for p in previous:
        PatchPolicyDefinition.objects.update_or_create(
            generation=generation,
            policy_id=p.policy_id,
            defaults={
                "customer_id": generation.customer_id,
                "status": PatchPolicyDefinition.Status.COLLECTED,
                "name": p.name,
                "description": p.description,
                "general_settings": p.general_settings,
                "os_rules": p.os_rules,
                "software_rules": p.software_rules,
                "content_hash": p.content_hash,
                "fetched_at": p.fetched_at,
            },
        )
        n += 1
    return n


def content_hash(d: PatchPolicyDefinitionData) -> str:
    canonical = json.dumps(
        [d.name, d.description, d.general_settings, d.os_rules, d.software_rules], sort_keys=True, default=str
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def record_definition(generation: Any, d: PatchPolicyDefinitionData) -> None:
    PatchPolicyDefinition.objects.update_or_create(
        generation=generation,
        policy_id=d.policy_id,
        defaults={
            "customer_id": generation.customer_id,
            "status": PatchPolicyDefinition.Status.COLLECTED,
            "name": d.name,
            "description": d.description,
            "general_settings": d.general_settings,
            "os_rules": d.os_rules,
            "software_rules": d.software_rules,
            "content_hash": content_hash(d),
            "fetched_at": timezone.now(),
        },
    )


def record_definition_failure(generation: Any, policy_id: str) -> None:
    PatchPolicyDefinition.objects.update_or_create(
        generation=generation,
        policy_id=policy_id,
        defaults={
            "customer_id": generation.customer_id,
            "status": PatchPolicyDefinition.Status.FAILED,
            "fetched_at": timezone.now(),
        },
    )


# ---------------------------------------------------------------------------------------------- drift


class Drift:
    NO_BASELINE = "no_baseline"
    UNKNOWN = "unknown"
    MATCHES = "matches"
    DIFFERENT_POLICY = "different_policy"
    MISSING_POLICY = "missing_policy"
    UNEXPECTED_POLICY = "unexpected_policy"

    ALL = (NO_BASELINE, UNKNOWN, MATCHES, DIFFERENT_POLICY, MISSING_POLICY, UNEXPECTED_POLICY)
    LABELS = {
        NO_BASELINE: "No approved expectation covers this device",
        UNKNOWN: "Assignment unknown (not collected or no Patch Management entry)",
        MATCHES: "Matches the approved expectation",
        DIFFERENT_POLICY: "A different policy is assigned",
        MISSING_POLICY: "Expected a policy; No Policy is explicitly configured",
        UNEXPECTED_POLICY: "Expected no policy; a policy is assigned",
    }


def approved_baselines(customer_id: Any) -> dict[tuple[str, str], ExpectedPatchPolicy]:
    return {
        (b.scope_type, b.scope_external_id): b
        for b in ExpectedPatchPolicy.objects.filter(customer_id=customer_id, state=ExpectedPatchPolicy.State.APPROVED)
    }


def baseline_for(
    baselines: dict[tuple[str, str], ExpectedPatchPolicy], org_id: str, site_id: str, group_id: str
) -> ExpectedPatchPolicy | None:
    for key in (("group", group_id), ("site", site_id), ("organization", org_id)):
        if key[1] and key in baselines:
            return baselines[key]
    return None


def drift(baseline: ExpectedPatchPolicy | None, patch_state: str, policy_id: str) -> str:
    if baseline is None:
        return Drift.NO_BASELINE
    if patch_state in (PatchPolicyState.UNKNOWN, PatchPolicyState.NOT_REPORTED):
        return Drift.UNKNOWN
    if baseline.expect_no_policy:
        return Drift.MATCHES if patch_state == PatchPolicyState.EXPLICIT_NONE else Drift.UNEXPECTED_POLICY
    if patch_state == PatchPolicyState.EXPLICIT_NONE:
        return Drift.MISSING_POLICY
    return Drift.MATCHES if policy_id == baseline.expected_policy_id else Drift.DIFFERENT_POLICY
