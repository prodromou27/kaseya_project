"""DSF-05: SMTP settings under portal settings (super admin). GET / PATCH /system/smtp/, POST /system/smtp/test/."""

from __future__ import annotations

import smtplib
import ssl
from typing import Any

from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.accounts.permissions import IsSystemAdmin
from apps.audit.services import record_event

from . import email
from .models import SmtpSettings

FIELDS = ("enabled", "host", "port", "security", "username", "from_address")
# Changing where the password goes requires entering it again, so a stored password is never sent to a new server.
_PASSWORD_BOUND = ("host", "port", "username")


class SmtpSettingsSerializer(serializers.ModelSerializer):
    password = serializers.CharField(
        write_only=True, required=False, allow_blank=True, max_length=512, trim_whitespace=False
    )
    clear_password = serializers.BooleanField(write_only=True, required=False, default=False)
    has_password = serializers.SerializerMethodField()
    updated_by = serializers.SerializerMethodField()

    class Meta:
        model = SmtpSettings
        fields = [*FIELDS, "password", "clear_password", "has_password", "updated_at", "updated_by"]
        read_only_fields = ["has_password", "updated_at", "updated_by"]

    def get_has_password(self, obj: SmtpSettings) -> bool:
        return bool(obj.password_ciphertext)

    def get_updated_by(self, obj: SmtpSettings) -> str | None:
        return obj.updated_by.email if obj.updated_by_id else None

    def validate_password(self, value: str) -> str:
        if value and not value.isascii():
            raise ValidationError("Use only ASCII characters; SMTP sign-in cannot send other characters.")
        return value

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        inst = self.instance
        if (
            inst is not None
            and inst.password_ciphertext
            and not attrs.get("password")
            and not attrs.get("clear_password")
        ):
            moved = [k for k in _PASSWORD_BOUND if k in attrs and attrs[k] != getattr(inst, k)]
            if moved:
                raise ValidationError({"password": f"Enter the password again when changing the {', '.join(moved)}."})
        enabled = attrs.get("enabled", inst.enabled if inst else False)
        host = attrs.get("host", inst.host if inst else "")
        sender = attrs.get("from_address", inst.from_address if inst else "")
        if enabled and not (host and sender):
            raise ValidationError({"enabled": "Enter the server and the From address before switching email on."})
        return attrs


def _response(cfg: SmtpSettings) -> Response:
    return Response(SmtpSettingsSerializer(cfg).data)


class SmtpSettingsView(APIView):
    permission_classes = [IsSystemAdmin]

    @extend_schema(responses={200: SmtpSettingsSerializer})
    def get(self, request: Request) -> Response:
        return _response(SmtpSettings.load())

    @extend_schema(request=SmtpSettingsSerializer, responses={200: SmtpSettingsSerializer})
    def patch(self, request: Request) -> Response:
        from apps.integrations.secrets import CredentialStorageUnavailable, encrypt_secret

        cfg = SmtpSettings.load()
        body = SmtpSettingsSerializer(cfg, data=request.data, partial=True)
        body.is_valid(raise_exception=True)
        data = dict(body.validated_data)
        password = data.pop("password", "")
        clear = data.pop("clear_password", False)
        changed = sorted(k for k, v in data.items() if getattr(cfg, k) != v)
        for k, v in data.items():
            setattr(cfg, k, v)
        if password:  # blank keeps the stored password
            try:
                cfg.password_ciphertext = encrypt_secret("smtp", password)
            except CredentialStorageUnavailable as exc:
                raise ValidationError({"password": str(exc)}) from exc
            changed.append("password")
        elif clear and cfg.password_ciphertext:
            cfg.password_ciphertext = ""
            changed.append("password")
        cfg.updated_by = request.user
        cfg.save()
        record_event(
            action="system.smtp_saved",
            outcome="success",
            actor=request.user,
            target_type="smtp_settings",
            target_id="1",
            request=request,
            metadata={"changed": changed, "enabled": cfg.enabled, "host": cfg.host, "security": cfg.security},
        )
        return _response(cfg)


class SmtpTestView(APIView):
    permission_classes = [IsSystemAdmin]
    # The server address is admin-chosen: a rate limit keeps the test from being used to sweep internal ports.
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "smtp_test"

    @extend_schema(
        request=None, responses={200: inline_serializer("SmtpTestResult", {"sent": serializers.BooleanField()})}
    )
    def post(self, request: Request) -> Response:
        from apps.integrations.secrets import CredentialUnavailable

        to = request.user.email
        try:
            email.send_portal_email(
                [to],
                "Odyssey VSA test email",
                "This is a test email from the Odyssey VSA portal. Email is set up correctly.",
            )
        except (email.EmailNotConfigured, CredentialUnavailable) as exc:
            self._audit(request, "failure", type(exc).__name__)
            raise ValidationError({"detail": str(exc)}) from exc
        except (smtplib.SMTPException, ssl.SSLError, ValueError) as exc:
            # Only the error class: server replies can echo user input (never the password, but stay safe).
            reason = type(exc).__name__
            code = getattr(exc, "smtp_code", None)
            self._audit(request, "failure", reason, code)
            hint = f" (server code {code})" if isinstance(code, int) else ""
            raise ValidationError({"detail": f"The test email could not be sent: {reason}{hint}."}) from exc
        except OSError as exc:
            # Refused, timed out and unreachable read the same, so the reply says nothing about other ports or hosts.
            self._audit(request, "failure", type(exc).__name__)
            raise ValidationError(
                {"detail": "The test email could not be sent: the server could not be reached."}
            ) from exc
        except Exception as exc:  # any other failure: still a plain 400 and an audit event
            reason = type(exc).__name__
            self._audit(request, "failure", reason)
            raise ValidationError({"detail": f"The test email could not be sent: {reason}."}) from exc
        self._audit(request, "success", "")
        return Response({"sent": True})

    @staticmethod
    def _audit(request: Request, outcome: str, reason: str, code: Any = None) -> None:
        meta: dict[str, Any] = {"reason": reason} if reason else {}
        if isinstance(code, int):
            meta["smtp_code"] = code
        record_event(
            action="system.smtp_tested",
            outcome=outcome,
            actor=request.user,
            target_type="smtp_settings",
            target_id="1",
            request=request,
            metadata=meta,
        )
