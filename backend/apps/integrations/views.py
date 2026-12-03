from __future__ import annotations

from datetime import timedelta
from typing import Any

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import QuerySet
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response

from apps.accounts import scope
from apps.accounts.permissions import IsSystemAdmin
from apps.accounts.roles import Cap
from apps.audit.services import record_event

from . import schedule_times
from .models import ConnectorHost, IntegrationInstance, SyncQuarantine, SyncSchedule
from .providers import PROVIDERS, validate_fields
from .secrets import (
    READ_REF,
    VAULT_REF,
    WRITE_REF,
    CredentialStorageUnavailable,
    credential_source,
    encrypt_fields,
    encrypt_write_token,
    has_write_credential,
    storage_available,
    write_credential_source,
)


class CredentialSerializer(serializers.Serializer):
    """Write-only credential fields for the integration's provider (see ``GET /integrations/providers/``).

    All values are encrypted together; they are never echoed back, logged or audited.
    """

    fields = serializers.DictField(child=serializers.CharField(allow_blank=True, max_length=1000), write_only=True)


class WriteCredentialSerializer(serializers.Serializer):
    """Optional separate VSA X write token. Write-only; encrypted; never echoed, logged or audited."""

    token_id = serializers.CharField(max_length=200, write_only=True)
    token_secret = serializers.CharField(max_length=500, write_only=True)


class RouteValidationSerializer(serializers.Serializer):
    device = serializers.CharField(max_length=255, help_text="Test workstation hostname or VSA X device ID.")
    field_id = serializers.RegexField(r"^[0-9]{1,18}$", help_text="VSA X custom field ID.")
    value = serializers.CharField(max_length=255, allow_blank=True)
    confirm_test_device = serializers.BooleanField()

    def validate_confirm_test_device(self, value: bool) -> bool:
        if not value:
            raise ValidationError("Confirm that this is an authorised test workstation.")
        return value


class ConnectSerializer(serializers.Serializer):
    """Connect VSA wizard input. The token values are write-only and never echoed, logged or audited."""

    base_url = serializers.CharField(max_length=500)
    token_id = serializers.CharField(max_length=200, write_only=True)
    token_secret = serializers.CharField(max_length=500, write_only=True)
    name = serializers.CharField(max_length=120, required=False, allow_blank=True, default="")


