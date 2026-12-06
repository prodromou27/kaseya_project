from __future__ import annotations

import logging
import time
from typing import Any

from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.db import IntegrityError, transaction
from django.db.models import Prefetch, ProtectedError, RestrictedError
from django.http import HttpResponseRedirect
from django.middleware.csrf import get_token
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.audit.services import record_event
from apps.core.errors import error_body
from apps.customers.models import CustomerMembership

from . import scope
from .authentication import SessionAuthentication401
from .middleware import AUTH_AT_SESSION_KEY
from .models import PermissionSet, Role, User
from .oidc import OIDCClient, OIDCError, provision_user
from .permissions import IsSystemAdmin
from .roles import SUPER_ADMIN
from .serializers import LoginSerializer, PermissionSetSerializer, RoleSerializer, UserSerializer, me_payload

logger = logging.getLogger("portal.auth")


def _start_session(request: Request, user: User, method: str) -> None:
    login(request._request, user, backend="django.contrib.auth.backends.ModelBackend")  # rotates session key
    request.session[AUTH_AT_SESSION_KEY] = time.time()
    request.session["okp_auth_method"] = method


class AuthConfigView(APIView):
    """Public: which login methods are enabled. Also issues the CSRF cookie for the SPA."""

    authentication_classes: list = []
    permission_classes = [AllowAny]
    public_endpoint = True

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request: Request) -> Response:
        get_token(request._request)
        return Response({"local_login_enabled": settings.LOCAL_LOGIN_ENABLED, "oidc_enabled": settings.OIDC["ENABLED"]})


class LocalLoginView(APIView):
    """Local password login — bootstrap/dev only (SECURITY.md §2). CSRF-protected and rate limited."""

    authentication_classes: list = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"
    public_endpoint = True

    @extend_schema(request=LoginSerializer, responses={200: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT})
    def post(self, request: Request) -> Response:
        SessionAuthentication401().enforce_csrf(request)
        if not settings.LOCAL_LOGIN_ENABLED:
            raise PermissionDenied("Local login is disabled. Use single sign-on.")
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"].strip().lower()
        user = authenticate(request._request, username=email, password=serializer.validated_data["password"])
        if user is None or user.auth_source != User.AuthSource.LOCAL:
            record_event(
                action="auth.login",
                outcome="failure",
                actor_label=email,
                target_type="user",
                request=request,
                metadata={"method": "local"},
            )
            return Response(
                error_body("invalid_credentials", "Invalid email or password."), status=status.HTTP_400_BAD_REQUEST
            )
        _start_session(request, user, "local")
        record_event(
            action="auth.login",
            outcome="success",
            actor=user,
            target_type="user",
            target_id=str(user.id),
            request=request,
            metadata={"method": "local"},
        )
        return Response(me_payload(user, scope.membership_capabilities(user)))


class LogoutView(APIView):
    @extend_schema(request=None, responses={204: None})
    def post(self, request: Request) -> Response:
        user = request.user
        record_event(action="auth.logout", outcome="success", actor=user, request=request)
        logout(request._request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request: Request) -> Response:
        return Response(me_payload(request.user, scope.membership_capabilities(request.user)))


class PreferencesView(APIView):
    """FRM-01: the signed-in user's own display preferences. Only ``theme`` (light | dark) is accepted."""

    @extend_schema(
        request=inline_serializer("PreferencesInput", {"theme": serializers.ChoiceField(choices=["light", "dark"])}),
        responses={200: OpenApiTypes.OBJECT},
    )
    def patch(self, request: Request) -> Response:
        theme = request.data.get("theme") if isinstance(request.data, dict) else None
        if theme not in ("light", "dark"):
            raise ValidationError({"theme": "Choose light or dark."})
        user = request.user
        prefs = dict(user.preferences) if isinstance(user.preferences, dict) else {}
        prefs["theme"] = theme
        user.preferences = prefs
        user.save(update_fields=["preferences", "updated_at"])
        return Response(me_payload(user, scope.membership_capabilities(user)))


