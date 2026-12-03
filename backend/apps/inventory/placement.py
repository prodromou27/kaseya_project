"""GMP-01: propose group moves from device custom fields (product owner, 2026-12-03).

A customer saves which approved device custom field names the VSA X **site** (e.g. *Ministry*) and which names the
**agent group** (e.g. *Department*). For every current device the portal reads those two values from the latest sync
and works out the group the device belongs in:

1. the site value is matched to a site of the device's VSA X source: first a saved mapping (``PlacementAlias``), then
   the site whose name is the same text (upper/lower case, accents, punctuation and extra spaces ignored);
2. the group value is matched the same way, but only among the active groups of that site;
3. a device without a group value (no *Department*) gets the site only: an administrator picks one of the site's
   groups in the row. A value that matches nothing, or several names, also offers the site's groups to pick from.

Nothing is recorded or sent here. Moves go through the normal one-device step (``moves.move_now`` / ``moves.propose``),
so every check, approval rule and audit event still applies per device. Never a fuzzy guess: names must match, or an
administrator maps the value once.
"""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from typing import Any

from django.conf import settings
from rest_framework.exceptions import ValidationError

from apps.accounts import scope
from apps.accounts.roles import Cap

from . import move_execution
from .models import (
    CustomFieldAllowlist,
    DeviceCustomField,
    DeviceDetailFetch,
    GroupMoveRequest,
    GroupNode,
    PlacementAlias,
    PlacementRule,
    SiteNode,
)
from .queries import current_generations, current_observations, stale_cutoff

MOVE = "move"
PICK = ("pick_group", "group_not_found", "group_ambiguous")  # a group is chosen in the row, from the site's groups
NOTES = {
    MOVE: "Will be moved",
    "already_there": "Already in this group",
    "in_site": "In the right site; no group value, so it stays in its group",
    "pick_group": "No group value: choose one of the site's groups",
    "group_not_found": "No group of this site has this name: choose one (and remember it)",
    "group_ambiguous": "Several groups of this site have this name: choose one",
    "no_site_value": "The site field is empty - nothing proposed",
    "site_not_found": "No site has this name - map it under Mappings",
    "site_ambiguous": "Several sites have this name - map it under Mappings",
    "not_read": "Custom fields were not read in the last sync - nothing proposed",
    "stale": "Inventory is out of date - synchronize first",
    "no_group": "VSA X reports no group for this device",
    "other_organization": "The proposed group is in another VSA organisation - skipped",
}


def key(text: str) -> str:
    """Comparison form of a name: accents removed (Greek capitals drop them), case folded, punctuation as spaces."""
    t = unicodedata.normalize("NFKD", text or "")
    t = "".join(c for c in t if not unicodedata.combining(c)).casefold()
    return " ".join(re.sub(r"[\W_]+", " ", t).split())


def approved_fields(customer: Any) -> list[str]:
    return list(
        CustomFieldAllowlist.objects.filter(customer=customer, state=CustomFieldAllowlist.State.APPROVED)
        .order_by("name")
        .values_list("name", flat=True)
    )


def rule_payload(customer: Any) -> dict[str, Any]:
    rule = PlacementRule.objects.filter(customer=customer).select_related("updated_by").first()
    return {
        "site_field": rule.site_field if rule else "",
        "group_field": rule.group_field if rule else "",
        "updated_at": rule.updated_at.isoformat() if rule else None,
        "updated_by": (rule.updated_by.email if rule else ""),
        "approved_fields": approved_fields(customer),
    }


def save_rule(customer: Any, user: Any, site_field: str, group_field: str) -> PlacementRule:
    names = {key(n): n for n in approved_fields(customer)}
    site, group = (site_field or "").strip(), (group_field or "").strip()
    if key(site) not in names:
        raise ValidationError({"site_field": "Choose an approved custom field name (Customer -> Custom fields)."})
    if group and key(group) not in names:
        raise ValidationError({"group_field": "Choose an approved custom field name, or leave it empty."})
    if group and key(group) == key(site):
        raise ValidationError({"group_field": "The group field must differ from the site field."})
    rule, _ = PlacementRule.objects.update_or_create(
        customer=customer,
        defaults={
            "site_field": names[key(site)],
            "group_field": names[key(group)] if group else "",
            "updated_by": user,
        },
    )
    return rule


