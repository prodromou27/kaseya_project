from django.urls import include, path
from rest_framework.routers import SimpleRouter

from . import (
    cause_views,
    failure_views,
    overview_views,
    patch_history_views,
    patch_state_views,
    policy_views,
    views,
)

nested = SimpleRouter()
nested.register("os-updates", views.CustomerOsUpdateViewSet, basename="customer-os-update")
nested.register("patch-policies", policy_views.CustomerPatchPolicyViewSet, basename="customer-patch-policy")
nested.register("patch-policy-baselines", policy_views.ExpectedPatchPolicyViewSet, basename="customer-patch-baseline")
nested.register("patch-failures", failure_views.CustomerPatchFailureViewSet, basename="customer-patch-failure")
nested.register(
    "patching-overview", overview_views.CustomerPatchingOverviewViewSet, basename="customer-patching-overview"
)

nested.register("patch-status", patch_state_views.CustomerPatchStatusViewSet, basename="customer-patch-status")
nested.register("patch-installs", patch_history_views.CustomerPatchInstallsViewSet, basename="customer-patch-installs")
nested.register(
    "patch-pending-trend", patch_history_views.CustomerPendingTrendViewSet, basename="customer-patch-pending-trend"
)

top = SimpleRouter()
top.register("patch-error-causes", cause_views.PatchErrorCauseViewSet, basename="patch-error-cause")

urlpatterns = [
    path("customers/<str:customer_pk>/", include(nested.urls)),
    path("patch-state-script/", patch_state_views.PatchStateScriptView.as_view(), name="patch-state-script"),
    *top.urls,
]
