"""DSH-01: dashboard widget and filter validation (allowlisted types, metrics and sizes; customer-checked reports)."""

from __future__ import annotations

import uuid
from typing import Any

from rest_framework import serializers

MAX_WIDGETS = 24
SIZES = ("s", "m", "l")
KPI_METRICS = ("devices", "patch_compliance", "failed_patches", "onboarded_30d")
ALERT_CATEGORIES = ("all", "patching", "health", "placement")
PLAIN = ("update_status", "top_errors", "sites")  # the Operations widgets, no settings
TYPES = ("kpi", "alerts", "report", *PLAIN)
FILTER_KEYS = ("site", "group", "os")  # dashboard device filters (Devices page names)


def _bad(message: str) -> serializers.ValidationError:
    return serializers.ValidationError({"widgets": message})


def _report(customer: Any, owner: Any, visibility: str, value: Any, title: str) -> dict[str, Any]:
    from apps.reporting.models import ReportDefinition

    try:
        pk = uuid.UUID(str(value))
    except ValueError as exc:
        raise _bad(f"{title}: choose a saved report.") from exc
    d = ReportDefinition.objects.filter(pk=pk, customer=customer, report_type="custom").first()
    if d is None or (d.owner_id != owner.pk and not d.shared):
        raise _bad(f"{title}: saved report not found.")
    if visibility == "shared" and not d.shared:
        raise _bad(f"{title}: a shared dashboard can only show shared reports. Share the report first.")
    return {"definition": str(d.pk)}


def clean(
    customer: Any, owner: Any, visibility: str, widgets: Any, existing: list[dict[str, Any]] | None = None
) -> list[dict[str, Any]]:
    """``existing``: the stored widgets. A report widget saved unchanged (same id and report) is kept as it was, so
    unsharing or deleting a report never blocks other edits; its data endpoint still refuses what the viewer may not
    see. New or changed report widgets are checked."""
    kept = {
        w["id"]: w["config"].get("definition")
        for w in existing or []
        if isinstance(w, dict) and w.get("type") == "report" and isinstance(w.get("config"), dict)
    }
    if not isinstance(widgets, list):
        raise _bad("Widgets must be a list.")
    if len(widgets) > MAX_WIDGETS:
        raise _bad(f"At most {MAX_WIDGETS} widgets.")
    out, seen = [], set()
    for i, w in enumerate(widgets, start=1):
        if not isinstance(w, dict):
            raise _bad(f"Widget {i} is not an object.")
        wid, kind, size = str(w.get("id") or ""), w.get("type"), w.get("size") or "m"
        title = str(w.get("title") or "").strip()[:80]
        label = f"Widget {i}"
        if not wid or len(wid) > 40 or wid in seen:
            raise _bad(f"{label}: needs a unique id (at most 40 characters).")
        seen.add(wid)
        if kind not in TYPES:
            raise _bad(f"{label}: unknown widget type.")
        if size not in SIZES:
            raise _bad(f"{label}: size must be s, m or l.")
        config = w.get("config") if isinstance(w.get("config"), dict) else {}
        if kind == "kpi":
            if config.get("metric") not in KPI_METRICS:
                raise _bad(f"{label}: unknown KPI.")
            config = {"metric": config["metric"]}
        elif kind == "alerts":
            category = config.get("category") or "all"
            if category not in ALERT_CATEGORIES:
                raise _bad(f"{label}: unknown alert category.")
            config = {"category": category}
        elif kind == "report":
            ref = config.get("definition")
            if wid in kept and kept[wid] == ref and ref:
                config = {"definition": str(ref)}
            else:
                config = _report(customer, owner, visibility, ref, label)
        else:
            config = {}
        out.append({"id": wid, "type": kind, "size": size, "title": title, "config": config})
    return out


def clean_filters(customer: Any, filters: Any) -> dict[str, Any]:
    from apps.inventory.population import asset_ids

    if filters in (None, ""):
        return {}
    if not isinstance(filters, dict) or set(filters) - {"device_filters", "days"}:
        raise serializers.ValidationError({"filters": "Use device_filters and days."})
    devices = filters.get("device_filters") or {}
    if not isinstance(devices, dict) or set(devices) - set(FILTER_KEYS):
        raise serializers.ValidationError({"filters": "Dashboard device filters are site, group and os."})
    devices = {k: str(v)[:255] for k, v in devices.items() if v not in (None, "")}
    if devices:
        asset_ids(customer, devices)  # same validation as the Devices page
    days = filters.get("days")
    if days in (None, ""):
        days = None
    elif isinstance(days, bool) or not isinstance(days, int) or not 1 <= days <= 365:
        raise serializers.ValidationError({"filters": "Days must be from 1 to 365."})
    out: dict[str, Any] = {}
    if devices:
        out["device_filters"] = dict(sorted(devices.items()))
    if days:
        out["days"] = days
    return out