def _values(observation_ids: list[Any], fields: list[str]) -> tuple[dict[Any, dict[str, str]], set[Any]]:
    """Per observation: {field key: value} for the rule's fields, and the observations whose custom fields were read."""
    wanted = {key(f) for f in fields if f}
    values: dict[Any, dict[str, str]] = defaultdict(dict)
    rows = DeviceCustomField.objects.filter(fetch__observation_id__in=observation_ids).values_list(
        "fetch__observation_id", "name", "value"
    )
    for obs_id, name, value in rows.iterator(chunk_size=5000):
        if key(name) in wanted and (value or "").strip():
            values[obs_id][key(name)] = value.strip()
    read = set(
        DeviceDetailFetch.objects.filter(
            observation_id__in=observation_ids,
            kind=DeviceDetailFetch.Kind.CUSTOM_FIELDS,
            status__in=(DeviceDetailFetch.Status.COLLECTED, DeviceDetailFetch.Status.CARRIED_FORWARD),
        ).values_list("observation_id", flat=True)
    )
    return values, read


def plan(customer: Any, user: Any = None) -> dict[str, Any]:
    """Every current device with the group its custom fields point to and what would happen (see ``NOTES``)."""
    rule = PlacementRule.objects.filter(customer=customer).first()
    if rule is None:
        raise ValidationError({"rule": "Choose which custom fields hold the site and the group first (Setup)."})
    gens = current_generations(customer.id)
    sites: dict[tuple[str, str], list[SiteNode]] = defaultdict(list)  # (instance, name key) -> sites
    site_by_id: dict[tuple[str, str], SiteNode] = {}
    for s in SiteNode.objects.filter(customer=customer, generation__in=gens).select_related("generation"):
        inst = str(s.generation.integration_instance_id)
        sites[(inst, key(s.name or s.external_id))].append(s)
        site_by_id[(inst, s.external_id)] = s
    groups_of_site: dict[tuple[str, str], list[GroupNode]] = defaultdict(list)  # (instance, site id) -> groups
    group_by_ext: dict[tuple[str, str], GroupNode] = {}
    for g in (
        GroupNode.objects.filter(customer=customer, generation__in=gens, is_active=True)
        .select_related("generation")
        .order_by("name", "external_id")
    ):
        inst = str(g.generation.integration_instance_id)
        groups_of_site[(inst, g.site_external_id)].append(g)
        group_by_ext[(inst, g.external_id)] = g
    aliases = {
        (str(a.integration_instance_id), a.kind, a.site_external_id, a.value_key): a.target_external_id
        for a in PlacementAlias.objects.filter(customer=customer)
    }
    observations = list(
        current_observations(customer.id).select_related("generation", "asset").order_by("hostname", "asset_id")
    )
    values, read = _values([o.pk for o in observations], [rule.site_field, rule.group_field])
    pending = set(
        GroupMoveRequest.objects.filter(customer=customer, state="pending").values_list("asset_id", flat=True)
    )
    cutoff = stale_cutoff()
    site_key, group_key = key(rule.site_field), key(rule.group_field)
    rows: list[dict[str, Any]] = []
    unmatched_sites: dict[tuple[str, str], dict[str, Any]] = {}
    unmatched_groups: dict[tuple[str, str, str], dict[str, Any]] = {}
    for o in observations:
        inst = str(o.asset.integration_instance_id)
        site_value = values[o.pk].get(site_key, "")
        group_value = values[o.pk].get(group_key, "") if group_key else ""
        row: dict[str, Any] = {
            "asset_id": str(o.asset_id),
            "device": o.asset.external_id,
            "hostname": o.hostname or o.asset.external_id,
            "instance": inst,
            "site_value": site_value,
            "group_value": group_value,
            "current_site": o.site_name or o.site_external_id,
            "current_group": o.group_name or o.group_external_id,
            "site": None,
            "target": None,
            "choices": [],
            "has_pending_suggestion": o.asset_id in pending,
        }
        status = ""
        if o.pk not in read:
            status = "not_read"
        elif not site_value:
            status = "no_site_value"
        else:
            alias = aliases.get((inst, "site", "", key(site_value)))
            found = (
                [site_by_id[(inst, alias)]]
                if alias and (inst, alias) in site_by_id
                else sites.get((inst, key(site_value)), [])
            )
            if len(found) != 1:
                status = "site_not_found" if not found else "site_ambiguous"
                u = unmatched_sites.setdefault(
                    (inst, key(site_value)), {"value": site_value, "instance": inst, "devices": 0, "status": status}
                )
                u["devices"] += 1
            else:
                site = found[0]
                row["site"] = {"id": site.external_id, "name": site.name or site.external_id}
                in_site = groups_of_site.get((inst, site.external_id), [])
                choices = [{"id": str(g.id), "name": g.name or g.external_id} for g in in_site]
                if not group_value:
                    status = "in_site" if o.site_external_id == site.external_id else "pick_group"
                else:
                    g_alias = aliases.get((inst, "group", site.external_id, key(group_value)))
                    if g_alias and (inst, g_alias) in group_by_ext:
                        matches = [group_by_ext[(inst, g_alias)]]
                    else:
                        matches = [g for g in in_site if key(g.name or g.external_id) == key(group_value)]
                    if len(matches) == 1:
                        g = matches[0]
                        row["target"] = {"id": str(g.id), "name": g.name or g.external_id, "external_id": g.external_id}
                        if o.group_external_id == g.external_id:
                            status = "already_there"
                        elif str(o.organization_external_id) != str(g.organization_external_id):
                            status = "other_organization"
                        else:
                            status = MOVE
                    else:
                        status = "group_not_found" if not matches else "group_ambiguous"
                        if matches:
                            choices = [{"id": str(g.id), "name": g.name or g.external_id} for g in matches]
                        u = unmatched_groups.setdefault(
                            (inst, site.external_id, key(group_value)),
                            {
                                "value": group_value,
                                "instance": inst,
                                "site_id": site.external_id,
                                "site_name": site.name or site.external_id,
                                "devices": 0,
                                "status": status,
                            },
                        )
                        u["devices"] += 1
                if status in PICK:
                    row["choices"] = choices
        if status in (MOVE, *PICK):
            if o.generation.published_at < cutoff:
                status = "stale"
            elif not o.group_external_id:
                status = "no_group"
        row["status"] = status
        row["note"] = NOTES[status]
        rows.append(row)
    counts: dict[str, int] = defaultdict(int)
    for r in rows:
        counts[r["status"]] += 1
    instance = observations[0].asset.integration_instance if observations else None
    available, why = move_execution.availability(instance) if instance else (False, "No devices in the inventory.")
    return {
        "rule": {"site_field": rule.site_field, "group_field": rule.group_field},
        "sites": sorted(
            ({"id": s.external_id, "name": s.name or s.external_id, "instance": i} for (i, _), s in site_by_id.items()),
            key=lambda s: s["name"].casefold(),
        ),
        "rows": rows,
        "counts": dict(counts),
        "to_move": counts.get(MOVE, 0),
        "unmatched_sites": sorted(unmatched_sites.values(), key=lambda u: -u["devices"]),
        "unmatched_groups": sorted(unmatched_groups.values(), key=lambda u: -u["devices"]),
        "execution_available": available,
        "execution_unavailable_reason": why,
        "move_now_allowed": bool(
            available
            and user is not None
            and not settings.CATALOG_REQUIRE_SEPARATE_REVIEWER
            and scope.has_customer_capability(user, customer.id, Cap.CUSTOMER_APPROVE_MOVE)
        ),
    }


