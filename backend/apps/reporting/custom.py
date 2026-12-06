"""Custom report builder: pick a data source, columns, filter conditions and sort.

Every source reads the customer's pinned (or current) snapshot through the same read models as the portal pages,
so a custom report never shows data the customer's pages would not. The specification is allowlisted end to end:
source keys, field keys, operators and value types are validated here; nothing user-supplied reaches SQL.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from django.utils import timezone
from rest_framework import serializers

MAX_COLUMNS = 40
MAX_CONDITIONS = 20
MAX_GROUPS = 50  # RPB-02: the rest is summed into REST_GROUP
REST_GROUP = "(others)"  # in brackets like "(empty)", so a real value "Other" is never merged with it
CHARTS = ("table", "bar", "line", "donut")
EMPTY_GROUP = "(empty)"

TEXT_OPS = ("contains", "not_contains", "equals", "not_equals", "starts_with", "is_empty", "not_empty")
NUMBER_OPS = ("eq", "ne", "gt", "gte", "lt", "lte", "is_empty", "not_empty")
ENUM_OPS = ("in", "not_in")
BOOL_OPS = ("is_true", "is_false", "is_empty")
DATE_OPS = ("before", "after", "within_days", "older_than_days", "is_empty", "not_empty")
OPS = {"text": TEXT_OPS, "number": NUMBER_OPS, "enum": ENUM_OPS, "bool": BOOL_OPS, "date": DATE_OPS}


@dataclass(frozen=True)
class F:
    label: str
    type: str = "text"  # text | number | enum | bool | date
    values: tuple[str, ...] = ()


@dataclass(frozen=True)
class Source:
    label: str
    description: str
    fields: dict[str, F]
    default_columns: tuple[str, ...]
    load: Callable[[Any, dict[str, Any]], list[dict[str, Any]]]
    note: str = ""
    # RPB-01: rows carry ``asset_id`` (never a column) so the device filters apply; False for non-device data sets.
    device_based: bool = True
    # RPB-02: the date field the time range applies to ("" = no time range).
    time_field: str = ""


# ------------------------------------------------------------------------------------------------ loaders


def _group_names(customer: Any, gens: list[Any]) -> dict[tuple[str, str], str]:
    from apps.inventory.models import GroupNode

    return {
        (str(g), e): n
        for g, e, n in GroupNode.objects.filter(customer=customer, generation_id__in=gens).values_list(
            "generation_id", "external_id", "name"
        )
    }


def _observations(customer: Any, pins: dict[str, Any]) -> list[Any]:
    from apps.inventory.models import AssetObservation

    return list(
        AssetObservation.objects.filter(customer=customer, generation_id__in=pins["generation_ids"]).select_related(
            "generation"
        )
    )


def _load_devices(customer: Any, pins: dict[str, Any]) -> list[dict[str, Any]]:
    groups = _group_names(customer, pins["generation_ids"])
    out = []
    for o in _observations(customer, pins):
        snapshot = o.generation.published_at or o.collected_at
        out.append(
            {
                "asset_id": str(o.asset_id),
                "hostname": o.hostname,
                "description": o.description,
                "device_type": o.device_type,
                "os_name": o.os_name,
                "os_version": o.os_version,
                "site": o.site_name or o.site_external_id,
                "group": groups.get((str(o.generation_id), o.group_external_id)) or o.group_name,
                "group_id": o.group_external_id,
                "organization_id": o.organization_external_id,
                "agent_version": o.client_version,
                "agent_installed": o.is_agent_installed,
                "last_seen": o.last_seen_online,
                "days_since_seen": round((snapshot - o.last_seen_online).total_seconds() / 86400, 1)
                if o.last_seen_online
                else None,
                "manufacturer": o.manufacturer,
                "model": o.model,
                "serial_number": o.serial_number,
                "domain": o.domain,
                "public_ip": o.public_ip,
                "tags": ", ".join(str(t) for t in (o.tags or [])),
                "software_collected": o.software_status == "collected",
                "installed_programs": o.software_count,
                "cpu": o.cpu_name,
            }
        )
    return out


def _load_health(customer: Any, pins: dict[str, Any]) -> list[dict[str, Any]]:
    from apps.inventory.health import device_rows

    return [
        {
            "asset_id": r["asset_id"],
            "hostname": r["hostname"],
            "site": r["site_name"] or r["site_external_id"],
            "group": r["group_name"],
            "device_type": r["device_type"],
            "connectivity": r["connectivity"],
            "days_since_seen": r["days_since_seen"],
            "agent_installed": r["agent_installed"],
            "agent_version_state": r["agent_version"],
            "agent_version": r["client_version"],
            "disk": r["disk"],
            "worst_disk_free_pct": r["worst_disk_free_pct"],
            "antivirus": r["antivirus"],
            "firewall": r["firewall"],
            "patch_policy": r["patch_policy"],
        }
        for r in device_rows(customer.id, generation_ids=pins["generation_ids"])
    ]


def _hosts(customer: Any, pins: dict[str, Any]) -> dict[str, tuple[str, str]]:
    groups = _group_names(customer, pins["generation_ids"])
    return {
        str(o.asset_id): (o.hostname, groups.get((str(o.generation_id), o.group_external_id)) or o.group_name)
        for o in _observations(customer, pins)
    }


def _load_software(customer: Any, pins: dict[str, Any]) -> list[dict[str, Any]]:
    from apps.software.models import ComplianceResult, SoftwareInstallation

    hosts = _hosts(customer, pins)
    results = {
        i: (state, product, ref)
        for i, state, product, ref in ComplianceResult.objects.filter(
            customer=customer, evaluation__is_current=True, evaluation__generation_id__in=pins["generation_ids"]
        ).values_list("installation_id", "state", "product__product", "catalog_revision__reference_version")
    }
    out = []
    for iid, aid, name, publisher, version in SoftwareInstallation.objects.filter(
        customer=customer, generation_id__in=pins["generation_ids"]
    ).values_list("id", "asset_id", "raw_name", "raw_publisher", "raw_version"):
        state, product, ref = results.get(iid, ("unsupported", None, None))
        host, group = hosts.get(str(aid), ("", ""))
        out.append(
            {
                "asset_id": str(aid),
                "hostname": host,
                "group": group,
                "program": name,
                "publisher": publisher,
                "version": version,
                "version_state": state,
                "catalog_product": product or "",
                "reference_version": ref or "",
            }
        )
    return out


def _load_os_updates(customer: Any, pins: dict[str, Any]) -> list[dict[str, Any]]:
    from apps.patching.models import DeviceOsUpdate

    hosts = _hosts(customer, pins)
    out = []
    for aid, state, severity, cvss, installed_at, kb, title, release in DeviceOsUpdate.objects.filter(
        customer=customer, generation_id__in=pins["generation_ids"]
    ).values_list(
        "asset_id",
        "state",
        "severity",
        "cvss_score",
        "installed_at_raw",
        "os_update__kb_article",
        "os_update__title",
        "os_update__release_date",
    ):
        host, group = hosts.get(str(aid), ("", ""))
        out.append(
            {
                "asset_id": str(aid),
                "hostname": host,
                "group": group,
                "kb": f"KB{kb}" if kb else "",
                "title": title,
                "state": state,
                "severity": severity or "Unspecified",
                "cvss": float(cvss) if cvss is not None else None,
                "release_date": release,
                "installed_at": installed_at,
            }
        )
    return out


def _load_compliance(customer: Any, pins: dict[str, Any]) -> list[dict[str, Any]]:
    from apps.compliance import engine
    from apps.compliance.models import ComplianceBaseline

    baselines = list(ComplianceBaseline.objects.filter(customer=customer, enabled=True).prefetch_related("rules"))
    if not baselines:
        return []
    facts = engine.load_facts(customer.id)
    out = []
    for b in baselines:
        result = engine.evaluate(b, facts)
        labels = {r["id"]: r["label"] for r in result["rules"]}
        for d in result["devices"]:
            failed = [r for r in d["results"] if r["state"] == "fail"]
            unknown = [r for r in d["results"] if r["state"] == "unknown"]
            out.append(
                {
                    "baseline": b.name,
                    "hostname": d["hostname"],
                    "site": d["site_name"] or d["site_external_id"],
                    "group": d["group_name"],
                    "status": d["status"],
                    "failed_rules": len(failed),
                    "failed_high": d["failed_high"],
                    "failing": "; ".join(f"{labels[r['rule_id']]}: {r['reason']}" for r in failed),
                    "unknown": "; ".join(f"{labels[r['rule_id']]}: {r['reason']}" for r in unknown),
                }
            )
    return out


def _load_third_party(customer: Any, pins: dict[str, Any]) -> list[dict[str, Any]]:
    from apps.software import thirdparty

    return [
        {
            "asset_id": str(r["asset_id"]),
            "hostname": r["hostname"],
            "group": r["group_name"],
            "program": r["program"],
            "publisher": r["publisher"],
            "installed_version": r["installed_version"],
            "reference_version": r["reference_version"] or "",
            "version_state": r["version_state"],
            "coverage": r["coverage"],
            "rule_action": r["rule_action"],
            "policy": r["policy_name"],
        }
        for r in thirdparty.rows(customer.id)
    ]


def _load_script_values(customer: Any, pins: dict[str, Any]) -> list[dict[str, Any]]:
    from apps.automation.models import DeviceScriptValue

    hosts = _hosts(customer, pins)
    out = []
    for v in DeviceScriptValue.objects.filter(customer=customer, collector__enabled=True).select_related("collector"):
        host, group = hosts.get(str(v.asset_id), ("", ""))
        if not host:
            continue  # device not in the pinned snapshot
        allowed = set(v.collector.allowed_variables)
        base = {
            "asset_id": str(v.asset_id),
            "hostname": host,
            "group": group,
            "collector": v.collector.label,
            "state": v.state,
            "executed_at": v.executed_at,
        }
        if not v.values:
            out.append({**base, "variable": "", "value": ""})
        for name, item in v.values.items():
            if name in allowed:
                out.append({**base, "variable": name, "value": item.get("value", "")})
    return out


def _load_scope_fields(customer: Any, pins: dict[str, Any]) -> list[dict[str, Any]]:
    from apps.inventory.models import GroupNode, ScopeCustomField, SiteNode

    gens = pins["generation_ids"]
    names = {
        ("site", e): n for e, n in SiteNode.objects.filter(generation_id__in=gens).values_list("external_id", "name")
    }
    names.update(
        {
            ("group", e): n
            for e, n in GroupNode.objects.filter(generation_id__in=gens).values_list("external_id", "name")
        }
    )
    labels = {"organization": "Organisation", "site": "Site", "group": "Group"}
    return [
        {
            "scope_type": labels[f.scope_type],
            "scope": names.get(
                (f.scope_type, f.scope_external_id), customer.name if f.scope_type == "organization" else ""
            ),
            "scope_id": f.scope_external_id,
            "field": f.name,
            "value": f.value,
        }
        for f in ScopeCustomField.objects.filter(customer=customer, generation_id__in=gens)
    ]


def _load_subnets(customer: Any, pins: dict[str, Any]) -> list[dict[str, Any]]:
    from apps.inventory import subnets

    return [
        {
            "cidr": r["cidr"],
            "kind": r["kind"],
            "devices": r["device_count"],
            "groups": ", ".join(g["group_name"] or g["group_external_id"] for g in r["groups"]),
            "group_count": len(r["groups"]),
            "dominant_group": r["dominant_group"]["group_name"],
            "dominant_share_pct": r["dominant_group"]["share_pct"],
            "sites": ", ".join(s["site_name"] or s["site_external_id"] for s in r["sites"]),
            "gateways": ", ".join(r["gateways"]),
            "approved_status": r["status"],
            "approved_scope": f"{r['expected']['scope_type']} {r['expected']['scope_external_id']}"
            if r["expected"]
            else "",
            "devices_outside": r["outside_expected"],
        }
        for r in subnets.collect(customer.id)
    ]


def _load_patch_status(customer: Any, pins: dict[str, Any]) -> list[dict[str, Any]]:
    from apps.patching.policy_status import device_facts

    return [
        {
            "asset_id": r["asset_id"],
            "hostname": r["hostname"],
            "site": r["site_name"],
            "group": r["group_name"],
            "patch_state": r["patch_state"],
            "policy": r["policy_name"],
            "update_data": r["update_data"],
            "missing_critical": r["missing_critical"],
            "missing_important": r["missing_important"],
            "up_to_date": r["up_to_date"] if r["missing_critical"] is not None else None,
            "last_install": r["last_install"],
            "failures_7d": r["failures_7d"],
            "offline_7d": r["offline_7d"],
        }
        for r in device_facts(customer.id, list(pins["generation_ids"]))
    ]


def _load_patch_errors(customer: Any, pins: dict[str, Any]) -> list[dict[str, Any]]:
    from apps.inventory.models import DeviceNotification
    from apps.patching import failures
    from apps.patching.models import PatchErrorCause

    hosts = _hosts(customer, pins)
    rows = list(
        DeviceNotification.objects.filter(customer=customer, generation_id__in=pins["generation_ids"])
        .filter(failures.failure_q())
        .values_list("asset_id", "occurred_at", "message")
    )
    codes = {failures.fingerprint(m)[1] for _, _, m in rows} - {""}
    causes = dict(PatchErrorCause.objects.filter(code__in=codes).values_list("code", "meaning"))
    out = []
    for aid, occurred, message in rows:
        host, group = hosts.get(str(aid), ("", ""))
        code = failures.fingerprint(message, host)[1]
        out.append(
            {
                "asset_id": str(aid),
                "hostname": host,
                "group": group,
                "occurred_at": occurred,
                "kind": failures.classify(message) or "",
                "code": code,
                "cause": causes.get(code, ""),
                "kb": ", ".join(failures.extract_kbs(message)),
                "message": message,
            }
        )
    out.sort(key=lambda r: (r["hostname"].casefold(), r["occurred_at"] or datetime.min.replace(tzinfo=UTC)))
    return out


def _load_policies(customer: Any, pins: dict[str, Any]) -> list[dict[str, Any]]:
    from apps.patching import policy_status

    gens = list(pins["generation_ids"])
    rows = policy_status.summarize(
        policy_status.device_facts(customer.id, gens), policy_status.definitions(customer.id, gens)
    )
    return [
        {
            "policy": r["name"],
            "policy_id": r["policy_id"],
            "verdict": r["verdict"],
            "devices": r["devices"],
            "missing_critical": r["missing_critical"],
            "missing_important": r["missing_important"],
            "up_to_date": r["up_to_date"],
            "not_collected": r["not_collected"],
            "failed_devices_7d": r["failed_devices_7d"],
            "offline_7d": r["offline_7d"],
        }
        for r in rows
    ]


def _load_custom_fields(customer: Any, pins: dict[str, Any]) -> list[dict[str, Any]]:
    from apps.inventory.models import DeviceCustomField

    hosts = _hosts(customer, pins)
    out = []
    for aid, name, value, collected in DeviceCustomField.objects.filter(
        customer=customer, generation_id__in=pins["generation_ids"]
    ).values_list("asset_id", "name", "value", "fetch__collected_at"):
        host, group = hosts.get(str(aid), ("", ""))
        out.append(
            {
                "asset_id": str(aid),
                "hostname": host,
                "group": group,
                "field": name,
                "value": value,
                "collected_at": collected,
            }
        )
    return out


def _load_groups(customer: Any, pins: dict[str, Any]) -> list[dict[str, Any]]:
    from apps.inventory.hierarchy import hierarchy

    out = []
    for org in hierarchy(customer.id)["organizations"]:
        for site in org["sites"]:
            for g in site["groups"]:
                c = g["counts"]
                known = c["patch_known"]
                out.append(
                    {
                        "organization": org["name"],
                        "site": site["name"],
                        "group": g["name"],
                        "group_id": g["external_id"],
                        "onboarding": g["is_onboarding"],
                        "devices": c["devices"],
                        "offline": c["offline"],
                        "low_disk": c["low_disk"],
                        "agent_not_installed": c["agent_not_installed"],
                        "patch_failed": c["patch_failed"],
                        "compliant_pct": round(100 * c["patch_compliant"] / known, 1) if known else None,
                        "wrong_placement": c["wrong_placement"],
                    }
                )
    return out


def _load_alerts(customer: Any, pins: dict[str, Any]) -> list[dict[str, Any]]:
    from apps.alerts.issues import DEFINITIONS, cached_counts
    from apps.alerts.models import IssueState

    since = dict(IssueState.objects.filter(customer=customer).values_list("key", "since"))
    out = []
    for key, n in cached_counts(customer).items():
        if n <= 0 or key not in DEFINITIONS:
            continue
        category, title, _, _ = DEFINITIONS[key]
        out.append({"alert": title, "category": category, "devices": n, "since": since.get(key)})
    return out


def _change_text(c: dict[str, Any], side: str) -> str:
    if side in c:
        return "" if c[side] is None else str(c[side])
    key = "removed" if side == "from" else "added"
    return ", ".join(str(x) if not isinstance(x, (list, tuple)) else " ".join(map(str, x)) for x in c.get(key, []))


def _load_changes(customer: Any, pins: dict[str, Any]) -> list[dict[str, Any]]:
    from apps.inventory import changes

    out = []
    for gen_id in pins["generation_ids"]:
        try:
            frm, to = changes.resolve_pair(customer.id, None, gen_id)
        except changes.NotComparable:
            continue
        for dev in changes.diff(customer.id, frm, to)["devices"]:
            for c in dev["changes"]:
                out.append(
                    {
                        "asset_id": dev["asset_id"],
                        "hostname": dev["hostname"],
                        "group_id": dev["group_external_id"],
                        "kind": c["kind"],
                        "from": _change_text(c, "from"),
                        "to": _change_text(c, "to"),
                        "compared_from": frm.published_at,
                        "compared_to": to.published_at,
                    }
                )
    return out


# ------------------------------------------------------------------------------------------------ catalog

STATE_VALUES = ("current", "outdated", "newer", "unknown", "unsupported", "excluded")
LIVE_NOTE = (
    "Evaluated against the snapshot current when the report is generated; the figures are kept with the run so a "
    "regeneration reproduces them."
)

SOURCES: dict[str, Source] = {
    "devices": Source(
        "Devices",
        "One row per device: identity, placement, OS, agent and hardware.",
        {
            "hostname": F("Device"),
            "description": F("Description"),
            "device_type": F("Device type"),
            "os_name": F("Operating system"),
            "os_version": F("OS version"),
            "site": F("Site"),
            "group": F("Group"),
            "group_id": F("Group ID"),
            "organization_id": F("Organisation ID"),
            "agent_version": F("Agent version"),
            "agent_installed": F("Agent installed", "bool"),
            "last_seen": F("Last seen", "date"),
            "days_since_seen": F("Days since seen", "number"),
            "manufacturer": F("Manufacturer"),
            "model": F("Model"),
            "serial_number": F("Serial number"),
            "domain": F("Domain"),
            "public_ip": F("Public IP"),
            "tags": F("Tags"),
            "software_collected": F("Software collected", "bool"),
            "installed_programs": F("Installed programs", "number"),
            "cpu": F("CPU"),
        },
        ("hostname", "site", "group", "os_name", "os_version", "agent_version", "last_seen"),
        _load_devices,
    ),
    "health": Source(
        "Device health",
        "One row per device: connectivity, agent, disk, antivirus, firewall and patch policy.",
        {
            "hostname": F("Device"),
            "site": F("Site"),
            "group": F("Group"),
            "device_type": F("Device type"),
            "connectivity": F("Connectivity", "enum", ("seen_recently", "offline", "stale", "never_seen")),
            "days_since_seen": F("Days since seen", "number"),
            "agent_installed": F("Agent installed", "enum", ("installed", "not_installed", "unknown")),
            "agent_version_state": F(
                "Agent version state", "enum", ("current", "old", "missing", "unparseable", "not_evaluated")
            ),
            "agent_version": F("Agent version"),
            "disk": F(
                "Disk",
                "enum",
                ("ok", "warning", "critical", "no_disks_reported", "free_pct_not_reported", "not_collected"),
            ),
            "worst_disk_free_pct": F("Lowest disk free %", "number"),
            "antivirus": F(
                "Antivirus",
                "enum",
                (
                    "enabled_up_to_date",
                    "enabled_outdated",
                    "enabled_update_unknown",
                    "disabled",
                    "state_unknown",
                    "not_reported",
                    "not_collected",
                ),
            ),
            "firewall": F(
                "Firewall", "enum", ("enabled", "disabled", "state_unknown", "not_reported", "not_collected")
            ),
            "patch_policy": F("Patch policy", "enum", ("assigned", "explicit_none", "not_reported", "unknown")),
        },
        ("hostname", "group", "connectivity", "disk", "worst_disk_free_pct", "antivirus", "firewall"),
        _load_health,
    ),
    "software": Source(
        "Installed software",
        "One row per installed program per device, with the catalog version state.",
        {
            "hostname": F("Device"),
            "group": F("Group"),
            "program": F("Program"),
            "publisher": F("Publisher"),
            "version": F("Installed version"),
            "version_state": F("Version state", "enum", STATE_VALUES),
            "catalog_product": F("Catalog product"),
            "reference_version": F("Reference version"),
        },
        ("hostname", "program", "publisher", "version", "version_state", "reference_version"),
        _load_software,
    ),
    "os_updates": Source(
        "Windows updates",
        "One row per device and OS update (available or installed).",
        {
            "hostname": F("Device"),
            "group": F("Group"),
            "kb": F("KB"),
            "title": F("Title"),
            "state": F("State", "enum", ("available", "installed")),
            "severity": F("Severity", "enum", ("Critical", "Important", "Moderate", "Low", "Unspecified")),
            "cvss": F("CVSS", "number"),
            "release_date": F("Release date"),
            "installed_at": F("Installed at"),
        },
        ("hostname", "kb", "title", "state", "severity", "release_date"),
        _load_os_updates,
    ),
    "compliance": Source(
        "Compliance",
        "One row per device per enabled baseline, with failing and unknown rules.",
        {
            "baseline": F("Baseline"),
            "hostname": F("Device"),
            "site": F("Site"),
            "group": F("Group"),
            "status": F("Status", "enum", ("pass", "fail", "unknown")),
            "failed_rules": F("Failed rules", "number"),
            "failed_high": F("Failed high-severity rules", "number"),
            "failing": F("Failing rules"),
            "unknown": F("Unknown rules"),
        },
        ("baseline", "hostname", "group", "status", "failed_rules", "failing"),
        _load_compliance,
        LIVE_NOTE,
        device_based=False,
    ),
    "third_party": Source(
        "Third-party patching",
        "One row per installed program per device: version state and patch-rule coverage.",
        {
            "hostname": F("Device"),
            "group": F("Group"),
            "program": F("Program"),
            "publisher": F("Publisher"),
            "installed_version": F("Installed version"),
            "reference_version": F("Reference version"),
            "version_state": F("Version state", "enum", STATE_VALUES),
            "coverage": F("Patch-rule coverage", "enum", ("covered", "not_covered", "no_policy", "unknown")),
            "rule_action": F("Rule action"),
            "policy": F("Patch policy"),
        },
        ("hostname", "program", "installed_version", "reference_version", "version_state", "coverage", "policy"),
        _load_third_party,
        LIVE_NOTE + " Coverage is policy configuration, never deployment state.",
    ),
    "script_values": Source(
        "Script results",
        "One row per device and collected script variable (VSA script collectors).",
        {
            "hostname": F("Device"),
            "group": F("Group"),
            "collector": F("Collector"),
            "variable": F("Variable"),
            "value": F("Value"),
            "executed_at": F("Script ran", "date"),
            "state": F("State", "enum", ("collected", "never_run", "failed")),
        },
        ("hostname", "collector", "variable", "value", "executed_at"),
        _load_script_values,
        LIVE_NOTE + " Only administrator-allowlisted script variables are included.",
    ),
    "scope_fields": Source(
        "VSA custom fields (organisation, site, group)",
        "One row per approved custom field on the organisation, a site or a group.",
        {
            "scope_type": F("Level", "enum", ("Organisation", "Site", "Group")),
            "scope": F("Name"),
            "scope_id": F("ID"),
            "field": F("Field"),
            "value": F("Value"),
        },
        ("scope_type", "scope", "field", "value"),
        _load_scope_fields,
        "Only custom field names approved for this customer are collected.",
        device_based=False,
    ),
    "subnets": Source(
        "Subnets",
        "One row per observed subnet: devices, groups, gateways and approved-subnet match.",
        {
            "cidr": F("Subnet"),
            "kind": F("Address kind", "enum", ("private", "public", "other")),
            "devices": F("Devices", "number"),
            "groups": F("Groups"),
            "group_count": F("Group count", "number"),
            "dominant_group": F("Main group"),
            "dominant_share_pct": F("Main group share %", "number"),
            "sites": F("Sites"),
            "gateways": F("Gateways"),
            "approved_status": F("Approved subnet", "enum", ("assigned", "contained", "unassigned")),
            "approved_scope": F("Approved scope"),
            "devices_outside": F("Devices outside approved scope", "number"),
        },
        ("cidr", "devices", "groups", "dominant_group", "gateways", "approved_status"),
        _load_subnets,
        LIVE_NOTE + " Derived from endpoint-reported addresses, not network topology.",
        device_based=False,
    ),
    "patch_status": Source(
        "Patch status",
        "One row per device: patch policy, OS update data, missing updates, last install and recent failures.",
        {
            "hostname": F("Device"),
            "site": F("Site"),
            "group": F("Group"),
            "patch_state": F("Patch policy state", "enum", ("assigned", "explicit_none", "not_reported", "unknown")),
            "policy": F("Patch policy"),
            "update_data": F(
                "Update data", "enum", ("collected", "carried_forward", "not_requested", "failed", "not_collected")
            ),
            "missing_critical": F("Missing Critical updates", "number"),
            "missing_important": F("Missing Important updates", "number"),
            "up_to_date": F("Up to date", "bool"),
            "last_install": F("Last update installed"),
            "failures_7d": F("Patch failures (7 days)", "number"),
            "offline_7d": F("Offline over 7 days", "bool"),
        },
        ("hostname", "group", "policy", "missing_critical", "missing_important", "last_install", "failures_7d"),
        _load_patch_status,
        "Missing and up-to-date figures are empty for devices whose OS updates were not read.",
    ),
    "patch_errors": Source(
        "Patch errors",
        "One row per patch-failure notification: device, time, error code, documented meaning and KB.",
        {
            "hostname": F("Device"),
            "group": F("Group"),
            "occurred_at": F("Occurred", "date"),
            "kind": F("Kind", "enum", ("os", "third_party")),
            "code": F("Error code"),
            "cause": F("Meaning"),
            "kb": F("KB"),
            "message": F("Message"),
        },
        ("hostname", "occurred_at", "kind", "code", "cause", "kb"),
        _load_patch_errors,
        "From the VSA X notifications collected per device; devices whose notifications were not read are absent.",
        time_field="occurred_at",
    ),
    "policies": Source(
        "Patch policies",
        "One row per patch policy (plus no policy / not collected): devices, missing updates and failures.",
        {
            "policy": F("Policy"),
            "policy_id": F("Policy ID"),
            "verdict": F(
                "Status", "enum", ("at_risk", "attention", "not_enough_data", "healthy", "no_policy", "unknown")
            ),
            "devices": F("Devices", "number"),
            "missing_critical": F("Devices missing Critical", "number"),
            "missing_important": F("Devices missing Important", "number"),
            "up_to_date": F("Devices up to date", "number"),
            "not_collected": F("Devices without update data", "number"),
            "failed_devices_7d": F("Devices with failures (7 days)", "number"),
            "offline_7d": F("Devices offline over 7 days", "number"),
        },
        ("policy", "verdict", "devices", "missing_critical", "failed_devices_7d", "not_collected"),
        _load_policies,
        "Derived from what VSA X reports per device; a policy's deployment runs are not available.",
        device_based=False,
    ),
    "custom_fields": Source(
        "Device custom fields",
        "One row per device and approved VSA X custom field.",
        {
            "hostname": F("Device"),
            "group": F("Group"),
            "field": F("Field"),
            "value": F("Value"),
            "collected_at": F("Read", "date"),
        },
        ("hostname", "group", "field", "value", "collected_at"),
        _load_custom_fields,
        "Only approved custom field names are read; devices whose custom fields were not read are absent.",
    ),
    "groups": Source(
        "Sites & groups",
        "One row per group: site, organisation and health counts.",
        {
            "organization": F("Organisation"),
            "site": F("Site"),
            "group": F("Group"),
            "group_id": F("Group ID"),
            "onboarding": F("Onboarding group", "bool"),
            "devices": F("Devices", "number"),
            "offline": F("Offline", "number"),
            "low_disk": F("Low disk", "number"),
            "agent_not_installed": F("No agent", "number"),
            "patch_failed": F("Patch failed", "number"),
            "compliant_pct": F("Patch compliance %", "number"),
            "wrong_placement": F("Wrong placement", "number"),
        },
        ("organization", "site", "group", "devices", "offline", "low_disk", "patch_failed", "compliant_pct"),
        _load_groups,
        "Current snapshot. Compliance covers devices whose OS updates were read; wrong placement is empty until a "
        "placement rule is saved.",
        device_based=False,
    ),
    "alerts": Source(
        "Alerts",
        "One row per current alert: devices affected and since when.",
        {
            "alert": F("Alert"),
            "category": F("Category", "enum", ("patching", "health", "placement")),
            "devices": F("Devices", "number"),
            "since": F("Since", "date"),
        },
        ("alert", "category", "devices", "since"),
        _load_alerts,
        "Current snapshot; acknowledgements are per user and not part of the report.",
        device_based=False,
    ),
    "changes": Source(
        "Inventory changes",
        "One row per change between the report's snapshot and the complete snapshot before it.",
        {
            "hostname": F("Device"),
            "group_id": F("Group ID"),
            "kind": F(
                "Change",
                "enum",
                (
                    "device_added",
                    "device_removed",
                    "hostname",
                    "group",
                    "site",
                    "os",
                    "agent_version",
                    "agent_installed",
                    "ip_addresses",
                    "software",
                ),
            ),
            "from": F("From / removed"),
            "to": F("To / added"),
            "compared_from": F("Compared from", "date"),
            "compared_to": F("Compared to", "date"),
        },
        ("hostname", "kind", "from", "to"),
        _load_changes,
        "Empty until two complete snapshots exist. Device filters match devices in the current inventory, so removed "
        "devices are left out when a device filter is set.",
    ),
}


def catalog() -> list[dict[str, Any]]:
    return [
        {
            "key": k,
            "label": s.label,
            "description": s.description,
            "note": s.note,
            "default_columns": list(s.default_columns),
            "device_based": s.device_based,
            "time_field": s.time_field,
            "fields": [
                {"key": fk, "label": f.label, "type": f.type, "values": list(f.values), "operators": list(OPS[f.type])}
                for fk, f in s.fields.items()
            ],
        }
        for k, s in SOURCES.items()
    ]


# ------------------------------------------------------------------------------------------------ validation


def clean_spec(spec: dict[str, Any]) -> dict[str, Any]:
    source = SOURCES.get(spec.get("source", ""))
    if source is None:
        raise serializers.ValidationError({"source": "Unknown data source."})
    columns = spec.get("columns") or list(source.default_columns)
    if not isinstance(columns, list) or not columns or len(columns) > MAX_COLUMNS:
        raise serializers.ValidationError({"columns": f"Choose 1 to {MAX_COLUMNS} columns."})
    bad = [c for c in columns if c not in source.fields]
    if bad or len(set(columns)) != len(columns):
        raise serializers.ValidationError({"columns": "Unknown or repeated column."})
    conditions = spec.get("conditions") or []
    if not isinstance(conditions, list) or len(conditions) > MAX_CONDITIONS:
        raise serializers.ValidationError({"conditions": f"At most {MAX_CONDITIONS} conditions."})
    cleaned = []
    for c in conditions:
        if not isinstance(c, dict) or c.get("field") not in source.fields:
            raise serializers.ValidationError({"conditions": "Unknown field in a condition."})
        f = source.fields[c["field"]]
        op = c.get("op")
        if op not in OPS[f.type]:
            raise serializers.ValidationError({"conditions": f"“{op}” is not valid for {f.label}."})
        value = c.get("value")
        if op in ("is_empty", "not_empty", "is_true", "is_false"):
            value = None
        elif f.type == "enum":
            if not isinstance(value, list) or not value or any(v not in f.values for v in value):
                raise serializers.ValidationError({"conditions": f"Pick one or more values for {f.label}."})
        elif f.type == "number" or op in ("within_days", "older_than_days"):
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise serializers.ValidationError({"conditions": f"{f.label} needs a number."})
        elif f.type == "date":
            try:
                datetime.fromisoformat(str(value))
            except ValueError as exc:
                raise serializers.ValidationError({"conditions": f"{f.label} needs a date (YYYY-MM-DD)."}) from exc
        else:
            if not isinstance(value, str) or not value.strip() or len(value) > 200:
                raise serializers.ValidationError({"conditions": f"{f.label} needs text (max 200 characters)."})
            value = value.strip()
        cleaned.append({"field": c["field"], "op": op, "value": value})
    sort = spec.get("sort") or columns[0]
    if sort not in source.fields:
        raise serializers.ValidationError({"sort": "Unknown sort field."})
    match = spec.get("match", "all")
    if match not in ("all", "any"):
        raise serializers.ValidationError({"match": "Use all or any."})
    title = str(spec.get("title") or "").strip()[:120]
    return {
        **_clean_view(source, spec),
        "source": spec["source"],
        "columns": columns,
        "conditions": cleaned,
        "match": match,
        "sort": sort,
        "descending": bool(spec.get("descending")),
        "title": title,
    }


def _clean_device_filters(source: Source, raw: Any) -> dict[str, str]:
    """RPB-02: the FLT-02 device filters (same names and validation as the Devices page). The customer-specific
    checks (approved custom fields, own scopes) run in ``validate_for_customer`` / ``execute``."""
    from apps.inventory.filters import AssetFilters
    from apps.inventory.population import DEVICE_KEYS

    if raw in (None, ""):
        return {}
    if not isinstance(raw, dict):
        raise serializers.ValidationError({"device_filters": "Device filters must be an object."})
    out = {str(k): str(v).lower() if isinstance(v, bool) else str(v) for k, v in raw.items() if v not in (None, "")}
    if not out:
        return {}
    if not source.device_based:
        raise serializers.ValidationError({"device_filters": f"{source.label} has no devices to filter."})
    unknown = sorted(set(out) - DEVICE_KEYS)
    if unknown:
        raise serializers.ValidationError({"device_filters": f"Unknown device filter: {', '.join(unknown)}."})
    if any(len(v) > 255 for v in out.values()):
        raise serializers.ValidationError({"device_filters": "A device filter value is too long."})
    check = AssetFilters(data=out)
    if not check.is_valid():
        raise serializers.ValidationError({"device_filters": check.errors})
    return dict(sorted(out.items()))


def _clean_view(source: Source, spec: dict[str, Any]) -> dict[str, Any]:
    """RPB-02: device filters, time range, grouping and chart."""
    days = spec.get("days")
    if days in (None, ""):
        days = None
    elif not source.time_field:
        raise serializers.ValidationError({"days": f"{source.label} has no date to apply a time range to."})
    elif isinstance(days, bool) or not isinstance(days, int) or not 1 <= days <= 365:
        raise serializers.ValidationError({"days": "Use a number of days from 1 to 365."})
    group_by = spec.get("group_by") or ""
    if group_by and group_by not in source.fields:
        raise serializers.ValidationError({"group_by": "Unknown field to group by."})
    chart = spec.get("chart") or "table"
    if chart not in CHARTS:
        raise serializers.ValidationError({"chart": "Use table, bar, line or donut."})
    if chart != "table" and not group_by:
        raise serializers.ValidationError({"chart": "A chart needs a field to group by."})
    if chart == "line" and source.fields[group_by].type != "date":
        raise serializers.ValidationError({"chart": "A line chart needs a date to group by."})
    return {
        "device_filters": _clean_device_filters(source, spec.get("device_filters")),
        "days": days,
        "group_by": group_by,
        "chart": chart,
    }


# ------------------------------------------------------------------------------------------------ execution


def _as_dt(v: Any) -> datetime | None:
    if isinstance(v, datetime):
        return v
    if isinstance(v, str) and v:
        try:
            d = datetime.fromisoformat(v)
        except ValueError:
            return None
        return d if d.tzinfo else d.replace(tzinfo=timezone.get_current_timezone())
    return None


def _test(f: F, op: str, actual: Any, value: Any, now: datetime) -> bool:
    empty = actual is None or actual == ""
    if op == "is_empty":
        return empty
    if op == "not_empty":
        return not empty
    if f.type == "bool":
        return actual is True if op == "is_true" else actual is False
    if f.type == "enum":
        return (str(actual) in value) if op == "in" else (str(actual) not in value)
    if f.type == "number":
        if empty:
            return op == "ne"
        a = float(actual)
        return {
            "eq": a == value,
            "ne": a != value,
            "gt": a > value,
            "gte": a >= value,
            "lt": a < value,
            "lte": a <= value,
        }[op]
    if f.type == "date":
        d = _as_dt(actual)
        if d is None:
            return False
        if op == "within_days":
            return d >= now - timedelta(days=value)
        if op == "older_than_days":
            return d < now - timedelta(days=value)
        ref = _as_dt(value)
        return d < ref if op == "before" else d > ref
    a, v = str(actual or "").casefold(), str(value).casefold()
    return {
        "contains": v in a,
        "not_contains": v not in a,
        "equals": a == v,
        "not_equals": a != v,
        "starts_with": a.startswith(v),
    }[op]


def execute(
    customer: Any, spec: dict[str, Any], pins: dict[str, Any], narrow: dict[str, Any] | None = None
) -> tuple[list[str], list[dict[str, Any]]]:
    """Rows of a specification. ``narrow`` (dashboard device filters) is applied after the specification's own device
    filters, so it can only narrow the result further."""
    from apps.inventory.population import narrow_rows

    source = SOURCES[spec["source"]]
    rows = source.load(customer, pins)
    now = timezone.now()
    for filters in (spec.get("device_filters"), narrow):
        if filters:
            rows = narrow_rows(customer, filters, rows)
    if spec.get("days") and source.time_field:
        since = now - timedelta(days=spec["days"])
        rows = [r for r in rows if (d := _as_dt(r.get(source.time_field))) is not None and d >= since]
    conds = spec["conditions"]
    if conds:
        check = all if spec["match"] == "all" else any
        rows = [
            r
            for r in rows
            if check(_test(source.fields[c["field"]], c["op"], r.get(c["field"]), c["value"], now) for c in conds)
        ]
    key = spec["sort"]
    return spec["columns"], sort_rows(rows, key, spec["descending"], dates=source.fields[key].type == "date")


def sort_rows(rows: list[dict[str, Any]], key: str, descending: bool, dates: bool = False) -> list[dict[str, Any]]:
    """Rows ordered by ``key``, empty values last. Values of different kinds never fail the sort: numbers come before
    text, and a date column compares as dates whether a value is a datetime or ISO text, with or without a zone."""

    def order(v: Any) -> tuple[int, Any]:
        if dates and (d := _as_dt(v)) is not None:
            return (1, d if d.tzinfo else d.replace(tzinfo=timezone.get_current_timezone()))
        if isinstance(v, bool | int | float):
            return (0, float(v))
        return (2, str(v).casefold())

    present = [r for r in rows if r.get(key) not in (None, "")]
    missing = [r for r in rows if r.get(key) in (None, "")]
    present.sort(key=lambda r: order(r[key]), reverse=descending)
    return present + missing


def _group_value(f: F, v: Any) -> str:
    if v is None or v == "":
        return EMPTY_GROUP
    if v is True or v is False:
        return "yes" if v else "no"
    if f.type == "date":
        d = _as_dt(v)
        return d.date().isoformat() if d else str(v)[:10]
    return str(v)


def grouped(spec: dict[str, Any], rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], bool]:
    """RPB-02: ``([{value, count}], truncated)`` for ``group_by``. Counts add up to the number of rows; a line chart
    is ordered by day, everything else by count (largest first). Past ``MAX_GROUPS`` the rest is one REST_GROUP."""
    f = SOURCES[spec["source"]].fields[spec["group_by"]]
    counts: dict[str, int] = {}
    for r in rows:
        key = _group_value(f, r.get(spec["group_by"]))
        counts[key] = counts.get(key, 0) + 1
    if spec.get("chart") == "line":
        # Days ascending; past MAX_GROUPS days only the newest are kept (an "Other" point has no place on a timeline).
        days = sorted((kv for kv in counts.items() if kv[0] != EMPTY_GROUP), key=lambda kv: kv[0])
        empty = [(EMPTY_GROUP, counts[EMPTY_GROUP])] if EMPTY_GROUP in counts else []
        truncated = len(days) + len(empty) > MAX_GROUPS
        kept = days[-(MAX_GROUPS - len(empty)) :] if truncated else days
        return [{"value": k, "count": n} for k, n in [*kept, *empty]], truncated
    items = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0].casefold()))
    truncated = len(items) > MAX_GROUPS
    if truncated:
        items = [*items[: MAX_GROUPS - 1], (REST_GROUP, sum(n for _, n in items[MAX_GROUPS - 1 :]))]
    return [{"value": k, "count": n} for k, n in items], truncated


def cell(v: Any) -> Any:
    if isinstance(v, datetime):
        return v.isoformat()
    if v is True:
        return "yes"
    if v is False:
        return "no"
    return "" if v is None else v


def labels(spec: dict[str, Any]) -> tuple[str, ...]:
    source = SOURCES[spec["source"]]
    if spec.get("group_by"):
        return (source.fields[spec["group_by"]].label, "Rows")
    return tuple(source.fields[c].label for c in spec["columns"])


def preview_payload(
    customer: Any, spec: dict[str, Any], pins: dict[str, Any], limit: int, narrow: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Preview / dashboard widget data: the first ``limit`` rows, the total, and the groups when grouped."""
    columns, rows = execute(customer, spec, pins, narrow)
    source = SOURCES[spec["source"]]
    groups, truncated = grouped(spec, rows) if spec.get("group_by") else (None, False)
    return {
        "spec": spec,
        "columns": [{"key": c, "label": source.fields[c].label} for c in columns],
        "count": len(rows),
        "rows": [[cell(r.get(c)) for c in columns] for r in rows[:limit]],
        "note": source.note,
        "groups": groups,
        "groups_truncated": truncated,
        "chart": spec.get("chart") or "table",
        "group_label": source.fields[spec["group_by"]].label if spec.get("group_by") else "",
    }


