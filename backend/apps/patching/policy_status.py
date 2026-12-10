"""PPS-01: patch policy status - per policy, is it keeping its devices patched?

VSA X has no API for a policy's deployment progress or last run (``/patchmanagement/policies/{id}`` is configuration
only), so the status is *derived* from evidence already collected per device: assigned policy, available and
installed OS updates, last seen online, patch-failure notifications, the approved baseline and the policy's
configuration. Everything is scoped to one customer and to the given (current or report-pinned) generations.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from typing import Any

from django.db.models import Count, Max, Q
from django.utils import timezone

from .failures import failure_q
from .models import (
    AppliedPolicyObservation,
    DeviceOsUpdate,
    PatchObservation,
    PatchPolicyDefinition,
    PatchPolicyState,
    UpdateStatus,
)
from .policies import Drift, approved_baselines, baseline_for, drift

OFFLINE_DAYS, NO_INSTALL_DAYS, FAILURE_DAYS, FAILURE_SHARE = 7, 30, 7, 20
THRESHOLDS = {
    "offline_days": OFFLINE_DAYS,
    "no_install_days": NO_INSTALL_DAYS,
    "failure_days": FAILURE_DAYS,
    "failure_share": FAILURE_SHARE,
}
VERDICTS = {
    "at_risk": "At risk",
    "attention": "Attention",
    "not_enough_data": "Not enough data",
    "healthy": "Healthy",
    "no_policy": "No policy",
    "unknown": "Unknown",
}
_ORDER = ("at_risk", "attention", "not_enough_data", "healthy", "no_policy", "unknown")
NO_POLICY_KEYS = {
    "explicit_none": "No policy (explicitly configured)",
    "not_reported": "No Patch Management entry reported",
    "unknown": "Not collected",
}
ISSUES = (
    "missing_critical",
    "missing_important",
    "no_install_30d",
    "offline_7d",
    "failed_7d",
    "off_baseline",
    "not_collected",
)
NOTE = (
    "Status is derived from what VSA X reports per device (assigned policy, available and installed OS updates, last "
    "seen, patch-failure notifications) and the approved baseline. VSA X does not expose a policy's deployment runs, "
    "so this is not a record of what the policy executed. Installed dates are the vendor value without a timezone."
)
_UPDATE_DATA_OK = (UpdateStatus.COLLECTED, UpdateStatus.CARRIED_FORWARD)


def _gens(customer_id: Any, gens: list[Any] | None) -> list[Any]:
    from apps.inventory.queries import current_generations

    return list(gens) if gens is not None else list(current_generations(customer_id).values_list("id", flat=True))


def device_facts(customer_id: Any, gens: list[Any] | None = None) -> list[dict[str, Any]]:
    """One row per device of the customer's generations with every fact the status uses."""
    from apps.inventory.models import AssetObservation, DeviceNotification, GroupNode

    gens = _gens(customer_id, gens)
    now = timezone.now()
    observations = AssetObservation.objects.filter(customer_id=customer_id, generation_id__in=gens).values(
        "id",
        "asset_id",
        "generation_id",
        "hostname",
        "site_name",
        "group_external_id",
        "organization_external_id",
        "site_external_id",
        "last_seen_online",
    )
    pol = {
        p["observation_id"]: p
        for p in AppliedPolicyObservation.objects.filter(customer_id=customer_id, generation_id__in=gens).values(
            "observation_id", "patch_state", "patch_policy_id", "patch_policy_name", "collected_at"
        )
    }
    patch = {
        p["observation_id"]: p
        for p in PatchObservation.objects.filter(customer_id=customer_id, generation_id__in=gens).values(
            "id", "observation_id", "available_status", "available_count", "installed_status"
        )
    }
    updates = DeviceOsUpdate.objects.filter(customer_id=customer_id, generation_id__in=gens)
    missing = {
        r["patch_observation_id"]: r
        for r in updates.filter(state=DeviceOsUpdate.State.AVAILABLE)
        .values("patch_observation_id")
        .annotate(
            critical=Count("id", filter=Q(severity__iexact="Critical")),
            important=Count("id", filter=Q(severity__iexact="Important")),
        )
    }
    last_install = dict(
        updates.filter(state=DeviceOsUpdate.State.INSTALLED)
        .exclude(installed_at_raw="")
        .values("patch_observation_id")
        .annotate(last=Max("installed_at_raw"))
        .values_list("patch_observation_id", "last")
    )
    since = now - timedelta(days=FAILURE_DAYS)
    failures: dict[Any, list[int]] = defaultdict(lambda: [0, 0])
    for asset_id, occurred in (
        DeviceNotification.objects.filter(customer_id=customer_id, generation_id__in=gens)
        .filter(failure_q())
        .filter(occurred_at__gte=now - timedelta(days=30))
        .values_list("asset_id", "occurred_at")
    ):
        failures[asset_id][1] += 1
        if occurred >= since:
            failures[asset_id][0] += 1
    groups = {
        (g.generation_id, g.external_id): g.name
        for g in GroupNode.objects.filter(customer_id=customer_id, generation_id__in=gens)
    }
    baselines = approved_baselines(customer_id)
    install_cutoff = (now - timedelta(days=NO_INSTALL_DAYS)).date().isoformat()
    offline_cutoff = now - timedelta(days=OFFLINE_DAYS)
    rows = []
    for o in observations.order_by("hostname", "asset_id"):
        p = pol.get(o["id"])
        state = p["patch_state"] if p else PatchPolicyState.UNKNOWN
        policy_id = p["patch_policy_id"] if p else ""
        key = f"policy:{policy_id}" if state == PatchPolicyState.ASSIGNED and policy_id else str(state)
        po = patch.get(o["id"])
        data_ok = bool(po and po["available_status"] in _UPDATE_DATA_OK)
        miss = missing.get(po["id"], {}) if po else {}
        last = (last_install.get(po["id"]) or "")[:10] if po else ""
        installed_ok = bool(po and po["installed_status"] in _UPDATE_DATA_OK)
        fails = failures.get(o["asset_id"], [0, 0])
        base = baseline_for(baselines, o["organization_external_id"], o["site_external_id"], o["group_external_id"])
        d = drift(base, state, policy_id)
        seen = o["last_seen_online"]
        rows.append(
            {
                "asset_id": str(o["asset_id"]),
                "hostname": o["hostname"],
                "site_name": o["site_name"],
                "group_name": groups.get((o["generation_id"], o["group_external_id"]), ""),
                "key": key,
                "patch_state": state,
                "policy_id": policy_id,
                "policy_name": p["patch_policy_name"] if p else "",
                # When VSA X last answered for this device's policy (carried-forward rows keep the original time).
                "policy_read_at": p["collected_at"].isoformat() if p and p["collected_at"] else None,
                "update_data": po["available_status"] if po else UpdateStatus.NOT_COLLECTED,
                "missing_critical": miss.get("critical", 0) if data_ok else None,
                "missing_important": miss.get("important", 0) if data_ok else None,
                "up_to_date": data_ok and (po["available_count"] or 0) == 0,
                "last_install": last,
                # Only judged when installed updates were collected and at least one dated install exists.
                "no_install_30d": installed_ok and bool(last) and last < install_cutoff,
                "last_seen_online": seen.isoformat() if seen else None,
                "offline_7d": seen is not None and seen < offline_cutoff,
                "failures_7d": fails[0],
                "failures_30d": fails[1],
                "drift": d,
                "off_baseline": d in (Drift.DIFFERENT_POLICY, Drift.MISSING_POLICY, Drift.UNEXPECTED_POLICY),
            }
        )
    return rows


