"""PST-01: GET /customers/{id}/patch-status/ (customer read; Devices page filters, ``show``, ``policy``, ``ring``,
``search``, ``page``; ``asset`` for one device; ``type=csv`` downloads every matching row)."""

from __future__ import annotations

import csv
import io
import uuid
from pathlib import Path
from typing import Any

from django.http import HttpResponse
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, viewsets
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.roles import Cap
from apps.audit.services import record_event
from apps.core.csv_safety import neutralize_cell
from apps.customers.views import CustomerScopedMixin

from . import patch_state

SCRIPT_PATH = Path(__file__).resolve().parent / "scripts" / "PatchState.ps1"
PAGE_SIZE = 50
SHOW = ("", "reboot", "failing", "repeat", "overdue", "not_collected")


class _Failure(serializers.Serializer):
    at = serializers.CharField()
    kb = serializers.CharField()
    code = serializers.CharField()
    attempts = serializers.IntegerField(allow_null=True)


class _LastFailure(_Failure):
    meaning = serializers.CharField()
    likely_cause = serializers.CharField()
    fix = serializers.CharField()


class PatchStatusRowSerializer(serializers.Serializer):
    asset_id = serializers.CharField()
    hostname = serializers.CharField()
    site_name = serializers.CharField()
    group_external_id = serializers.CharField()
    group_name = serializers.CharField()
    policy = serializers.CharField()
    ring = serializers.CharField()
    pending = serializers.IntegerField(allow_null=True)
    critical = serializers.IntegerField()
    oldest_days = serializers.IntegerField(allow_null=True)
    last_install_at = serializers.CharField(allow_null=True)
    last_install_source = serializers.CharField()
    script = serializers.CharField()
    script_ran_at = serializers.CharField(allow_null=True)
    script_stale = serializers.BooleanField()
    reboot_pending = serializers.BooleanField(allow_null=True)
    reboot_reasons = serializers.ListField(child=serializers.CharField())
    reboot_since = serializers.CharField(allow_null=True)
    reboot_days = serializers.IntegerField(allow_null=True)
    failed_attempts_30d = serializers.IntegerField(allow_null=True)
    failing_updates = _Failure(many=True)
    repeat_failing = serializers.BooleanField()
    last_failure = _LastFailure(allow_null=True)


class PatchStatusSummarySerializer(serializers.Serializer):
    devices = serializers.IntegerField()
    configured = serializers.BooleanField()
    script_collected = serializers.IntegerField()
    script_never_run = serializers.IntegerField()
    script_stale = serializers.IntegerField()
    oldest_script_run = serializers.CharField(allow_null=True)
    reboot_pending = serializers.IntegerField()
    reboot_over_7d = serializers.IntegerField()
    failing = serializers.IntegerField()
    repeat_failing = serializers.IntegerField()
    failed_attempts_30d = serializers.IntegerField()
    pending = serializers.IntegerField()
    overdue_30d = serializers.IntegerField()
    pending_reporting = serializers.IntegerField()


class PatchStatusSerializer(serializers.Serializer):
    summary = PatchStatusSummarySerializer()
    count = serializers.IntegerField()
    results = PatchStatusRowSerializer(many=True)


CSV_COLUMNS = [
    ("Device", lambda r: r["hostname"]),
    ("Site", lambda r: r["site_name"]),
    ("Group", lambda r: r["group_name"] or r["group_external_id"]),
    ("Policy", lambda r: r["policy"]),
    ("Ring", lambda r: r["ring"]),
    ("Pending updates", lambda r: "" if r["pending"] is None else r["pending"]),
    ("Critical pending", lambda r: r["critical"]),
    ("Oldest pending (days)", lambda r: r["oldest_days"]),
    ("Reboot pending", lambda r: {True: "Yes", False: "No"}.get(r["reboot_pending"], "Not collected")),
    ("Reboot pending since (first read)", lambda r: r["reboot_since"]),
    ("Reboot reasons", lambda r: ", ".join(r["reboot_reasons"])),
    ("Failed attempts (30 days)", lambda r: r["failed_attempts_30d"]),
    (
        "Failing updates",
        lambda r: "; ".join(
            f"{f['kb'] or '?'} {f['code']} {f['at'][:10]}" + (f" ({f['attempts']} attempts)" if f["attempts"] else "")
            for f in r["failing_updates"]
        ),
    ),
    ("Last install", lambda r: r["last_install_at"]),
    (
        "Last install source",
        lambda r: {"script": "Windows Update history", "vsax": "VSA X"}.get(r["last_install_source"], ""),
    ),
    ("Script ran", lambda r: r["script_ran_at"]),
]