class IntegrationInstanceSerializer(serializers.ModelSerializer):
    """``credential_ref`` is write-only: responses only say whether one is configured."""

    credential_ref = serializers.CharField(write_only=True, required=False, allow_blank=True, max_length=200)
    credential_configured = serializers.SerializerMethodField()
    credential_source = serializers.SerializerMethodField()
    credential_set_by = serializers.SerializerMethodField()
    # VSA5-EXEC: the write token reference is write-only; responses only say whether one is set.
    write_credential_ref = serializers.CharField(write_only=True, required=False, allow_blank=True, max_length=80)
    write_credential_configured = serializers.SerializerMethodField()
    write_credential_source = serializers.SerializerMethodField()
    write_credential_set_by = serializers.SerializerMethodField()
    group_move_execution_server_enabled = serializers.SerializerMethodField()
    custom_field_writes_server_enabled = serializers.SerializerMethodField()

    class Meta:
        model = IntegrationInstance
        fields = [
            "id",
            "name",
            "provider",
            "base_url",
            "region",
            "credential_ref",
            "credential_configured",
            "credential_source",
            "credential_set_at",
            "credential_set_by",
            "enabled",
            "group_move_execution_enabled",
            "write_credential_ref",
            "write_credential_configured",
            "write_credential_source",
            "write_credential_set_at",
            "write_credential_set_by",
            "group_move_execution_server_enabled",
            "custom_field_writes_enabled",
            "custom_field_write_route",
            "custom_field_route_validated_at",
            "custom_field_approval_threshold",
            "custom_field_writes_server_enabled",
            "installed_updates_budget",
            "applied_policies_budget",
            "notifications_budget",
            "custom_fields_budget",
            "last_test_at",
            "last_test_outcome",
            "last_test_result",
            "vsa_version",
            "vsa_server_type",
            "vsa_language",
            "vsa_version_checked_at",
            "vsa_previous_version",
            "vsa_version_changed_at",
            "verify_tls",
            "max_rps",
            "status",
            "is_fixture",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "verify_tls",
            "status",
            "created_at",
            "updated_at",
            "credential_configured",
            "credential_set_at",
            "write_credential_set_at",
            "vsa_version",
            "vsa_server_type",
            "vsa_language",
            "vsa_version_checked_at",
            "vsa_previous_version",
            "vsa_version_changed_at",
            # Set only by the test-workstation validation (portal or manage.py vsa_custom_field_validate).
            "custom_field_write_route",
            "custom_field_route_validated_at",
        ]

    def get_custom_field_writes_server_enabled(self, obj: IntegrationInstance) -> bool:
        return bool(getattr(settings, "VSA_CUSTOM_FIELD_WRITES_ENABLED", True))

    def get_credential_configured(self, obj: IntegrationInstance) -> bool:
        return bool(obj.credential_ref or obj.credential_ciphertext)

    def validate_credential_ref(self, value: str) -> str:
        # vault: references are kept for the future vault backend (P5-02) and cannot be resolved today.
        if value and not (READ_REF.fullmatch(value) or VAULT_REF.fullmatch(value)):
            raise ValidationError("Use env:VSA_<NAME> (a server secret holding TOKEN_ID:TOKEN_SECRET).")
        return value

    def validate_write_credential_ref(self, value: str) -> str:
        if value and not WRITE_REF.fullmatch(value):
            raise ValidationError("Use env:VSA_WRITE_<NAME> (a separate server secret for the write token).")
        return value

    def get_write_credential_configured(self, obj: IntegrationInstance) -> bool:
        return has_write_credential(obj)

    def get_write_credential_source(self, obj: IntegrationInstance) -> str:
        """``portal`` (entered in the portal, encrypted), ``server`` (env/file reference) or ``none``."""
        return write_credential_source(obj)

    def get_write_credential_set_by(self, obj: IntegrationInstance) -> str | None:
        return obj.write_credential_set_by.email if obj.write_credential_set_by_id else None

    def get_group_move_execution_server_enabled(self, obj: IntegrationInstance) -> bool:
        return bool(getattr(settings, "VSA_GROUP_MOVE_EXECUTION_ENABLED", False))

    def get_credential_source(self, obj: IntegrationInstance) -> str:
        """``portal`` (entered in the portal, encrypted), ``server`` (env/file reference) or ``none``."""
        return credential_source(obj)

    def get_credential_set_by(self, obj: IntegrationInstance) -> str | None:
        return obj.credential_set_by.email if obj.credential_set_by_id else None

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        instance = self.instance or IntegrationInstance()
        if self.instance is not None and "provider" in attrs and attrs["provider"] != self.instance.provider:
            raise ValidationError({"provider": "Provider cannot be changed after creation."})
        if self.instance is not None and "is_fixture" in attrs and attrs["is_fixture"] != self.instance.is_fixture:
            raise ValidationError({"is_fixture": "Fixture/live designation cannot be changed after creation."})
        for key, value in attrs.items():
            setattr(instance, key, value)
        try:
            instance.clean()
        except DjangoValidationError as exc:
            raise ValidationError(exc.message_dict if hasattr(exc, "message_dict") else exc.messages) from exc
        attrs["base_url"] = instance.base_url
        return attrs


class IntegrationInstanceViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    """Global connector configuration (super admin). No delete: disable instead; mappings reference it."""

    serializer_class = IntegrationInstanceSerializer
    # DELETE exists only for the ``credential`` action; there is no destroy mixin (disable instead).
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]
    queryset = IntegrationInstance.objects.select_related("credential_set_by", "write_credential_set_by")

    def get_permissions(self) -> list[Any]:
        if self.action == "options_list":
            return [IsAuthenticated()]
        return [IsSystemAdmin()]

    def get_queryset(self) -> QuerySet[IntegrationInstance]:
        return IntegrationInstance.objects.select_related("credential_set_by", "write_credential_set_by")

    def perform_create(self, serializer: IntegrationInstanceSerializer) -> None:
        inst = serializer.save()
        record_event(
            action="integration.created",
            outcome="success",
            actor=self.request.user,
            target_type="integration",
            target_id=str(inst.id),
            request=self.request,
            metadata={"provider": inst.provider, "base_url": inst.base_url, "is_fixture": inst.is_fixture},
        )

    def perform_update(self, serializer: IntegrationInstanceSerializer) -> None:
        changed = sorted(serializer.validated_data.keys())
        # From the DB: ``validate()`` has already applied the new values to ``serializer.instance``.
        old_url, was_enabled = IntegrationInstance.objects.values_list("base_url", "enabled").get(
            pk=serializer.instance.pk
        )
        inst = serializer.save()
        if inst.enabled and not was_enabled:
            # Schedules may have been skipped while the integration was disabled: sync now instead of in a day.
            SyncSchedule.objects.filter(
                mapping__integration_instance=inst, mapping__mapping_status="approved", enabled=True
            ).update(next_run_at=timezone.now())
        if inst.base_url != old_url and (
            inst.group_move_execution_enabled or inst.custom_field_writes_enabled or inst.custom_field_write_route
        ):
            # A new server must be re-approved (and the custom field route re-validated) for writes.
            inst.group_move_execution_enabled = inst.custom_field_writes_enabled = False
            inst.custom_field_write_route, inst.custom_field_route_validated_at = "", None
            inst.save(
                update_fields=[
                    "group_move_execution_enabled",
                    "custom_field_writes_enabled",
                    "custom_field_write_route",
                    "custom_field_route_validated_at",
                ]
            )
        if inst.base_url != old_url and inst.write_credential_ciphertext:
            _clear_write_credential(inst)
            record_event(
                action="integration.write_credential_cleared",
                outcome="success",
                actor=self.request.user,
                target_type="integration",
                target_id=str(inst.id),
                request=self.request,
                metadata={"reason": "base_url_changed"},
            )
        if inst.base_url != old_url and inst.credential_ciphertext:
            # Never send a token entered for one server to another: the admin must enter it again.
            _clear_portal_credential(inst)
            record_event(
                action="integration.credential_cleared",
                outcome="success",
                actor=self.request.user,
                target_type="integration",
                target_id=str(inst.id),
                request=self.request,
                metadata={"reason": "base_url_changed"},
            )
        record_event(
            action="integration.updated",
            outcome="success",
            actor=self.request.user,
            target_type="integration",
            target_id=str(inst.id),
            request=self.request,
            metadata={"changed": changed, "enabled": inst.enabled, "base_url": inst.base_url},
        )

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    @action(detail=True, methods=["get"])
    def organizations(self, request: Request, pk: str | None = None) -> Response:
        """Live (or fixture) list of source organisations with their mapping status. One read-only API crawl."""
        instance = self.get_object()
        record_event(
            action="integration.discovery",
            outcome="success",
            actor=request.user,
            target_type="integration",
            target_id=str(instance.id),
            request=request,
        )
        return _discover_organizations(instance)

    @extend_schema(request=None, responses={200: OpenApiTypes.OBJECT})
    @action(detail=True, methods=["post"], url_path="test-connection")
    def test_connection(self, request: Request, pk: str | None = None) -> Response:
        """VSA1-01: one read-only ``GET /api/v3/ratelimits``. Records outcome, latency and reported limits only."""
        instance = self.get_object()
        result = _test_connection(instance, actor=request.user, request=request)
        instance.last_test_at = timezone.now()
        instance.last_test_outcome = result["outcome"]
        instance.last_test_result = result
        instance.save(update_fields=["last_test_at", "last_test_outcome", "last_test_result"])
        record_event(
            action="integration.connection_test",
            outcome="success" if result["outcome"] == "ok" else "failure",
            actor=request.user,
            target_type="integration",
            target_id=str(instance.id),
            request=request,
            metadata={
                "outcome": result["outcome"],
                "latency_ms": result.get("latency_ms"),
                "status": result.get("http_status"),
            },
        )
        return Response({**result, "tested_at": instance.last_test_at})

    @extend_schema(request=CredentialSerializer, responses={200: IntegrationInstanceSerializer})
    @action(detail=True, methods=["post", "delete"], url_path="credential")
    def credential(self, request: Request, pk: str | None = None) -> Response:
        """Set (POST) or remove (DELETE) the API token entered in the portal. Write-only; super admin only."""
        instance = self.get_object()
        if request.method == "DELETE":
            had = bool(instance.credential_ciphertext)
            _clear_portal_credential(instance)
            record_event(
                action="integration.credential_cleared",
                outcome="success",
                actor=request.user,
                target_type="integration",
                target_id=str(instance.id),
                request=request,
                metadata={"reason": "admin_removed", "had_credential": had},
            )
            return Response(self.get_serializer(instance).data)
        if instance.is_fixture:
            raise ValidationError({"detail": "Fixture instances never use credentials."})
        body = CredentialSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        clean, errors = validate_fields(instance.provider, body.validated_data["fields"])
        if errors:
            raise ValidationError(errors)
        try:
            ciphertext = encrypt_fields(instance, clean)
        except CredentialStorageUnavailable as exc:
            raise ValidationError({"detail": str(exc)}) from exc
        replaced = bool(instance.credential_ciphertext)
        instance.credential_ciphertext = ciphertext
        instance.credential_set_at = timezone.now()
        instance.credential_set_by = request.user
        # The previous connection test was for the old credential.
        instance.last_test_at, instance.last_test_outcome, instance.last_test_result = None, "", {}
        instance.save(update_fields=[*_CREDENTIAL_FIELDS])
        record_event(
            action="integration.credential_set",
            outcome="success",
            actor=request.user,
            target_type="integration",
            target_id=str(instance.id),
            request=request,
            metadata={"replaced": replaced, "server_reference_also_set": bool(instance.credential_ref)},
        )
        return Response(self.get_serializer(instance).data)

    @extend_schema(request=WriteCredentialSerializer, responses={200: IntegrationInstanceSerializer})
    @action(detail=True, methods=["post", "delete"], url_path="write-credential")
    def write_credential(self, request: Request, pk: str | None = None) -> Response:
        """Set (POST) or remove (DELETE) the optional separate write token. Write-only, encrypted; super admin only."""
        instance = self.get_object()
        if request.method == "DELETE":
            had = bool(instance.write_credential_ciphertext)
            _clear_write_credential(instance)
            record_event(
                action="integration.write_credential_cleared",
                outcome="success",
                actor=request.user,
                target_type="integration",
                target_id=str(instance.id),
                request=request,
                metadata={"reason": "admin_removed", "had_credential": had},
            )
            return Response(self.get_serializer(instance).data)
        if instance.is_fixture:
            raise ValidationError({"detail": "Fixture instances never use credentials."})
        if instance.provider != IntegrationInstance.Provider.VSA_X:
            raise ValidationError({"detail": "Only VSA X integrations have a write token."})
        body = WriteCredentialSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        token_id = body.validated_data["token_id"].strip()
        token_secret = body.validated_data["token_secret"].strip()
        if not token_id or not token_secret or ":" in token_id:
            raise ValidationError({"detail": "Enter the write token's ID and secret."})
        try:
            ciphertext = encrypt_write_token(instance, token_id, token_secret)
        except CredentialStorageUnavailable as exc:
            raise ValidationError({"detail": str(exc)}) from exc
        replaced = bool(instance.write_credential_ciphertext)
        instance.write_credential_ciphertext = ciphertext
        instance.write_credential_set_at = timezone.now()
        instance.write_credential_set_by = request.user
        instance.save(update_fields=[*_WRITE_CREDENTIAL_FIELDS])
        record_event(
            action="integration.write_credential_set",
            outcome="success",
            actor=request.user,
            target_type="integration",
            target_id=str(instance.id),
            request=request,
            metadata={"replaced": replaced, "server_reference_also_set": bool(instance.write_credential_ref)},
        )
        return Response(self.get_serializer(instance).data)

    @extend_schema(request=RouteValidationSerializer, responses={200: OpenApiTypes.OBJECT})
    @action(detail=True, methods=["post"], url_path="validate-custom-field-route")
    def validate_custom_field_route(self, request: Request, pk: str | None = None) -> Response:
        """Write ONE value to ONE authorised test workstation, read it back, record the working route. Super admin."""
        from apps.customfields.validation import ValidationFailed, validate_route

        instance = self.get_object()
        body = RouteValidationSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        try:
            result = validate_route(
                instance,
                device=body.validated_data["device"],
                field_id=body.validated_data["field_id"],
                value=body.validated_data["value"],
                actor=request.user,
                request=request,
            )
        except ValidationFailed as exc:
            raise ValidationError({"detail": str(exc)}) from exc
        instance.refresh_from_db()
        return Response({"result": result, "integration": self.get_serializer(instance).data})

    @extend_schema(request=ConnectSerializer, responses={200: OpenApiTypes.OBJECT})
    @action(detail=False, methods=["post"], url_path="connect")
    def connect(self, request: Request) -> Response:
        """Connect VSA wizard, step 1: allow host, create/reuse integration, store credentials, test, list orgs."""
        from .connect import connect

        body = ConnectSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        return Response(connect(request.user, request, **body.validated_data))

    @extend_schema(request=OpenApiTypes.OBJECT, responses={200: OpenApiTypes.OBJECT})
    @action(detail=True, methods=["post"], url_path="import-orgs")
    def import_orgs(self, request: Request, pk: str | None = None) -> Response:
        """Connect VSA wizard, step 2: ticked organisations become customers that sync now and daily."""
        from .connect import import_organizations

        picks = request.data.get("organizations") if isinstance(request.data, dict) else None
        return Response(import_organizations(request.user, request, self.get_object(), picks or []))

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    @action(detail=False, methods=["get"], url_path="providers")
    def providers(self, request: Request) -> Response:
        """Provider catalog: which integrations exist and what an administrator must enter for each."""
        return Response([spec.as_dict() for spec in PROVIDERS.values()])

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    @action(detail=False, methods=["get"], url_path="credential-storage")
    def credential_storage(self, request: Request) -> Response:
        """Whether this server can store portal-entered credentials (an encryption key is configured)."""
        return Response({"available": storage_available()})

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    @action(detail=False, methods=["get"], url_path="options")
    def options_list(self, request: Request) -> Response:
        """Minimal id/name/provider list for users who may propose source mappings."""
        user = request.user
        ids = scope.accessible_customer_ids(user, Cap.CUSTOMER_PROPOSE_MAPPINGS)
        if ids is not None and not ids:
            raise PermissionDenied()
        data = [
            {"id": str(i.id), "name": i.name, "provider": i.provider, "is_fixture": i.is_fixture}
            for i in IntegrationInstance.objects.order_by("provider", "name")
        ]
        return Response(data)


