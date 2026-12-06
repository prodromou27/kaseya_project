"""FLT-02: one set of device filters for every device list.

Device health, Windows updates, Software (third-party), Servers and Patch failures each have their own filters (health
state, KB, owner ...). On top of those, they all accept the device filters of the Devices page (site, group, OS,
role, device scope, patch policy, custom fields, software, last seen ...) with the same parameter names and the same
meaning (``filters.AssetFilters`` / ``filters.filter_inventory``). This module turns those parameters into the set of
devices a list is narrowed to.

The list's own ``search`` / ``q``, ``ordering`` and paging stay the list's own: they are never read here.
"""

from __future__ import annotations

import copy
from typing import Any

from django.db.models import QuerySet
from rest_framework import serializers

from .filters import AssetFilters, filter_inventory
from .queries import current_observations

# Parameters that keep the list's own meaning (or are not device conditions) and are never read as device filters.
OWN = frozenset({"search", "ordering", "asset_ids", "page", "page_size"})
DEVICE_KEYS = frozenset(AssetFilters().fields) - OWN


def device_params(params: Any, *, exclude: tuple[str, ...] = ()) -> dict[str, str]:
    """The device-filter parameters present in ``params`` (blank values dropped)."""
    return {k: str(params.get(k)) for k in DEVICE_KEYS if k not in exclude and params.get(k) not in (None, "")}


def asset_ids(customer: Any, params: Any, *, exclude: tuple[str, ...] = ()) -> QuerySet[Any] | None:
    """``asset_id`` values of the customer's current devices matching the device filters in ``params``, as a
    subquery for ``asset_id__in=``; ``None`` when no device filter is set (the list is not narrowed).

    Invalid values raise a 400 ``ValidationError`` naming the parameter, exactly as on the Devices page.
    """
    raw = device_params(params, exclude=exclude)
    if not raw:
        return None
    # The day count is not a condition of its own: it only sets what "offline" means (the offline filter or issue).
    if "offline_days" in raw and "offline" not in raw and raw.get("issue") != "offline":
        raw.pop("offline_days")
        if not raw:
            return None
    serializer = AssetFilters(data=raw)
    serializer.is_valid(raise_exception=True)
    serializer.validate_for_customer(customer, serializer.validated_data)
    return filter_inventory(current_observations(customer.id), serializer.validated_data).values("asset_id")


def narrow(customer: Any, qs: QuerySet[Any], params: Any, *, field: str = "asset_id") -> QuerySet[Any]:
    """``qs`` narrowed to the devices matching the device filters in ``params`` (unchanged when none is set)."""
    ids = asset_ids(customer, params)
    return qs if ids is None else qs.filter(**{f"{field}__in": ids})


def _device_fields() -> dict[str, serializers.Field]:
    declared = AssetFilters._declared_fields  # type: ignore[attr-defined]
    return {k: copy.deepcopy(f) for k, f in declared.items() if k in DEVICE_KEYS}


# Report filters that also accept the device filters (exports of the lists above). Fields a report declares itself
# keep the report's meaning; ``reporting.registry.validate_filters`` checks the device filters exactly as the
# Devices page does (``asset_ids``).
DeviceFilterFields: type[serializers.Serializer] = type(
    "DeviceFilterFields", (serializers.Serializer,), {"__module__": __name__, **_device_fields()}
)


def narrow_rows(customer: Any, params: Any, rows: list[dict[str, Any]], **kw: Any) -> list[dict[str, Any]]:
    """Keep only the rows (dicts with ``asset_id``) of devices matching the device filters in ``params``."""
    ids = asset_ids(customer, params, **kw)
    if ids is None:
        return rows
    wanted = {str(a) for a in ids.values_list("asset_id", flat=True)}
    return [r for r in rows if str(r.get("asset_id")) in wanted]
