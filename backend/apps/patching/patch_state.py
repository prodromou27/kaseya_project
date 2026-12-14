"""PST-01: pending reboots and failed updates per device, from the optional VSA X "Patch state" script.

The VSA X API documents no reboot-required field and no per-attempt update result. Windows keeps both locally, so a
small PowerShell script (``apps/patching/scripts/PatchState.ps1``), added and scheduled in VSA X by the customer,
reports them as script output variables. The portal reads those variables through the SCR-01 script collector marked
``purpose=patch_state`` (read-only, allowlisted names only) and parses them here.

Output variables (all Text in VSA X; names fixed):

* ``PatchStateVersion``  - script format version ("2"; "1" had no per-update attempt count).
* ``RebootPending``      - "Yes" or "No" (Component Based Servicing or Windows Update says a restart is required).
* ``RebootReasons``      - comma list of ComponentServicing, WindowsUpdate, FileRename (FileRename alone does not set
  RebootPending: many installers leave it behind).
* ``LastInstallAt``      - newest successful update install in the Windows Update history, ISO 8601 UTC, or "".
* ``FailedAttempts30d``  - failed or aborted install attempts in the last 30 days.
* ``FailingUpdates``     - updates whose latest attempt in 30 days failed, newest first, ``at|KB|code|attempts`` joined
  by ";" (``attempts``: failed attempts of that update in 30 days; absent in format 1).

Devices without a value are "not collected", never "no reboot" or "no failures".
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import Any

from django.utils import timezone
from django.utils.dateparse import parse_datetime

from .cause_seed import normalize_code

PURPOSE = "patch_state"
VARIABLES = [
    "FailedAttempts30d",
    "FailingUpdates",
    "LastInstallAt",
    "PatchStateVersion",
    "RebootPending",
    "RebootReasons",
]
REASONS = ("ComponentServicing", "WindowsUpdate", "FileRename")
FAILING_KEPT = 10
REPEAT_ATTEMPTS = 2  # PST-02: "the same update failed twice"
STALE_DAYS = 7
_KB = re.compile(r"^KB(\d{5,8})$", re.IGNORECASE)


def _value(values: dict[str, Any], name: str) -> str:
    item = values.get(name)
    raw = item.get("value") if isinstance(item, dict) else None
    return str(raw).strip() if raw is not None else ""


def _when(text: str) -> datetime | None:
    parsed = parse_datetime(text) if text else None
    if parsed is None:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _bool(text: str) -> bool | None:
    t = text.casefold()
    if t in {"yes", "true", "1"}:
        return True
    if t in {"no", "false", "0"}:
        return False
    return None


def _count(text: str) -> int | None:
    return int(text) if text.isdigit() and len(text) <= 6 else None


def parse_failing(text: str) -> list[dict[str, Any]]:
    """``at|KB|code[|attempts];...`` -> [{at, kb, code, attempts}] newest first; ``attempts`` is None when the
    script (format 1) did not report it. Malformed entries are skipped, never guessed."""
    out = []
    for entry in text.split(";"):
        parts = [p.strip() for p in entry.split("|")]
        if len(parts) not in (3, 4):
            continue
        attempts = _count(parts[3]) if len(parts) == 4 else None
        if len(parts) == 4 and attempts is None:
            continue
        at = _when(parts[0])
        kb = _KB.match(parts[1])
        code = normalize_code(parts[2]) or ("aborted" if parts[2].casefold() == "aborted" else None)
        if at is None or code is None:
            continue
        out.append({"at": at.isoformat(), "kb": f"KB{kb.group(1)}" if kb else "", "code": code, "attempts": attempts})
    out.sort(key=lambda f: f["at"], reverse=True)
    return out[:FAILING_KEPT]


def parse(values: dict[str, Any]) -> dict[str, Any]:
    reasons = [r for r in (x.strip() for x in _value(values, "RebootReasons").split(",")) if r in REASONS]
    return {
        "script_version": _value(values, "PatchStateVersion")[:10],
        "reboot_pending": _bool(_value(values, "RebootPending")),
        "reboot_reasons": sorted(set(reasons), key=REASONS.index),
        "last_install_at": _when(_value(values, "LastInstallAt")),
        "failed_attempts_30d": _count(_value(values, "FailedAttempts30d")),
        "failing_updates": parse_failing(_value(values, "FailingUpdates")),
    }


def record(collector: Any, asset: Any, customer: Any, values: dict[str, Any], executed_at: datetime | None) -> None:
    """Store the parsed state of one device's latest successful run. Keeps when "reboot pending" was first read."""
    from .models import DevicePatchState

    now = timezone.now()
    parsed = parse(values)
    previous = DevicePatchState.objects.filter(asset=asset).first()
    first_seen = None
    if parsed["reboot_pending"]:
        kept = previous and previous.reboot_pending and previous.reboot_first_seen_at
        first_seen = previous.reboot_first_seen_at if kept else (executed_at or now)
    DevicePatchState.objects.update_or_create(
        asset=asset,
        defaults={
            "customer": customer,
            "collector": collector,
            "executed_at": executed_at,
            "reboot_first_seen_at": first_seen,
            "read_at": now,
            **parsed,
        },
    )