_CREDENTIAL_FIELDS = (
    "credential_ciphertext",
    "credential_set_at",
    "credential_set_by",
    "last_test_at",
    "last_test_outcome",
    "last_test_result",
    "updated_at",
)


_WRITE_CREDENTIAL_FIELDS = (
    "write_credential_ciphertext",
    "write_credential_set_at",
    "write_credential_set_by",
    "updated_at",
)


def _clear_write_credential(instance: IntegrationInstance) -> None:
    instance.write_credential_ciphertext = ""
    instance.write_credential_set_at = None
    instance.write_credential_set_by = None
    instance.save(update_fields=[*_WRITE_CREDENTIAL_FIELDS])


def _clear_portal_credential(instance: IntegrationInstance) -> None:
    instance.credential_ciphertext = ""
    instance.credential_set_at = None
    instance.credential_set_by = None
    instance.last_test_at, instance.last_test_outcome, instance.last_test_result = None, "", {}
    instance.save(update_fields=[*_CREDENTIAL_FIELDS])


class SyncQuarantineSerializer(serializers.ModelSerializer):
    integration = serializers.CharField(source="integration_instance.name", read_only=True)

    class Meta:
        model = SyncQuarantine
        fields = [
            "id",
            "sync_run",
            "integration",
            "external_id",
            "external_org_id",
            "reason",
            "snapshot",
            "created_at",
            "resolved_at",
        ]
        read_only_fields = fields


class SyncQuarantineViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """Quarantined source records — cross-customer by nature, therefore super admin only."""

    permission_classes = [IsSystemAdmin]
    serializer_class = SyncQuarantineSerializer
    queryset = SyncQuarantine.objects.select_related("integration_instance").all()

    def get_queryset(self) -> Any:
        qs = super().get_queryset()
        reason = self.request.query_params.get("reason", "").strip()[:64]
        return qs.filter(reason=reason) if reason else qs


_TEST_MESSAGES = {
    "ok": "Connected. The token can read the rate-limit endpoint.",
    "auth_failed": "The VSA X server rejected the credentials (401/403). Check the token reference; not retried.",
    "rate_limited": "The VSA X server reported the rate limit is exhausted (429). Try again after the reset time.",
    "vendor_unavailable": "The VSA X server did not respond or returned a server error.",
    "egress_blocked": "The host is not on the deployment allowlist, resolves to a blocked address, or redirected.",
    "endpoint_not_allowed": "The request path is not on the read-only allowlist.",
    "credential_unavailable": "No usable API token: enter it with 'Set API token', or check the server "
    "credential reference.",
    "bad_response": "The server answered, but not with the documented rate-limit response.",
    "vendor_client_error": "The server rejected the request (4xx).",
}


def _test_connection(instance: IntegrationInstance, *, actor: Any = None, request: Any = None) -> dict[str, Any]:
    import time

    from .http import ConnectorError
    from .secrets import CredentialUnavailable
    from .vsa.adapter import VsaXAdapter
    from .vsa.schema import RecordInvalid, normalize_rate_limits

    if instance.provider != IntegrationInstance.Provider.VSA_X:
        raise ValidationError({"detail": "Connection tests are implemented for VSA X only."})
    started = time.monotonic()
    out: dict[str, Any] = {"data_basis": "fixture" if instance.is_fixture else "live"}
    try:
        adapter = VsaXAdapter(instance)
        limits = normalize_rate_limits(adapter.get_rate_limits())
        out.update(outcome="ok", **limits)
        # VER-01: installed version (best effort; never changes the outcome).
        from .environment import record_environment

        out["vsa_version"] = record_environment(instance, adapter, actor=actor, request=request).get("product_version")
    except CredentialUnavailable:
        out["outcome"] = "credential_unavailable"
    except RecordInvalid:
        out["outcome"] = "bad_response"
    except ConnectorError as exc:
        out["outcome"] = exc.code
        out["http_status"] = exc.status
        if exc.retry_after is not None:
            out["retry_after_seconds"] = exc.retry_after
    out["latency_ms"] = round((time.monotonic() - started) * 1000)
    out["message"] = _TEST_MESSAGES.get(out["outcome"], "The connection test failed.")
    return out