class OIDCLoginView(APIView):
    authentication_classes: list = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"
    public_endpoint = True

    @extend_schema(responses={302: None})
    def get(self, request: Request) -> HttpResponseRedirect:
        if not settings.OIDC["ENABLED"]:
            raise PermissionDenied("Single sign-on is not configured.")
        try:
            url = OIDCClient(settings.OIDC).begin(request.session)
        except OIDCError as exc:
            logger.warning("oidc_begin_failed", extra={"oidc_error": exc.code})
            return HttpResponseRedirect("/login?error=sso_unavailable")
        return HttpResponseRedirect(url)


class OIDCCallbackView(APIView):
    authentication_classes: list = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"
    public_endpoint = True

    @extend_schema(responses={302: None})
    def get(self, request: Request) -> HttpResponseRedirect:
        if not settings.OIDC["ENABLED"]:
            raise PermissionDenied("Single sign-on is not configured.")
        params: dict[str, Any] = {k: request.query_params.get(k, "") for k in ("code", "state", "error")}
        try:
            claims = OIDCClient(settings.OIDC).complete(request.session, params)
            user = provision_user(claims, settings.OIDC)
        except OIDCError as exc:
            record_event(
                action="auth.login",
                outcome="failure",
                target_type="user",
                request=request,
                metadata={"method": "oidc", "reason": exc.code},
            )
            return HttpResponseRedirect(f"/login?error={exc.code}")
        _start_session(request, user, "oidc")
        record_event(
            action="auth.login",
            outcome="success",
            actor=user,
            target_type="user",
            target_id=str(user.id),
            request=request,
            metadata={"method": "oidc", "amr": claims.get("amr")},
        )
        return HttpResponseRedirect(settings.OIDC["POST_LOGIN_REDIRECT"])


class RoleViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    permission_classes = [IsAuthenticated]
    serializer_class = RoleSerializer
    queryset = Role.objects.all()
    pagination_class = None


class UserViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    """System user administration (super admin only). Users are deactivated, never deleted (audit history)."""

    permission_classes = [IsSystemAdmin]
    serializer_class = UserSerializer
    queryset = (
        User.objects.filter(deleted_at__isnull=True)
        .select_related("global_role", "permission_set")
        .prefetch_related(
            Prefetch("memberships", queryset=CustomerMembership.objects.select_related("customer", "role"))
        )
    )
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self) -> Any:
        qs = super().get_queryset()
        search = self.request.query_params.get("search", "").strip()[:100]
        if search:
            qs = qs.filter(email__icontains=search)
        return qs

    def perform_create(self, serializer: UserSerializer) -> None:
        if not settings.LOCAL_LOGIN_ENABLED:
            raise ValidationError({"detail": "Local accounts are disabled; users are provisioned through SSO."})
        user = serializer.save()
        record_event(
            action="user.created",
            outcome="success",
            actor=self.request.user,
            target_type="user",
            target_id=str(user.id),
            request=self.request,
            metadata={"email": user.email, "global_role": user.global_role.key if user.global_role_id else None},
        )

    def perform_update(self, serializer: UserSerializer) -> None:
        target: User = serializer.instance
        changes = {k: v for k, v in serializer.validated_data.items() if k != "password"}
        if target.pk == self.request.user.pk and (
            changes.get("is_active") is False or ("global_role" in changes and changes["global_role"] is None)
        ):
            raise ValidationError({"detail": "You cannot deactivate or demote your own account."})
        role = changes.get("global_role", target.global_role)
        removes_super_admin = target.is_super_admin and (
            changes.get("is_active") is False or role is None or role.key != SUPER_ADMIN
        )
        with transaction.atomic():
            if removes_super_admin:
                _lock_super_admins()
                if is_last_active_super_admin(target):
                    raise ValidationError({"detail": "This is the last active super administrator; keep at least one."})
            user = serializer.save()
        scope.invalidate_cache(user)
        record_event(
            action="user.updated",
            outcome="success",
            actor=self.request.user,
            target_type="user",
            target_id=str(user.id),
            request=self.request,
            metadata={
                "changed": sorted(changes.keys()) + (["password"] if "password" in serializer.validated_data else []),
                "is_active": user.is_active,
                "global_role": user.global_role.key if user.global_role_id else None,
            },
        )

    @extend_schema(
        request=None,
        responses={
            200: inline_serializer("UserDeleted", {"mode": serializers.CharField(help_text="removed or anonymised")})
        },
    )
    @action(detail=True, methods=["post"], url_path="delete")
    def delete_user(self, request: Request, pk: str | None = None) -> Response:
        """USR-03: remove the account, or anonymise it when history (audit, approvals) refers to it."""
        target: User = self.get_object()
        if target.pk == request.user.pk:
            raise ValidationError({"detail": "You cannot delete your own account."})
        target_id = str(target.pk)
        mode = "removed"
        with transaction.atomic():
            _lock_super_admins()
            target.refresh_from_db(fields=["global_role", "is_active"])
            if is_last_active_super_admin(target):
                raise ValidationError({"detail": "This is the last active super administrator; it cannot be deleted."})
            try:
                with transaction.atomic():
                    target.delete()
            except (ProtectedError, RestrictedError, IntegrityError):
                mode = "anonymised"
                anonymise_user(target)
        record_event(
            action="user.deleted",
            outcome="success",
            actor=request.user,
            target_type="user",
            target_id=target_id,
            request=request,
            metadata={"mode": mode},
        )
        return Response({"mode": mode})


