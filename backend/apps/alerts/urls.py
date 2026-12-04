from django.urls import include, path
from rest_framework.routers import SimpleRouter

from .issue_views import CustomerIssueViewSet
from .notify_views import NotificationPreferenceView
from .operations_views import CustomerOperationsSummaryViewSet
from .views import AlertSubscriptionViewSet, AlertViewSet

router = SimpleRouter()
router.register("alert-subscriptions", AlertSubscriptionViewSet, basename="alert-subscription")
router.register("alerts", AlertViewSet, basename="alert")

nested = SimpleRouter()
nested.register("issues", CustomerIssueViewSet, basename="customer-issue")
nested.register("operations-summary", CustomerOperationsSummaryViewSet, basename="customer-operations-summary")

urlpatterns = [
    path("notification-preferences/", NotificationPreferenceView.as_view(), name="notification-preferences"),
    path("", include(router.urls)),
    path("customers/<str:customer_pk>/", include(nested.urls)),
]
