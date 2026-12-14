"""PAT-03: the Patching overview (spec §8.2) for one customer, from data the portal already holds.

Each current device has one status, the first that applies:
- ``failed``: a patch failure notification in the last 7 days;
- ``pending``: OS update data was read and at least one update is available;
- ``up_to_date``: OS update data was read and nothing is available;
- ``not_reporting``: no OS update data (never counted as up to date).

Compliance uses the dashboard formula: devices reporting with no available update / devices reporting (``None`` when
none report), so the dashboard and this page agree. "Reboot required" comes only from the optional Patch state script
(PST-01): VSA X documents no such field, so without the script it is ``None``.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from .models import UpdateStatus

STATUSES = ("up_to_date", "pending", "failed", "not_reporting")
FAILED_DAYS = 7
TREND_DAYS = 30
REBOOT_NOTE = (
    "Not available: VSA X documents no reboot-required field. Add the Patch state script (PST-01) to collect it."
)
REBOOT_SCRIPT_NOTE = "From the Patch state script: devices whose latest run reported a pending reboot."


def _pct(part: int, whole: int) -> float | None:
    return round(100 * part / whole, 1) if whole else None


def _ring_values(customer_id: Any, field_name: str) -> dict[str, str]:
    from apps.inventory.models import DeviceCustomField
    from apps.inventory.queries import current_generations

    if not field_name:
        return {}
    return {
        str(a): v
        for a, v in DeviceCustomField.objects.filter(
            customer_id=customer_id, generation__in=current_generations(customer_id), name__iexact=field_name
        ).values_list("asset_id", "value")
    }


def _breakdown(devices: list[dict[str, Any]], key: str, label: str) -> list[dict[str, Any]]:
    rows: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"key": "", "label": "", "devices": 0, "reporting": 0, "zero": 0, **dict.fromkeys(STATUSES, 0)}
    )
    for d in devices:
        r = rows[d[key]]
        r["key"], r["label"] = d[key], d[label] or r["label"]
        r["devices"] += 1
        r[d["status"]] += 1
        r["reporting"] += d["reporting"]
        r["zero"] += d["zero"]
    out = []
    for r in rows.values():
        reporting, zero = r.pop("reporting"), r.pop("zero")
        out.append({**r, "compliance_pct": _pct(zero, reporting)})
    out.sort(key=lambda r: (r["compliance_pct"] is None, r["compliance_pct"] or 0, r["label"].casefold()))
    return out


def overview(customer: Any, *, asset_ids: Any = None) -> dict[str, Any]:
    from apps.alerts.operations import compliance_trend
    from apps.core.models import PortalSettings
    from apps.inventory.queries import current_observations
    from apps.reporting.trends import trend_points

    from . import failures
    from .error_groups import placement
    from .queries import current_patch_observations

    cfg = PortalSettings.load()
    obs = current_observations(customer.id)
    if asset_ids is not None:
        obs = obs.filter(asset_id__in=asset_ids)
    ids = [str(a) for a in obs.values_list("asset_id", flat=True)]
    where = placement(customer.id)
    patch = {
        str(a): (status, count)
        for a, status, count in current_patch_observations(customer.id)
        .filter(asset_id__in=ids)
        .values_list("asset_id", "available_status", "available_count")
    }
    failed = {
        str(a)
        for a in failures.failures(customer.id, days=FAILED_DAYS)
        .filter(asset_id__in=ids)
        .values_list("asset_id", flat=True)
    }
    policies = failures.policy_by_asset(customer.id, ids)
    rings = _ring_values(customer.id, cfg.ring_field_name)
    devices = []
    for a in ids:
        status, count = patch.get(a, ("", None))
        reporting = status == UpdateStatus.COLLECTED and count is not None
        zero = reporting and count == 0
        if a in failed:
            state = "failed"
        elif reporting:
            state = "up_to_date" if zero else "pending"
        else:
            state = "not_reporting"
        w = where.get(a, {})
        policy = policies.get(a, "")
        ring = rings.get(a, "")
        devices.append(
            {
                "status": state,
                "reporting": int(reporting),
                "zero": int(zero),
                "site": w.get("site_external_id", ""),
                "site_label": w.get("site_name") or w.get("site_external_id") or "(no site)",
                "group": w.get("group_external_id", ""),
                "group_label": w.get("group_name") or w.get("group_external_id") or "(no group)",
                "policy": policy,
                "policy_label": policy or "(no policy)",
                "ring": ring,
                "ring_label": ring or "(no value)",
            }
        )
    from .models import DevicePatchState
    from .patch_state import PURPOSE, configured

    reboot = (
        DevicePatchState.objects.filter(
            customer=customer,
            asset_id__in=ids,
            reboot_pending=True,
            collector__purpose=PURPOSE,
            collector__enabled=True,
        ).count()
        if configured(customer)
        else None
    )
    reporting = sum(d["reporting"] for d in devices)
    counts = {s: sum(1 for d in devices if d["status"] == s) for s in STATUSES}
    trend = compliance_trend(trend_points(customer.id, TREND_DAYS)["points"]) if devices and asset_ids is None else []
    return {
        "kpis": {
            "devices": len(devices),
            "reporting": reporting,
            **counts,
            "compliance_pct": _pct(sum(d["zero"] for d in devices), reporting),
            "target_pct": cfg.patch_target_pct,
            "reboot_required": reboot,
        },
        "reboot_note": REBOOT_NOTE if reboot is None else REBOOT_SCRIPT_NOTE,
        "trend": trend,
        "ring_field": cfg.ring_field_name,
        "breakdown": {
            "site": _breakdown(devices, "site", "site_label"),
            "group": _breakdown(devices, "group", "group_label"),
            "policy": _breakdown(devices, "policy", "policy_label"),
            "ring": _breakdown(devices, "ring", "ring_label") if cfg.ring_field_name else [],
        },
    }