def _discover_organizations(instance: IntegrationInstance) -> Response:
    from apps.customers.models import CustomerSourceMapping

    from .http import ConnectorError
    from .secrets import CredentialUnavailable
    from .vsa.adapter import VsaXAdapter
    from .vsa.schema import PageInvalid

    if instance.provider != IntegrationInstance.Provider.VSA_X:
        raise ValidationError({"detail": "Organisation discovery is implemented for VSA X only."})
    try:
        orgs, invalid = VsaXAdapter(instance).list_organizations()
    except (ConnectorError, CredentialUnavailable, PageInvalid) as exc:
        code = getattr(exc, "code", "credential_unavailable" if isinstance(exc, CredentialUnavailable) else "bad_page")
        raise ValidationError({"detail": f"Discovery failed: {code}."}) from exc
    mappings = {
        m.external_org_id: m
        for m in CustomerSourceMapping.objects.filter(
            integration_instance=instance, mapping_status__in=["proposed", "approved"]
        ).select_related("customer")
    }
    return Response(
        {
            "data_basis": "fixture" if instance.is_fixture else "live",
            "invalid_records": len(invalid),
            "organizations": [
                {
                    "external_org_id": o.id,
                    "name": o.name,
                    "type": o.type,
                    "mapping": None
                    if o.id not in mappings
                    else {
                        "id": str(mappings[o.id].id),
                        "status": mappings[o.id].mapping_status,
                        "customer": {"id": str(mappings[o.id].customer_id), "code": mappings[o.id].customer.code},
                    },
                }
                for o in orgs
            ],
        }
    )


class SyncScheduleSerializer(serializers.ModelSerializer):
    customer = serializers.SerializerMethodField()
    integration = serializers.CharField(source="mapping.integration_instance.name", read_only=True)
    external_org_id = serializers.CharField(source="mapping.external_org_id", read_only=True)
    times = serializers.ListField(child=serializers.CharField(), required=False, max_length=12)
    time_zone = serializers.SerializerMethodField()

    class Meta:
        model = SyncSchedule
        fields = [
            "id",
            "mapping",
            "customer",
            "integration",
            "external_org_id",
            "interval_hours",
            "times",
            "time_zone",
            "enabled",
            "next_run_at",
            "last_run_at",
            "created_at",
        ]
        read_only_fields = [
            "id",
            "customer",
            "integration",
            "external_org_id",
            "next_run_at",
            "last_run_at",
            "created_at",
        ]

    def get_customer(self, obj: SyncSchedule) -> dict[str, str]:
        return {"id": str(obj.mapping.customer_id), "code": obj.mapping.customer.code}

    def get_time_zone(self, obj: SyncSchedule) -> str:
        return settings.PORTAL_TIME_ZONE

    def validate_times(self, value: list[str]) -> list[str]:
        """DSF-02: 1-6 HH:MM local times, or an empty list to sync every ``interval_hours`` instead."""
        if not value:
            return []
        try:
            return schedule_times.validate(value)
        except DjangoValidationError as exc:
            raise ValidationError(exc.messages) from exc

    def validate_mapping(self, value: Any) -> Any:
        if self.instance is not None and value.pk != self.instance.mapping_id:
            raise ValidationError("A schedule's mapping cannot be changed; add a schedule for the other mapping.")
        if value.mapping_status != "approved":
            raise ValidationError("Only approved mappings can be scheduled.")
        return value


