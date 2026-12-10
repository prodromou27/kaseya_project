"""PAT-02: patch errors grouped by cause (spec §8.2).

Failures are VSA X device notifications (PFL-01). Each failure gets a fingerprint: the Windows error code when the
message names one (0x8xxxxxxx), otherwise the normalized message. A group shows the code and its documented meaning,
likely cause and fix from the cause library, the devices, sites and groups it hits, the KBs named, first and last
seen, and a per-day trend. Only devices whose notifications were read are covered (``coverage``).
"""

from __future__ import annotations

from collections import Counter
from datetime import timedelta
from typing import Any

from django.conf import settings
from django.utils import timezone

from . import failures

KBS_SHOWN = 10


def window(days: int) -> int:
    return max(1, min(days, settings.NOTIFICATION_WINDOW_DAYS))


def placement(customer_id: Any) -> dict[str, dict[str, str]]:
    """Site and group of each current device (current snapshot), with group names."""
    from apps.inventory.models import GroupNode
    from apps.inventory.queries import current_generations, current_observations

    names = {
        (str(gen), ext): name
        for gen, ext, name in GroupNode.objects.filter(
            customer_id=customer_id, generation__in=current_generations(customer_id)
        ).values_list("generation_id", "external_id", "name")
    }
    return {
        str(o["asset_id"]): {
            "site_external_id": o["site_external_id"] or "",
            "site_name": o["site_name"] or "",
            "group_external_id": o["group_external_id"] or "",
            "group_name": names.get((str(o["generation_id"]), o["group_external_id"]), ""),
        }
        for o in current_observations(customer_id).values(
            "asset_id", "generation_id", "site_external_id", "site_name", "group_external_id"
        )
    }


def groups(
    customer_id: Any,
    *,
    days: int,
    kind: str = "",
    kb: str = "",
    code: str = "",
    q: str = "",
    asset_ids: Any = None,
    device_scope: Any = None,
    asset: Any = None,
) -> dict[str, Any]:
    from apps.inventory.models import DeviceDetailFetch, DeviceNotification
    from apps.inventory.queries import current_generations, current_observations

    from .models import PatchErrorCause

    days = window(days)
    qs = failures.failures(customer_id, kind=kind, q=q, days=days, asset=asset, device_scope=device_scope)
    qs = failures.names_kb_or_code(qs, kb, code)
    if asset_ids is not None:
        qs = qs.filter(asset_id__in=asset_ids)
    rows = list(qs.values("asset_id", "occurred_at", "message", "fetch__observation__hostname"))
    where = placement(customer_id)
    # The window is the last ``days`` x 24 hours, so it starts part-way through a day: that day is in the trend too.
    today = timezone.localdate()
    first = timezone.localdate(timezone.now() - timedelta(days=days))
    day_list = [first + timedelta(days=i) for i in range((today - first).days + 1)]
    acc: dict[str, dict[str, Any]] = {}
    for r in rows:
        host = r["fetch__observation__hostname"] or ""
        fp, fp_code = failures.fingerprint(r["message"], host)
        if code and fp_code != code:
            continue
        g = acc.setdefault(
            fp,
            {
                "fingerprint": fp,
                "code": fp_code,
                "kinds": Counter(),
                "pattern": failures.normalized(r["message"], host),
                "sample_message": r["message"],
                "failures": 0,
                "assets": set(),
                "kbs": Counter(),
                "first_seen": None,
                "last_seen": None,
                "by_day": Counter(),
            },
        )
        asset_id = str(r["asset_id"])
        g["failures"] += 1
        g["assets"].add(asset_id)
        g["kinds"][failures.classify(r["message"]) or "third_party"] += 1
        g["kbs"].update(failures.extract_kbs(r["message"]))
        at = r["occurred_at"]
        if at:
            if g["first_seen"] is None or at < g["first_seen"]:
                g["first_seen"] = at
            if g["last_seen"] is None or at > g["last_seen"]:
                g["last_seen"] = at
                g["sample_message"] = r["message"]
            g["by_day"][timezone.localtime(at).date()] += 1
    causes = {
        c.code: c for c in PatchErrorCause.objects.filter(code__in=[g["code"] for g in acc.values() if g["code"]])
    }
    out = [_group(g, where, causes.get(g["code"]), day_list) for g in acc.values()]
    out.sort(key=lambda g: (-g["devices"], -g["failures"], g["fingerprint"]))
    in_scope = current_observations(customer_id)
    fetches = DeviceDetailFetch.objects.filter(
        customer_id=customer_id,
        generation__in=current_generations(customer_id),
        kind="notifications",
        status__in=["collected", "carried_forward"],
    )
    if asset_ids is not None:
        in_scope = in_scope.filter(asset_id__in=asset_ids)
        fetches = fetches.filter(asset_id__in=asset_ids)
    if asset:  # one device selected: coverage is about that device
        in_scope = in_scope.filter(asset_id=asset)
        fetches = fetches.filter(asset_id=asset)
    if device_scope:
        scoped = failures.assets_in_scope(customer_id, device_scope)
        in_scope = in_scope.filter(asset_id__in=scoped)
        fetches = fetches.filter(asset_id__in=scoped)
    gens = current_generations(customer_id).select_related("integration_instance")
    # NOT-EMPTY: an empty page must say whether VSA X sent anything at all (GV1: only "System registered.").
    notifications = DeviceNotification.objects.filter(
        fetch__in=fetches, occurred_at__gte=timezone.now() - timedelta(days=days)
    ).count()
    return {
        "days": days,
        "window_days": settings.NOTIFICATION_WINDOW_DAYS,
        "groups": out,
        "coverage": {
            "devices": in_scope.count(),
            "notifications_collected": fetches.values("asset_id").distinct().count(),
            "notifications": notifications,
            "notifications_enabled": any(g.integration_instance.notifications_budget > 0 for g in gens),
        },
    }