def definitions(customer_id: Any, gens: list[Any]) -> dict[str, dict[str, Any]]:
    out = {}
    for d in PatchPolicyDefinition.objects.filter(customer_id=customer_id, generation_id__in=gens):
        previous = (
            PatchPolicyDefinition.objects.filter(
                customer_id=customer_id,
                policy_id=d.policy_id,
                status=PatchPolicyDefinition.Status.COLLECTED,
                fetched_at__lt=d.fetched_at,
            )
            .exclude(generation_id__in=gens)
            .order_by("-fetched_at")
            .values_list("content_hash", flat=True)
            .first()
        )
        settings = d.general_settings or {}
        out[d.policy_id] = {
            "status": d.status,
            "name": d.name,
            "schedule": settings.get("Schedule"),
            "reboot_option": settings.get("RebootOption"),
            "automatic_update": settings.get("AutomaticUpdate"),
            "os_rules": len(d.os_rules or []),
            "software_rules": len(d.software_rules or []),
            "changed_since_previous": None
            if previous is None or d.status != PatchPolicyDefinition.Status.COLLECTED
            else previous != d.content_hash,
        }
    return out


def _n(value: int, word: str) -> str:
    return f"{value} {word}{'' if value == 1 else 's'}"


def _verdict(row: dict[str, Any], config: dict[str, Any] | None) -> tuple[str, list[str]]:
    """(verdict, reasons). At risk reasons first, then attention reasons."""
    if row["key"] == "explicit_none":
        return "no_policy", []
    if not row["key"].startswith("policy:"):
        return "unknown", []
    risk, attention = [], []
    n = row["devices"]
    if row["missing_critical"]:
        risk.append(f"{_n(row['missing_critical'], 'device')} missing Critical OS updates")
    if row["failed_devices_7d"] and 100 * row["failed_devices_7d"] >= FAILURE_SHARE * n:
        risk.append(f"Patch failures on {row['failed_devices_7d']} of {n} devices in {FAILURE_DAYS} days")
    elif row["failures_7d"]:
        attention.append(f"{_n(row['failures_7d'], 'patch failure')} in {FAILURE_DAYS} days")
    if config is None or config["status"] != PatchPolicyDefinition.Status.COLLECTED:
        risk.append("Policy configuration could not be collected")
    if row["missing_important"]:
        attention.append(f"{_n(row['missing_important'], 'device')} missing Important OS updates")
    if row["no_install_30d"]:
        attention.append(f"{_n(row['no_install_30d'], 'device')} with no OS update installed in {NO_INSTALL_DAYS} days")
    if row["offline_7d"]:
        attention.append(f"{_n(row['offline_7d'], 'device')} offline for more than {OFFLINE_DAYS} days")
    if config and config.get("changed_since_previous"):
        attention.append("Configuration changed since the previous sync")
    if row["off_baseline"]:
        attention.append(f"{_n(row['off_baseline'], 'device')} not on the approved expected policy")
    if risk:
        return "at_risk", risk + attention
    if attention:
        return "attention", attention
    if 2 * row["data_collected"] < n:
        return "not_enough_data", [f"Update data collected for {row['data_collected']} of {n} devices"]
    return "healthy", []


