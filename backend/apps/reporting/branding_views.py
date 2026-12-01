"""RPT-02 API: portal report branding (super administrators) and a customer's report logo (customer administrators).

* ``GET/PATCH /api/v1/report-branding/`` - company name, accent colour, footer text;
* ``GET/PUT/DELETE /api/v1/report-branding/logo/`` - the portal logo (GET for any signed-in user: it is shown on
  their reports' previews and is not customer data);
* ``GET/PUT/DELETE /api/v1/customers/{id}/report-logo/`` - the customer's logo (read: customer readers; change:
  customer administrators).

Uploads are re-encoded by ``branding.clean_logo`` (PNG/JPEG only, metadata removed) and served as ``image/png`` with
``nosniff``; the original file is never stored.
"""

from __future__ import annotations

from typing import Any

from django.http import HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsSystemAdmin
from apps.accounts.roles import Cap
from apps.audit.services import record_event
from apps.customers.views import CustomerScopedMixin

from .branding import DEFAULT_ACCENT, DEFAULT_COMPANY, HEX, LogoError, clean_logo
from .models import CustomerReportLogo, ReportBranding


def _png(data: bytes) -> HttpResponse:
    response = HttpResponse(bytes(data), content_type="image/png")
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, no-cache"
    response["Content-Security-Policy"] = "default-src 'none'; sandbox"
    return response


def _upload(request: Request) -> bytes:
    upload = request.FILES.get("file")
    if upload is None:
        raise ValidationError({"file": "Choose a PNG or JPEG file."})
    try:
        return clean_logo(upload.read(2 * 1024 * 1024 + 1))
    except LogoError as exc:
        raise ValidationError({"file": str(exc)}) from exc


class BrandingSerializer(serializers.ModelSerializer):
    has_logo = serializers.SerializerMethodField()
    updated_by = serializers.SlugRelatedField(slug_field="email", read_only=True)

    class Meta:
        model = ReportBranding
        fields = ["company_name", "accent_color", "footer_text", "has_logo", "updated_by", "updated_at"]
        read_only_fields = ["has_logo", "updated_by", "updated_at"]

    def get_has_logo(self, obj: ReportBranding) -> bool:
        return bool(obj.logo)

    def validate_accent_color(self, value: str) -> str:
        if not HEX.match(value or ""):
            raise serializers.ValidationError("Use a colour like #1E3A5F.")
        return value.upper()


def _branding() -> ReportBranding:
    brand, _ = ReportBranding.objects.get_or_create(key="default", defaults={"accent_color": DEFAULT_ACCENT})
    return brand


class ReportBrandingView(APIView):
    permission_classes = [IsSystemAdmin]

    @extend_schema(responses={200: BrandingSerializer})
    def get(self, request: Request) -> Response:
        data = BrandingSerializer(_branding()).data
        return Response({**data, "default_company_name": DEFAULT_COMPANY})

    @extend_schema(request=BrandingSerializer, responses={200: BrandingSerializer})
    def patch(self, request: Request) -> Response:
        brand = _branding()
        body = BrandingSerializer(brand, data=request.data, partial=True)
        body.is_valid(raise_exception=True)
        before = {k: getattr(brand, k) for k in ("company_name", "accent_color", "footer_text")}
        brand = body.save(updated_by=request.user)
        record_event(
            action="report_branding.updated",
            outcome="success",
            actor=request.user,
            target_type="report_branding",
            target_id="default",
            request=request,
            metadata={"before": before, "after": {k: getattr(brand, k) for k in before}},
        )
        return Response({**BrandingSerializer(brand).data, "default_company_name": DEFAULT_COMPANY})


