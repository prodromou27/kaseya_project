from django.urls import include, path
from rest_framework.routers import SimpleRouter

from .views import CustomerDashboardViewSet

nested = SimpleRouter()
nested.register("dashboards", CustomerDashboardViewSet, basename="customer-dashboard")

urlpatterns = [path("customers/<str:customer_pk>/", include(nested.urls))]
