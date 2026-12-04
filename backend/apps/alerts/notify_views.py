"""NTF-01: the signed-in user's status-update choices (what they follow, the email digest)."""

from __future__ import annotations

from typing import Any

from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.services import record_event

from . import notify
from .models import NotificationPreference


class _Kind(serializers.Serializer):
    key = serializers.CharField()
    label = serializers.CharField()
    description = serializers.CharField()


class NotificationPreferenceSerializer(serializers.Serializer):
    follows = serializers.ListField(child=serializers.ChoiceField(choices=notify.KINDS), max_length=len(notify.KINDS))
    email_digest = serializers.BooleanField()
    email_available = serializers.BooleanField(read_only=True)
    kinds = _Kind(many=True, read_only=True)


def email_available() -> bool:
    from apps.core.models import SmtpSettings

    cfg = SmtpSettings.objects.filter(pk=1).first()
    return bool(cfg and cfg.enabled and cfg.host and cfg.from_address)


def _payload(user: Any) -> dict[str, Any]:
    pref = NotificationPreference.objects.filter(user=user).first()
    chosen = set(pref.follows) if pref else set(notify.DEFAULT_FOLLOWS)
    return {
        "follows": [k for k in notify.KINDS if k in chosen],
        "email_digest": bool(pref and pref.email_digest),
        "email_available": email_available(),
        "kinds": [
            {"key": k, "label": notify.KIND_INFO[k][0], "description": notify.KIND_INFO[k][1]} for k in notify.KINDS
        ],
    }


class NotificationPreferenceView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: NotificationPreferenceSerializer})
    def get(self, request: Request) -> Response:
        return Response(_payload(request.user))

    @extend_schema(request=NotificationPreferenceSerializer, responses={200: NotificationPreferenceSerializer})
    def patch(self, request: Request) -> Response:
        serializer = NotificationPreferenceSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        pref, _ = NotificationPreference.objects.get_or_create(
            user=request.user, defaults={"follows": sorted(notify.DEFAULT_FOLLOWS)}
        )
        if "follows" in data:
            pref.follows = [k for k in notify.KINDS if k in set(data["follows"])]
        if "email_digest" in data:
            pref.email_digest = data["email_digest"]
        pref.save()
        record_event(
            action="notification.preferences_saved",
            outcome="success",
            actor=request.user,
            request=request,
            metadata={"follows": pref.follows, "email_digest": pref.email_digest},
        )
        return Response(_payload(request.user))
