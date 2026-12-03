from django.urls import include, path
from rest_framework.routers import SimpleRouter

from apps.integrations.coverage_views import CustomerDataCoverageViewSet

from . import (
    batch_views,
    changes_views,
    details_views,
    health_views,
    move_views,
    network_views,
    placement_views,
    scope_views,
    views,
)

router = SimpleRouter()
router.register("assets", views.AssetDetailViewSet, basename="asset")

nested = SimpleRouter()
nested.register("assets", views.CustomerAssetViewSet, basename="customer-asset")
nested.register("datasets", views.DatasetStatusViewSet, basename="customer-dataset")
nested.register("sync-runs", views.CustomerSyncRunViewSet, basename="customer-sync-run")
nested.register("hierarchy", views.CustomerHierarchyViewSet, basename="customer-hierarchy")
nested.register("groups", views.CustomerGroupViewSet, basename="customer-group")
nested.register("device-health", health_views.CustomerDeviceHealthViewSet, basename="customer-device-health")
nested.register("health-thresholds", health_views.HealthThresholdsViewSet, basename="customer-health-thresholds")
nested.register("notifications", details_views.CustomerNotificationViewSet, basename="customer-notification")
nested.register(
    "custom-field-allowlist", details_views.CustomFieldAllowlistViewSet, basename="customer-custom-field-allowlist"
)
nested.register("changes", changes_views.CustomerChangesViewSet, basename="customer-changes")
nested.register("expected-subnets", network_views.ExpectedSubnetViewSet, basename="customer-expected-subnet")
nested.register("subnets", network_views.CustomerSubnetViewSet, basename="customer-subnet")
nested.register("cleanup", network_views.CustomerCleanupViewSet, basename="customer-cleanup")
nested.register("scope-custom-fields", network_views.CustomerScopeFieldsViewSet, basename="customer-scope-fields")
nested.register("group-moves", move_views.GroupMoveViewSet, basename="customer-group-move")
nested.register("group-move-batches", batch_views.GroupMoveBatchViewSet, basename="customer-group-move-batch")
nested.register("group-placement", placement_views.PlacementViewSet, basename="customer-group-placement")
nested.register(
    "group-placement-aliases", placement_views.PlacementAliasViewSet, basename="customer-group-placement-alias"
)
nested.register("device-scopes", scope_views.CustomerDeviceScopeViewSet, basename="customer-device-scope")
nested.register("data-coverage", CustomerDataCoverageViewSet, basename="customer-data-coverage")  # DSF-03

urlpatterns = [
    path("", include(router.urls)),
    path("customers/<str:customer_pk>/", include(nested.urls)),
]
