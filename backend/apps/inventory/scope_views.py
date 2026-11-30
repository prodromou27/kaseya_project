"""SCP-01 API: ``/customers/{id}/device-scopes/`` - list, create, edit, delete, preview and patch status per scope."""

from __future__ import annotations

from collections import Counter
from typing import Any

from django.db import IntegrityError, transaction
from django.db.models import QuerySet
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.request import Request
from rest_framework.response import Response

from apps.accounts.roles import Cap
from apps.audit.services import record_event
from apps.customers.views import CustomerScopedMixin

from . import scopes
from .models import DeviceScope
from .queries import current_observations


class DeviceScopeSerializer(serializers.ModelSerializer):
    created_by = serializers.SlugRelatedField(slug_field="email", read_only=True)
    updated_by = serializers.SlugRelatedField(slug_field="email", read_only=True)
    device_count = serializers.SerializerMethodField()

    class Meta:
        model = DeviceScope
        fields = [
            "id",
            "name",
            "description",
            "source",
            "criteria",
            "vsa_criteria",
            "synced_at",
            "created_by",
            "updated_by",
            "updated_at",
            "device_count",
        ]
        read_only_fields = [
            "id",
            "source",
            "vsa_criteria",
            "synced_at",
            "created_by",
            "updated_by",
            "updated_at",
            "device_count",
        ]

    def get_device_count(self, obj: DeviceScope) -> int:
        return scopes.filter_scope(current_observations(obj.customer_id), obj).count()

    def validate_name(self, value: str) -> str:
        if not value.strip():
            raise serializers.ValidationError("Enter a name, e.g. _Ring0.")
        if len(value.strip()) > 120:
            raise serializers.ValidationError("Use at most 120 characters.")
        return value.strip()

    def validate_criteria(self, value: Any) -> dict[str, Any]:
        data = scopes.CriteriaSerializer(data=value if isinstance(value, dict) else {})
        data.is_valid(raise_exception=True)
        data.validate_for_customer(self.context["customer"], data.validated_data)
        return dict(data.validated_data)


class CustomerDeviceScopeViewSet(
    CustomerScopedMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = DeviceScopeSerializer
    pagination_class = None
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_customer(self) -> Any:
        # Everyone who can read the customer uses scopes; engineers and administrators maintain and preview them.
        writes = ("create", "partial_update", "update", "destroy", "preview")
        self.customer_capability = Cap.CUSTOMER_SYNC if self.action in writes else Cap.CUSTOMER_READ
        return super().get_customer()

    def get_queryset(self) -> QuerySet[DeviceScope]:
        if getattr(self, "swagger_fake_view", False):
            return DeviceScope.objects.none()
        return (
            DeviceScope.objects.filter(customer=self.get_customer())
            .select_related("created_by", "updated_by")
            .order_by("-source", "name")  # VSA X scopes first
        )

    def get_serializer_context(self) -> dict[str, Any]:
        return {**super().get_serializer_context(), "customer": self.get_customer()}

    def _audit(self, action: str, scope: DeviceScope, **meta: Any) -> None:
        record_event(
            action=f"device_scope.{action}",
            outcome="success",
            actor=self.request.user,
            customer=scope.customer,
            target_type="device_scope",
            target_id=str(scope.id),
            request=self.request,
            metadata={"name": scope.name, **meta},
        )

    def _save(self, serializer: DeviceScopeSerializer, **extra: Any) -> DeviceScope:
        try:
            with transaction.atomic():
                return serializer.save(**extra)
        except IntegrityError as exc:
            raise ValidationError({"name": "A scope with this name already exists."}) from exc

    def perform_create(self, serializer: DeviceScopeSerializer) -> None:
        scope = self._save(serializer, customer=self.get_customer(), created_by=self.request.user)
        self._audit("created", scope, criteria=scope.criteria)

    def perform_update(self, serializer: DeviceScopeSerializer) -> None:
        self._portal_only(serializer.instance)
        before = serializer.instance.criteria
        scope = self._save(serializer, updated_by=self.request.user)
        self._audit("updated", scope, before=before, after=scope.criteria)

    @staticmethod
    def _portal_only(scope: DeviceScope) -> None:
        if scope.source == DeviceScope.Source.VSA:
            raise PermissionDenied("This scope comes from VSA X and is read-only here; change it in VSA X.")

    def perform_destroy(self, instance: DeviceScope) -> None:
        self._portal_only(instance)
        self._audit("deleted", instance, criteria=instance.criteria)
        instance.delete()

    @extend_schema(request=OpenApiTypes.OBJECT, responses={200: OpenApiTypes.OBJECT})
    @action(detail=False, methods=["post"])
    def preview(self, request: Request, **kwargs: Any) -> Response:
        """Which devices a set of rules selects right now (nothing is saved)."""
        customer = self.get_customer()
        data = scopes.CriteriaSerializer(data=request.data if isinstance(request.data, dict) else {})
        data.is_valid(raise_exception=True)
        data.validate_for_customer(customer, data.validated_data)
        qs = scopes.filter_by_criteria(current_observations(customer.id), data.validated_data)
        return Response(
            {
                "device_count": qs.count(),
                "sample": list(qs.order_by("hostname").values_list("hostname", flat=True)[:12]),
            }
        )

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    @action(detail=True, methods=["get"], url_path="patch-status")
    def patch_status(self, request: Request, pk: str | None = None, **kwargs: Any) -> Response:
        """Patch status of the scope's devices now: Failed / Pending / Up to date / Not reported, with totals."""
        from apps.patching import patch_report
        from apps.reporting.registry import _pin_software

        scope = self.get_object()
        customer = scope.customer
        rows = patch_report.rows(customer, {"device_scope": scope.id}, _pin_software(customer, None))
        col = {name: i for i, name in enumerate(patch_report.COLUMNS)}
        status = Counter(r[col["patch_status"]] for r in rows)
        known = len(rows) - status["Not reported"]
        return Response(
            {
                "scope": scope.name,
                "devices": len(rows),
                "by_status": {s: status[s] for s in patch_report.STATUSES},
                "compliance_pct": round(100 * status["Up to date"] / known) if known else None,
                "updates_pending": sum(r[col["os_updates_pending"]] for r in rows),
                "updates_optional": sum(r[col["os_updates_optional"]] for r in rows),
                "pending_critical": sum(r[col["pending_critical"]] for r in rows),
                "patch_failures": sum(r[col["os_patch_failures"]] + r[col["third_party_failures"]] for r in rows),
                "third_party_outdated": sum(r[col["third_party_outdated"]] for r in rows),
                "attention": [
                    {
                        "hostname": r[col["hostname"]],
                        "status": r[col["patch_status"]],
                        "pending": r[col["os_updates_pending"]],
                        "critical": r[col["pending_critical"]],
                        "failures": r[col["os_patch_failures"]] + r[col["third_party_failures"]],
                        "patch_policy": r[col["patch_policy"]],
                    }
                    for r in sorted(
                        (r for r in rows if r[col["patch_status"]] in ("Failed", "Pending")),
                        key=lambda r: (
                            r[col["patch_status"]] != "Failed",
                            -r[col["pending_critical"]],
                            -r[col["os_updates_pending"]],
                        ),
                    )[:15]
                ],
            }
        )
