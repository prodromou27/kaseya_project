"""PST-02: GET /customers/{id}/patch-installs/ and /customers/{id}/patch-pending-trend/ (customer read; Devices page
filters; ``days`` 7, 30 or 90). Installs also take ``search``, ``page`` and ``type=csv``."""

from __future__ import annotations

import csv
import io
from typing import Any

from django.http import HttpResponse
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, viewsets
from rest_framework.exceptions import ValidationError
from rest_framework.request import Request
from rest_framework.response import Response

from apps.accounts.roles import Cap
from apps.audit.services import record_event
from apps.core.csv_safety import neutralize_cell
from apps.customers.views import CustomerScopedMixin

from . import patch_history

PAGE_SIZE = 50


def _days(params: Any) -> int:
    raw = params.get("days") or "30"
    if raw not in {str(p) for p in patch_history.PERIODS}:
        raise ValidationError({"days": ", ".join(str(p) for p in patch_history.PERIODS)})
    return int(raw)


class _PatchInstallDay(serializers.Serializer):
    day = serializers.CharField()
    installs = serializers.IntegerField()
    devices = serializers.IntegerField()


class _PatchInstallRow(serializers.Serializer):
    asset_id = serializers.CharField()
    hostname = serializers.CharField()
    installed_at = serializers.CharField(help_text="VSA X InstalledAt as reported (documented without timezone).")
    kb_article = serializers.CharField()
    title = serializers.CharField()
    severity = serializers.CharField()
    category = serializers.CharField()
    installed_by_agent = serializers.BooleanField(allow_null=True)


class PatchInstallsSerializer(serializers.Serializer):
    days = serializers.IntegerField()
    first_day = serializers.CharField()
    per_day = _PatchInstallDay(many=True)
    devices = serializers.IntegerField()
    count = serializers.IntegerField()
    results = _PatchInstallRow(many=True)


class _PendingTrendGroup(serializers.Serializer):
    group = serializers.CharField()
    devices = serializers.IntegerField()


class _PendingTrendValue(serializers.Serializer):
    group = serializers.CharField()
    reporting = serializers.IntegerField()
    pending = serializers.IntegerField()


class _PendingTrendPoint(serializers.Serializer):
    day = serializers.CharField()
    groups = _PendingTrendValue(many=True)


class PendingTrendSerializer(serializers.Serializer):
    days = serializers.IntegerField()
    by = serializers.CharField()
    groups = _PendingTrendGroup(many=True)
    points = _PendingTrendPoint(many=True)


CSV_COLUMNS = [
    ("Installed (as reported)", "installed_at"),
    ("Device", "hostname"),
    ("KB", "kb_article"),
    ("Title", "title"),
    ("Severity", "severity"),
    ("Category", "category"),
]

PERIOD = OpenApiParameter("days", int, enum=list(patch_history.PERIODS))


class CustomerPatchInstallsViewSet(CustomerScopedMixin, viewsets.ViewSet):
    customer_capability = Cap.CUSTOMER_READ

    @extend_schema(
        parameters=[
            PERIOD,
            OpenApiParameter("search", str, description="Device name, KB or title."),
            OpenApiParameter("page", int),
            OpenApiParameter("type", str, enum=["csv"]),
        ],
        responses={200: PatchInstallsSerializer, (200, "text/csv"): OpenApiTypes.BINARY},
        summary="OS updates installed in the period (VSA X InstalledAt)",
    )
    def list(self, request: Request, customer_pk: str) -> Any:
        from apps.inventory.population import asset_ids

        customer = self.get_customer()
        params = request.query_params
        data = patch_history.installs(
            customer, asset_ids=asset_ids(customer, params), days=_days(params), search=params.get("search", "")
        )
        rows = data.pop("rows")
        if params.get("type") == "csv":
            return self._csv(request, customer, rows, data["days"])
        try:
            page = max(1, int(params.get("page") or 1))
        except ValueError as exc:
            raise ValidationError({"page": "A positive number."}) from exc
        start = (page - 1) * PAGE_SIZE
        return Response({**data, "count": len(rows), "results": rows[start : start + PAGE_SIZE]})

    def _csv(self, request: Request, customer: Any, rows: list[dict[str, Any]], days: int) -> HttpResponse:
        buf = io.StringIO()
        out = csv.writer(buf)
        out.writerow([*(name for name, _ in CSV_COLUMNS), "Installed by agent"])
        for r in rows:
            agent = {True: "Yes", False: "No"}.get(r["installed_by_agent"], "")
            out.writerow([*(neutralize_cell(r[key]) for _, key in CSV_COLUMNS), agent])
        record_event(
            action="patch_installs.exported",
            outcome="success",
            actor=request.user,
            customer=customer,
            target_type="customer",
            target_id=str(customer.id),
            request=request,
            metadata={"rows": len(rows), "days": days},
        )
        resp = HttpResponse(buf.getvalue(), content_type="text/csv; charset=utf-8")
        stamp = timezone.now().strftime("%Y%m%d-%H%M")
        resp["Content-Disposition"] = f'attachment; filename="patch-installs-{stamp}.csv"'
        resp["X-Content-Type-Options"] = "nosniff"
        return resp


class CustomerPendingTrendViewSet(CustomerScopedMixin, viewsets.ViewSet):
    customer_capability = Cap.CUSTOMER_READ

    @extend_schema(
        parameters=[PERIOD, OpenApiParameter("by", str, enum=list(patch_history.GROUP_BY))],
        responses={200: PendingTrendSerializer},
        summary="Devices with pending OS updates per day, by current patch policy or ring",
    )
    def list(self, request: Request, customer_pk: str) -> Response:
        from apps.inventory.population import asset_ids

        customer = self.get_customer()
        params = request.query_params
        by = params.get("by") or "policy"
        if by not in patch_history.GROUP_BY:
            raise ValidationError({"by": ", ".join(patch_history.GROUP_BY)})
        return Response(
            patch_history.pending_trend(customer, asset_ids=asset_ids(customer, params), days=_days(params), by=by)
        )
