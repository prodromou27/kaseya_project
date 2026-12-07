"""Report type registry (templates). Report types are code, never user-supplied templates or queries.

Snapshot reports ``pin`` the exact dataset generations / compliance evaluations once; the provenance block and the
rows are both produced from those pinned IDs, so a concurrent publish can never mix snapshots. A regenerated run is
pinned to the *original* IDs (P2-06), which makes historical reports reproducible.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from django.db.models import Count, Q
from django.utils import timezone
from rest_framework import serializers

from apps.accounts.roles import Cap
from apps.inventory.filters import AssetFilters, filter_inventory
from apps.inventory.population import DEVICE_KEYS, DeviceFilterFields
from apps.inventory.population import narrow as narrow_devices
from apps.patching import patch_report

ALL_FORMATS = ("csv", "xlsx", "pdf", "docx")


@dataclass(frozen=True)
class ReportType:
    key: str
    title: str
    formats: tuple[str, ...]
    # Capabilities required on the report's customer to request, view *and* download it.
    required_capabilities: frozenset[str]
    filter_serializer: type[serializers.Serializer]
    columns: tuple[str, ...]
    rows: Callable[[Any, dict[str, Any], dict[str, Any]], Iterator[list[Any]]]
    data_basis: str = "portal_internal"
    # pin(customer, pinned_or_None) -> {"generation_ids", "evaluation_ids", "data_basis", "provenance"}
    pin: Callable[[Any, dict[str, Any] | None], dict[str, Any]] | None = None
    limitations: str = ""
    description: str = ""
    extra: dict[str, Any] = field(default_factory=dict)
    # Report types whose columns/title/limitations depend on the (validated) filters, e.g. the custom builder.
    columns_for: Callable[[dict[str, Any]], tuple[str, ...]] | None = None
    title_for: Callable[[dict[str, Any]], str] | None = None
    limitations_for: Callable[[dict[str, Any]], str] | None = None
    # True when rows are evaluated at generation time rather than read from pinned snapshot tables; such rows are
    # frozen with the run so regeneration reproduces them (CRM-03).
    evaluated_live: Callable[[dict[str, Any]], bool] | None = None
    # PRP-01: extra tables (Excel sheets / PDF sections) computed from the same run, and the main table's name.
    sections: Callable[[Any, dict[str, Any], dict[str, Any], list[list[Any]]], list[Any]] | None = None
    main_name: str = "Records"
    # Filters offered in the Reports page form (all filter_serializer fields are still accepted, e.g. from Devices).
    ui_filters: tuple[str, ...] = ()


class ScopedAssetFilterMixin:
    """Any ``asset`` filter must reference an asset of the report's customer (cross-tenant filters denied)."""

    def validate_for_customer(self, customer: Any, data: dict[str, Any]) -> None:
        from apps.inventory.models import Asset

        asset = data.get("asset")
        if asset is not None and not Asset.objects.filter(pk=asset, customer=customer).exists():
            raise serializers.ValidationError({"asset": "Asset not found for this customer."})


# ---------------------------------------------------------------------------------------------- audit


class AuditLogFilters(serializers.Serializer):
    action_prefix = serializers.CharField(required=False, allow_blank=True, max_length=64)
    outcome = serializers.ChoiceField(choices=["success", "denied", "failure"], required=False)
    since = serializers.DateTimeField(required=False)
    until = serializers.DateTimeField(required=False)


def _audit_rows(customer: Any, filters: dict[str, Any], pins: dict[str, Any]) -> Iterator[list[Any]]:
    from apps.audit.models import AuditEvent

    qs = AuditEvent.objects.filter(customer=customer).order_by("created_at", "id")
    if filters.get("action_prefix"):
        qs = qs.filter(action__startswith=filters["action_prefix"])
    if filters.get("outcome"):
        qs = qs.filter(outcome=filters["outcome"])
    if filters.get("since"):
        qs = qs.filter(created_at__gte=filters["since"])
    if filters.get("until"):
        qs = qs.filter(created_at__lt=filters["until"])
    for e in qs.iterator(chunk_size=2000):
        yield [e.created_at.isoformat(), e.action, e.outcome, e.actor_label, e.target_type, e.target_id, e.request_id]


# ---------------------------------------------------------------------------------------------- pinning


def _pin_generations(customer: Any, pinned: dict[str, Any] | None) -> dict[str, Any]:
    from apps.integrations.models import DatasetGeneration
    from apps.inventory.queries import current_generations

    if pinned is not None:
        # Re-pin to the original snapshot. IDs are constrained to this customer: a forged pin can't cross tenants.
        gens = list(
            DatasetGeneration.objects.filter(
                customer=customer, id__in=pinned.get("generations", []), state__in=["published", "superseded"]
            ).select_related("integration_instance")
        )
    else:
        gens = list(current_generations(customer.id).select_related("integration_instance"))
    datasets = "; ".join(f"VSA assets generation {g.id} ({g.integration_instance.name})" for g in gens)
    return {
        "extra_pins": {
            "inventory_filter_at": (pinned or {}).get("inventory_filter_at") or timezone.now().isoformat(),
        },
        "generation_ids": [str(g.id) for g in gens],
        "evaluation_ids": [],
        "data_basis": ",".join(sorted({g.data_basis for g in gens})) or "none",
        "provenance": {
            "Datasets": datasets or "NA",
            "Source last successful sync": "; ".join(g.published_at.isoformat() for g in gens) or "never",
            "Applied catalog revision": "NA",
        },
    }


def _pin_software(customer: Any, pinned: dict[str, Any] | None) -> dict[str, Any]:
    from apps.software.comparator import ALGORITHM_VERSION
    from apps.software.models import ComplianceEvaluation
    from apps.software.queries import current_evaluations

    pins = _pin_generations(customer, pinned)
    if pinned is not None:
        evals = list(ComplianceEvaluation.objects.filter(customer=customer, id__in=pinned.get("evaluations", [])))
    else:
        evals = list(current_evaluations(customer.id))
    pins["evaluation_ids"] = [str(e.id) for e in evals]
    revision_ids = sorted({r for e in evals for r in e.revision_ids})
    algos = sorted({e.algorithm_version for e in evals}) or [ALGORITHM_VERSION]
    applied = f"{len(revision_ids)} revision(s): {', '.join(revision_ids)}" if revision_ids else "none applied"
    pins["provenance"]["Applied catalog revision"] = f"{applied}; comparator {', '.join(algos)}"
    totals: dict[str, int] = {}
    for e in evals:
        for k, v in e.summary.items():
            totals[k] = totals.get(k, 0) + v
    pins["provenance"]["Records unknown/unsupported/excluded"] = (
        f"unknown={totals.get('unknown', 0)}; unsupported={totals.get('unsupported', 0)}; "
        f"excluded={totals.get('excluded', 0)}"
    )
    return pins


def _pin_os_updates(customer: Any, pinned: dict[str, Any] | None) -> dict[str, Any]:
    from apps.patching.models import PatchObservation

    pins = _pin_generations(customer, pinned)
    counts = dict(
        PatchObservation.objects.filter(customer=customer, generation_id__in=pins["generation_ids"])
        .values_list("available_status")
        .annotate(n=Count("id"))
    )
    pins["provenance"]["Devices by AvailableUpdates status"] = (
        "; ".join(f"{k}={v}" for k, v in sorted(counts.items())) or "no devices"
    )
    return pins


# ---------------------------------------------------------------------------------------------- RPT-01


def _observations(customer: Any, pins: dict[str, Any]) -> Any:
    from apps.inventory.models import AssetObservation

    return AssetObservation.objects.filter(customer=customer, generation_id__in=pins["generation_ids"]).select_related(
        "asset", "generation"
    )


