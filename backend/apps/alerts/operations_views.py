"""OPS-02: GET /customers/{id}/operations-summary/ (customer read)."""

from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework import serializers, viewsets
from rest_framework.request import Request
from rest_framework.response import Response

from apps.accounts.roles import Cap
from apps.customers.views import CustomerScopedMixin

from . import operations


class _Kpis(serializers.Serializer):
    devices = serializers.IntegerField()
    online = serializers.IntegerField()
    offline = serializers.IntegerField()
    patch_compliance_pct = serializers.FloatField(allow_null=True)
    patch_target_pct = serializers.IntegerField()
    failed_patch_devices = serializers.IntegerField()
    new_devices_30d = serializers.IntegerField()


class _OsStatus(serializers.Serializer):
    compliant = serializers.IntegerField()
    missing_critical = serializers.IntegerField()
    missing_other = serializers.IntegerField()
    not_reporting = serializers.IntegerField()


class _ThirdPartyStatus(serializers.Serializer):
    current = serializers.IntegerField()
    outdated = serializers.IntegerField()
    unknown = serializers.IntegerField()


class _UpdateStatus(serializers.Serializer):
    os = _OsStatus()
    third_party = _ThirdPartyStatus()


class _TrendPoint(serializers.Serializer):
    day = serializers.CharField()
    pct = serializers.FloatField(allow_null=True)


class _TopError(serializers.Serializer):
    kind = serializers.ChoiceField(choices=["os", "third_party"])
    message = serializers.CharField()
    count = serializers.IntegerField()


class _Site(serializers.Serializer):
    instance_id = serializers.CharField(help_text="The source (integration) the site belongs to.")
    site_external_id = serializers.CharField()
    site_name = serializers.CharField()
    devices = serializers.IntegerField()
    low_disk = serializers.IntegerField()
    not_seen = serializers.IntegerField()
    no_group = serializers.IntegerField()
    issues = serializers.IntegerField()


class OperationsSummarySerializer(serializers.Serializer):
    kpis = _Kpis()
    update_status = _UpdateStatus()
    compliance_trend = _TrendPoint(many=True)
    top_errors = _TopError(many=True)
    sites = _Site(many=True)


class CustomerOperationsSummaryViewSet(CustomerScopedMixin, viewsets.ViewSet):
    customer_capability = Cap.CUSTOMER_READ

    @extend_schema(responses=OperationsSummarySerializer, summary="Operations dashboard figures for this customer")
    def list(self, request: Request, customer_pk: str) -> Response:
        return Response(operations.summary(self.get_customer()))
