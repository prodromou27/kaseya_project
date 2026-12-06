"""PAT-01 API: ``/patch-error-causes/``. Every signed-in user reads the cause library; super administrators edit it
(audited). Global reference data: no customer data is stored in it."""

from __future__ import annotations

from typing import Any

from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import SAFE_METHODS, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response

from apps.accounts.permissions import IsSystemAdmin
from apps.audit.services import record_event

from . import cause_seed
from .cause_seed import normalize_code
from .models import PatchErrorCause


class PatchErrorCauseSerializer(serializers.ModelSerializer):
    updated_by = serializers.SerializerMethodField()

    class Meta:
        model = PatchErrorCause
        fields = ["code", "meaning", "likely_cause", "fix", "reference_url", "seeded", "updated_by", "updated_at"]
        read_only_fields = ["seeded", "updated_by", "updated_at"]
        extra_kwargs = {"code": {"validators": []}}  # duplicates are checked after normalizing

    def get_updated_by(self, obj: PatchErrorCause) -> str:
        return obj.updated_by.get_username() if obj.updated_by else ""

    def validate_code(self, value: str) -> str:
        if self.instance is not None:
            return self.instance.code  # the code is the key and cannot be changed
        code = normalize_code(value)
        if code is None:
            raise serializers.ValidationError("An error code such as 0x80070643 (8 hexadecimal digits).")
        if not code.startswith("0x8"):
            # Patch errors are grouped by failure codes only (0x8...), so another code would never match a group.
            raise serializers.ValidationError("Only failure codes are grouped: use a code that starts with 0x8.")
        if PatchErrorCause.objects.filter(code=code).exists():
            raise serializers.ValidationError("This code is already in the library.")
        return code


class PatchErrorCauseViewSet(viewsets.ModelViewSet):
    serializer_class = PatchErrorCauseSerializer
    queryset = PatchErrorCause.objects.select_related("updated_by").order_by("code")
    pagination_class = None
    lookup_field = "code"
    lookup_url_kwarg = "pk"
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_permissions(self) -> list[Any]:
        return [IsAuthenticated()] if self.request.method in SAFE_METHODS else [IsAuthenticated(), IsSystemAdmin()]

    def get_object(self) -> PatchErrorCause:
        self.kwargs["pk"] = str(self.kwargs["pk"]).lower()
        return super().get_object()

    def _audit(self, action: str, code: str, **extra: Any) -> None:
        record_event(
            action=action,
            outcome="success",
            actor=self.request.user,
            target_type="patch_error_cause",
            target_id=code,
            request=self.request,
            metadata={"code": code, **extra} if code else extra,
        )

    def perform_create(self, serializer: Any) -> None:
        obj = serializer.save(updated_by=self.request.user, seeded=False)
        self._audit("patch_cause.created", obj.code)

    def perform_update(self, serializer: Any) -> None:
        before = serializer.instance
        changed = sorted(
            k for k, v in serializer.validated_data.items() if k != "code" and getattr(before, k) != v
        )  # field names only: the audit log never repeats the texts
        obj = serializer.save(updated_by=self.request.user, seeded=False)
        self._audit("patch_cause.updated", obj.code, fields=changed)

    def perform_destroy(self, instance: PatchErrorCause) -> None:
        code = instance.code
        instance.delete()
        self._audit("patch_cause.deleted", code)

    @extend_schema(
        request=None, responses={200: inline_serializer("CauseRestore", {"restored": serializers.IntegerField()})}
    )
    @action(detail=False, methods=["post"], url_path="restore-built-in")
    def restore_built_in(self, request: Request) -> Response:
        """Bring back built-in causes that were deleted. Causes already in the library (edited or not) are kept."""
        restored = cause_seed.apply(PatchErrorCause)
        self._audit("patch_cause.restored", "", restored=restored)
        return Response({"restored": restored})
