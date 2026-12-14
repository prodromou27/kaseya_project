"""PST-02: patch history for one customer, from data the portal already holds.

* ``installs``: OS updates VSA X lists as installed on the current devices, with ``InstalledAt`` inside the period.
  ``InstalledAt`` is documented without a timezone, so it is shown and grouped by its own date, as reported. VSA X
  lists what is installed now; an update that was installed and later removed is not in this list.
* ``pending_trend``: devices with pending OS updates per day, from the retained daily snapshots (the latest per day and
  source; days without a snapshot have no point). The devices counted are the current devices, grouped by their
  current patch policy or ring, so a line follows the same devices over the whole period.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from typing import Any

from django.utils import timezone

PERIODS = (7, 30, 90)
GROUP_BY = ("policy", "ring")
NO_GROUP = {"policy": "(no policy)", "ring": "(no value)"}


def _current_ids(customer: Any, asset_ids: Any) -> list[str]:
    from apps.inventory.queries import current_observations

    obs = current_observations(customer.id)
    if asset_ids is not None:
        obs = obs.filter(asset_id__in=asset_ids)
    return [str(a) for a in obs.values_list("asset_id", flat=True)]


def installs(customer: Any, *, asset_ids: Any, days: int, search: str = "") -> dict[str, Any]:
    """Installed updates with an ``InstalledAt`` date in the last ``days`` days (by its reported date), newest first,
    and the number of updates and devices per day (every day of the period, 0 when nothing was installed)."""
    from .models import DeviceOsUpdate
    from .queries import current_device_updates

    today = timezone.now().date()
    first = today - timedelta(days=days - 1)
    qs = (
        current_device_updates(customer.id)
        .filter(state=DeviceOsUpdate.State.INSTALLED, installed_at_raw__gte=first.isoformat())
        .exclude(installed_at_raw="")
    )
    if asset_ids is not None:
        qs = qs.filter(asset_id__in=asset_ids)
    rows = [
        {
            "asset_id": str(r["asset_id"]),
            "hostname": r["patch_observation__observation__hostname"],
            "installed_at": r["installed_at_raw"],
            "kb_article": r["os_update__kb_article"],
            "title": r["os_update__title"],
            "severity": r["severity"],
            "category": r["category"],
            "installed_by_agent": r["installed_by_agent"],
        }
        for r in qs.values(
            "asset_id",
            "patch_observation__observation__hostname",
            "installed_at_raw",
            "os_update__kb_article",
            "os_update__title",
            "severity",
            "category",
            "installed_by_agent",
        )
    ]
    per_day: dict[str, list[Any]] = {(first + timedelta(days=i)).isoformat(): [0, set()] for i in range(days)}
    for r in rows:
        day = per_day.get(r["installed_at"][:10])
        if day is not None:  # a date after today (device clock) is listed but not charted
            day[0] += 1
            day[1].add(r["asset_id"])
    if term := search.strip().casefold()[:100]:
        rows = [
            r
            for r in rows
            if term in r["hostname"].casefold() or term in f"kb{r['kb_article']}" or term in r["title"].casefold()
        ]
    rows.sort(key=lambda r: (r["installed_at"], r["hostname"].casefold()), reverse=True)
    return {
        "days": days,
        "first_day": first.isoformat(),
        "per_day": [{"day": d, "installs": n, "devices": len(a)} for d, (n, a) in per_day.items()],
        "devices": len({r["asset_id"] for r in rows}),
        "rows": rows,
    }


def _groups(customer: Any, ids: list[str], by: str) -> dict[str, str]:
    from apps.core.models import PortalSettings

    from .failures import policy_by_asset
    from .overview import _ring_values

    values = (
        policy_by_asset(customer.id, ids)
        if by == "policy"
        else _ring_values(customer.id, PortalSettings.load().ring_field_name)
    )
    return {a: values.get(a) or NO_GROUP[by] for a in ids}


def pending_trend(customer: Any, *, asset_ids: Any, days: int, by: str) -> dict[str, Any]:
    """Per day and group: current devices whose OS updates were read that day, and those with pending updates."""
    from apps.reporting.trends import daily_generations

    from .models import DeviceOsUpdate, PatchObservation, UpdateStatus

    ids = _current_ids(customer, asset_ids)
    group_of = _groups(customer, ids, by)
    sizes: dict[str, int] = defaultdict(int)
    for g in group_of.values():
        sizes[g] += 1
    days_seen: dict[str, dict[str, set[str]]] = {}
    for gen in daily_generations(customer.id, days):
        day = days_seen.setdefault(gen.published_at.date().isoformat(), {"reporting": set(), "pending": set()})
        day["reporting"].update(
            str(a)
            for a in PatchObservation.objects.filter(
                generation=gen, available_status=UpdateStatus.COLLECTED
            ).values_list("asset_id", flat=True)
        )
        day["pending"].update(
            str(a)
            for a in DeviceOsUpdate.objects.filter(generation=gen, state=DeviceOsUpdate.State.AVAILABLE)
            .values_list("asset_id", flat=True)
            .distinct()
        )
    order = sorted(sizes, key=lambda g: (-sizes[g], g.casefold()))
    points = []
    for day, seen in sorted(days_seen.items()):
        values = {g: {"reporting": 0, "pending": 0} for g in order}
        for a in seen["reporting"]:
            if a in group_of:
                v = values[group_of[a]]
                v["reporting"] += 1
                v["pending"] += a in seen["pending"]
        points.append({"day": day, "groups": [{"group": g, **values[g]} for g in order]})
    return {
        "days": days,
        "by": by,
        "groups": [{"group": g, "devices": sizes[g]} for g in order],
        "points": points,
    }
