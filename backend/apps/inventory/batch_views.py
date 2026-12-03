from django.db.models import Count, Q
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from apps.accounts import scope
from apps.accounts.roles import Cap
from apps.customers.views import CustomerScopedMixin

from . import move_batches
from .models import GroupMoveBatch, GroupMoveBatchItem


class ItemInput(serializers.Serializer):
    asset = serializers.UUIDField(required=False)
    target_group = serializers.UUIDField(required=False)
    proposal = serializers.UUIDField(required=False)


class BatchInput(serializers.Serializer):
    mode = serializers.ChoiceField(choices=["move", "suggest", "execute", "approve", "reject", "verify"])
    origin = serializers.ChoiceField(choices=["manual", "placement"], default="manual")
    reason = serializers.CharField(max_length=1000, allow_blank=True, default="")
    items = serializers.ListField(child=ItemInput(), min_length=1, max_length=5000)

    def validate(self, data):
        if data["origin"] == "placement" and data["mode"] not in ("move", "suggest"):
            raise serializers.ValidationError({"origin": "Placement evidence applies to move or suggest jobs."})
        keys = {"asset", "target_group"} if data["mode"] in ("move", "suggest") else {"proposal"}
        if any(set(item) != keys for item in data["items"]):
            raise serializers.ValidationError(
                {"items": "Provide only the device/destination pair or proposal for this mode."}
            )
        if data["mode"] == "suggest" and len(data["reason"].strip()) < 10:
            raise serializers.ValidationError({"reason": "A suggestion requires at least 10 characters."})
        return data


class BatchItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = GroupMoveBatchItem
        fields = ["id", "asset", "hostname", "target_group", "proposal", "state", "message", "position"]


class BatchSerializer(serializers.ModelSerializer):
    requested_by = serializers.SlugRelatedField(slug_field="email", read_only=True)
    counts = serializers.SerializerMethodField()

    class Meta:
        model = GroupMoveBatch
        fields = [
            "id",
            "mode",
            "origin",
            "reason",
            "state",
            "requested_by",
            "cancel_requested",
            "created_at",
            "started_at",
            "finished_at",
            "error_code",
            "counts",
        ]
        read_only_fields = fields

    def get_counts(self, obj) -> dict[str, int]:
        states = ("pending", "running", "succeeded", "failed", "unknown", "not_run")
        if hasattr(obj, "count_pending"):
            return {state: getattr(obj, f"count_{state}") for state in states if getattr(obj, f"count_{state}")}
        return dict(
            obj.items.filter(customer_id=obj.customer_id).order_by().values_list("state").annotate(n=Count("id"))
        )


class GroupMoveBatchViewSet(
    CustomerScopedMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet
):
    serializer_class = BatchSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return GroupMoveBatch.objects.none()
        return (
            GroupMoveBatch.objects.filter(customer=self.get_customer())
            .select_related("requested_by")
            .annotate(
                **{
                    f"count_{state}": Count("items", filter=Q(items__state=state))
                    for state in ("pending", "running", "succeeded", "failed", "unknown", "not_run")
                }
            )
            .order_by("-created_at", "id")
        )

    @extend_schema(request=BatchInput, responses={202: BatchSerializer})
    def create(self, request, **kwargs):
        customer = self.get_customer()
        if not any(
            scope.has_customer_capability(request.user, customer.id, cap)
            for cap in (Cap.CUSTOMER_PROPOSE_MOVE, Cap.CUSTOMER_APPROVE_MOVE)
        ):
            raise PermissionDenied()
        data = BatchInput(data=request.data)
        data.is_valid(raise_exception=True)
        if not scope.has_customer_capability(
            request.user, customer.id, move_batches.capability(data.validated_data["mode"])
        ):
            raise PermissionDenied()
        batch = move_batches.create(customer, request.user, **data.validated_data)
        batch.refresh_from_db()
        return Response(BatchSerializer(batch).data, status=status.HTTP_202_ACCEPTED)

    @extend_schema(request=None, responses=BatchSerializer)
    @action(detail=True, methods=["post"])
    def cancel(self, request, **kwargs):
        batch = self.get_object()
        if batch.requested_by_id != request.user.id and not scope.has_customer_capability(
            request.user, batch.customer_id, Cap.CUSTOMER_APPROVE_MOVE
        ):
            raise PermissionDenied()
        return Response(BatchSerializer(move_batches.cancel(batch, request.user)).data)

    @extend_schema(responses=BatchItemSerializer(many=True))
    @action(detail=True, methods=["get"])
    def items(self, request, **kwargs):
        batch = self.get_object()
        page = self.paginate_queryset(batch.items.filter(customer_id=batch.customer_id))
        return self.get_paginated_response(BatchItemSerializer(page, many=True).data)
