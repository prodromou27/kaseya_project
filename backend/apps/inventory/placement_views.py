"""GMP-01 API: group moves proposed from device custom fields (see ``placement``).

``/customers/{id}/group-placement/``
  ``GET  plan/``            every device with the group its custom fields point to (records and sends nothing)
  ``GET  rule/`` / ``POST``  which approved custom fields hold the site and the group (saved per customer)
  ``GET  aliases/`` / ``POST``
  ``DELETE group-placement-aliases/{id}/``  values mapped once to a site or group whose name differs
  ``POST script/``          the stand-alone move script for the chosen devices (token never written into it)

Moves themselves use ``group-moves/move-now/`` (administrators) or a suggestion, one device at a time.
"""

from __future__ import annotations

from typing import Any

from django.http import HttpResponse
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response

from apps.accounts.roles import Cap
from apps.audit.services import record_event
from apps.customers.views import CustomerScopedMixin

from . import move_script, placement
from .models import PlacementAlias


class RuleInput(serializers.Serializer):
    site_field = serializers.CharField(max_length=120)
    group_field = serializers.CharField(max_length=120, required=False, allow_blank=True)


class AliasInput(serializers.Serializer):
    kind = serializers.ChoiceField(choices=PlacementAlias.Kind.choices)
    value = serializers.CharField(max_length=255, allow_blank=True, help_text="Site value (pair: may be empty)")
    group_value = serializers.CharField(max_length=255, required=False, allow_blank=True, help_text="Pair: group value")
    instance = serializers.UUIDField()
    target = serializers.CharField(
        max_length=64, help_text="Site: the VSA X site ID. Group and pair: the group's portal ID."
    )
    site = serializers.CharField(max_length=64, required=False, allow_blank=True, help_text="Group aliases: site ID")


class ScriptInput(serializers.Serializer):
    moves = serializers.ListField(child=serializers.DictField(child=serializers.CharField()), max_length=5000)


def _alias(a: PlacementAlias) -> dict[str, Any]:
    return {
        "id": str(a.id),
        "kind": a.kind,
        "value": a.value,
        "group_value": a.group_value,
        "instance": str(a.integration_instance_id),
        "site": a.site_external_id,
        "target": a.target_external_id,
        "target_name": a.target_name,
        "created_at": a.created_at.isoformat(),
    }