class SyncScheduleViewSet(
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    """Scheduled read-only collection (super admin). Dispatched by Celery Beat."""

    permission_classes = [IsSystemAdmin]
    serializer_class = SyncScheduleSerializer
    queryset = SyncSchedule.objects.select_related("mapping", "mapping__customer", "mapping__integration_instance")
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def perform_create(self, serializer: SyncScheduleSerializer) -> None:
        from django.utils import timezone

        s = serializer.save(next_run_at=timezone.now())
        record_event(
            action="sync.schedule_saved",
            outcome="success",
            actor=self.request.user,
            customer=s.mapping.customer,
            target_type="sync_schedule",
            target_id=str(s.id),
            request=self.request,
            metadata={"interval_hours": s.interval_hours, "times": s.times},
        )

    def perform_update(self, serializer: SyncScheduleSerializer) -> None:
        old_interval, old_times = serializer.instance.interval_hours, list(serializer.instance.times)
        s = serializer.save()
        if s.times and s.times != old_times:
            # DSF-02: the next run is the next of the new local times.
            s.next_run_at = schedule_times.next_slot(s.times, timezone.now())
            s.save(update_fields=["next_run_at"])
        elif not s.times and (s.interval_hours != old_interval or old_times):
            # The next run follows the new interval: counted from the last run, never in the past.
            now = timezone.now()
            nxt = (s.last_run_at or now) + timedelta(hours=s.interval_hours)
            s.next_run_at = max(nxt, now)
            s.save(update_fields=["next_run_at"])
        record_event(
            action="sync.schedule_saved",
            outcome="success",
            actor=self.request.user,
            customer=s.mapping.customer,
            target_type="sync_schedule",
            target_id=str(s.id),
            request=self.request,
            metadata={"interval_hours": s.interval_hours, "times": s.times, "enabled": s.enabled},
        )

    @extend_schema(request=None, responses=SyncScheduleSerializer)
    @action(detail=True, methods=["post"], url_path="run-now")
    def run_now(self, request: Request, pk: str | None = None) -> Response:
        """Make the schedule due now: the worker collects at its next check (about a minute)."""
        s = self.get_object()
        if not s.enabled:
            raise ValidationError({"enabled": "Enable the schedule first."})
        s.next_run_at = timezone.now()
        s.save(update_fields=["next_run_at"])
        record_event(
            action="sync.schedule_run_now",
            outcome="success",
            actor=request.user,
            customer=s.mapping.customer,
            target_type="sync_schedule",
            target_id=str(s.id),
            request=request,
        )
        return Response(self.get_serializer(s).data)


class ConnectorHostSerializer(serializers.ModelSerializer):
    added_by = serializers.SerializerMethodField()

    class Meta:
        model = ConnectorHost
        fields = ["id", "provider", "hostname", "reason", "added_by", "created_at"]
        read_only_fields = ["id", "added_by", "created_at"]

    def get_added_by(self, obj: ConnectorHost) -> str | None:
        return obj.added_by.email if obj.added_by_id else None

    def validate_hostname(self, value: str) -> str:
        from .urlpolicy import normalize_api_hostname

        try:
            return normalize_api_hostname(value)
        except DjangoValidationError as exc:
            raise ValidationError(exc.messages) from exc

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if attrs["provider"] != IntegrationInstance.Provider.VSA_X:
            raise ValidationError({"provider": "Only VSA X is supported in this phase."})
        if ConnectorHost.objects.filter(provider=attrs["provider"], hostname=attrs["hostname"]).exists():
            raise ValidationError({"hostname": "This host is already allowed."})
        return attrs


class ConnectorHostViewSet(
    mixins.ListModelMixin, mixins.CreateModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet
):
    """Connector egress allowlist managed in the portal (super admin). Deployment-configured hosts are listed too."""

    permission_classes = [IsSystemAdmin]
    serializer_class = ConnectorHostSerializer
    queryset = ConnectorHost.objects.select_related("added_by")
    pagination_class = None

    def list(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        from django.conf import settings

        rows = self.get_serializer(self.get_queryset(), many=True).data
        deployment = [
            {"provider": provider, "hostname": host.lower()}
            for provider, hosts in settings.CONNECTOR_ALLOWED_HOSTS.items()
            for host in hosts
        ]
        return Response({"results": rows, "deployment": deployment})

    def perform_create(self, serializer: ConnectorHostSerializer) -> None:
        row = serializer.save(added_by=self.request.user)
        record_event(
            action="integration.host_allowed",
            outcome="success",
            actor=self.request.user,
            target_type="connector_host",
            target_id=str(row.id),
            request=self.request,
            metadata={"provider": row.provider, "hostname": row.hostname, "reason": row.reason[:200]},
        )

    def perform_destroy(self, instance: ConnectorHost) -> None:
        from django.conf import settings

        deployment_hosts = {h.lower() for h in settings.CONNECTOR_ALLOWED_HOSTS.get(instance.provider, [])}
        in_deployment = instance.hostname in deployment_hosts
        users = [
            i.name
            for i in IntegrationInstance.objects.filter(provider=instance.provider, is_fixture=False)
            if (i.base_url or "").lower().removeprefix("https://").rstrip("/") == instance.hostname
        ]
        if users and not in_deployment:
            raise ValidationError(
                {"detail": f"Still used by: {', '.join(sorted(users))}. Change or disable those integrations first."}
            )
        record_event(
            action="integration.host_removed",
            outcome="success",
            actor=self.request.user,
            target_type="connector_host",
            target_id=str(instance.id),
            request=self.request,
            metadata={"provider": instance.provider, "hostname": instance.hostname},
        )
        instance.delete()


class RetentionSerializer(serializers.Serializer):
    generation_retention_days = serializers.IntegerField(min_value=0, max_value=3650)
    updated_at = serializers.DateTimeField(read_only=True)
    updated_by = serializers.SerializerMethodField()
    last_run_at = serializers.DateTimeField(read_only=True)
    last_pruned_count = serializers.IntegerField(read_only=True)
    prunable_now = serializers.SerializerMethodField()

    def get_updated_by(self, obj: Any) -> str | None:
        return obj.updated_by.email if obj.updated_by else None

    def get_prunable_now(self, obj: Any) -> int:
        from . import retention

        return retention.prunable_generations(obj.generation_retention_days).count()


class RetentionView(viewsets.ViewSet):
    """RET-01: how long old dataset snapshots keep their per-device telemetry (super admin)."""

    permission_classes = [IsSystemAdmin]

    @extend_schema(responses={200: RetentionSerializer})
    def list(self, request: Request) -> Response:
        from .models import RetentionPolicy

        return Response(RetentionSerializer(RetentionPolicy.get()).data)

    @extend_schema(request=RetentionSerializer, responses={200: RetentionSerializer})
    def create(self, request: Request) -> Response:
        from .models import RetentionPolicy

        policy = RetentionPolicy.get()
        data = RetentionSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        before = policy.generation_retention_days
        policy.generation_retention_days = data.validated_data["generation_retention_days"]
        policy.updated_by = request.user
        policy.save(update_fields=["generation_retention_days", "updated_by", "updated_at"])
        record_event(
            action="retention.updated",
            outcome="success",
            actor=request.user,
            target_type="retention_policy",
            target_id="1",
            request=request,
            metadata={"before_days": before, "after_days": policy.generation_retention_days},
        )
        return Response(RetentionSerializer(policy).data)

    @extend_schema(request=None, responses={200: OpenApiTypes.OBJECT})
    @action(detail=False, methods=["post"], url_path="run")
    def run(self, request: Request) -> Response:
        """Prune now (also runs daily on a schedule)."""
        from . import retention

        result = retention.run_retention()
        record_event(
            action="retention.pruned",
            outcome="success",
            actor=request.user,
            target_type="retention_policy",
            target_id="1",
            request=request,
            metadata=result,
        )
        from .models import RetentionPolicy

        return Response({**result, **RetentionSerializer(RetentionPolicy.get()).data})