def summarize(facts: list[dict[str, Any]], definitions: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for f in facts:
        groups[f["key"]].append(f)
    out = []
    for key, devices in groups.items():
        first = devices[0]
        policy_id = first["policy_id"] if key.startswith("policy:") else ""
        names = sorted({d["policy_name"] for d in devices if d["policy_name"]})
        row: dict[str, Any] = {
            "key": key,
            "policy_id": policy_id,
            "name": (names[0] if names else f"Policy {policy_id}") if policy_id else NO_POLICY_KEYS.get(key, key),
            "devices": len(devices),
            "offline_7d": sum(d["offline_7d"] for d in devices),
            "missing_critical": sum(bool(d["missing_critical"]) for d in devices),
            "missing_important": sum(bool(d["missing_important"]) for d in devices),
            "up_to_date": sum(d["up_to_date"] for d in devices),
            "data_collected": sum(d["missing_critical"] is not None for d in devices),
            "last_install": max((d["last_install"] for d in devices), default="") or None,
            "no_install_30d": sum(d["no_install_30d"] for d in devices),
            "failures_7d": sum(d["failures_7d"] for d in devices),
            "failed_devices_7d": sum(bool(d["failures_7d"]) for d in devices),
            "failures_30d": sum(d["failures_30d"] for d in devices),
            "off_baseline": sum(d["off_baseline"] for d in devices),
            "oldest_read_at": min((d["policy_read_at"] for d in devices if d["policy_read_at"]), default=None),
        }
        row["not_collected"] = row["devices"] - row["data_collected"]
        config = definitions.get(policy_id) if policy_id else None
        row["configuration"] = config
        row["verdict"], row["reasons"] = _verdict(row, config)
        row["verdict_label"] = VERDICTS[row["verdict"]]
        out.append(row)
    out.sort(key=lambda r: (_ORDER.index(r["verdict"]), -r["devices"], r["name"].lower()))
    return out


def status(customer_id: Any, gens: list[Any] | None = None) -> dict[str, Any]:
    gens = _gens(customer_id, gens)
    facts = device_facts(customer_id, gens)
    policies = summarize(facts, definitions(customer_id, gens))
    counts = defaultdict(int)
    for p in policies:
        counts[p["verdict"]] += 1
    return {
        "devices": len(facts),
        "policies": policies,
        "verdict_counts": {v: counts.get(v, 0) for v in VERDICTS},
        "verdict_labels": VERDICTS,
        "thresholds": THRESHOLDS,
        "note": NOTE,
    }


def devices(customer_id: Any, key: str, issue: str = "", gens: list[Any] | None = None) -> list[dict[str, Any]]:
    rows = [f for f in device_facts(customer_id, gens) if f["key"] == key]
    if issue == "failed_7d":
        rows = [r for r in rows if r["failures_7d"]]
    elif issue == "not_collected":
        rows = [r for r in rows if r["missing_critical"] is None]
    elif issue in ISSUES:
        rows = [r for r in rows if r[issue]]
    return rows


def valid_key(key: str) -> bool:
    if key in NO_POLICY_KEYS:
        return True
    return key.startswith("policy:") and key[7:].isdigit() and len(key) <= 27