def _asset_rows(customer: Any, filters: dict[str, Any], pins: dict[str, Any]) -> Iterator[list[Any]]:
    from django.utils.dateparse import parse_datetime

    filter_at = pins.get("extra_pins", {}).get("inventory_filter_at")
    qs = filter_inventory(
        _observations(customer, pins), filters, as_of=parse_datetime(filter_at) if filter_at else None
    )
    for o in qs.iterator(chunk_size=2000):
        yield [
            o.asset.external_id,
            o.hostname,
            o.device_type,
            o.group_name,
            o.site_external_id,
            o.os_name,
            o.os_version,
            o.client_version,
            o.last_seen_online.isoformat() if o.last_seen_online else "unknown",
            o.serial_number,
            o.software_status,
            o.generation.published_at.isoformat(),
            str(o.generation_id),
        ]


# ---------------------------------------------------------------------------------------------- RPT-03 / RPT-05


class NetworkFilters(AssetFilters):
    def validate_for_customer(self, customer: Any, data: dict[str, Any]) -> None:
        super().validate_for_customer(customer, data)
        if data.get("group_id") and not data.get("instance"):
            from apps.inventory.models import GroupNode
            from apps.inventory.queries import current_generations

            sources = (
                GroupNode.objects.filter(
                    customer=customer, generation__in=current_generations(customer.id), external_id=data["group_id"]
                )
                .values("generation__integration_instance_id")
                .distinct()
            )
            if sources.count() > 1:
                raise serializers.ValidationError({"instance": "Select a VSA instance for this ambiguous group ID."})


def _network_rows(customer: Any, filters: dict[str, Any], pins: dict[str, Any]) -> Iterator[list[Any]]:
    from django.utils.dateparse import parse_datetime

    filter_at = pins.get("extra_pins", {}).get("inventory_filter_at")
    qs = filter_inventory(
        _observations(customer, pins), filters, as_of=parse_datetime(filter_at) if filter_at else None
    )
    qs = qs.select_related("generation__integration_instance").prefetch_related("adapters__ips")
    for observation in qs.iterator(chunk_size=1000):
        prefix = [
            observation.asset.external_id,
            observation.hostname,
            str(observation.generation.integration_instance_id),
            observation.generation.integration_instance.name,
            observation.site_name or observation.site_external_id,
            f"{observation.group_name} ({observation.group_external_id})",
            observation.network_status,
        ]
        suffix = [
            observation.public_ip or "not reported",
            observation.generation.published_at.isoformat(),
            str(observation.generation_id),
        ]
        adapters = sorted(observation.adapters.all(), key=lambda adapter: (adapter.name, str(adapter.id)))
        if not adapters:
            yield [*prefix, "not reported", "", "", "", "", "", "not reported", "", "", *suffix]
        for adapter in adapters:
            for address in sorted(
                adapter.ips.all(), key=lambda address: (address.address, address.raw, str(address.id))
            ) or [None]:
                yield [
                    *prefix,
                    adapter.name,
                    adapter.mac,
                    address.address or address.raw if address else "not reported",
                    address.kind if address else "not reported",
                    adapter.subnet_mask,
                    address.network_cidr if address else "",
                    address.cidr_status if address else "not reported",
                    ", ".join(adapter.gateways),
                    ", ".join(adapter.dns_servers),
                    *suffix,
                ]


class SoftwareFilters(ScopedAssetFilterMixin, serializers.Serializer):
    state = serializers.ChoiceField(
        choices=["current", "outdated", "newer", "unknown", "unsupported", "excluded"], required=False
    )
    product = serializers.UUIDField(required=False)
    asset = serializers.UUIDField(required=False)
    search = serializers.CharField(required=False, allow_blank=True, max_length=100)


def _results(customer: Any, filters: dict[str, Any], pins: dict[str, Any]) -> Any:
    from apps.software.models import ComplianceResult

    qs = ComplianceResult.objects.filter(customer=customer, evaluation_id__in=pins["evaluation_ids"])
    if filters.get("state"):
        qs = qs.filter(state=filters["state"])
    if filters.get("product"):
        qs = qs.filter(product_id=filters["product"])
    if filters.get("asset"):
        qs = qs.filter(asset_id=filters["asset"])
    if filters.get("search"):
        term = filters["search"]
        from apps.software.queries import search_results

        qs = search_results(qs, term)
    return qs


def _software_rows(customer: Any, filters: dict[str, Any], pins: dict[str, Any]) -> Iterator[list[Any]]:
    qs = _results(customer, filters, pins).select_related(
        "installation", "installation__observation", "asset", "product", "catalog_revision"
    )
    ordering = ("installation__observation__hostname", "installation__raw_name", "id")
    for r in qs.order_by(*ordering).iterator(chunk_size=2000):
        rev = r.catalog_revision
        yield [
            r.asset.external_id,
            r.installation.observation.hostname,
            r.installation.raw_name,
            r.installation.raw_publisher,
            r.installation.raw_version,
            str(r.product) if r.product else "",
            r.product.channel if r.product else "",
            rev.reference_version if rev else "",
            r.state,
            r.reason_code,
            str(rev.id) if rev else "",
            rev.vendor_url if rev else "",
        ]


class DistributionFilters(serializers.Serializer):
    product = serializers.UUIDField(required=False)


def _distribution_rows(customer: Any, filters: dict[str, Any], pins: dict[str, Any]) -> Iterator[list[Any]]:
    qs = _results(customer, filters, pins).exclude(product__isnull=True)
    rows = (
        qs.values("product__vendor", "product__product", "product__channel", "installation__raw_version", "state")
        .annotate(n=Count("id"), assets=Count("asset_id", distinct=True))
        .order_by("product__vendor", "product__product", "product__channel", "-n", "installation__raw_version")
    )
    for r in rows:
        yield [
            f"{r['product__vendor']} {r['product__product']}",
            r["product__channel"],
            r["installation__raw_version"] or "(blank)",
            r["state"],
            r["n"],
            r["assets"],
        ]


class InstalledProgramFilters(DeviceFilterFields):  # type: ignore[valid-type,misc]
    search = serializers.CharField(required=False, allow_blank=True, max_length=100)
    include_microsoft = serializers.BooleanField(required=False, default=False)


# Microsoft and Windows components (Windows parts, Office, Edge, runtimes, updates): by publisher, or by name when the
# source sent no publisher (for example "Windows Driver Package - ...").
MICROSOFT_Q = (
    Q(raw_publisher__icontains="microsoft") | Q(raw_name__istartswith="microsoft") | Q(raw_name__istartswith="windows")
)


def _installed_program_counts(
    customer: Any, filters: dict[str, Any], pins: dict[str, Any]
) -> tuple[list[dict[str, Any]], dict[tuple[str, str], int]]:
    """Programs the source reported on the pinned snapshot: devices per (name, publisher, version), sorted with the
    most widespread program first and its commonest version first, and devices per (name, publisher)."""
    from apps.software.models import SoftwareInstallation

    qs = SoftwareInstallation.objects.filter(customer=customer, generation_id__in=pins["generation_ids"])
    if term := (filters.get("search") or "").strip():
        qs = qs.filter(Q(raw_name__icontains=term) | Q(raw_publisher__icontains=term))
    if not filters.get("include_microsoft"):
        qs = qs.exclude(MICROSOFT_Q)
    qs = narrow_devices(customer, qs, filters)
    per_version = (
        qs.values("raw_name", "raw_publisher", "raw_version").annotate(devices=Count("asset_id", distinct=True))
    ).order_by()
    per_program = {
        (r["raw_name"], r["raw_publisher"]): r["devices"]
        for r in qs.values("raw_name", "raw_publisher").annotate(devices=Count("asset_id", distinct=True)).order_by()
    }
    rows = sorted(
        per_version,
        key=lambda r: (
            -per_program[(r["raw_name"], r["raw_publisher"])],
            r["raw_name"].casefold(),
            r["raw_publisher"].casefold(),
            -r["devices"],
            r["raw_version"],
        ),
    )
    return rows, per_program


def _installed_program_rows(customer: Any, filters: dict[str, Any], pins: dict[str, Any]) -> Iterator[list[Any]]:
    """Every program the source reported, one row per name, publisher and version, with how many devices have that
    version and how many have the program at all. No catalog needed."""
    rows, per_program = _installed_program_counts(customer, filters, pins)
    for r in rows:
        yield [
            r["raw_name"],
            r["raw_publisher"],
            r["raw_version"] or "(not reported)",
            r["devices"],
            per_program[(r["raw_name"], r["raw_publisher"])],
        ]