def _group(g: dict[str, Any], where: dict[str, dict[str, str]], cause: Any, day_list: list[Any]) -> dict[str, Any]:
    sites: dict[str, dict[str, Any]] = {}
    grps: dict[str, dict[str, Any]] = {}
    for a in g["assets"]:
        w = where.get(a, {"site_external_id": "", "site_name": "", "group_external_id": "", "group_name": ""})
        s = sites.setdefault(
            w["site_external_id"],
            {"site_external_id": w["site_external_id"], "site_name": w["site_name"], "devices": 0},
        )
        s["devices"] += 1
        x = grps.setdefault(
            w["group_external_id"],
            {"group_external_id": w["group_external_id"], "group_name": w["group_name"], "devices": 0},
        )
        x["devices"] += 1
    return {
        "fingerprint": g["fingerprint"],
        "code": g["code"],
        "kind": g["kinds"].most_common(1)[0][0],
        "pattern": g["pattern"],
        "sample_message": g["sample_message"],
        "cause": None
        if cause is None
        else {
            "meaning": cause.meaning,
            "likely_cause": cause.likely_cause,
            "fix": cause.fix,
            "reference_url": cause.reference_url,
        },
        "failures": g["failures"],
        "devices": len(g["assets"]),
        "sites": sorted(sites.values(), key=lambda s: (-s["devices"], s["site_name"].casefold())),
        "groups": sorted(grps.values(), key=lambda x: (-x["devices"], x["group_name"].casefold())),
        "kbs": [kb for kb, _ in g["kbs"].most_common(KBS_SHOWN)],
        "first_seen": g["first_seen"],
        "last_seen": g["last_seen"],
        "trend": [{"day": d.isoformat(), "failures": g["by_day"].get(d, 0)} for d in day_list],
    }


def failure_ids(qs: Any, fingerprint: str) -> list[Any]:
    """IDs of the failures in ``qs`` (already filtered by the request) with this fingerprint (drill-down)."""
    if fingerprint.startswith("code:"):
        qs = qs.filter(message__icontains=fingerprint[5:])
    return [
        r["id"]
        for r in qs.values("id", "message", "fetch__observation__hostname")
        if failures.fingerprint(r["message"], r["fetch__observation__hostname"] or "")[0] == fingerprint
    ]
