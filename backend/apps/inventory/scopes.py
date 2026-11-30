"""SCP-01: device scopes - named, self-updating device sets that mirror VSA X device scopes (e.g. ``_Ring0``).

VSA X documents a device scope as a set of "groups, tags, and device types" that "will continue to curate itself"
(help: Devices > Scopes). Its editor has these sections, which the portal mirrors one to one:

* **Tags** - the device has the tags; *Match all* = every tag, otherwise any of them;
* **System type** - Windows, Windows workstation, Windows server, Linux, Mac;
* **Name / description contains** - at least one of the strings (device name or description);
* **Custom field rules** - *Match all* = every rule, otherwise any rule (same rules as the device filters);
* **Context** - the device is in one of the chosen sites or agent groups.

VSA X does not say how the sections combine; the portal requires every section that is filled in (AND), and an empty
section does not restrict. Scopes defined in VSA X are imported with their exact members instead (SCP-02,
``scope_sync``); rules here are for sets that do not exist in VSA X.
"""

from __future__ import annotations

from typing import Any

from django.db.models import Q, QuerySet
from rest_framework import serializers

SYSTEM_TYPES = ("windows", "windows_workstation", "windows_server", "linux", "mac")
CF_STATES = ("missing", "set", "equals", "not_equals", "missing_or_equals", "not_read")
MAX_ITEMS = 50


class _Rule(serializers.Serializer):
    field = serializers.CharField(max_length=255)
    state = serializers.ChoiceField(choices=CF_STATES, default="equals")
    value = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if attrs["state"] in ("equals", "not_equals", "missing_or_equals") and not attrs["value"].strip():
            raise serializers.ValidationError({"value": "Enter the value to compare with."})
        return attrs


def _strings(max_length: int = 255) -> serializers.ListField:
    return serializers.ListField(
        child=serializers.CharField(max_length=max_length), required=False, default=list, max_length=MAX_ITEMS
    )


class CriteriaSerializer(serializers.Serializer):
    tags = _strings()
    tags_match_all = serializers.BooleanField(required=False, default=False)
    system_types = serializers.ListField(
        child=serializers.ChoiceField(choices=SYSTEM_TYPES), required=False, default=list, max_length=len(SYSTEM_TYPES)
    )
    description_contains = _strings(100)
    custom_fields = serializers.ListField(child=_Rule(), required=False, default=list, max_length=10)
    custom_fields_match_all = serializers.BooleanField(required=False, default=True)
    sites = _strings(64)
    groups = _strings(64)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        for key in ("tags", "description_contains", "sites", "groups"):
            attrs[key] = sorted({v.strip() for v in attrs.get(key, []) if v.strip()}, key=str.casefold)
        if not any(
            attrs.get(k) for k in ("tags", "system_types", "description_contains", "custom_fields", "sites", "groups")
        ):
            raise serializers.ValidationError("Add at least one condition (tags, type, name, custom field or context).")
        return attrs

    def validate_for_customer(self, customer: Any, attrs: dict[str, Any]) -> None:
        from .models import CustomFieldAllowlist

        for rule in attrs.get("custom_fields", []):
            approved = CustomFieldAllowlist.objects.filter(
                customer=customer, name_key=rule["field"].strip().casefold(), state=CustomFieldAllowlist.State.APPROVED
            ).exists()
            if not approved:
                raise serializers.ValidationError(
                    {
                        "custom_fields": f"Values of '{rule['field']}' are not collected for this customer. "
                        "Approve it first."
                    }
                )


def _any(conditions: list[Any]) -> Any:
    out = conditions[0]
    for c in conditions[1:]:
        out = out | c
    return out


def _all(conditions: list[Any]) -> Any:
    out = conditions[0]
    for c in conditions[1:]:
        out = out & c
    return out


def filter_by_criteria(qs: QuerySet, criteria: dict[str, Any]) -> QuerySet:
    """Restrict an AssetObservation queryset to the devices the scope rules select."""
    from .filters import _server_q, custom_field_q

    if tags := criteria.get("tags"):
        conds = [Q(tags__contains=[t]) for t in tags]
        qs = qs.filter(_all(conds) if criteria.get("tags_match_all") else _any(conds))
    if types := criteria.get("system_types"):
        windows = Q(device_type__iexact="windows")
        by_type = {
            "windows": windows,
            "windows_workstation": windows & ~_server_q(),
            "windows_server": windows & _server_q(),
            "linux": Q(device_type__iexact="linux"),
            "mac": Q(device_type__iexact="mac"),
        }
        qs = qs.filter(_any([by_type[t] for t in types if t in by_type]))
    if words := criteria.get("description_contains"):
        qs = qs.filter(_any([Q(hostname__icontains=w) | Q(description__icontains=w) for w in words]))
    if rules := criteria.get("custom_fields"):
        conds = [custom_field_q(r["field"], r.get("state", "equals"), r.get("value", "")) for r in rules]
        qs = qs.filter(_all(conds) if criteria.get("custom_fields_match_all", True) else _any(conds))
    context = []
    if sites := criteria.get("sites"):
        context.append(Q(site_external_id__in=sites))
    if groups := criteria.get("groups"):
        context.append(Q(group_external_id__in=groups))
    if context:
        qs = qs.filter(_any(context))
    return qs


def filter_scope(qs: QuerySet, scope: Any) -> QuerySet:
    """Devices of a scope: VSA X scopes by the members VSA X reported, portal scopes by their rules."""
    from .models import DeviceScopeMember

    if scope.source == "vsa":
        return qs.filter(asset_id__in=DeviceScopeMember.objects.filter(scope=scope).values("asset_id"))
    return filter_by_criteria(qs, scope.criteria)


def apply(qs: QuerySet, scope_id: Any) -> QuerySet:
    """Restrict to a saved scope (an unknown scope selects nothing)."""
    from .models import DeviceScope

    scope = DeviceScope.objects.filter(pk=scope_id).only("criteria", "source").first()
    if scope is None:
        return qs.none()
    return filter_scope(qs, scope)