def _installed_program_summary_rows(
    customer: Any, filters: dict[str, Any], pins: dict[str, Any]
) -> Iterator[list[Any]]:
    """The same programs, one row each, with every version and its device count in one cell (an inventory list)."""
    rows, per_program = _installed_program_counts(customer, filters, pins)
    versions: dict[tuple[str, str], list[str]] = {}
    for r in rows:  # already in program order, commonest version first
        versions.setdefault((r["raw_name"], r["raw_publisher"]), []).append(
            f"{r['raw_version'] or '(not reported)'} · {r['devices']}"
        )
    for (name, publisher), listed in versions.items():
        yield [name, publisher, per_program[(name, publisher)], "; ".join(listed)]


SOFTWARE_LIMITATIONS = (
    "Version comparison against a reviewed reference catalog only; NOT evidence of missing third-party patches or "
    "vulnerabilities. VSA X InstalledSoftware does not report architecture or channel; those come from catalog aliases."
)


# ---------------------------------------------------------------------------------------------- RPT-04


class OsUpdateFilters(ScopedAssetFilterMixin, DeviceFilterFields):  # type: ignore[valid-type,misc]
    search = serializers.CharField(required=False, allow_blank=True, max_length=100)
    state = serializers.ChoiceField(choices=["available", "installed"], required=False)
    severity = serializers.CharField(required=False, allow_blank=True, max_length=32)
    kb = serializers.RegexField(r"^(?:[Kk][Bb])?[0-9]{4,10}$", required=False, max_length=12)
    asset = serializers.UUIDField(required=False)


def _os_update_rows(customer: Any, filters: dict[str, Any], pins: dict[str, Any]) -> Iterator[list[Any]]:
    from apps.patching.models import DeviceOsUpdate

    qs = DeviceOsUpdate.objects.filter(customer=customer, generation_id__in=pins["generation_ids"]).select_related(
        "os_update", "asset", "patch_observation", "patch_observation__observation", "generation"
    )
    if filters.get("state"):
        qs = qs.filter(state=filters["state"])
    if filters.get("severity"):
        qs = qs.filter(severity__iexact=filters["severity"])
    if filters.get("kb"):
        qs = qs.filter(os_update__kb_article=filters["kb"].upper().removeprefix("KB"))
    if filters.get("asset"):
        qs = qs.filter(asset_id=filters["asset"])
    from apps.patching.queries import search_update_rows

    qs = narrow_devices(customer, search_update_rows(qs, filters.get("search", "")), filters)
    for d in qs.order_by("patch_observation__observation__hostname", "state", "os_update__kb_article", "id").iterator(
        chunk_size=2000
    ):
        po = d.patch_observation
        yield [
            d.asset.external_id,
            po.observation.hostname,
            d.state,
            f"KB{d.os_update.kb_article}" if d.os_update.kb_article else "",
            d.os_update.title,
            d.severity,
            d.category,
            "" if d.cvss_score is None else str(d.cvss_score),
            d.os_update.release_date,
            d.installed_at_raw,
            po.installed_status if d.state == "installed" else po.available_status,
            po.installed_collected_at.isoformat() if (d.state == "installed" and po.installed_collected_at) else "",
            d.generation.published_at.isoformat(),
        ]


class CoverageFilters(DeviceFilterFields):  # type: ignore[valid-type,misc]
    available_status = serializers.ChoiceField(
        choices=["collected", "not_collected", "not_supported", "failed", "not_requested", "carried_forward"],
        required=False,
    )
    search = serializers.CharField(required=False, allow_blank=True, max_length=100)


def _coverage_rows(customer: Any, filters: dict[str, Any], pins: dict[str, Any]) -> Iterator[list[Any]]:
    from apps.patching.models import PatchObservation
    from apps.patching.queries import filter_device_coverage

    qs = PatchObservation.objects.filter(customer=customer, generation_id__in=pins["generation_ids"]).select_related(
        "asset", "observation", "generation"
    )
    for row in (
        narrow_devices(customer, filter_device_coverage(qs, filters), filters)
        .order_by("observation__hostname", "asset_id")
        .iterator(chunk_size=2000)
    ):
        yield [
            row.asset.external_id,
            row.observation.hostname,
            row.observation.device_type,
            row.observation.os_name,
            row.available_status,
            row.available_count if row.available_count is not None else "",
            row.installed_status,
            row.installed_count if row.installed_count is not None else "",
            row.installed_collected_at.isoformat() if row.installed_collected_at else "",
            str(row.generation.integration_instance_id),
            str(row.generation_id),
            row.generation.published_at.isoformat(),
        ]


# ---------------------------------------------------------------------------------------------- RPT-06


class StaleFilters(serializers.Serializer):
    stale_days = serializers.IntegerField(min_value=1, max_value=365, default=7)
    group = serializers.CharField(required=False, allow_blank=True, max_length=255)
    only_stale = serializers.BooleanField(default=True)


def _stale_rows(customer: Any, filters: dict[str, Any], pins: dict[str, Any]) -> Iterator[list[Any]]:
    now = timezone.now()
    cutoff = now - timedelta(days=int(filters.get("stale_days", 7)))
    qs = _observations(customer, pins)
    if filters.get("group"):
        qs = qs.filter(group_name=filters["group"])
    if filters.get("only_stale", True):
        qs = qs.filter(Q(last_seen_online__lt=cutoff) | Q(last_seen_online__isnull=True))
    for o in qs.order_by("last_seen_online", "hostname").iterator(chunk_size=2000):
        if o.last_seen_online is None:
            state, age = "never_seen_or_unreported", ""
        else:
            age = f"{(now - o.last_seen_online).total_seconds() / 86400:.1f}"
            state = "stale" if o.last_seen_online < cutoff else "recently_seen"
        yield [
            o.asset.external_id,
            o.hostname,
            o.group_name,
            o.site_external_id,
            o.last_seen_online.isoformat() if o.last_seen_online else "unknown",
            age,
            state,
            o.generation.published_at.isoformat(),
        ]


# ---------------------------------------------------------------------------------------------- R08 (VSA3-04)


class PolicyFilters(serializers.Serializer):
    patch_state = serializers.ChoiceField(
        choices=["assigned", "explicit_none", "not_reported", "unknown"], required=False
    )
    drift = serializers.ChoiceField(
        choices=["no_baseline", "unknown", "matches", "different_policy", "missing_policy", "unexpected_policy"],
        required=False,
    )


def _policy_rows(customer: Any, filters: dict[str, Any], pins: dict[str, Any]) -> Iterator[list[Any]]:
    from apps.patching.models import AppliedPolicyObservation
    from apps.patching.policies import approved_baselines, baseline_for, drift

    pol = {
        p.observation_id: p
        for p in AppliedPolicyObservation.objects.filter(customer=customer, generation_id__in=pins["generation_ids"])
    }
    baselines = approved_baselines(customer.id)
    for o in _observations(customer, pins).order_by("hostname", "asset_id").iterator(chunk_size=2000):
        p = pol.get(o.pk)
        state = p.patch_state if p else "unknown"
        base = baseline_for(baselines, o.organization_external_id, o.site_external_id, o.group_external_id)
        d = drift(base, state, p.patch_policy_id if p else "")
        if filters.get("patch_state") and state != filters["patch_state"]:
            continue
        if filters.get("drift") and d != filters["drift"]:
            continue
        yield [
            o.asset.external_id,
            o.hostname,
            o.site_external_id,
            o.group_external_id,
            state,
            p.patch_policy_id if p else "",
            p.patch_policy_name if p else "",
            p.status if p else "not_collected",
            p.collected_at.isoformat() if p and p.collected_at else "",
            "" if base is None else f"{base.scope_type}:{base.scope_external_id}",
            "" if base is None else ("no policy" if base.expect_no_policy else base.expected_policy_id),
            d,
            o.generation.published_at.isoformat(),
        ]