def failing(state: Any) -> list[dict[str, Any]]:
    """Stored failing updates with ``attempts`` always present (rows stored from format 1 have none)."""
    return [{**f, "attempts": f.get("attempts")} for f in (state.failing_updates if state else [])]


def repeated(failures: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Failing updates that failed at least twice in 30 days (unknown counts never match)."""
    return [f for f in failures if (f["attempts"] or 0) >= REPEAT_ATTEMPTS]


def _vsax_last_install(customer_id: Any, ids: list[str]) -> dict[str, str]:
    """Newest ``InstalledAt`` VSA X reported per device (vendor value, documented without timezone)."""
    from django.db.models import Max

    from .models import DeviceOsUpdate
    from .queries import current_device_updates

    return {
        str(r["asset_id"]): r["last"]
        for r in current_device_updates(customer_id)
        .filter(state=DeviceOsUpdate.State.INSTALLED, asset_id__in=ids)
        .exclude(installed_at_raw="")
        .values("asset_id")
        .annotate(last=Max("installed_at_raw"))
    }


def configured(customer: Any) -> bool:
    from apps.automation.models import ScriptCollector
    from apps.customers.models import CustomerSourceMapping

    instances = CustomerSourceMapping.objects.filter(customer=customer, mapping_status="approved").values(
        "integration_instance_id"
    )
    return ScriptCollector.objects.filter(integration_instance_id__in=instances, purpose=PURPOSE, enabled=True).exists()


def rows(customer: Any, *, asset_ids: Any = None) -> list[dict[str, Any]]:
    """One row per current device: pending updates (VSA X), reboot and failures (script), last install, placement."""
    from apps.automation.models import DeviceScriptValue
    from apps.core.models import PortalSettings
    from apps.inventory.queries import current_observations

    from .error_groups import placement
    from .failures import policy_by_asset
    from .models import DevicePatchState, PatchErrorCause, UpdateStatus
    from .overview import _ring_values
    from .queries import current_patch_observations, pending_by_device

    obs = current_observations(customer.id)
    if asset_ids is not None:
        obs = obs.filter(asset_id__in=asset_ids)
    devices = {str(a): h for a, h in obs.values_list("asset_id", "hostname")}
    ids = list(devices)
    reporting = {
        str(a)
        for a in current_patch_observations(customer.id)
        .filter(asset_id__in=ids, available_status=UpdateStatus.COLLECTED)
        .values_list("asset_id", flat=True)
    }
    pending = {d["asset_id"]: d for d in pending_by_device(customer.id, asset_ids=ids)}
    states = {
        str(s.asset_id): s
        for s in DevicePatchState.objects.filter(
            customer=customer, asset_id__in=ids, collector__purpose=PURPOSE, collector__enabled=True
        )
    }
    script_runs = {
        str(a): st
        for a, st in DeviceScriptValue.objects.filter(
            customer=customer, asset_id__in=ids, collector__purpose=PURPOSE, collector__enabled=True
        ).values_list("asset_id", "state")
    }
    codes = {f["code"] for s in states.values() for f in s.failing_updates[:1]}
    causes = {c.code: c for c in PatchErrorCause.objects.filter(code__in=codes)}
    vsax_install = _vsax_last_install(customer.id, ids)
    where = placement(customer.id)
    policies = policy_by_asset(customer.id, ids)
    rings = _ring_values(customer.id, PortalSettings.load().ring_field_name)
    now = timezone.now()
    out = []
    for a, hostname in devices.items():
        p = pending.get(a)
        s = states.get(a)
        w = where.get(a, {})
        fails = failing(s)
        failure = fails[0] if fails else None
        cause = causes.get(failure["code"]) if failure else None
        since = s.reboot_first_seen_at if s and s.reboot_pending else None
        if s and s.last_install_at:
            last_install, source = s.last_install_at.isoformat(), "script"
        elif a in vsax_install:
            last_install, source = vsax_install[a], "vsax"
        else:
            last_install, source = None, ""
        out.append(
            {
                "asset_id": a,
                "hostname": hostname,
                "site_name": w.get("site_name", ""),
                "group_external_id": w.get("group_external_id", ""),
                "group_name": w.get("group_name", ""),
                "policy": policies.get(a, ""),
                "ring": rings.get(a, ""),
                "pending": (p["available"] if p else 0) if a in reporting else None,
                "critical": p["critical"] if p else 0,
                "oldest_days": p["age_days"] if p else None,
                "last_install_at": last_install,
                "last_install_source": source,
                "script": "collected" if s else script_runs.get(a, "not_read"),
                "script_ran_at": s.executed_at.isoformat() if s and s.executed_at else None,
                "script_stale": bool(s and s.executed_at and now - s.executed_at > timedelta(days=STALE_DAYS)),
                "reboot_pending": s.reboot_pending if s else None,
                "reboot_reasons": s.reboot_reasons if s else [],
                "reboot_since": since.isoformat() if since else None,
                "reboot_days": (now - since).days if since else None,
                "failed_attempts_30d": s.failed_attempts_30d if s else None,
                "failing_updates": fails,
                "repeat_failing": bool(repeated(fails)),
                "last_failure": None
                if failure is None
                else {
                    **failure,
                    "meaning": cause.meaning if cause else "",
                    "likely_cause": cause.likely_cause if cause else "",
                    "fix": cause.fix if cause else "",
                },
            }
        )
    out.sort(key=_order)
    return out


def _order(r: dict[str, Any]) -> tuple[Any, ...]:
    """Failing first, then reboot pending longest, then most critical / oldest pending."""
    return (
        not r["failing_updates"],
        not r["reboot_pending"],
        -(r["reboot_days"] or 0),
        -r["critical"],
        -(r["oldest_days"] or 0),
        r["hostname"].casefold(),
    )


def filter_rows(items: list[dict[str, Any]], params: Any) -> list[dict[str, Any]]:
    show = params.get("show", "")
    if show == "reboot":
        items = [r for r in items if r["reboot_pending"]]
    elif show == "failing":
        items = [r for r in items if r["failing_updates"]]
    elif show == "repeat":
        items = [r for r in items if r["repeat_failing"]]
    elif show == "overdue":
        items = [r for r in items if (r["oldest_days"] or 0) >= 30]
    elif show == "not_collected":
        items = [r for r in items if r["script"] != "collected"]
    for key in ("policy", "ring"):
        if value := params.get(key):
            want = "" if value == "__none__" else value
            items = [r for r in items if r[key] == want]
    if term := (params.get("search") or "").strip().casefold()[:100]:
        items = [r for r in items if term in r["hostname"].casefold()]
    return items


def summary(items: list[dict[str, Any]], is_configured: bool) -> dict[str, Any]:
    collected = [r for r in items if r["script"] == "collected"]
    ran = sorted(r["script_ran_at"] for r in collected if r["script_ran_at"])
    return {
        "devices": len(items),
        "configured": is_configured,
        "script_collected": len(collected),
        "script_never_run": sum(r["script"] == "never_run" for r in items),
        "script_stale": sum(r["script_stale"] for r in items),
        "oldest_script_run": ran[0] if ran else None,
        "reboot_pending": sum(bool(r["reboot_pending"]) for r in items),
        "reboot_over_7d": sum((r["reboot_days"] or 0) >= 7 for r in items),
        "failing": sum(bool(r["failing_updates"]) for r in items),
        "repeat_failing": sum(r["repeat_failing"] for r in items),
        "failed_attempts_30d": sum(r["failed_attempts_30d"] or 0 for r in collected),
        "pending": sum(bool(r["pending"]) for r in items),
        "overdue_30d": sum((r["oldest_days"] or 0) >= 30 for r in items),
        "pending_reporting": sum(r["pending"] is not None for r in items),
    }
