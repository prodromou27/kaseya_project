"""SCP-02: import VSA X device scopes (read-only) and their members for one customer, on every sync.

Documented routes (https://api.vsax.net/, verified 2026-11-30): ``GET /api/v3/scopes`` lists the scopes and
``GET /api/v3/devices?scopeId={id}`` "Returns devices only from the specified Scope" - here also filtered to the
customer's organisation, so VSA X decides membership and nothing of another customer is read. The tenant is shared:
a scope is imported for a customer only when it contains at least one of the customer's devices, and its rules are
shown without other customers' organisation/site/group IDs.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from django.db import transaction
from django.utils import timezone

logger = logging.getLogger(__name__)

SCOPE_CAP = 100
CONTEXT_TYPES = ("Organization", "Site", "Group")


def _text(value: Any, limit: int = 255) -> str:
    return str(value or "").strip()[:limit]


def _visible_criteria(raw: list[dict[str, Any]], org_id: str, sites: dict[str, str], groups: dict[str, str]) -> list:
    """Rules for display: other customers' organisation/site/group IDs and custom-field values are dropped."""
    out = []
    for c in raw[:50]:
        kind = _text(c.get("type"), 64)
        ident = _text(c.get("identifier"))
        label = ident
        if kind == "Organization":
            ident = label = ident if ident == org_id else ""
            label = "this customer" if ident else ""
        elif kind == "Site":
            label = sites.get(ident, "")
            ident = ident if label else ""
        elif kind == "Group":
            label = groups.get(ident, "")
            ident = ident if label else ""
        elif "custom" in kind.casefold():
            ident = label = ""
        out.append({"type": kind, "identifier": ident, "label": label})
    return out


def sync_vsa_scopes(run: Any, adapter: Any, budget: int) -> int:
    """Refresh this customer's VSA X scopes; the oldest-refreshed first, at most ``budget`` member lookups.
    Returns the number of API calls. Never raises for vendor errors (scopes are optional context)."""
    from apps.automation.models import AutomationScope
    from apps.integrations.http import ConnectorError

    from .models import Asset, AssetObservation, DeviceScope, DeviceScopeMember

    customer, instance = run.customer, run.integration_instance
    org_id = _text(run.mapping.external_org_id, 20)
    try:
        listed = adapter.list_scopes()[:SCOPE_CAP]
    except ConnectorError:
        return 1
    calls = 1
    current = {_text(r.get("Id"), 20): r for r in listed if isinstance(r, dict) and _text(r.get("Id"), 20).isdigit()}
    existing = {
        s.external_id: s
        for s in DeviceScope.objects.filter(customer=customer, integration_instance=instance, source="vsa")
    }
    for sid, scope in existing.items():
        if sid not in current:
            scope.delete()  # removed in VSA X
    oldest = datetime.min.replace(tzinfo=UTC)
    order = sorted(current, key=lambda sid: (existing[sid].synced_at or oldest) if sid in existing else oldest)
    assets = dict(
        Asset.objects.filter(customer=customer, integration_instance=instance).values_list("external_id", "id")
    )
    rules = {a.external_id: a.criteria for a in AutomationScope.objects.filter(integration_instance=instance)}
    obs = AssetObservation.objects.filter(customer=customer, generation=run.generation)
    sites = {s: n or s for s, n in obs.values_list("site_external_id", "site_name").distinct() if s}
    groups = {g: n or g for g, n in obs.values_list("group_external_id", "group_name").distinct() if g}
    now = timezone.now()
    for sid in order[: max(0, budget)]:
        try:
            ids = adapter.list_scope_devices(sid, org_id)
        except (ConnectorError, ValueError):
            calls += 1
            continue
        calls += 1
        members = {assets[i] for i in ids if i in assets}
        scope = existing.get(sid)
        if not members:
            if scope is not None:
                scope.delete()  # no longer holds any of this customer's devices
            continue
        row = current[sid]
        with transaction.atomic():
            scope, _ = DeviceScope.objects.update_or_create(
                customer=customer,
                integration_instance=instance,
                source="vsa",
                external_id=sid,
                defaults={
                    "name": _text(row.get("Name")) or f"Scope {sid}",
                    "description": _text(row.get("Description"), 500),
                    "criteria": {},
                    "vsa_criteria": _visible_criteria(rules.get(sid) or [], org_id, sites, groups),
                    "synced_at": now,
                },
            )
            DeviceScopeMember.objects.filter(scope=scope).exclude(asset_id__in=members).delete()
            have = set(DeviceScopeMember.objects.filter(scope=scope).values_list("asset_id", flat=True))
            DeviceScopeMember.objects.bulk_create(
                [DeviceScopeMember(scope=scope, customer=customer, asset_id=a) for a in members - have]
            )
    logger.info("vsa_scopes_synced", extra={"sync_run_id": str(run.id), "scopes": len(current), "api_calls": calls})
    return calls