class CustomerPatchStatusViewSet(CustomerScopedMixin, viewsets.ViewSet):
    customer_capability = Cap.CUSTOMER_READ

    @extend_schema(
        parameters=[
            OpenApiParameter("show", str, enum=list(SHOW)),
            OpenApiParameter("policy", str),
            OpenApiParameter("ring", str),
            OpenApiParameter("search", str),
            OpenApiParameter("asset", str, description="One device (asset ID)."),
            OpenApiParameter("page", int),
            OpenApiParameter("type", str, enum=["csv"]),
        ],
        responses={200: PatchStatusSerializer, (200, "text/csv"): OpenApiTypes.BINARY},
        summary="Patch status per device (pending updates, reboot pending, failing updates)",
    )
    def list(self, request: Request, customer_pk: str) -> Any:
        from apps.inventory.population import asset_ids

        customer = self.get_customer()
        params = request.query_params
        if params.get("show", "") not in SHOW:
            raise ValidationError({"show": ", ".join(s for s in SHOW if s)})
        ids = asset_ids(customer, params)
        if asset := params.get("asset"):
            try:
                ids = [str(uuid.UUID(asset))]
            except ValueError as exc:
                raise ValidationError({"asset": "An asset ID."}) from exc
        everything = patch_state.rows(customer, asset_ids=ids)
        items = patch_state.filter_rows(everything, params)
        if params.get("type") == "csv":
            return self._csv(request, customer, items)
        try:
            page = max(1, int(params.get("page") or 1))
        except ValueError as exc:
            raise ValidationError({"page": "A positive number."}) from exc
        start = (page - 1) * PAGE_SIZE
        return Response(
            {
                "summary": patch_state.summary(everything, patch_state.configured(customer)),
                "count": len(items),
                "results": items[start : start + PAGE_SIZE],
            }
        )

    def _csv(self, request: Request, customer: Any, items: list[dict[str, Any]]) -> HttpResponse:
        buf = io.StringIO()
        out = csv.writer(buf)
        out.writerow([name for name, _ in CSV_COLUMNS])
        for r in items:
            out.writerow([neutralize_cell(get(r)) for _, get in CSV_COLUMNS])
        record_event(
            action="patch_status.exported",
            outcome="success",
            actor=request.user,
            customer=customer,
            target_type="customer",
            target_id=str(customer.id),
            request=request,
            metadata={"rows": len(items), "show": request.query_params.get("show", "")},
        )
        resp = HttpResponse(buf.getvalue(), content_type="text/csv; charset=utf-8")
        stamp = timezone.now().strftime("%Y%m%d-%H%M")
        resp["Content-Disposition"] = f'attachment; filename="patch-status-{stamp}.csv"'
        resp["X-Content-Type-Options"] = "nosniff"
        return resp


class PatchStateScriptView(APIView):
    """``GET /patch-state-script/`` - the portal's Patch state PowerShell script, to add in VSA X. No secrets in it."""

    permission_classes = [IsAuthenticated]

    @extend_schema(responses={(200, "text/plain"): OpenApiTypes.BINARY}, summary="Download the Patch state script")
    def get(self, request: Request) -> HttpResponse:
        resp = HttpResponse(SCRIPT_PATH.read_bytes(), content_type="text/plain; charset=utf-8")
        resp["Content-Disposition"] = 'attachment; filename="PatchState.ps1"'
        resp["X-Content-Type-Options"] = "nosniff"
        return resp
