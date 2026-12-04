"""OPS-02: portal-wide dashboard and alert settings (super administrators, audited)."""

from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsSystemAdmin
from apps.audit.services import record_event

from .models import PortalSettings


class PortalSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = PortalSettings
        fields = ["patch_target_pct", "onboarding_stuck_days", "ring_field_name"]


class PortalSettingsView(APIView):
    permission_classes = [IsSystemAdmin]

    @extend_schema(responses={200: PortalSettingsSerializer})
    def get(self, request: Request) -> Response:
        return Response(PortalSettingsSerializer(PortalSettings.load()).data)

    @extend_schema(request=PortalSettingsSerializer, responses={200: PortalSettingsSerializer})
    def patch(self, request: Request) -> Response:
        cfg = PortalSettings.load()
        body = PortalSettingsSerializer(cfg, data=request.data, partial=True)
        body.is_valid(raise_exception=True)
        changed = sorted(k for k, v in body.validated_data.items() if getattr(cfg, k) != v)
        body.save()
        record_event(
            action="system.portal_settings_saved",
            outcome="success",
            actor=request.user,
            target_type="portal_settings",
            target_id="1",
            request=request,
            metadata={"changed": changed, **body.data},
        )
        return Response(body.data)
