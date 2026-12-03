"""DSF-03: GET /customers/{id}/data-coverage/ (customer-scoped, read access)."""

from __future__ import annotations

from typing import Any

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import viewsets
from rest_framework.request import Request
from rest_framework.response import Response

from apps.accounts.roles import Cap
from apps.customers.views import CustomerScopedMixin

from . import coverage


class CustomerDataCoverageViewSet(CustomerScopedMixin, viewsets.GenericViewSet):
    """How many devices each per-device detail (updates, policies, notifications, custom fields) was read for."""

    customer_capability = Cap.CUSTOMER_READ
    pagination_class = None

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def list(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return Response(coverage.summary(self.get_customer()))
