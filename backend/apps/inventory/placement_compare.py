"""PLC-01: placement evidence per device, side by side (read-only; records and sends nothing).

For each current device: its group, then the evidence about where it belongs, strongest first - subnet (approved
subnets, then subnets observed on other groups' devices, as ``group_suggestions.NOTE``), the custom-field placement
rule (``placement.plan``), and the hostname prefix. A group is suggested only when every definite piece of evidence
points to the same group; conflicting evidence is shown and never auto-picked. Every query is customer-scoped.
"""

from __future__ import annotations

import hashlib
import ipaddress
from collections import Counter, defaultdict
from typing import Any

from .group_suggestions import NOTE, SuggestionContext, name_word_strength, naming_prefix, peer_prefixes
from .models import AssetObservation, ExpectedSubnet, GroupNode, IpAddressObservation, PlacementRule
from .network import CidrStatus, is_review_relevant

KINDS = ("subnet", "custom_field", "name")
MOVING_CACHE_SECONDS = 300


def moving_assets(customer: Any) -> set[str] | None:
    """Asset IDs the custom-field placement plan would move (``None`` without a saved rule).

    The plan reads every current device, so the result is cached per customer for a few minutes and keyed on what it
    depends on: current generations, the rule, the mappings (aliases) and the latest custom-field collection."""
    from django.core.cache import cache
    from django.db.models import Count, Max

    from . import placement
    from .models import DeviceDetailFetch, PlacementAlias
    from .queries import current_generations

    rule = PlacementRule.objects.filter(customer=customer).first()
    if rule is None:
        return None
    gens = sorted(str(g) for g in current_generations(customer.id).values_list("id", flat=True))
    aliases = sorted(
        (str(a), t) for a, t in PlacementAlias.objects.filter(customer=customer).values_list("id", "target_external_id")
    )
    fields = DeviceDetailFetch.objects.filter(customer=customer, kind="custom_fields").aggregate(
        n=Count("id"), last=Max("collected_at")
    )
    parts = (str(customer.id), gens, rule.site_field, rule.group_field, str(rule.updated_at), aliases, fields)
    key = "okp:placement-moving:" + hashlib.sha256(repr(parts).encode()).hexdigest()
    cached = cache.get(key)
    if cached is not None:
        return set(cached)
    rows = placement.plan(customer, suggestions=False)["rows"]
    moving = sorted(r["asset_id"] for r in rows if r["status"] == placement.MOVE)
    cache.set(key, moving, MOVING_CACHE_SECONDS)
    return set(moving)


def _ref(external_id: str, name: str) -> dict[str, str]:
    return {"external_id": external_id, "name": name or external_id}


def _evidence(kind: str, group: dict[str, str] | None, detail: str, **extra: Any) -> dict[str, Any]:
    return {"kind": kind, "group": group, "detail": detail, "ambiguous": False, **extra}


def _addresses(o: AssetObservation, ips: list[Any]) -> set[Any]:
    out = set()
    if o.network_status != "collected":
        return out
    for ip in ips:
        if ip.address and is_review_relevant(ip.kind):
            try:
                out.add(ipaddress.ip_address(ip.address))
            except ValueError:
                continue
    return out


def _subnet(o, current, result, addrs, own_approved, own_observed) -> dict[str, Any]:
    if o.network_status != "collected":
        return _evidence("subnet", None, "Network data was not collected for this device.")
    if not addrs:
        return _evidence("subnet", None, "No usable IP address reported.")
    cands = result["suggestions"]
    approved = [c for c in cands if c["rank"] == 1]
    observed = [c for c in cands if c["rank"] == 2]

    def cidrs(c: dict[str, Any]) -> str:
        return ", ".join(sorted({m["cidr"] for m in c["matches"]}))

    mine = [str(n) for n in own_approved if any(a.version == n.version and a in n for a in addrs)]
    if approved and mine:
        names = ", ".join([current["name"], *(c["name"] for c in approved)])
        return {
            **_evidence("subnet", None, f"Approved subnets of several groups contain its address ({names})."),
            "ambiguous": True,
            "basis": "approved_subnet",
        }
    if len(approved) == 1:
        c = approved[0]
        return _evidence(
            "subnet",
            _ref(c["external_id"], c["name"]),
            f"Address in {cidrs(c)}, approved for {c['name']}.",
            basis="approved_subnet",
        )
    if len(approved) > 1:
        return {
            **_evidence("subnet", None, "Approved subnets of several groups contain its address."),
            "ambiguous": True,
            "basis": "approved_subnet",
        }
    if mine:
        return _evidence(
            "subnet", current, f"Address in {', '.join(mine)}, approved for its current group.", basis="approved_subnet"
        )
    shared = [str(n) for n in own_observed if any(a.version == n.version and a in n for a in addrs)]
    if observed:
        if shared:
            return {
                **_evidence("subnet", None, f"Its subnet ({', '.join(shared)}) is also used in its current group."),
                "ambiguous": True,
                "basis": "observed_subnet",
            }
        if len(observed) == 1:
            c = observed[0]
            return _evidence(
                "subnet",
                _ref(c["external_id"], c["name"]),
                f"Address in {cidrs(c)}, seen on devices of {c['name']} (observed, not approved).",
                basis="observed_subnet",
            )
        return {
            **_evidence("subnet", None, "Its subnet is seen in several groups."),
            "ambiguous": True,
            "basis": "observed_subnet",
        }
    if shared:
        # Seen only on other devices of its own group: that supports where it is, like an approved subnet does.
        return _evidence(
            "subnet",
            current,
            f"Its subnet ({', '.join(shared)}) is used by other devices of its current group (observed, not approved).",
            basis="observed_subnet",
        )
    return _evidence("subnet", None, "No approved or observed subnet of another group contains its address.")


