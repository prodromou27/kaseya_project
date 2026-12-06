"""OPS-02: one customer's Operations dashboard figures (spec §8.1), from data the portal already holds.

Definitions (also in the User guide):
- patch compliance = devices reporting OS update data with no available update / devices reporting (null if none);
- online = health connectivity "online"; offline = offline + stale + never seen;
- failed patches = devices with a patch failure notification in the last 7 days;
- new in 30 days = active devices the portal first saw in the last 30 days.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from typing import Any

from django.core.cache import cache
from django.utils import timezone

from .issues import CACHE_SECONDS, LOW_DISK_STATES, NOT_SEEN_STATES, invalidate, snapshot_key

__all__ = ["compliance_trend", "invalidate", "summary"]

TREND_DAYS = 30
SITES_SHOWN = 10


def _pct(part: int, whole: int) -> float | None:
    return round(100 * part / whole, 1) if whole else None


def _sites(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    # Keyed by source and site: two sources can both have a site "5".
    sites: dict[tuple[str, str], dict[str, Any]] = defaultdict(
        lambda: {
            "instance_id": "",
            "site_external_id": "",
            "site_name": "",
            "devices": 0,
            "low_disk": 0,
            "not_seen": 0,
            "no_group": 0,
            "issues": 0,
        }
    )
    for r in rows:
        s = sites[(r["instance_id"], r["site_external_id"] or "")]
        s["instance_id"] = r["instance_id"]
        s["site_external_id"] = r["site_external_id"] or ""
        s["site_name"] = r["site_name"] or s["site_name"]
        s["devices"] += 1
        low, unseen, nogroup = (
            r["disk"] in LOW_DISK_STATES,
            r["connectivity"] in NOT_SEEN_STATES,
            not r["group_external_id"],
        )
        s["low_disk"] += low
        s["not_seen"] += unseen
        s["no_group"] += nogroup
        s["issues"] += low or unseen or nogroup
    ranked = sorted((s for s in sites.values() if s["issues"]), key=lambda s: (-s["issues"], s["site_name"].casefold()))
    return ranked[:SITES_SHOWN]


def compliance_trend(points: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One point per day: sources of the same day are added up; never below 0 %."""
    days: dict[str, list[int]] = {}
    for p in points:
        r, a = days.setdefault(p["day"], [0, 0]), p["os_updates"]
        r[0] += a["devices_reporting"]
        r[1] += a["devices_with_available"]
    return [{"day": d, "pct": _pct(max(0, rep - avail), rep)} for d, (rep, avail) in sorted(days.items())]


def summary(customer: Any) -> dict[str, Any]:
    key = snapshot_key("operations", customer)
    data = cache.get(key)
    if data is None:
        data = _summary(customer)
        cache.set(key, data, CACHE_SECONDS)
    return data


def os_slices(devices: int, reporting: int, compliant: int, critical: int) -> dict[str, int]:
    """The OS update ring: four slices that always add up to ``devices``. Devices with updates are the reporting
    devices that are not up to date (other counts can include devices whose update list is incomplete)."""
    reporting = min(reporting, devices)
    compliant = min(compliant, reporting)
    missing = reporting - compliant
    critical = min(critical, missing)
    return {
        "compliant": compliant,
        "missing_critical": critical,
        "missing_other": missing - critical,
        "not_reporting": devices - reporting,
    }


def _summary(customer: Any) -> dict[str, Any]:
    from apps.core.models import PortalSettings
    from apps.inventory.health import device_rows
    from apps.inventory.models import Asset
    from apps.patching import failures
    from apps.patching import queries as os_queries
    from apps.reporting.trends import trend_points
    from apps.software import queries as sw_queries

    target = PortalSettings.load().patch_target_pct
    rows = device_rows(customer.id)
    online = sum(1 for r in rows if r["connectivity"] == "online")
    offline = sum(1 for r in rows if r["connectivity"] in NOT_SEEN_STATES)
    os = os_queries.summary(customer.id)
    reporting = os["devices_reporting_updates"]
    critical = os["devices_by_severity"].get("Critical", 0)
    fails = failures.summary(customer.id, 7)
    sw = sw_queries.summary(customer.id)["totals"]
    current = sw.get("current", 0) + sw.get("newer", 0)
    # Unknown = no justified classification only; excluded and unsupported installations are not "unknown".
    trend = compliance_trend(trend_points(customer.id, TREND_DAYS)["points"]) if rows else []
    new_since = timezone.now() - timedelta(days=30)
    return {
        "kpis": {
            "devices": len(rows),
            "online": online,
            "offline": offline,
            "patch_compliance_pct": _pct(os["devices_with_zero_available"], reporting),
            "patch_target_pct": target,
            "failed_patch_devices": fails["devices_affected"],
            "new_devices_30d": Asset.objects.filter(
                customer=customer, id__in=[r["asset_id"] for r in rows], created_at__gte=new_since
            ).count(),
        },
        "update_status": {
            "os": os_slices(len(rows), reporting, os["devices_with_zero_available"], critical),
            "third_party": {
                "current": current,
                "outdated": sw.get("outdated", 0),
                "unknown": sw.get("unknown", 0),
            },
        },
        "compliance_trend": trend,
        "top_errors": [
            {"kind": m["kind"], "message": m["message"], "count": m["count"]} for m in fails["top_messages"][:5]
        ],
        "sites": _sites(rows),
    }