def _lock_super_admins() -> None:
    """Lock the active super administrators until the transaction ends, so two requests that each remove one cannot
    both pass the "last one" check (the second waits for the first and then sees its result)."""
    list(
        User.objects.select_for_update(of=("self",))
        .filter(global_role__key=SUPER_ADMIN, is_active=True, deleted_at__isnull=True)
        .values_list("pk", flat=True)
    )


def is_last_active_super_admin(user: User) -> bool:
    if not user.is_super_admin:
        return False
    return not (
        User.objects.filter(global_role__key=SUPER_ADMIN, is_active=True, deleted_at__isnull=True)
        .exclude(pk=user.pk)
        .exists()
    )


def anonymise_user(user: User) -> None:
    """Strip personal data but keep the row so audit events and approvals keep their actor link."""
    with transaction.atomic():
        user.email = f"deleted-{user.pk}@deleted.invalid"
        user.display_name = f"Deleted user #{str(user.pk)[:8]}"
        user.is_active = False
        user.set_unusable_password()
        user.oidc_issuer = None
        user.oidc_subject = None
        user.auth_source = User.AuthSource.LOCAL
        user.preferences = {}
        user.permission_set = None
        user.permission_overrides = {}
        user.global_role = None
        user.deleted_at = timezone.now()
        user.save()
        CustomerMembership.objects.filter(user=user, is_active=True).update(is_active=False, revoked_at=timezone.now())
    scope.invalidate_cache(user)


class PermissionSetViewSet(viewsets.ModelViewSet):
    """USR-03: saved permission sets (super administrators). Built-in sets can be edited, not deleted."""

    permission_classes = [IsSystemAdmin]
    serializer_class = PermissionSetSerializer
    queryset = PermissionSet.objects.all()
    pagination_class = None
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def _audit(self, action_name: str, obj: PermissionSet, **extra: Any) -> None:
        record_event(
            action=f"permission_set.{action_name}",
            outcome="success",
            actor=self.request.user,
            target_type="permission_set",
            target_id=str(obj.pk),
            request=self.request,
            metadata={"name": obj.name, **extra},
        )

    def perform_create(self, serializer: PermissionSetSerializer) -> None:
        obj = serializer.save(updated_by=self.request.user)
        self._audit("created", obj, levels=obj.levels)

    def perform_update(self, serializer: PermissionSetSerializer) -> None:
        before = dict(serializer.instance.levels or {})
        obj = serializer.save(updated_by=self.request.user)
        after = obj.levels or {}
        changed = sorted(k for k in set(before) | set(after) if before.get(k, "view") != after.get(k, "view"))
        self._audit("updated", obj, changed_features=changed)

    def perform_destroy(self, instance: PermissionSet) -> None:
        if instance.builtin:
            raise ValidationError({"detail": "Built-in permission sets cannot be deleted."})
        in_use = instance.users.count()
        if in_use:
            inactive = instance.users.filter(is_active=False).count()
            note = f" ({inactive} inactive)" if inactive else ""
            raise ValidationError(
                {
                    "detail": f"{in_use} user{'s use' if in_use != 1 else ' uses'} this set{note}; "
                    "move them to another set first."
                }
            )
        self._audit("deleted", instance)
        instance.delete()
