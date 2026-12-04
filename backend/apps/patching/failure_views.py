"""PFL-01 API: ``/customers/{id}/patch-failures/`` (list) and ``/patch-failures/summary/`` (charts and tops)."""

from __future__ import annotations

import re
import uuid
from typing import Any

from django.conf import settings
from django.db.models import QuerySet
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.request import Request
from rest_framework.response import Response

from apps.accounts.roles import Cap
from apps.customers.views import CustomerScopedMixin
from apps.inventory.models import DeviceNotification

from . import error_groups, failures
from .cause_seed import normalize_code


class PatchFailureSerializer(serializers.ModelSerializer):
    hostname = serializers.CharField(source="fetch.observation.hostname", read_only=True)
    kind = serializers.SerializerMethodField()
    patch_policy = serializers.SerializerMethodField()

    class Meta:
        model = DeviceNotification
        fields = [
            "id",
            "asset",
            "hostname",
            "kind",
            "priority",
            "occurred_at",
            "occurred_raw",
            "message",
            "patch_policy",
        ]
        read_only_fields = fields

    def get_kind(self, obj: DeviceNotification) -> str:
        return failures.classify(obj.message) or "third_party"

    def get_patch_policy(self, obj: DeviceNotification) -> str:
        return self.context.get("policies", {}).get(str(obj.asset_id), "")


def _params(request: Request) -> dict[str, Any]:
    p = request.query_params
    kind = p.get("kind", "")
    if kind and kind not in failures.KINDS:
        raise ValidationError({"kind": "os or third_party"})
    days = p.get("days", "")
    try:
        days_n = int(days) if days else None
    except ValueError as exc:
        raise ValidationError({"days": "A number of days."}) from exc
    if days_n is not None and not 1 <= days_n <= 366:
        raise ValidationError({"days": "1 to 366."})
    asset = p.get("asset", "")
    if asset:
        try:
            asset = uuid.UUID(asset)
        except ValueError as exc:
            raise ValidationError({"asset": "Not a valid ID."}) from exc
    scope = p.get("device_scope", "")
    if scope:
        try:
            scope = uuid.UUID(scope)
        except ValueError as exc:
            raise ValidationError({"device_scope": "Not a valid ID."}) from exc
    return {
        "kind": kind,
        "q": p.get("q", "").strip()[:100],
        "days": days_n,
        "asset": asset or None,
        "policy": p.get("policy", "")[:255],
        "device_scope": scope or None,
    }


def _group_params(request: Request) -> dict[str, Any]:
    """PAT-02 filters: KB (``KB1234567``) and error code (``0x80070643``, normalized)."""
    p = request.query_params
    kb = p.get("kb", "").strip()
    if kb and not re.fullmatch(r"(?i)kb[0-9]{6,8}", kb):
        raise ValidationError({"kb": "A KB number such as KB5034441."})
    code = p.get("code", "").strip()
    if code:
        normal = normalize_code(code)
        if normal is None:
            raise ValidationError({"code": "An error code such as 0x80070643."})
        code = normal
    fingerprint = p.get("fingerprint", "").strip()
    if fingerprint and not re.fullmatch(r"code:0x[0-9a-f]{8}|msg:[0-9a-f]{16}", fingerprint):
        raise ValidationError({"fingerprint": "A fingerprint from the error groups."})
    return {"kb": kb.upper(), "code": code, "fingerprint": fingerprint}


class CustomerPatchFailureViewSet(CustomerScopedMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    customer_capability = Cap.CUSTOMER_READ
    serializer_class = PatchFailureSerializer

    def get_queryset(self) -> QuerySet[DeviceNotification]:
        if getattr(self, "swagger_fake_view", False):
            return DeviceNotification.objects.none()
        from apps.inventory.population import asset_ids

        customer = self.get_customer()
        qs = failures.failures(customer.id, **_params(self.request))
        if (ids := asset_ids(customer, self.request.query_params)) is not None:  # FLT-02
            qs = qs.filter(asset_id__in=ids)
        extra = _group_params(self.request)
        if extra["kb"]:
            qs = qs.filter(message__icontains=extra["kb"])
        if extra["code"]:
            qs = qs.filter(message__icontains=extra["code"])
        if extra["fingerprint"]:
            qs = qs.filter(id__in=error_groups.failure_ids(customer.id, extra["fingerprint"]))
        return qs.select_related("fetch__observation").order_by("-occurred_at", "id")

    def get_serializer_context(self) -> dict[str, Any]:
        context = super().get_serializer_context()
        page = getattr(self, "_page_assets", None)
        if page is not None:
            context["policies"] = failures.policy_by_asset(self.get_customer().id, page)
        return context

    def paginate_queryset(self, queryset: Any) -> Any:
        page = super().paginate_queryset(queryset)
        self._page_assets = [row.asset_id for row in (page or [])]
        return page

    @extend_schema(
        parameters=[
            OpenApiParameter(n, str)
            for n in ("kind", "q", "days", "asset", "policy", "device_scope", "kb", "code", "fingerprint")
        ],
        responses={200: PatchFailureSerializer(many=True)},
    )
    def list(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return super().list(request, *args, **kwargs)

    @extend_schema(parameters=[OpenApiParameter("days", int)], responses={200: OpenApiTypes.OBJECT})
    @action(detail=False, methods=["get"])
    def summary(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        try:
            days = int(request.query_params.get("days") or settings.NOTIFICATION_WINDOW_DAYS)
        except ValueError as exc:
            raise ValidationError({"days": "A number of days."}) from exc
        scope = request.query_params.get("device_scope") or None
        if scope:
            try:
                scope = uuid.UUID(scope)
            except ValueError as exc:
                raise ValidationError({"device_scope": "Not a valid ID."}) from exc
        return Response(failures.summary(self.get_customer().id, days, device_scope=scope))

    @extend_schema(
        parameters=[OpenApiParameter(n, str) for n in ("kind", "q", "days", "asset", "device_scope", "kb", "code")],
        responses={200: OpenApiTypes.OBJECT},
    )
    @action(detail=False, methods=["get"])
    def groups(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """PAT-02: failures grouped by cause (error code, else normalized message), with the cause library."""
        from apps.inventory.population import asset_ids

        customer = self.get_customer()
        p = _params(request)
        extra = _group_params(request)
        return Response(
            error_groups.groups(
                customer.id,
                days=p["days"] or 14,
                kind=p["kind"],
                q=p["q"],
                kb=extra["kb"],
                code=extra["code"],
                asset=p["asset"],
                device_scope=p["device_scope"],
                asset_ids=asset_ids(customer, request.query_params),
            )
        )