def chosen_moves(customer: Any, wanted: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The requested ``[{asset, target_group}]`` checked against a fresh plan: the target must be the proposed group
    or one of the row's choices. Rows that are no longer movable are dropped."""
    by_asset = {r["asset_id"]: r for r in plan(customer)["rows"]}
    out = []
    for item in wanted:
        row = by_asset.get(str(item.get("asset", "")))
        target = str(item.get("target_group", ""))
        if row is None or row["status"] not in (MOVE, *PICK):
            continue
        allowed = (
            {row["target"]["id"]} if row["status"] == MOVE and row["target"] else {c["id"] for c in row["choices"]}
        )
        if target in allowed:
            out.append({**row, "target_group": target})
    return out


def alias_target(customer: Any, instance_id: Any, kind: str, target_id: str, site_id: str = "") -> tuple[str, str]:
    """Validate a mapping's destination: a site, or an active group of ``site_id``, of the customer's current inventory.
    Returns (external id, name)."""
    gens = current_generations(customer.id)
    if kind == PlacementAlias.Kind.SITE:
        site = SiteNode.objects.filter(
            customer=customer,
            generation__in=gens,
            generation__integration_instance_id=instance_id,
            external_id=target_id,
        ).first()
        if site is None:
            raise ValidationError({"target": "Choose a site of this customer's current inventory."})
        return site.external_id, site.name or site.external_id
    group = GroupNode.objects.filter(
        customer=customer,
        generation__in=gens,
        generation__integration_instance_id=instance_id,
        is_active=True,
        pk=target_id,
        site_external_id=site_id,
    ).first()
    if group is None:
        raise ValidationError({"target": "Choose an active group of that site."})
    return group.external_id, group.name or group.external_id