class ReportBrandingLogoView(APIView):
    parser_classes = (MultiPartParser, FormParser, JSONParser)

    def get_permissions(self) -> list[Any]:
        return [IsAuthenticated()] if self.request.method == "GET" else [IsSystemAdmin()]

    @extend_schema(responses={200: OpenApiTypes.BINARY})
    def get(self, request: Request) -> HttpResponse:
        brand = ReportBranding.objects.filter(key="default").first()
        if brand is None or not brand.logo:
            raise NotFound("No logo.")
        return _png(brand.logo)

    @extend_schema(request={"multipart/form-data": OpenApiTypes.OBJECT}, responses={200: BrandingSerializer})
    def put(self, request: Request) -> Response:
        data = _upload(request)
        brand = _branding()
        brand.logo, brand.updated_by = data, request.user
        brand.save(update_fields=["logo", "updated_by", "updated_at"])
        record_event(
            action="report_branding.logo_updated",
            outcome="success",
            actor=request.user,
            target_type="report_branding",
            target_id="default",
            request=request,
            metadata={"bytes": len(data)},
        )
        return Response(BrandingSerializer(brand).data)

    @extend_schema(request={"multipart/form-data": OpenApiTypes.OBJECT}, responses={200: BrandingSerializer})
    def post(self, request: Request) -> Response:
        """Same as PUT (browsers upload with POST)."""
        return self.put(request)

    @extend_schema(responses={204: None})
    def delete(self, request: Request) -> Response:
        brand = _branding()
        brand.logo, brand.updated_by = None, request.user
        brand.save(update_fields=["logo", "updated_by", "updated_at"])
        record_event(
            action="report_branding.logo_removed",
            outcome="success",
            actor=request.user,
            target_type="report_branding",
            target_id="default",
            request=request,
        )
        return Response(status=204)


class CustomerReportLogoView(CustomerScopedMixin, APIView):
    parser_classes = (MultiPartParser, FormParser, JSONParser)

    def initial(self, request: Request, *args: Any, **kwargs: Any) -> None:
        # Readers see the logo on their reports; customer administrators change it.
        self.customer_capability = Cap.CUSTOMER_READ if request.method == "GET" else Cap.CUSTOMER_MANAGE_MEMBERS
        super().initial(request, *args, **kwargs)

    @extend_schema(responses={200: OpenApiTypes.BINARY})
    def get(self, request: Request, **kwargs: Any) -> HttpResponse:
        logo = CustomerReportLogo.objects.filter(customer=self.get_customer()).first()
        if request.query_params.get("meta") == "1":
            return Response(
                {"has_logo": logo is not None, "updated_at": logo.updated_at if logo else None}  # type: ignore[return-value]
            )
        if logo is None:
            raise NotFound("No logo.")
        return _png(logo.logo)

    @extend_schema(request={"multipart/form-data": OpenApiTypes.OBJECT}, responses={200: OpenApiTypes.OBJECT})
    def put(self, request: Request, **kwargs: Any) -> Response:
        customer = self.get_customer()
        data = _upload(request)
        CustomerReportLogo.objects.update_or_create(
            customer=customer, defaults={"logo": data, "updated_by": request.user}
        )
        record_event(
            action="customer.report_logo_updated",
            outcome="success",
            actor=request.user,
            customer=customer,
            target_type="customer",
            target_id=str(customer.id),
            request=request,
            metadata={"bytes": len(data)},
        )
        return Response({"has_logo": True})

    @extend_schema(request={"multipart/form-data": OpenApiTypes.OBJECT}, responses={200: OpenApiTypes.OBJECT})
    def post(self, request: Request, **kwargs: Any) -> Response:
        """Same as PUT (browsers upload with POST)."""
        return self.put(request, **kwargs)

    @extend_schema(responses={204: None})
    def delete(self, request: Request, **kwargs: Any) -> Response:
        customer = self.get_customer()
        CustomerReportLogo.objects.filter(customer=customer).delete()
        record_event(
            action="customer.report_logo_removed",
            outcome="success",
            actor=request.user,
            customer=customer,
            target_type="customer",
            target_id=str(customer.id),
            request=request,
        )
        return Response(status=204)
