"""PAT-03: GET /customers/{id}/patching-overview/ (customer read; accepts the Devices page filters)."""

from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework import serializers, viewsets
from rest_framework.request import Request
from rest_framework.response import Response

from apps.accounts.roles import Cap
from apps.alerts.operations_views import _TrendPoint
from apps.customers.views import CustomerScopedMixin

from . import overview


class _PatchingKpis(serializers.Serializer):
    devices = serializers.IntegerField()
    reporting = serializers.IntegerField()
    up_to_date = serializers.IntegerField()
    pending = serializers.IntegerField()
    failed = serializers.IntegerField()
    not_reporting = serializers.IntegerField()
    compliance_pct = serializers.FloatField(allow_null=True)
    target_pct = serializers.IntegerField()
    reboot_required = serializers.IntegerField(allow_null=True)


class _PatchingRow(serializers.Serializer):
    key = serializers.CharField()
    label = serializers.CharField()
    devices = serializers.IntegerField()
    up_to_date = serializers.IntegerField()
    pending = serializers.IntegerField()
    failed = serializers.IntegerField()
    not_reporting = serializers.IntegerField()
    compliance_pct = serializers.FloatField(allow_null=True)


class _PatchingBreakdown(serializers.Serializer):
    site = _PatchingRow(many=True)
    group = _PatchingRow(many=True)
    policy = _PatchingRow(many=True)
    ring = _PatchingRow(many=True)


class PatchingOverviewSerializer(serializers.Serializer):
    kpis = _PatchingKpis()
    reboot_note = serializers.CharField()
    trend = _TrendPoint(many=True)
    ring_field = serializers.CharField()
    breakdown = _PatchingBreakdown()


class CustomerPatchingOverviewViewSet(CustomerScopedMixin, viewsets.ViewSet):
    customer_capability = Cap.CUSTOMER_READ

    @extend_schema(responses=PatchingOverviewSerializer, summary="Patching overview for this customer")
    def list(self, request: Request, customer_pk: str) -> Response:
        from apps.inventory.population import asset_ids

        customer = self.get_customer()
        return Response(overview.overview(customer, asset_ids=asset_ids(customer, request.query_params)))
