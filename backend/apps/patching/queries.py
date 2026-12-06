"""Customer-keyed OS update read models (RPT-04 basis). Definitions follow docs/REPORTING.md §2:
counts are based on actual ``AvailableUpdates`` records; devices whose section was absent or unsupported are
reported separately and are never counted as "0 missing updates"."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from django.db.models import Count, Q, QuerySet

from apps.inventory.queries import current_generations

from .models import DeviceOsUpdate, PatchObservation, UpdateStatus

FRESHNESS_NOTE = (
    "The VSA X API does not document a per-device update-scan timestamp. Freshness shown is the portal collection "
    "time and the device's LastSeenOnline."
)
SEVERITIES = ["Critical", "Important", "Moderate", "Low", "Unspecified"]


def current_patch_observations(customer_id: Any) -> QuerySet[PatchObservation]:
    return PatchObservation.objects.filter(customer_id=customer_id, generation__in=current_generations(customer_id))


def current_device_updates(customer_id: Any) -> QuerySet[DeviceOsUpdate]:
    return DeviceOsUpdate.objects.filter(
        customer_id=customer_id, generation__in=current_generations(customer_id)
    ).select_related("os_update", "patch_observation__observation")


def summary(customer_id: Any) -> dict[str, Any]:
    pos = current_patch_observations(customer_id)
    by_available = {s: 0 for s in UpdateStatus.values}
    for row in pos.values("available_status").annotate(n=Count("id")):
        by_available[row["available_status"]] = row["n"]
    by_installed = {s: 0 for s in UpdateStatus.values}
    for row in pos.values("installed_status").annotate(n=Count("id")):
        by_installed[row["installed_status"]] = row["n"]
    collected = pos.filter(available_status=UpdateStatus.COLLECTED)
    available_rows = current_device_updates(customer_id).filter(state=DeviceOsUpdate.State.AVAILABLE)
    # One pass over the available-update rows for all device counts (was six scans; P5-06).
    known = Q()
    for sev in SEVERITIES:
        known |= Q(severity__iexact=sev)
    counts = available_rows.aggregate(
        any=Count("asset_id", distinct=True),
        other=Count("asset_id", distinct=True, filter=~known),
        **{f"sev_{sev}": Count("asset_id", distinct=True, filter=Q(severity__iexact=sev)) for sev in SEVERITIES},
    )
    devices_any = counts["any"]
    by_severity = {sev: counts[f"sev_{sev}"] for sev in SEVERITIES}
    other_severity = counts["other"]
    top = list(
        available_rows.values("os_update_id", "os_update__kb_article", "os_update__title", "os_update__severity")
        .annotate(devices=Count("asset_id", distinct=True))
        .order_by("-devices", "os_update__kb_article")[:50]
    )
    gens = list(current_generations(customer_id))
    return {
        "as_of": [g.published_at for g in gens],
        "generation_ids": [str(g.id) for g in gens],
        "data_basis": sorted({g.data_basis for g in gens}),
        "devices_total": pos.count(),
        "available_section": by_available,
        "devices_reporting_updates": collected.count(),
        "devices_with_available_updates": devices_any,
        "devices_with_zero_available": collected.filter(available_count=0).count(),
        "devices_by_severity": by_severity,
        "devices_with_other_severity": other_severity,
        "installed_section": by_installed,
        "top_available_updates": [
            {
                "os_update_id": str(r["os_update_id"]),
                "kb_article": r["os_update__kb_article"],
                "title": r["os_update__title"],
                "severity": r["os_update__severity"],
                "devices": r["devices"],
            }
            for r in top
        ],
        "freshness_note": FRESHNESS_NOTE,
        "scope_note": "Operating-system updates reported by VSA X only. Not third-party application patches.",
    }


def _uuid(value: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(value)
    except ValueError:
        return None


def filtered_device_updates(customer_id: Any, params: Any) -> QuerySet[DeviceOsUpdate]:
    qs = current_device_updates(customer_id)
    state = params.get("state")
    if state in DeviceOsUpdate.State.values:
        qs = qs.filter(state=state)
    severity = (params.get("severity") or "").strip()[:32]
    if severity:
        qs = qs.filter(severity__iexact=severity)
    kb = (params.get("kb") or "").strip().upper().removeprefix("KB")[:10]
    if kb:
        qs = qs.filter(os_update__kb_article=kb) if kb.isdigit() else qs.none()
    for param, field in (("asset", "asset_id"), ("os_update", "os_update_id")):
        value = (params.get(param) or "").strip()
        if value:
            parsed = _uuid(value)
            qs = qs.filter(**{field: parsed}) if parsed else qs.none()
    return search_update_rows(qs, params.get("search") or "")


def filtered_devices(customer_id: Any, params: Any) -> QuerySet[PatchObservation]:
    qs = current_patch_observations(customer_id).select_related("observation", "asset")
    return filter_device_coverage(qs, params)


def filter_device_coverage(qs: QuerySet[PatchObservation], params: Any) -> QuerySet[PatchObservation]:
    for param, field in (("available_status", "available_status"), ("installed_status", "installed_status")):
        value = params.get(param)
        if value in UpdateStatus.values:
            qs = qs.filter(**{field: value})
    if search := (params.get("search") or "").strip()[:100]:
        qs = qs.filter(Q(observation__hostname__icontains=search) | Q(asset__external_id__icontains=search))
    return qs


def search_update_rows(qs: QuerySet[DeviceOsUpdate], search: str) -> QuerySet[DeviceOsUpdate]:
    term = search.strip()[:100]
    if not term:
        return qs
    return qs.filter(
        Q(os_update__title__icontains=term)
        | Q(patch_observation__observation__hostname__icontains=term)
        | Q(os_update__kb_article__icontains=term.upper().removeprefix("KB"))
    )


def pending_by_device(customer_id: Any, *, severity: str = "", asset_ids: Any = None) -> list[dict[str, Any]]:
    """PAT-04: devices with at least one available OS update: counts by severity, the oldest release date and its age,
    and the KBs (newest first, at most 5). With ``severity``, only updates of that severity are counted."""
    from django.utils import timezone

    from .error_groups import placement

    rows = current_device_updates(customer_id).filter(state=DeviceOsUpdate.State.AVAILABLE)
    if severity:
        rows = rows.filter(severity__iexact=severity)
    if asset_ids is not None:
        rows = rows.filter(asset_id__in=asset_ids)
    devices: dict[str, dict[str, Any]] = {}
    for r in rows.values(
        "asset_id",
        "severity",
        "os_update__kb_article",
        "os_update__release_date",
        "patch_observation__observation__hostname",
    ):
        a = str(r["asset_id"])
        d = devices.setdefault(
            a,
            {
                "asset_id": a,
                "hostname": r["patch_observation__observation__hostname"],
                "available": 0,
                "critical": 0,
                "important": 0,
                "releases": [],
            },
        )
        d["available"] += 1
        sev = (r["severity"] or "").casefold()
        d["critical"] += sev == "critical"
        d["important"] += sev == "important"
        d["releases"].append((r["os_update__release_date"] or "", r["os_update__kb_article"] or ""))
    where = placement(customer_id)
    today = timezone.localdate()
    out = []
    for d in devices.values():
        releases = d.pop("releases")
        dated = sorted(x for x, _ in releases if x)
        oldest = dated[0] if dated else ""
        try:
            age = (today - date.fromisoformat(oldest)).days if oldest else None
        except ValueError:
            age = None
        kbs = [f"KB{kb}" for _, kb in sorted(releases, reverse=True) if kb]
        w = where.get(d["asset_id"], {})
        out.append(
            {
                **d,
                "site_name": w.get("site_name", ""),
                "group_external_id": w.get("group_external_id", ""),
                "group_name": w.get("group_name", ""),
                "oldest_release": oldest,
                "age_days": age,
                "kbs": list(dict.fromkeys(kbs))[:5],
            }
        )
    out.sort(key=pending_order)
    return out


def pending_order(d: dict[str, Any]) -> tuple[Any, ...]:
    """Most critical first, then the oldest pending release; an unknown age comes last (a release from today is 0)."""
    age = d["age_days"]
    return (-d["critical"], -(age if age is not None else -1), (d["hostname"] or "").casefold())
