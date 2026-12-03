from django.urls import include, path
from rest_framework.routers import SimpleRouter

from .issue_views import CustomerIssueViewSet
from .views import AlertSubscriptionViewSet, AlertViewSet

router = SimpleRouter()
router.register("alert-subscriptions", AlertSubscriptionViewSet, basename="alert-subscription")
router.register("alerts", AlertViewSet, basename="alert")

nested = SimpleRouter()
nested.register("issues", CustomerIssueViewSet, basename="customer-issue")

urlpatterns = [path("", include(router.urls)), path("customers/<str:customer_pk>/", include(nested.urls))]