# ---------------------------------------------------------------------------------------------- PPS-01


class PolicyStatusFilters(serializers.Serializer):
    policy = serializers.RegexField(r"^(policy:[0-9]{1,18}|explicit_none|not_reported|unknown)$", required=False)


PPS_COLUMNS = (
    "hostname",
    "site",
    "group",
    "policy",
    "policy_verdict",
    "policy_reasons",
    "update_data",
    "missing_critical",
    "missing_important",
    "last_os_install",
    "no_install_30d",
    "last_seen_online",
    "offline_7d",
    "patch_failures_7d",
    "patch_failures_30d",
    "baseline",
)
PPS_SUMMARY_COLUMNS = (
    "policy",
    "verdict",
    "devices",
    "missing_critical",
    "missing_important",
    "up_to_date",
    "update_data_missing",
    "last_os_install",
    "no_install_30d",
    "offline_7d",
    "patch_failures_7d",
    "off_baseline",
    "reasons",
)


def _pps(customer: Any, pins: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    from apps.patching import policy_status

    facts = policy_status.device_facts(customer.id, pins["generation_ids"])
    return facts, policy_status.summarize(facts, policy_status.definitions(customer.id, pins["generation_ids"]))


def _policy_status_rows(customer: Any, filters: dict[str, Any], pins: dict[str, Any]) -> list[list[Any]]:
    from apps.patching.policies import Drift

    facts, summary = _pps(customer, pins)
    by_key = {s["key"]: s for s in summary}
    order = {s["key"]: i for i, s in enumerate(summary)}
    out = []
    for f in sorted(facts, key=lambda f: (order[f["key"]], f["hostname"].lower())):
        if filters.get("policy") and f["key"] != filters["policy"]:
            continue
        s = by_key[f["key"]]
        out.append(
            [
                f["hostname"],
                f["site_name"],
                f["group_name"],
                s["name"],
                s["verdict_label"],
                "; ".join(s["reasons"]),
                f["update_data"],
                "" if f["missing_critical"] is None else f["missing_critical"],
                "" if f["missing_important"] is None else f["missing_important"],
                f["last_install"],
                "yes" if f["no_install_30d"] else "",
                f["last_seen_online"] or "",
                "yes" if f["offline_7d"] else "",
                f["failures_7d"],
                f["failures_30d"],
                Drift.LABELS.get(f["drift"], f["drift"]),
            ]
        )
    return out


def _policy_status_sections(
    customer: Any, filters: dict[str, Any], pins: dict[str, Any], main: list[list[Any]]
) -> list[Any]:
    from apps.reporting.renderers import Section

    _, summary = _pps(customer, pins)
    rows = [
        [
            s["name"],
            s["verdict_label"],
            s["devices"],
            s["missing_critical"],
            s["missing_important"],
            s["up_to_date"],
            s["not_collected"],
            s["last_install"] or "",
            s["no_install_30d"],
            s["offline_7d"],
            s["failures_7d"],
            s["off_baseline"],
            "; ".join(s["reasons"]),
        ]
        for s in summary
        if not filters.get("policy") or s["key"] == filters["policy"]
    ]
    return [Section("Policies", PPS_SUMMARY_COLUMNS, rows, place="before")]


# ---------------------------------------------------------------------------------------------- R09/R13/R14 (VSA4)


class HealthFilters(serializers.Serializer):
    group_id = serializers.RegexField(r"^[0-9]{1,18}$", required=False)


def _health_rows(customer: Any, filters: dict[str, Any], pins: dict[str, Any]) -> list[dict[str, Any]]:
    from apps.inventory.health import device_rows

    rows = device_rows(customer.id, generation_ids=pins["generation_ids"])
    if filters.get("group_id"):
        rows = [r for r in rows if r["group_external_id"] == filters["group_id"]]
    return rows


def _agent_health_rows(customer: Any, filters: dict[str, Any], pins: dict[str, Any]) -> Iterator[list[Any]]:
    for r in _health_rows(customer, filters, pins):
        yield [
            r["hostname"],
            r["site_name"] or r["site_external_id"],
            r["group_name"] or r["group_external_id"],
            r["last_seen_online"] or "unknown",
            "" if r["days_since_seen"] is None else r["days_since_seen"],
            r["connectivity"],
            r["agent_installed"],
            r["client_version"],
            r["agent_version"],
            r["patch_policy"],
            r["snapshot_at"],
        ]


def _capacity_rows(customer: Any, filters: dict[str, Any], pins: dict[str, Any]) -> Iterator[list[Any]]:
    for r in _health_rows(customer, filters, pins):
        h = r["hardware"]
        yield [
            r["hostname"],
            r["group_name"] or r["group_external_id"],
            r["disk"],
            "" if r["worst_disk_free_pct"] is None else r["worst_disk_free_pct"],
            h["cpu"],
            h["cores"],
            h["logical_processors"],
            h["memory_total_raw"],
            r["snapshot_at"],
        ]


def _security_rows(customer: Any, filters: dict[str, Any], pins: dict[str, Any]) -> Iterator[list[Any]]:
    def tri(v: Any) -> str:
        return "unknown" if v is None else str(v).lower()

    for r in _health_rows(customer, filters, pins):
        a = r["reported_aggregates"]
        yield [
            r["hostname"],
            r["group_name"] or r["group_external_id"],
            r["antivirus"],
            r["firewall"],
            tri(a["AntivirusEnabled"]),
            tri(a["AntivirusUpToDate"]),
            tri(a["FirewallEnabled"]),
            tri(a["UacEnabled"]),
            r["snapshot_at"],
        ]


def _change_rows(customer: Any, filters: dict[str, Any], pins: dict[str, Any]) -> Iterator[list[Any]]:
    """R16: pinned generation vs the complete snapshot immediately before it (same instance)."""
    from apps.inventory import changes

    for gen_id in pins["generation_ids"]:
        try:
            frm, to = changes.resolve_pair(customer.id, None, gen_id)
        except changes.NotComparable:
            continue
        d = changes.diff(customer.id, frm, to)
        start = frm.published_at.isoformat() if frm.published_at else "?"
        end = to.published_at.isoformat() if to.published_at else "?"
        window = f"{start} .. {end}"
        for dev in d["devices"]:
            for c in dev["changes"]:
                if filters.get("kind") and c["kind"] != filters["kind"]:
                    continue
                detail = (
                    f"{c.get('from', '')} -> {c.get('to', '')}"
                    if "from" in c
                    else "; ".join(
                        p
                        for p in (
                            f"added: {', '.join(c.get('added', []))}" if c.get("added") else "",
                            f"removed: {', '.join(c.get('removed', []))}" if c.get("removed") else "",
                        )
                        if p
                    )
                )
                yield [
                    dev["external_id"],
                    dev["hostname"],
                    dev["group_external_id"],
                    c["kind"],
                    detail,
                    window,
                    str(frm.pk),
                    str(to.pk),
                ]


class NotificationFilters(serializers.Serializer):
    priority = serializers.CharField(required=False, allow_blank=True, max_length=32)


def _notification_rows(customer: Any, filters: dict[str, Any], pins: dict[str, Any]) -> Iterator[list[Any]]:
    from apps.inventory.models import DeviceNotification

    qs = DeviceNotification.objects.filter(customer=customer, generation_id__in=pins["generation_ids"]).select_related(
        "asset", "fetch__observation", "generation"
    )
    if filters.get("priority"):
        qs = qs.filter(priority=filters["priority"].lower())
    for n in qs.order_by("-occurred_at", "id").iterator(chunk_size=2000):
        yield [
            n.asset.external_id,
            n.fetch.observation.hostname,
            n.priority,
            n.occurred_at.isoformat() if n.occurred_at else (n.occurred_raw or "unknown"),
            n.message,
            n.redactions,
            n.generation.published_at.isoformat(),
        ]


class PatchFailureFilters(DeviceFilterFields):  # type: ignore[valid-type,misc]
    kind = serializers.ChoiceField(choices=["os", "third_party"], required=False)
    device_scope = serializers.UUIDField(required=False)
    q = serializers.CharField(required=False, allow_blank=True, max_length=100)
    days = serializers.IntegerField(required=False, min_value=1, max_value=366)
    policy = serializers.CharField(required=False, allow_blank=True, max_length=255)


def _patch_failure_rows(customer: Any, filters: dict[str, Any], pins: dict[str, Any]) -> Iterator[list[Any]]:
    """PFL-01: patch-failure notifications (OS / third-party) of the pinned snapshot."""
    from apps.inventory.models import DeviceNotification
    from apps.patching import failures

    qs = DeviceNotification.objects.filter(customer=customer, generation_id__in=pins["generation_ids"]).filter(
        failures.failure_q(filters.get("kind", ""))
    )
    if filters.get("q"):
        qs = qs.filter(message__icontains=filters["q"])
    if filters.get("days"):
        from datetime import timedelta

        from django.utils import timezone

        qs = qs.filter(occurred_at__gte=timezone.now() - timedelta(days=filters["days"]))
    if filters.get("policy"):
        qs = qs.filter(asset_id__in=failures.assets_with_policy(customer.id, filters["policy"]))
    if filters.get("device_scope"):
        qs = qs.filter(asset_id__in=failures.assets_in_scope(customer.id, filters["device_scope"]))
    qs = narrow_devices(customer, qs, filters)
    qs = qs.select_related("asset", "fetch__observation", "generation").order_by("-occurred_at", "id")
    rows = list(qs.iterator(chunk_size=2000))
    policies = failures.policy_by_asset(customer.id, list({n.asset_id for n in rows}))
    for n in rows:
        kind = failures.classify(n.message) or "third_party"
        yield [
            n.asset.external_id,
            n.fetch.observation.hostname,
            failures.KIND_LABEL[kind],
            n.priority,
            n.occurred_at.isoformat() if n.occurred_at else (n.occurred_raw or "unknown"),
            policies.get(str(n.asset_id), ""),
            n.message,
            n.generation.published_at.isoformat(),
        ]


class ChangeFilters(serializers.Serializer):
    kind = serializers.ChoiceField(
        choices=[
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
        ],
        required=False,
    )


# ---------------------------------------------------------------------------------------------- R17 lifecycle


class LifecycleFilters(serializers.Serializer):
    kind = serializers.ChoiceField(choices=["os", "software"], required=False)
    status = serializers.ChoiceField(choices=["end_of_support", "ending_soon", "supported", "unknown"], required=False)


def _pin_lifecycle(customer: Any, pinned: dict[str, Any] | None) -> dict[str, Any]:
    """Snapshot + software evaluation + the evaluation date + the exact approved lifecycle entries used."""
    from django.utils import timezone

    from apps.software import lifecycle

    pins = _pin_software(customer, pinned)
    if pinned is not None and "lifecycle_on" in pinned:
        on, entry_ids = pinned["lifecycle_on"], [str(i) for i in pinned.get("lifecycle_entries", [])]
    else:
        on = timezone.localdate().isoformat()
        os_entries, by_product = lifecycle.approved_entries()
        entry_ids = sorted({str(e.id) for e in os_entries} | {str(e.id) for es in by_product.values() for e in es})
    pins["extra_pins"] = {"lifecycle_on": on, "lifecycle_entries": entry_ids}
    pins["provenance"]["Lifecycle"] = (
        f"evaluated on {on}; {len(entry_ids)} approved lifecycle entr{'y' if len(entry_ids) == 1 else 'ies'}; "
        f"algorithm {lifecycle.ALGORITHM_VERSION}"
    )
    return pins


def _lifecycle_rows(customer: Any, filters: dict[str, Any], pins: dict[str, Any]) -> Iterator[list[Any]]:
    import datetime as dt

    from apps.software import lifecycle

    on = dt.date.fromisoformat(pins["extra_pins"]["lifecycle_on"])
    entry_ids = pins["extra_pins"]["lifecycle_entries"]
    kinds = [filters["kind"]] if filters.get("kind") else ["os", "software"]
    for kind in kinds:
        if kind == "os":
            rows = lifecycle.os_rows(customer.id, on, generation_ids=pins["generation_ids"], entry_ids=entry_ids)
        else:
            rows = lifecycle.software_rows(
                customer.id,
                on,
                generation_ids=pins["generation_ids"],
                evaluation_ids=pins["evaluation_ids"],
                entry_ids=entry_ids,
            )
        for r in rows:
            if filters.get("status") and r["status"] != filters["status"]:
                continue
            e = r["entry"] or {}
            yield [
                kind,
                r["hostname"],
                r.get("os_name") or r.get("name") or "",
                r.get("os_version") or r.get("installed_version") or "",
                r["status"],
                r["reason"],
                e.get("label", ""),
                e.get("end_of_support") or "",
                e.get("extended_until") or "",
                e.get("source_url", ""),
                e.get("source_checked_at") or "",
                on.isoformat(),
            ]


class CustomReportFilters(serializers.Serializer):
    """Custom builder specification; fully re-validated by ``custom.clean_spec`` (allowlisted sources/fields/ops)."""

    source = serializers.CharField(max_length=32)
    columns = serializers.ListField(child=serializers.CharField(max_length=64), required=False, max_length=40)
    conditions = serializers.ListField(child=serializers.DictField(), required=False, max_length=20)
    match = serializers.CharField(max_length=3, required=False)
    sort = serializers.CharField(max_length=64, required=False, allow_blank=True)
    descending = serializers.BooleanField(required=False)
    title = serializers.CharField(max_length=120, required=False, allow_blank=True)
    # RPB-02 (validated in custom.clean_spec): FLT-02 device filters, time range, grouping and chart.
    device_filters = serializers.JSONField(required=False, allow_null=True)
    days = serializers.JSONField(required=False, allow_null=True)
    group_by = serializers.CharField(max_length=64, required=False, allow_blank=True)
    chart = serializers.CharField(max_length=8, required=False, allow_blank=True)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        from . import custom

        return custom.clean_spec(attrs)

    def validate_for_customer(self, customer: Any, data: dict[str, Any]) -> None:
        if data.get("device_filters"):
            from apps.inventory.population import asset_ids

            try:
                asset_ids(customer, data["device_filters"])
            except serializers.ValidationError as exc:
                raise serializers.ValidationError({"device_filters": exc.detail}) from exc


def _custom_rows(customer: Any, filters: dict[str, Any], pins: dict[str, Any]) -> Iterator[list[Any]]:
    from . import custom

    columns, rows = custom.execute(customer, filters, pins)
    if filters.get("group_by"):
        groups, _ = custom.grouped(filters, rows)
        for g in groups:
            yield [g["value"], g["count"]]
        return
    for r in rows:
        yield [custom.cell(r.get(c)) for c in columns]


def _custom_columns(filters: dict[str, Any]) -> tuple[str, ...]:
    from . import custom

    return custom.labels(filters)


def _custom_title(filters: dict[str, Any]) -> str:
    from . import custom

    source = custom.SOURCES[filters["source"]]
    title = filters.get("title") or f"Custom report: {source.label}"
    if filters.get("group_by"):
        title += f" — grouped by {source.fields[filters['group_by']].label}"
    return title


def _custom_limitations(filters: dict[str, Any]) -> str:
    from . import custom

    note = custom.SOURCES[filters["source"]].note
    return " ".join(x for x in (SNAPSHOT_NOTE_SHORT, note) if x)


class ServerOwnerFilters(serializers.Serializer):
    """SRV-01. ``owner_group``: an owner group UUID of this customer, or "none" for servers without an owner."""

    owner_group = serializers.CharField(required=False, allow_blank=True, max_length=40)
    attention_only = serializers.BooleanField(required=False, default=False)

    def validate_for_customer(self, customer: Any, data: dict[str, Any]) -> None:
        import uuid

        from apps.servers.models import ServerOwnerGroup

        value = data.get("owner_group") or ""
        if value in ("", "none"):
            return
        try:
            gid = uuid.UUID(value)
        except ValueError as exc:
            raise serializers.ValidationError({"owner_group": "Owner group not found for this customer."}) from exc
        if not ServerOwnerGroup.objects.filter(customer=customer, pk=gid).exists():
            raise serializers.ValidationError({"owner_group": "Owner group not found for this customer."})


SERVER_OWNER_COLUMNS = (
    "owner_group",
    "owner_name",
    "owner_email",
    "hostname",
    "operating_system",
    "os_version",
    "site",
    "vsa_group",
    "server_source",
    "last_seen_online_utc",
    "os_updates_status",
    "os_updates_available",
    "critical_available",
    "important_available",
    "patch_policy",
    "outdated_programs",
    "os_lifecycle",
    "os_end_of_support",
    "needs_attention",
    "action_needed",
)


def _server_owner_rows(customer: Any, filters: dict[str, Any], pins: dict[str, Any]) -> Iterator[list[Any]]:
    from apps.servers import status as server_status

    owner = filters.get("owner_group") or ""
    data = server_status.rows(customer.id, generation_ids=pins["generation_ids"])
    if owner == "none":
        data = [r for r in data if not r["owner_group_id"]]
    elif owner:
        data = [r for r in data if r["owner_group_id"] == owner]
    if filters.get("attention_only"):
        data = [r for r in data if r["needs_attention"]]
    data.sort(
        key=lambda r: (r["owner_group"] == "", r["owner_group"].casefold(), not r["needs_attention"], r["hostname"])
    )
    for r in data:
        policy = r["patch_policy"] or {"explicit_none": "No policy (explicit)", "not_reported": "No policy"}.get(
            r["patch_policy_state"], "unknown"
        )
        yield [
            r["owner_group"] or "No owner assigned",
            r["owner_name"],
            r["owner_email"],
            r["hostname"],
            r["os_name"],
            r["os_version"],
            r["site"],
            r["vsa_group"],
            r["server_source"],
            r["last_seen_online"] or "unknown",
            r["os_updates_status"],
            "" if r["updates_available"] is None else r["updates_available"],
            r["critical_available"],
            r["important_available"],
            policy,
            r["outdated_programs"],
            r["os_lifecycle"],
            r["os_end_of_support"] or "",
            "yes" if r["needs_attention"] else "no",
            "; ".join(r["reasons"]) or "Nothing found from collected data",
        ]


def _server_owner_title(filters: dict[str, Any]) -> str:
    from apps.servers.models import ServerOwnerGroup

    owner = filters.get("owner_group") or ""
    if owner == "none":
        return "Server patching - servers without an owner"
    if owner:
        group = ServerOwnerGroup.objects.filter(pk=owner).values_list("name", flat=True).first()
        if group:
            return f"Server patching - {group}"
    return "Server patching by owner"


class ScorecardFilters(serializers.Serializer):
    """The scorecard has no filters: it always covers the whole customer."""


def _scorecard_rows(customer: Any, filters: dict[str, Any], pins: dict[str, Any]) -> Iterator[list[Any]]:
    from . import scorecard

    yield from scorecard.rows(customer)


SNAPSHOT_NOTE_SHORT = "Inventory snapshot, not live monitoring. Missing source data is shown empty, never as zero."

SNAPSHOT_NOTE = (
    "Inventory snapshot at the generation publish time, not live monitoring telemetry. 'unknown', 'not_reported' "
    "and 'not_collected' are neither healthy nor unhealthy. Thresholds are those approved at generation time "
    "(or documented defaults)."
)

# ---------------------------------------------------------------------------------------------- registry

SNAPSHOT_CAPS = frozenset({Cap.CUSTOMER_EXPORT, Cap.CUSTOMER_READ})

REPORT_TYPES: dict[str, ReportType] = {
    "customer_scorecard": ReportType(
        key="customer_scorecard",
        title="Customer scorecard (monthly)",
        description="One page per customer: health, patching, software, lifecycle, compliance and network measures, "
        "with the value about 30 days earlier where history exists.",
        formats=ALL_FORMATS,
        required_capabilities=SNAPSHOT_CAPS,
        filter_serializer=ScorecardFilters,
        columns=("section", "measure", "value", "previous_value", "previous_as_of", "change", "notes"),
        rows=_scorecard_rows,
        pin=_pin_generations,
        evaluated_live=lambda f: True,
        limitations="Snapshot observations, not live monitoring. Comparisons use retained published snapshots "
        "(latest on or before 30 days ago) and are only shown for measures with history. Compliance, third-party "
        "and network measures are evaluated when the report is generated and kept with the run, so a regeneration "
        "reproduces them. Unknown is never counted as compliant.",
    ),
    "server_owner_patching": ReportType(
        key="server_owner_patching",
        title="Server patching by owner",
        description="Servers grouped by their owner group, with available OS updates, patch policy, outdated "
        "programs and operating-system support, and the action each owner should take. One owner or all.",
        formats=ALL_FORMATS,
        required_capabilities=SNAPSHOT_CAPS,
        filter_serializer=ServerOwnerFilters,
        columns=SERVER_OWNER_COLUMNS,
        rows=_server_owner_rows,
        pin=_pin_os_updates,
        title_for=_server_owner_title,
        evaluated_live=lambda f: True,
        limitations="Servers and owner groups are recorded in this portal, not in VSA X. A server is a device marked "
        "as one, or whose reported OS name contains 'Server' (unless marked otherwise). Available updates come from "
        "the VSA X snapshot; 'not_collected' means unknown, not up to date. A patch policy is configuration, not "
        "proof of installation. Outdated programs use the reviewed software catalog; OS support uses the reviewed "
        "lifecycle catalog. Evaluated when generated and kept with the run.",
    ),
    "custom": ReportType(
        key="custom",
        title="Custom report",
        description="Your own selection of data source, columns, filters and sort order.",
        formats=ALL_FORMATS,
        required_capabilities=SNAPSHOT_CAPS,
        filter_serializer=CustomReportFilters,
        columns=(),
        rows=_custom_rows,
        pin=_pin_generations,
        extra={"builder": True},
        columns_for=_custom_columns,
        title_for=_custom_title,
        limitations_for=_custom_limitations,
        evaluated_live=lambda f: f.get("source") in ("compliance", "third_party", "subnets", "script_values"),
    ),
    "group_network": ReportType(
        key="group_network",
        title="Group network observations (R10)",
        formats=ALL_FORMATS,
        required_capabilities=SNAPSHOT_CAPS,
        filter_serializer=NetworkFilters,
        columns=(
            "device_id",
            "hostname",
            "source_instance_id",
            "source",
            "site",
            "group",
            "network_state",
            "adapter",
            "mac",
            "ip",
            "address_kind",
            "reported_mask",
            "derived_cidr",
            "cidr_state",
            "gateways",
            "dns_servers",
            "public_ip",
            "dataset_as_of_utc",
            "generation_id",
        ),
        rows=_network_rows,
        pin=_pin_generations,
        description="Reported interfaces and addresses with source and collection state. One row per address.",
        limitations="Endpoint inventory observations, not physical topology or authoritative subnet discovery. "
        "Uncollected and empty network sections retain a device row; missing addresses are not zero.",
    ),
    "customer_audit_log": ReportType(
        key="customer_audit_log",
        title="Customer audit log",
        description="Portal audit events for this customer.",
        formats=ALL_FORMATS,
        required_capabilities=frozenset({Cap.CUSTOMER_EXPORT, Cap.CUSTOMER_AUDIT_READ}),
        filter_serializer=AuditLogFilters,
        columns=("created_at_utc", "action", "outcome", "actor", "target_type", "target_id", "request_id"),
        rows=_audit_rows,
    ),
    "asset_inventory": ReportType(
        key="asset_inventory",
        title="Asset inventory (RPT-01)",
        description="Devices in the published inventory snapshot.",
        formats=ALL_FORMATS,
        required_capabilities=SNAPSHOT_CAPS,
        filter_serializer=AssetFilters,
        columns=(
            "device_id",
            "hostname",
            "type",
            "group",
            "site_id",
            "os",
            "os_version",
            "agent_version",
            "last_seen_online_utc",
            "serial_number",
            "software_inventory",
            "source_as_of_utc",
            "generation_id",
        ),
        rows=_asset_rows,
        pin=_pin_generations,
        limitations="Approved source mappings only; quarantined records are excluded (see sync health).",
    ),
    "software_compliance": ReportType(
        key="software_compliance",
        title="Software version compliance (RPT-03)",
        description="Each installation with its reference version and classification.",
        formats=ALL_FORMATS,
        required_capabilities=SNAPSHOT_CAPS,
        filter_serializer=SoftwareFilters,
        columns=(
            "device_id",
            "hostname",
            "installed_name",
            "publisher",
            "installed_version",
            "catalog_product",
            "channel",
            "reference_version",
            "classification",
            "reason_code",
            "catalog_revision_id",
            "catalog_evidence_url",
        ),
        rows=_software_rows,
        pin=_pin_software,
        limitations=SOFTWARE_LIMITATIONS,
    ),
    "os_update_coverage": ReportType(
        key="os_update_coverage",
        title="OS update collection coverage",
        description="One device per row with explicit collection evidence, not update records.",
        formats=ALL_FORMATS,
        required_capabilities=SNAPSHOT_CAPS,
        filter_serializer=CoverageFilters,
        ui_filters=("available_status", "search"),
        columns=(
            "device_id",
            "hostname",
            "device_type",
            "os",
            "available_status",
            "available_count",
            "installed_status",
            "installed_count",
            "installed_collected_at_utc",
            "source_instance_id",
            "generation_id",
            "source_as_of_utc",
        ),
        rows=_coverage_rows,
        pin=_pin_os_updates,
        limitations=(
            "Collection evidence only. Unknown/failed/unsupported sections are not zero updates. "
            "No vendor scan timestamp is established."
        ),
    ),
    "os_updates": ReportType(
        key="os_updates",
        title="Operating system updates (RPT-04)",
        description="Available and installed OS updates as reported by VSA X.",
        formats=ALL_FORMATS,
        required_capabilities=SNAPSHOT_CAPS,
        filter_serializer=OsUpdateFilters,
        ui_filters=("search", "state", "severity", "kb", "asset"),
        columns=(
            "device_id",
            "hostname",
            "state",
            "kb",
            "title",
            "severity",
            "category",
            "cvss",
            "release_date",
            "installed_at_as_reported_tz_unspecified",
            "section_status",
            "installed_collected_at_utc",
            "source_as_of_utc",
        ),
        rows=_os_update_rows,
        pin=_pin_os_updates,
        limitations=(
            "OS updates reported by VSA X only; not third-party application patches. Devices whose source returned no "
            "AvailableUpdates section, or non-Windows devices, are listed in the status counts above and are NOT "
            "counted as having zero missing updates. The API documents no scan timestamp; InstalledAt has no timezone."
        ),
    ),
    "installed_programs": ReportType(
        key="installed_programs",
        title="Installed programs",
        description="Every program reported on the customer's devices, per version, with the number of devices "
        "that have each version and the program.",
        formats=ALL_FORMATS,
        required_capabilities=SNAPSHOT_CAPS,
        filter_serializer=InstalledProgramFilters,
        ui_filters=("search", "include_microsoft"),
        columns=("program", "publisher", "version", "devices_with_version", "devices_with_program"),
        rows=_installed_program_rows,
        pin=_pin_generations,
        limitations="Microsoft and Windows components (publisher containing Microsoft, or a name starting with "
        "Microsoft or Windows) are left out unless Include Microsoft and Windows components is chosen. "
        "As reported by VSA X InstalledSoftware: names, publishers and versions are shown exactly as "
        "the source sent them (no catalog, no judgement of whether a version is current). Devices whose software "
        "list was not collected are not counted.",
    ),
    "installed_programs_summary": ReportType(
        key="installed_programs_summary",
        title="Installed programs (one row per program)",
        description="Every program reported on the customer's devices, one row per program, with all its versions and "
        "their device counts in one cell: an inventory of installed programs.",
        formats=ALL_FORMATS,
        required_capabilities=SNAPSHOT_CAPS,
        filter_serializer=InstalledProgramFilters,
        ui_filters=("search", "include_microsoft"),
        columns=("program", "publisher", "devices", "versions"),
        rows=_installed_program_summary_rows,
        pin=_pin_generations,
        limitations="Microsoft and Windows components (publisher containing Microsoft, or a name starting with "
        "Microsoft or Windows) are left out unless Include Microsoft and Windows components is chosen. "
        "As reported by VSA X InstalledSoftware: names, publishers and versions are shown exactly as "
        "the source sent them (no catalog, no judgement of whether a version is current). Devices whose software "
        "list was not collected are not counted.",
    ),
    "software_distribution": ReportType(
        key="software_distribution",
        title="Software version distribution (RPT-05)",
        description="Installations and unique devices per catalogued product version.",
        formats=ALL_FORMATS,
        required_capabilities=SNAPSHOT_CAPS,
        filter_serializer=DistributionFilters,
        columns=("product", "channel", "installed_version", "classification", "installations", "unique_devices"),
        rows=_distribution_rows,
        pin=_pin_software,
        limitations=SOFTWARE_LIMITATIONS,
    ),
    "stale_devices": ReportType(
        key="stale_devices",
        title="Offline / stale devices (RPT-06)",
        description="Devices not seen online within the threshold.",
        formats=ALL_FORMATS,
        required_capabilities=SNAPSHOT_CAPS,
        filter_serializer=StaleFilters,
        columns=(
            "device_id",
            "hostname",
            "group",
            "site_id",
            "last_seen_online_utc",
            "age_days",
            "state",
            "source_as_of_utc",
        ),
        rows=_stale_rows,
        pin=_pin_generations,
        limitations="Age is computed at generation time from LastSeenOnline; devices without a value are listed "
        "as never_seen_or_unreported, not as online.",
    ),
    "patch_policy_coverage": ReportType(
        key="patch_policy_coverage",
        title="Patch policy coverage and drift (R08)",
        description="Per-device Patch Management assignment, explicit No Policy, unknown, and drift vs approved "
        "expectations.",
        formats=ALL_FORMATS,
        required_capabilities=SNAPSHOT_CAPS,
        filter_serializer=PolicyFilters,
        columns=(
            "device_id",
            "hostname",
            "site_id",
            "group_id",
            "patch_state",
            "policy_id",
            "policy_name",
            "collection_status",
            "policy_collected_at_utc",
            "expected_scope",
            "expected_policy",
            "drift",
            "source_as_of_utc",
        ),
        rows=_policy_rows,
        pin=_pin_generations,
        limitations="Assignment is configuration, not deployment: an assigned policy is not evidence that patches "
        "were installed. 'unknown' = not collected; 'not_reported' = no Patch Management entry in the response. "
        "Drift uses the expectations approved at report generation time.",
    ),
    "device_notifications": ReportType(
        key="device_notifications",
        title="Device notifications (R15)",
        description="VSA X device notifications inside the retention window, redacted for credentials and "
        "personal data.",
        formats=ALL_FORMATS,
        required_capabilities=SNAPSHOT_CAPS,
        filter_serializer=NotificationFilters,
        columns=(
            "device_id",
            "hostname",
            "priority",
            "occurred_utc",
            "message_redacted",
            "redactions",
            "source_as_of_utc",
        ),
        rows=_notification_rows,
        pin=_pin_generations,
        limitations="Only devices within the per-sync notification budget are collected; a device with no rows may "
        "not have been collected. Messages are redacted (credentials, e-mail addresses, DOMAIN\\user) before storage.",
    ),
    "patch_status": ReportType(
        key="patch_status",
        title="Patch status by device",
        description="Full patch report for a device scope (customer, site, group or any device filters): OS updates "
        "installed and pending, OS and third-party patch failures, outdated third-party software and the patch "
        "policy per device, with totals by status, site and group. Excel adds the pending, installed and failure "
        "lists.",
        formats=ALL_FORMATS,
        required_capabilities=SNAPSHOT_CAPS,
        filter_serializer=AssetFilters,
        columns=patch_report.COLUMNS,
        rows=patch_report.rows,
        sections=patch_report.sections,
        main_name="Devices",
        extra={"pdf_columns": patch_report.PDF_COLUMNS, "section_names": patch_report.SECTION_NAMES},
        pin=_pin_software,
        ui_filters=(
            "device_scope",
            "site",
            "group_id",
            "instance",
            "role",
            "os",
            "patch_policy",
            "patch_failure",
            "missing_updates",
        ),
        limitations="Status per device: Failed = a patch failure alert; Pending = OS updates the device's patch policy "
        "approves are waiting (Critical and Important when the policy is unknown); Up to date = update data collected "
        "and no approved update pending (optional updates and outdated third-party programs are listed, not counted); "
        "Not reported = OS update data not collected (never counted as up to date). "
        "Failures are VSA X notifications matched on their text and only "
        "cover devices whose notifications were collected. Installed dates are the vendor value without a timezone.",
    ),
    "patch_policy_status": ReportType(
        key="patch_policy_status",
        title="Patch policy status",
        description="Per VSA X patch policy: a derived verdict (At risk, Attention, Healthy, Not enough data) with its "
        "reasons, then every device with its missing Critical/Important OS updates, last installed update, last seen, "
        "patch failures and baseline state.",
        formats=ALL_FORMATS,
        required_capabilities=SNAPSHOT_CAPS,
        filter_serializer=PolicyStatusFilters,
        columns=PPS_COLUMNS,
        rows=_policy_status_rows,
        sections=_policy_status_sections,
        main_name="Devices",
        pin=_pin_generations,
        limitations="Derived status: VSA X does not expose a patch policy's deployment runs. At risk = a device "
        "missing a Critical OS update, failures on 20% or more of the policy's devices in 7 days, or the policy "
        "configuration not collected. Attention = any failure in 7 days, missing Important updates, no OS update "
        "installed in 30 days, offline over 7 days, configuration changed or devices off the approved baseline. "
        "Installed dates are the vendor value without a timezone.",
    ),
    "patch_failures": ReportType(
        key="patch_failures",
        title="Patch failures (OS and third-party)",
        description="VSA X notifications that report a failed OS or third-party patch, with the device's assigned "
        "patch policy.",
        formats=ALL_FORMATS,
        required_capabilities=SNAPSHOT_CAPS,
        filter_serializer=PatchFailureFilters,
        ui_filters=("kind", "device_scope", "q", "days", "policy"),
        columns=(
            "device_id",
            "hostname",
            "patch_type",
            "priority",
            "occurred_utc",
            "patch_policy",
            "message_redacted",
            "source_as_of_utc",
        ),
        rows=_patch_failure_rows,
        pin=_pin_generations,
        limitations="Detected from the notification text (a patch or update and a failure); OS when a Windows "
        "update is named, otherwise third-party. Only devices whose notifications were collected are covered, and "
        "only notifications inside the retention window are kept.",
    ),
    "inventory_changes": ReportType(
        key="inventory_changes",
        title="Inventory changes (R16)",
        description="Devices added/removed and hostname, group, site, OS, agent, IP and software differences "
        "between the pinned snapshot and the complete snapshot before it.",
        formats=ALL_FORMATS,
        required_capabilities=SNAPSHOT_CAPS,
        filter_serializer=ChangeFilters,
        columns=(
            "device_id",
            "hostname",
            "group_id",
            "change",
            "detail",
            "observed_between_utc",
            "from_generation",
            "to_generation",
        ),
        rows=_change_rows,
        pin=_pin_generations,
        limitations="Differences observed between two complete snapshots; the time is the snapshot window, not when "
        "the change happened, and no person is attributed. IP/software sections are compared only when collected in "
        "both snapshots.",
    ),
    "agent_health": ReportType(
        key="agent_health",
        title="Agent health (R09)",
        description="Last seen, offline/stale cohort, agent installed, client version vs approved minimum.",
        formats=ALL_FORMATS,
        required_capabilities=SNAPSHOT_CAPS,
        filter_serializer=HealthFilters,
        columns=(
            "hostname",
            "site",
            "group",
            "last_seen_online_utc",
            "days_since_seen",
            "connectivity",
            "agent_installed",
            "client_version",
            "agent_version_state",
            "patch_policy",
            "source_as_of_utc",
        ),
        rows=_agent_health_rows,
        pin=_pin_generations,
        limitations=SNAPSHOT_NOTE + " agent_version_state is 'not_evaluated' until a minimum version is approved.",
    ),
    "disk_hardware": ReportType(
        key="disk_hardware",
        title="Disk and hardware capacity (R13)",
        description="Worst system-disk free %, disk state vs thresholds, CPU and memory as reported.",
        formats=ALL_FORMATS,
        required_capabilities=SNAPSHOT_CAPS,
        filter_serializer=HealthFilters,
        columns=(
            "hostname",
            "group",
            "disk_state",
            "worst_disk_free_pct",
            "cpu",
            "cores",
            "logical_processors",
            "memory_total_raw",
            "source_as_of_utc",
        ),
        rows=_capacity_rows,
        pin=_pin_generations,
        limitations=SNAPSHOT_NOTE + " MemoryTotal and disk TotalValue units are not documented and are shown raw.",
    ),
    "security_observations": ReportType(
        key="security_observations",
        title="Security observations (R14)",
        description="Antivirus and firewall state from the Security section plus the reported aggregate flags.",
        formats=ALL_FORMATS,
        required_capabilities=SNAPSHOT_CAPS,
        filter_serializer=HealthFilters,
        columns=(
            "hostname",
            "group",
            "antivirus_state",
            "firewall_state",
            "reported_AntivirusEnabled",
            "reported_AntivirusUpToDate",
            "reported_FirewallEnabled",
            "reported_UacEnabled",
            "source_as_of_utc",
        ),
        rows=_security_rows,
        pin=_pin_generations,
        limitations=SNAPSHOT_NOTE + " A disabled or unknown state is an observation, not a confirmed incident.",
    ),
    "lifecycle": ReportType(
        key="lifecycle",
        title="OS and software lifecycle (R17)",
        description="Support end dates per device OS and per catalogued software installation, with the cited source.",
        formats=ALL_FORMATS,
        required_capabilities=SNAPSHOT_CAPS,
        filter_serializer=LifecycleFilters,
        columns=(
            "kind",
            "hostname",
            "reported_name",
            "reported_version",
            "lifecycle_status",
            "reason",
            "lifecycle_entry",
            "end_of_support",
            "extended_support_until",
            "source_url",
            "source_checked_at",
            "evaluated_on",
        ),
        rows=_lifecycle_rows,
        pin=_pin_lifecycle,
        limitations=SNAPSHOT_NOTE
        + " Only approved lifecycle entries from official vendor sources classify a row; everything else is unknown."
        + " Lifecycle status is not a patch or vulnerability statement.",
    ),
}


def validate_filters(report_type: ReportType, customer: Any, raw: dict[str, Any]) -> dict[str, Any]:
    """Allowlisted, typed, customer-checked filters → JSON-safe dict. Raises ``ValidationError``."""
    s = report_type.filter_serializer(data=raw or {})
    s.is_valid(raise_exception=True)
    unknown = set(raw or {}) - set(s.fields)
    if unknown:
        raise serializers.ValidationError({"filters": f"Unknown filter keys: {', '.join(sorted(unknown))}"})
    if hasattr(s, "validate_for_customer"):
        s.validate_for_customer(customer, s.validated_data)
    if isinstance(s, DeviceFilterFields):
        # FLT-02: device filters are checked exactly as on the Devices page (custom field approval, own scope).
        from apps.inventory.population import asset_ids

        asset_ids(customer, {k: v for k, v in (raw or {}).items() if k in DEVICE_KEYS})
    return {
        k: (v.isoformat() if hasattr(v, "isoformat") else (str(v) if hasattr(v, "hex") else v))
        for k, v in s.validated_data.items()
    }