def _name(o, current, result, own_prefixes) -> dict[str, Any]:
    prefix = naming_prefix(o.hostname or "")
    if not prefix:
        return _evidence("name", None, "The name has no usable prefix (generic or too short).")
    by_peers = max((len(p) for p in own_prefixes if prefix.startswith(p)), default=0)
    # Its own group and site names count as they do for other groups.
    by_words = name_word_strength(prefix, [current.get("name", ""), getattr(o, "site_name", "")])
    own = max(by_peers, by_words)
    others = sorted((c for c in result["suggestions"] if c["naming_strength"]), key=lambda c: -c["naming_strength"])
    best = others[0]["naming_strength"] if others else 0
    top = [c for c in others if c["naming_strength"] == best]
    if best > own and len(top) == 1:
        c = top[0]
        return _evidence("name", _ref(c["external_id"], c["name"]), c["naming_evidence"][0])
    if best and (best == own or len(top) > 1):
        return {
            **_evidence("name", None, f"The name prefix '{prefix.upper()}' matches several groups."),
            "ambiguous": True,
        }
    if by_peers and by_peers >= by_words:
        return _evidence("name", current, "The name starts like the other devices of its current group.")
    if own:
        return _evidence("name", current, "The name starts like the name of its current group or site.")
    return _evidence("name", None, "No group's devices share its name prefix.")


def _custom_field(o, current, plan_rows, rule) -> dict[str, Any]:
    from . import placement

    if rule is None:
        return _evidence("custom_field", None, "No placement rule is saved (Group moves -> By custom fields).")
    row = plan_rows.get(str(o.asset_id))
    if row is None:
        return _evidence("custom_field", None, "Not evaluated.")
    status = row["status"]
    if status == placement.MOVE and row["target"]:
        t = row["target"]
        return _evidence(
            "custom_field",
            _ref(t["external_id"], t["name"]),
            f"Custom fields point to {t['name']} ({row['site_value']} / {row['group_value']}).",
        )
    if status == "already_there":
        return _evidence("custom_field", current, "Custom fields point to its current group.")
    return _evidence("custom_field", None, placement.NOTES.get(status, status))


def _decide(current: dict[str, str], evidence: list[dict[str, Any]]) -> tuple[str, dict[str, str] | None, str]:
    definite = [e for e in evidence if e["group"] and not e["ambiguous"]]
    targets = {e["group"]["external_id"]: e["group"] for e in definite}
    label = {"subnet": "subnet", "custom_field": "custom fields", "name": "name"}
    if len(targets) > 1:
        parts = "; ".join(f"{label[e['kind']]} -> {e['group']['name']}" for e in definite)
        return "conflict", None, f"The evidence disagrees ({parts}). Decide manually."
    if not targets:
        return "none", None, "No suggestion: no evidence points to a group."
    (target,) = targets.values()
    kinds = " and ".join(label[e["kind"]] for e in definite)
    if target["external_id"] == current["external_id"]:
        return "in_place", target, f"The {kinds} agree with its current group."
    return "move", target, f"The {kinds} point to {target['name']}."


