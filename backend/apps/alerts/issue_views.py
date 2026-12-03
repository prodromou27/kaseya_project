"""OPS-01: computed issues for one customer, with per-user acknowledge, snooze and restore (audited)."""

from __future__ import annotations

from typing import Any

from django.utils import timezone
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response

from apps.accounts.roles import Cap
from apps.audit.services import record_event
from apps.customers.views import CustomerScopedMixin

from . import issues


class IssueSerializer(serializers.Serializer):
    key = serializers.CharField()
    category = serializers.ChoiceField(choices=["patching", "health", "placement"])
    title = serializers.CharField()
    devices = serializers.IntegerField()
    since = serializers.DateTimeField()
    link = serializers.CharField()
    action_label = serializers.CharField()
    acknowledged = serializers.BooleanField()
    snoozed_until = serializers.DateTimeField(allow_null=True)


class IssueListSerializer(serializers.Serializer):
    issues = IssueSerializer(many=True)
    computed_at = serializers.DateTimeField()


class IssueKeySerializer(serializers.Serializer):
    key = serializers.ChoiceField(choices=list(issues.DEFINITIONS))


class IssueSnoozeSerializer(IssueKeySerializer):
    days = serializers.IntegerField(min_value=1, max_value=30)


OK = inline_serializer("IssueActionResult", {"key": serializers.CharField(), "state": serializers.CharField()})


class CustomerIssueViewSet(CustomerScopedMixin, viewsets.ViewSet):
    customer_capability = Cap.CUSTOMER_READ

    @extend_schema(responses=IssueListSerializer, summary="Computed issues (dashboard alerts) for this customer")
    def list(self, request: Request, customer_pk: str) -> Response:
        customer = self.get_customer()
        return Response({"issues": issues.compute(customer, request.user), "computed_at": timezone.now()})

    def _act(self, request: Request, serializer_class: type[IssueKeySerializer], event: str) -> Response:
        customer = self.get_customer()
        data = serializer_class(data=request.data)
        data.is_valid(raise_exception=True)
        key = data.validated_data["key"]
        metadata: dict[str, Any] = {"key": key}
        if event == "issue.acknowledged":
            issues.acknowledge(customer, request.user, key)
            state = "acknowledged"
        elif event == "issue.snoozed":
            days = data.validated_data["days"]
            issues.snooze(customer, request.user, key, days)
            metadata["days"] = days
            state = "snoozed"
        else:
            issues.restore(customer, request.user, key)
            state = "restored"
        record_event(
            action=event,
            outcome="success",
            actor=request.user,
            customer=customer,
            target_type="issue",
            target_id=key,
            request=request,
            metadata=metadata,
        )
        return Response({"key": key, "state": state})

    @extend_schema(request=IssueKeySerializer, responses=OK, summary="Acknowledge an issue (for you)")
    @action(detail=False, methods=["post"])
    def acknowledge(self, request: Request, customer_pk: str) -> Response:
        return self._act(request, IssueKeySerializer, "issue.acknowledged")

    @extend_schema(request=IssueSnoozeSerializer, responses=OK, summary="Snooze an issue for 1-30 days (for you)")
    @action(detail=False, methods=["post"])
    def snooze(self, request: Request, customer_pk: str) -> Response:
        return self._act(request, IssueSnoozeSerializer, "issue.snoozed")

    @extend_schema(request=IssueKeySerializer, responses=OK, summary="Show an acknowledged or snoozed issue again")
    @action(detail=False, methods=["post"])
    def restore(self, request: Request, customer_pk: str) -> Response:
        return self._act(request, IssueKeySerializer, "issue.restored")
