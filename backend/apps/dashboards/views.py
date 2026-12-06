"""DSH-01: ``/customers/{id}/dashboards/``. Read: own, shared and pinned. Change: owner with the manage cap. Pin:
the pin cap, shared dashboards only. Every change audited (never the widget settings)."""

from __future__ import annotations

from typing import Any

from django.db.models import Q, QuerySet
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.request import Request
from rest_framework.response import Response

from apps.accounts.roles import Cap
from apps.audit.services import record_event
from apps.customers.views import CustomerScopedMixin

from . import widgets
from .models import Dashboard


def departed(user: Any) -> bool:
    """The account was deactivated or deleted (anonymised, USR-03)."""
    return not user.is_active or user.deleted_at is not None


class DashboardSerializer(serializers.ModelSerializer):
    widgets = serializers.JSONField(required=False)
    filters = serializers.JSONField(required=False)
    is_mine = serializers.SerializerMethodField()
    can_edit = serializers.SerializerMethodField()
    can_delete = serializers.SerializerMethodField()
    owner_name = serializers.SerializerMethodField()

    class Meta:
        model = Dashboard
        fields = [
            "id",
            "name",
            "visibility",
            "pinned",
            "widgets",
            "filters",
            "is_mine",
            "can_delete",
            "can_edit",
            "owner_name",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "pinned",
            "is_mine",
            "can_delete",
            "can_edit",
            "owner_name",
            "created_at",
            "updated_at",
        ]

    def _user(self) -> Any:
        return self.context["request"].user

    def get_is_mine(self, obj: Dashboard) -> bool:
        return obj.owner_id == self._user().pk

    def get_can_edit(self, obj: Dashboard) -> bool:
        return obj.owner_id == self._user().pk and Cap.CUSTOMER_DASHBOARDS_MANAGE in self.context.get("caps", ())

    def get_can_delete(self, obj: Dashboard) -> bool:
        caps = self.context.get("caps", ())
        if Cap.CUSTOMER_DASHBOARDS_MANAGE not in caps:
            return False
        return obj.owner_id == self._user().pk or (departed(obj.owner) and Cap.CUSTOMER_DASHBOARDS_PIN in caps)

    def get_owner_name(self, obj: Dashboard) -> str:
        return obj.owner.display_name or obj.owner.email

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        customer = self.context["customer"]
        owner = self.instance.owner if self.instance is not None else self._user()
        visibility = attrs.get("visibility") or getattr(self.instance, "visibility", Dashboard.Visibility.PRIVATE)
        current = self.instance.widgets if self.instance is not None else []
        attrs["widgets"] = widgets.clean(customer, owner, visibility, attrs.get("widgets", current), existing=current)
        if "filters" in attrs or self.instance is None:
            attrs["filters"] = widgets.clean_filters(customer, attrs.get("filters"))
        return attrs


class CustomerDashboardViewSet(CustomerScopedMixin, viewsets.ModelViewSet):
    serializer_class = DashboardSerializer
    pagination_class = None
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    @property
    def customer_capability(self) -> str:  # type: ignore[override]
        act = getattr(self, "action", None)
        if act in ("create", "partial_update", "update", "destroy"):
            return Cap.CUSTOMER_DASHBOARDS_MANAGE
        if act in ("pin", "unpin"):
            return Cap.CUSTOMER_DASHBOARDS_PIN
        return Cap.CUSTOMER_READ

    def get_serializer_context(self) -> dict[str, Any]:
        from apps.accounts.scope import capabilities_for_customer

        ctx = super().get_serializer_context()
        if "customer_pk" in self.kwargs and not getattr(self, "swagger_fake_view", False):
            customer = self.get_customer()
            ctx["customer"] = customer
            ctx["caps"] = capabilities_for_customer(self.request.user, customer.id)
        return ctx

    def get_queryset(self) -> QuerySet[Dashboard]:
        if getattr(self, "swagger_fake_view", False):
            return Dashboard.objects.none()
        return (
            Dashboard.objects.filter(customer=self.get_customer())
            .filter(Q(owner=self.request.user) | Q(visibility=Dashboard.Visibility.SHARED) | Q(pinned=True))
            .select_related("owner")
        )

    def get_object(self) -> Dashboard:
        obj = super().get_object()
        changing = self.action in ("update", "partial_update", "destroy")
        takeover = self.action == "destroy" and self._may_remove_orphan(obj)
        if changing and obj.owner_id != self.request.user.pk and not takeover:
            raise PermissionDenied("Only the owner can change this dashboard.")
        return obj

    def _may_remove_orphan(self, obj: Dashboard) -> bool:
        """A departed owner's shared dashboard can be deleted (not edited) by someone who may pin dashboards."""
        from apps.accounts.scope import has_customer_capability

        return departed(obj.owner) and has_customer_capability(
            self.request.user, obj.customer_id, Cap.CUSTOMER_DASHBOARDS_PIN
        )

    def _audit(self, action_name: str, d: Dashboard) -> None:
        record_event(
            action=f"dashboard.{action_name}",
            outcome="success",
            actor=self.request.user,
            customer=d.customer,
            target_type="dashboard",
            target_id=str(d.id),
            request=self.request,
            metadata={"name": d.name, "visibility": d.visibility},
        )

    def perform_create(self, serializer: DashboardSerializer) -> None:
        self._audit("created", serializer.save(customer=self.get_customer(), owner=self.request.user))

    def perform_update(self, serializer: DashboardSerializer) -> None:
        private = serializer.validated_data.get("visibility") == Dashboard.Visibility.PRIVATE
        # A private dashboard is never pinned for everyone: unpinned in the same save.
        self._audit("updated", serializer.save(**({"pinned": False} if private else {})))

    def perform_destroy(self, instance: Dashboard) -> None:
        self._audit("deleted", instance)
        instance.delete()

    def _set_pinned(self, value: bool) -> Response:
        d = self.get_object()
        if value and d.visibility != Dashboard.Visibility.SHARED:
            raise ValidationError({"detail": "Share the dashboard with the team before pinning it."})
        d.pinned = value
        d.save(update_fields=["pinned", "updated_at"])
        self._audit("pinned" if value else "unpinned", d)
        return Response(self.get_serializer(d).data)

    @extend_schema(request=None, responses={200: DashboardSerializer})
    @action(detail=True, methods=["post"])
    def pin(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return self._set_pinned(True)

    @extend_schema(request=None, responses={200: DashboardSerializer})
    @action(detail=True, methods=["post"])
    def unpin(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return self._set_pinned(False)