class PlacementViewSet(CustomerScopedMixin, viewsets.ViewSet):
    def get_customer(self) -> Any:
        writes = self.request.method not in ("GET", "HEAD", "OPTIONS")
        self.customer_capability = {
            "plan": Cap.CUSTOMER_PROPOSE_MOVE,
            "script": Cap.CUSTOMER_APPROVE_MOVE,
            "rule": Cap.CUSTOMER_APPROVE_MOVE if writes else Cap.CUSTOMER_READ,
            "aliases": Cap.CUSTOMER_APPROVE_MOVE if writes else Cap.CUSTOMER_READ,
        }.get(getattr(self, "action", "") or "", Cap.CUSTOMER_READ)
        return super().get_customer()

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    @action(detail=False, methods=["get"])
    def plan(self, request: Any, **kwargs: Any) -> Response:
        return Response(placement.plan(self.get_customer(), request.user))

    @extend_schema(
        parameters=[
            OpenApiParameter("page", int),
            OpenApiParameter("page_size", int),
            OpenApiParameter("placement", str, description="'wrong': only devices the custom-field rule would move"),
        ],
        responses={200: OpenApiTypes.OBJECT},
    )
    @action(detail=False, methods=["get"])
    def compare(self, request: Any, **kwargs: Any) -> Response:
        """PLC-01: placement evidence per device (subnet > custom field > name); accepts the device filters."""
        from rest_framework.settings import api_settings

        from . import placement_compare
        from .population import narrow
        from .queries import current_observations

        customer = self.get_customer()
        qs = narrow(customer, current_observations(customer.id), request.query_params).select_related(
            "generation", "asset"
        )
        if wanted := request.query_params.get("placement", ""):
            if wanted != "wrong":
                raise ValidationError({"placement": "Only 'wrong' (custom fields point to another group)."})
            moving = placement_compare.moving_assets(customer)
            if moving is None:
                raise ValidationError({"placement": "No placement rule is saved."})
            qs = qs.filter(asset_id__in=moving)
        paginator = api_settings.DEFAULT_PAGINATION_CLASS()
        page = paginator.paginate_queryset(qs.order_by("hostname", "asset_id"), request, view=self)
        response = paginator.get_paginated_response(placement_compare.compare(customer, list(page or [])))
        rule = placement.PlacementRule.objects.filter(customer=customer).first()
        response.data["rule"] = {"site_field": rule.site_field, "group_field": rule.group_field} if rule else None
        response.data["note"] = placement_compare.NOTE
        return response

    @extend_schema(request=RuleInput, responses={200: OpenApiTypes.OBJECT})
    @action(detail=False, methods=["get", "post"])
    def rule(self, request: Any, **kwargs: Any) -> Response:
        customer = self.get_customer()
        if request.method == "POST":
            data = RuleInput(data=request.data)
            data.is_valid(raise_exception=True)
            rule = placement.save_rule(
                customer, request.user, data.validated_data["site_field"], data.validated_data.get("group_field", "")
            )
            record_event(
                action="group_move.placement_rule_saved",
                outcome="success",
                actor=request.user,
                customer=customer,
                target_type="placement_rule",
                target_id=str(customer.id),
                request=request,
                metadata={"site_field": rule.site_field, "group_field": rule.group_field},
            )
        return Response(placement.rule_payload(customer))

    @extend_schema(request=AliasInput, responses={200: OpenApiTypes.OBJECT})
    @action(detail=False, methods=["get", "post"])
    def aliases(self, request: Any, **kwargs: Any) -> Response:
        customer = self.get_customer()
        if request.method == "POST":
            data = AliasInput(data=request.data)
            data.is_valid(raise_exception=True)
            v = data.validated_data
            group_value = (v.get("group_value") or "").strip() if v["kind"] == PlacementAlias.Kind.PAIR else ""
            if v["kind"] == PlacementAlias.Kind.PAIR:
                if not placement.key(v["value"]) and not placement.key(group_value):
                    raise ValidationError({"value": "Enter the site value, the group value or both."})
                value_key = placement.pair_key(v["value"], group_value)
            else:
                value_key = placement.key(v["value"])
                if not value_key:
                    raise ValidationError({"value": "Enter the custom field value."})
            site = (v.get("site") or "").strip() if v["kind"] == PlacementAlias.Kind.GROUP else ""
            if v["kind"] == PlacementAlias.Kind.GROUP and not site:
                raise ValidationError({"site": "A group mapping belongs to one site."})
            target, name = placement.alias_target(customer, v["instance"], v["kind"], v["target"].strip(), site)
            alias, created = PlacementAlias.objects.update_or_create(
                customer=customer,
                integration_instance_id=v["instance"],
                kind=v["kind"],
                site_external_id=site,
                value_key=value_key,
                defaults={
                    "value": v["value"].strip(),
                    "group_value": group_value,
                    "target_external_id": target,
                    "target_name": name,
                    "created_by": request.user,
                },
            )
            record_event(
                action="group_move.placement_alias_saved",
                outcome="success",
                actor=request.user,
                customer=customer,
                target_type="placement_alias",
                target_id=str(alias.id),
                request=request,
                metadata={
                    "kind": alias.kind,
                    "value": alias.value,
                    "group_value": alias.group_value,
                    "target": name,
                    "created": created,
                },
            )
            return Response(_alias(alias), status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)
        return Response({"aliases": [_alias(a) for a in PlacementAlias.objects.filter(customer=customer)]})

    @extend_schema(request=ScriptInput, responses={200: OpenApiTypes.BINARY})
    @action(detail=False, methods=["post"])
    def script(self, request: Any, **kwargs: Any) -> HttpResponse:
        """The move script for the chosen devices, each to its own group. Every choice is checked against a fresh plan
        (the proposed group, or one of the row's site groups); the API token is never written into the file."""
        from .models import GroupNode

        customer = self.get_customer()
        data = ScriptInput(data=request.data)
        data.is_valid(raise_exception=True)
        chosen = placement.chosen_moves(customer, data.validated_data["moves"])
        if not chosen:
            raise ValidationError({"moves": "None of these devices can be moved now. Check the list again."})
        if len({r["instance"] for r in chosen}) > 1:
            raise ValidationError({"moves": "Choose devices of one VSA X source at a time."})
        nodes = {
            str(g.id): g
            for g in GroupNode.objects.filter(
                customer=customer, pk__in=[r["target_group"] for r in chosen]
            ).select_related("generation__integration_instance")
        }
        rows = [
            {
                **r,
                "status": "move",
                "group_id": nodes[r["target_group"]].external_id,
                "group_name": nodes[r["target_group"]].name or nodes[r["target_group"]].external_id,
            }
            for r in chosen
            if r["target_group"] in nodes
        ]
        first = nodes[rows[0]["target_group"]]
        result = {"target": {"external_id": first.external_id, "name": first.name}, "rows": rows}
        body = move_script.render_for(first.generation.integration_instance.base_url, result)
        record_event(
            action="group_move.placement_script_exported",
            outcome="success",
            actor=request.user,
            customer=customer,
            target_type="customer",
            target_id=str(customer.id),
            request=request,
            metadata={"devices": len(rows), "groups": len({r["group_id"] for r in rows})},
        )
        stamp = timezone.now().strftime("%Y%m%d-%H%M")
        resp = HttpResponse(body, content_type="text/x-python; charset=utf-8")
        resp["Content-Disposition"] = f'attachment; filename="move-devices-{stamp}.py"'
        resp["X-Content-Type-Options"] = "nosniff"
        return resp


class PlacementAliasViewSet(CustomerScopedMixin, viewsets.ViewSet):
    """``DELETE /customers/{id}/group-placement-aliases/{alias id}/``; listing and saving are under
    ``group-placement/aliases/``."""

    customer_capability = Cap.CUSTOMER_APPROVE_MOVE

    @extend_schema(
        request=None,
        responses={204: None},
        parameters=[OpenApiParameter("id", OpenApiTypes.UUID, OpenApiParameter.PATH, description="Mapping ID")],
    )
    def destroy(self, request: Any, pk: str | None = None, **kwargs: Any) -> Response:
        customer = self.get_customer()
        try:
            alias_uuid = serializers.UUIDField().run_validation(pk)
        except serializers.ValidationError as exc:
            raise NotFound() from exc
        alias = PlacementAlias.objects.filter(customer=customer, pk=alias_uuid).first()
        if alias is None:
            raise NotFound()
        record_event(
            action="group_move.placement_alias_deleted",
            outcome="success",
            actor=request.user,
            customer=customer,
            target_type="placement_alias",
            target_id=str(alias.id),
            request=request,
            metadata={
                "kind": alias.kind,
                "value": alias.value,
                "group_value": alias.group_value,
                "target": alias.target_name,
            },
        )
        alias.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
