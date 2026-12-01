"""PRP-01: full patch status report for any device scope (whole customer, a site, a group, or any device filters).

One row per device: OS updates installed and pending (by severity), OS and third-party patch failures, outdated
third-party software, the assigned patch policy and an overall status:

* **Failed** - at least one OS or third-party patch failure alert (VSA X notification) in the snapshot;
* **Pending** - no failure, but OS updates the device's patch policy approves are available (the policy's
  ``APPROVE...`` severity rules; Critical and Important when the policy is unknown);
* **Up to date** - OS update data was collected and no approved update is pending or failed. Optional updates the
  policy skips (drivers, optional, feature updates) and outdated third-party programs (portal catalog) are counted in
  their own columns but do not make a device Pending.
* **Not reported** - OS update data was not collected for the device (never counted as up to date).

Extra parts (Excel sheets, PDF sections): the scope, a summary by status, per-site and per-group totals, and the detail
lists of pending updates, installed updates and patch failures. Everything is read from the report's pinned snapshot,
so a regenerated report reproduces the same figures.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from django.conf import settings
from django.db.models import Count, Max

COLUMNS = (
    "device_id",
    "hostname",
    "site",
    "group",
    "role",
    "os",
    "patch_policy",
    "patch_status",
    "os_updates_installed",
    "last_installed",
    "os_updates_pending",
    "pending_critical",
    "pending_important",
    "os_updates_optional",
    "os_patch_failures",
    "third_party_outdated",
    "third_party_failures",
    "last_failure_utc",
    "update_data",
    "last_seen_utc",
)
# The PDF's device table (a landscape page): the essentials; Excel/CSV carry every column.
PDF_COLUMNS = (
    "hostname",
    "site",
    "group",
    "patch_policy",
    "patch_status",
    "os_updates_installed",
    "os_updates_pending",
    "pending_critical",
    "os_patch_failures",
    "third_party_outdated",
    "third_party_failures",
    "last_failure_utc",
)
STATUSES = ("Failed", "Pending", "Up to date", "Not reported")
DEFAULT_APPROVED = frozenset({"critical", "important"})
# RPT-02: the parts a user can include or leave out (names of the sections() below).
SECTION_NAMES = (
    "Scope",
    "Summary by status",
    "By site",
    "By group",
    "Patch failures",
    "Pending updates",
    "Installed updates",
)


def approved_severities(os_rules: Any) -> frozenset[str]:
    """Severities a VSA X patch policy installs: ``OsRules`` with ``Field=SEVERITY`` and an ``APPROVE...`` action
    (documented example: CRITICAL/IMPORTANT -> APPROVE_AND_INSTALL, OPTIONAL -> SKIP_AND_REVIEW). ``OPTIONAL``
    approved means every severity. No usable rule -> Critical and Important."""
    found = {
        str(r.get("Severity") or "").casefold()
        for r in os_rules or []
        if isinstance(r, dict)
        and str(r.get("Field") or "").upper() == "SEVERITY"
        and str(r.get("Action") or "").upper().startswith("APPROVE")
    } - {""}
    if "optional" in found:
        return frozenset({"*"})
    return frozenset(found) or DEFAULT_APPROVED


_STATUS_COL = COLUMNS.index("patch_status")


def _scope(customer: Any, filters: dict[str, Any], pins: dict[str, Any]) -> Any:
    from django.utils.dateparse import parse_datetime

    from apps.inventory.filters import filter_inventory
    from apps.reporting.registry import _observations

    filter_at = pins.get("extra_pins", {}).get("inventory_filter_at")
    return filter_inventory(
        _observations(customer, pins), filters, as_of=parse_datetime(filter_at) if filter_at else None
    )


def rows(customer: Any, filters: dict[str, Any], pins: dict[str, Any]) -> list[list[Any]]:
    from apps.inventory.models import DeviceNotification
    from apps.servers.models import ServerDesignation
    from apps.servers.status import server_source
    from apps.software.models import ComplianceResult

    from . import failures
    from .models import AppliedPolicyObservation, DeviceOsUpdate, PatchObservation, PatchPolicyDefinition, UpdateStatus

    scope = _scope(customer, filters, pins)
    ids = scope.values("id")
    obs = list(
        scope.values(
            "id",
            "generation_id",
            "asset_id",
            "asset__external_id",
            "hostname",
            "site_name",
            "site_external_id",
            "group_name",
            "os_name",
            "last_seen_online",
        ).order_by("site_name", "group_name", "hostname", "id")[: settings.REPORT_MAX_ROWS + 1]
    )
    read = dict(
        PatchObservation.objects.filter(observation_id__in=ids).values_list("observation_id", "available_status")
    )
    updates = DeviceOsUpdate.objects.filter(patch_observation__observation_id__in=ids)
    counts: dict[Any, Counter[str]] = defaultdict(Counter)
    for oid, state, n in updates.values_list("patch_observation__observation_id", "state").annotate(n=Count("id")):
        counts[oid][state] += n
    pending_sev: dict[Any, Counter[str]] = defaultdict(Counter)
    for oid, sev, n in (
        updates.filter(state=DeviceOsUpdate.State.AVAILABLE)
        .values_list("patch_observation__observation_id", "severity")
        .annotate(n=Count("id"))
    ):
        pending_sev[oid][(sev or "").casefold()] += n
    last_installed = dict(
        updates.filter(state=DeviceOsUpdate.State.INSTALLED)
        .exclude(installed_at_raw="")
        .values_list("patch_observation__observation_id")
        .annotate(last=Max("installed_at_raw"))
    )
    fails: dict[Any, Counter[str]] = defaultdict(Counter)
    last_fail: dict[Any, Any] = {}
    for oid, message, when in (
        DeviceNotification.objects.filter(fetch__observation_id__in=ids)
        .filter(failures.failure_q())
        .values_list("fetch__observation_id", "message", "occurred_at")
    ):
        fails[oid][failures.classify(message) or "third_party"] += 1
        if when and (oid not in last_fail or when > last_fail[oid]):
            last_fail[oid] = when
    outdated = dict(
        ComplianceResult.objects.filter(
            evaluation_id__in=pins.get("evaluation_ids", []),
            state=ComplianceResult.State.OUTDATED,
            installation__observation_id__in=ids,
        )
        .values_list("installation__observation_id")
        .annotate(n=Count("id"))
    )
    rules = {
        (gen, pid): approved_severities(r)
        for gen, pid, r in PatchPolicyDefinition.objects.filter(
            generation_id__in={o["generation_id"] for o in obs}, status="collected"
        ).values_list("generation_id", "policy_id", "os_rules")
    }
    approved = {
        oid: rules.get((gen, pid), DEFAULT_APPROVED) if state == "assigned" else DEFAULT_APPROVED
        for oid, gen, pid, state in AppliedPolicyObservation.objects.filter(observation_id__in=ids).values_list(
            "observation_id", "generation_id", "patch_policy_id", "patch_state"
        )
    }
    policy = {
        oid: (
            name if state == "assigned" else {"explicit_none": "No policy", "not_reported": "No policy"}.get(state, "")
        )
        for oid, state, name in AppliedPolicyObservation.objects.filter(observation_id__in=ids).values_list(
            "observation_id", "patch_state", "patch_policy_name"
        )
    }
    marks = dict(ServerDesignation.objects.filter(customer=customer).values_list("asset_id", "is_server"))

    out = []
    for o in obs:
        oid = o["id"]
        c, sev, f = counts.get(oid, Counter()), pending_sev.get(oid, Counter()), fails.get(oid, Counter())
        collected = read.get(oid) in (UpdateStatus.COLLECTED, UpdateStatus.CARRIED_FORWARD)
        allowed = approved.get(oid, DEFAULT_APPROVED)
        pending = c["available"] if "*" in allowed else sum(n for s, n in sev.items() if s in allowed)
        optional, tp_outdated = c["available"] - pending, outdated.get(oid, 0)
        if f["os"] or f["third_party"]:
            status = "Failed"
        elif pending:
            status = "Pending"
        elif collected:
            status = "Up to date"
        else:
            status = "Not reported"
        role = (
            "Server"
            if server_source(o["os_name"], marks.get(o["asset_id"])) in ("marked", "detected")
            else "Workstation"
        )
        out.append(
            [
                o["asset__external_id"],
                o["hostname"],
                o["site_name"] or o["site_external_id"],
                o["group_name"],
                role,
                o["os_name"],
                policy.get(oid, "") or "Not collected",
                status,
                c["installed"],
                last_installed.get(oid, ""),
                pending,
                sev["critical"],
                sev["important"],
                optional,
                f["os"],
                tp_outdated,
                f["third_party"],
                last_fail[oid].isoformat() if oid in last_fail else "",
                (read.get(oid) or "not collected").replace("_", " "),
                o["last_seen_online"].isoformat() if o["last_seen_online"] else "unknown",
            ]
        )
    return out


_LABELS = {
    "role": "Devices",
    "os": "Operating system",
    "patch_policy": "Patch policy",
    "patch_failure": "Patch failures",
    "missing_updates": "Missing OS updates",
}


def _scope_lines(customer: Any, filters: dict[str, Any], main: list[list[Any]]) -> list[list[str]]:
    """Readable scope: site and group by name (with their VSA ID), the source by name, other filters as given."""
    from apps.integrations.models import IntegrationInstance

    shown = {k: v for k, v in filters.items() if v not in ("", None)}
    if not shown:
        return [["Devices", "all devices of the customer"]]
    site_name = next((r[COLUMNS.index("site")] for r in main), "")
    group_name = next((r[COLUMNS.index("group")] for r in main), "")
    lines = []
    for key, value in sorted(shown.items()):
        if key == "site":
            lines.append(["Site", f"{site_name} ({value})" if site_name else str(value)])
        elif key == "group_id":
            lines.append(["Group", f"{group_name} ({value})" if group_name else str(value)])
        elif key == "instance":
            name = IntegrationInstance.objects.filter(pk=value).values_list("name", flat=True).first()
            lines.append(["VSA source", name or str(value)])
        else:
            lines.append([_LABELS.get(key, key.replace("_", " ").capitalize()), str(value).replace("_", " ")])
    return lines


def _totals(rows: list[list[Any]], key_col: int, label: str) -> tuple[tuple[str, ...], list[list[Any]]]:
    col = {name: i for i, name in enumerate(COLUMNS)}
    agg: dict[str, Counter[str]] = defaultdict(Counter)
    for r in rows:
        k = r[key_col] or "(none)"
        agg[k]["devices"] += 1
        agg[k][r[_STATUS_COL]] += 1
        agg[k]["pending_updates"] += r[col["os_updates_pending"]]
        agg[k]["critical"] += r[col["pending_critical"]]
        agg[k]["failures"] += r[col["os_patch_failures"]] + r[col["third_party_failures"]]
        agg[k]["installed"] += r[col["os_updates_installed"]]
    columns = (
        label,
        "devices",
        *[s.lower().replace(" ", "_") for s in STATUSES],
        "compliance_pct",
        "updates_installed",
        "updates_pending",
        "pending_critical",
        "patch_failures",
    )
    data = []
    for k in sorted(agg):
        a = agg[k]
        known = a["devices"] - a["Not reported"]
        pct = f"{round(100 * a['Up to date'] / known)}%" if known else "n/a"
        data.append(
            [
                k,
                a["devices"],
                *[a[s] for s in STATUSES],
                pct,
                a["installed"],
                a["pending_updates"],
                a["critical"],
                a["failures"],
            ]
        )
    return columns, data


def sections(customer: Any, filters: dict[str, Any], pins: dict[str, Any], main: list[list[Any]]) -> list[Any]:
    from apps.inventory.models import DeviceNotification
    from apps.reporting.renderers import Section

    from . import failures
    from .models import DeviceOsUpdate

    limit = settings.REPORT_MAX_ROWS
    scope_rows = [["Customer", f"{customer.name} ({customer.code})"], *_scope_lines(customer, filters, main)]
    scope_rows.append(["Devices in scope", str(len(main))])

    total = len(main) or 1
    by_status = Counter(r[_STATUS_COL] for r in main)
    summary = [[s, by_status[s], f"{round(100 * by_status[s] / total)}%"] for s in STATUSES]

    ids = _scope(customer, filters, pins).values("id")
    updates = DeviceOsUpdate.objects.filter(patch_observation__observation_id__in=ids).select_related(
        "os_update", "patch_observation__observation"
    )
    pending = [
        [
            u.patch_observation.observation.hostname,
            u.patch_observation.observation.site_name,
            u.patch_observation.observation.group_name,
            u.os_update.kb_article,
            u.os_update.title,
            u.severity or "Unspecified",
            u.category,
            "" if u.cvss_score is None else str(u.cvss_score),
        ]
        for u in updates.filter(state=DeviceOsUpdate.State.AVAILABLE).order_by(
            "patch_observation__observation__hostname", "os_update__kb_article"
        )[:limit]
    ]
    installed = [
        [
            u.patch_observation.observation.hostname,
            u.os_update.kb_article,
            u.os_update.title,
            u.installed_at_raw,
            "" if u.installed_by_agent is None else ("yes" if u.installed_by_agent else "no"),
        ]
        for u in updates.filter(state=DeviceOsUpdate.State.INSTALLED).order_by(
            "patch_observation__observation__hostname", "-installed_at_raw"
        )[:limit]
    ]
    fails = [
        [
            n.fetch.observation.hostname,
            failures.KIND_LABEL[failures.classify(n.message) or "third_party"],
            n.occurred_at.isoformat() if n.occurred_at else (n.occurred_raw or "unknown"),
            n.priority,
            n.message,
        ]
        for n in DeviceNotification.objects.filter(fetch__observation_id__in=ids)
        .filter(failures.failure_q())
        .select_related("fetch__observation")
        .order_by("fetch__observation__hostname", "-occurred_at")[:limit]
    ]
    site_cols, site_rows = _totals(main, COLUMNS.index("site"), "site")
    group_cols, group_rows = _totals(main, COLUMNS.index("group"), "group")
    return [
        Section("Scope", ("item", "value"), scope_rows, place="before"),
        Section("Summary by status", ("patch_status", "devices", "share"), summary, place="before"),
        Section("By site", site_cols, site_rows, place="before"),
        Section("By group", group_cols, group_rows, place="before"),
        Section("Patch failures", ("hostname", "patch_type", "occurred_utc", "priority", "message_redacted"), fails),
        Section(
            "Pending updates",
            ("hostname", "site", "group", "kb", "title", "severity", "category", "cvss"),
            pending,
            pdf=False,
        ),
        Section(
            "Installed updates",
            ("hostname", "kb", "title", "installed_at_source", "installed_by_agent"),
            installed,
            pdf=False,
        ),
    ]