def compare(customer: Any, observations: list[AssetObservation]) -> list[dict[str, Any]]:
    """Evidence rows for ``observations`` (current observations of ``customer``)."""
    from apps.core.models import PortalSettings
    from apps.patching.overview import _ring_values

    from . import placement
    from .queries import current_generations

    if not observations:
        return []
    gens = list(current_generations(customer.id).values_list("id", flat=True))
    rule = PlacementRule.objects.filter(customer=customer).first()
    plan_rows: dict[str, dict[str, Any]] = {}
    if rule is not None:
        plan = placement.plan(customer, suggestions=False, asset_ids=[o.asset_id for o in observations])
        plan_rows = {r["asset_id"]: r for r in plan["rows"]}
    ips: dict[Any, list[Any]] = defaultdict(list)
    for ip in IpAddressObservation.objects.filter(
        customer_id=customer.id, adapter__observation__in=[o.pk for o in observations]
    ).select_related("adapter"):
        ips[ip.adapter.observation_id].append(ip)
    names = {
        (g.generation_id, g.external_id): g.name
        for g in GroupNode.objects.filter(customer_id=customer.id, generation_id__in=gens)
    }
    groups = {(o.generation_id, o.group_external_id) for o in observations}
    members: dict[tuple[Any, str], list[tuple[Any, str]]] = defaultdict(list)
    for gen, group, asset_id, host in AssetObservation.objects.filter(
        customer_id=customer.id, generation_id__in=gens, group_external_id__in={g for _, g in groups}
    ).values_list("generation_id", "group_external_id", "asset_id", "hostname"):
        members[(gen, group)].append((asset_id, host))
    approved: dict[tuple[Any, str], list[Any]] = defaultdict(list)
    for inst, group, cidr in ExpectedSubnet.objects.filter(
        customer_id=customer.id, scope_type="group", state="approved"
    ).values_list("integration_instance_id", "scope_external_id", "cidr"):
        try:
            # strict, as for other groups' approved subnets (SuggestionContext.add_network)
            approved[(inst, group)].append(ipaddress.ip_network(cidr, strict=True))
        except ValueError:
            continue
    observed: dict[tuple[Any, str], dict[Any, set[Any]]] = defaultdict(lambda: defaultdict(set))
    for gen, group, asset_id, cidr in (
        IpAddressObservation.objects.filter(
            customer_id=customer.id,
            generation_id__in=gens,
            adapter__observation__group_external_id__in={g for _, g in groups},
            # The same networks as SuggestionContext uses for other groups.
            adapter__observation__network_status="collected",
            kind__in=["private", "public", "other"],
            cidr_status=CidrStatus.DERIVED,
        )
        .exclude(network_cidr="")
        .values_list("generation_id", "adapter__observation__group_external_id", "asset_id", "network_cidr")
    ):
        observed[(gen, group)][cidr].add(asset_id)
    ring_field = PortalSettings.load().ring_field_name
    rings = _ring_values(customer.id, ring_field) if ring_field else {}
    contexts: dict[tuple[Any, str, str], SuggestionContext] = {}
    wanted_rings: list[tuple[dict[str, str], Any, dict[str, str]]] = []
    out = []
    for o in observations:
        key = (o.generation_id, o.organization_external_id, o.group_external_id)
        if key not in contexts:
            contexts[key] = SuggestionContext(o)
        result = contexts[key].evaluate(o, ips.get(o.pk, []))
        gkey = (o.generation_id, o.group_external_id)
        current = _ref(o.group_external_id, names.get(gkey, o.group_name)) if o.group_external_id else None
        others = [h for a, h in members[gkey] if a != o.asset_id]
        own_observed = []
        for cidr, assets in observed[gkey].items():
            if assets - {o.asset_id}:
                try:
                    own_observed.append(ipaddress.ip_network(cidr, strict=False))
                except ValueError:
                    continue
        cur = current or _ref("", "No group")
        addrs = _addresses(o, ips.get(o.pk, []))
        inst = o.generation.integration_instance_id
        evidence = [
            _subnet(o, cur, result, addrs, approved[(inst, o.group_external_id)], own_observed),
            _custom_field(o, cur, plan_rows, rule),
            _name(o, cur, result, peer_prefixes(others) if others else {}),
        ]
        status, suggested, reason = _decide(cur, evidence)
        ring = None
        if ring_field:
            ring = {"field": ring_field, "current": rings.get(str(o.asset_id), ""), "suggested": "", "reason": ""}
            if status == "move" and suggested:
                wanted_rings.append((ring, o.generation_id, suggested))
        out.append(
            {
                "asset_id": str(o.asset_id),
                "hostname": o.hostname or o.asset.external_id,
                "current": current,
                "site_name": o.site_name or o.site_external_id,
                "evidence": evidence,
                "status": status,
                "suggested": suggested,
                "reason": reason,
                "ring": ring,
            }
        )
    _suggest_rings(customer.id, wanted_rings, rings)
    return out


def _suggest_rings(customer_id: Any, wanted: list[tuple[dict[str, str], Any, dict[str, str]]], rings: dict) -> None:
    """The ring most (> half) devices of each suggested group use, whatever page those devices are on."""
    if not wanted:
        return
    members: dict[tuple[Any, str], list[str]] = defaultdict(list)
    for gen, group, asset_id in AssetObservation.objects.filter(
        customer_id=customer_id,
        generation_id__in={g for _, g, _ in wanted},
        group_external_id__in={s["external_id"] for _, _, s in wanted},
    ).values_list("generation_id", "group_external_id", "asset_id"):
        members[(gen, group)].append(str(asset_id))
    for ring, gen, suggested in wanted:
        values = Counter(rings.get(a, "") for a in members[(gen, suggested["external_id"])])
        total = sum(values.values())
        if total:
            value, n = values.most_common(1)[0]
            if value and n * 2 > total:
                ring["suggested"] = value
                ring["reason"] = f"{n} of {total} devices in {suggested['name']} are in {value}."


__all__ = ["KINDS", "NOTE", "compare"]