# RPB-03: fixed report types the builder can express, offered as builder templates (key = fixed report type).
# The fixed types stay available: saved definitions and schedules reference them.
BUILDER_PRESETS: dict[str, dict[str, Any]] = {
    "asset_inventory": {"source": "devices", "title": "Device inventory"},
    "stale_devices": {
        "source": "devices",
        "title": "Devices not seen for 30 days",
        "conditions": [{"field": "days_since_seen", "op": "gte", "value": 30}],
        "sort": "days_since_seen",
        "descending": True,
    },
    "os_updates": {
        "source": "os_updates",
        "title": "Missing Windows updates",
        "conditions": [{"field": "state", "op": "in", "value": ["available"]}],
    },
    "patch_status": {"source": "patch_status", "title": "Patch status per device"},
    "patch_failures": {"source": "patch_errors", "title": "Patch errors", "days": 30},
    "patch_policy_coverage": {
        "source": "patch_status",
        "title": "Devices per patch policy",
        "group_by": "policy",
        "chart": "donut",
    },
    "patch_policy_status": {"source": "policies", "title": "Patch policy status"},
    "inventory_changes": {"source": "changes", "title": "Inventory changes"},
    "agent_health": {"source": "health", "title": "Device health"},
    "software_distribution": {
        "source": "software",
        "title": "Installed programs",
        "group_by": "program",
        "chart": "bar",
    },
}
