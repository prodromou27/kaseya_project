from django.urls import include, path
from rest_framework.routers import SimpleRouter

from . import cause_views, failure_views, overview_views, policy_views, views

nested = SimpleRouter()
nested.register("os-updates", views.CustomerOsUpdateViewSet, basename="customer-os-update")
nested.register("patch-policies", policy_views.CustomerPatchPolicyViewSet, basename="customer-patch-policy")
nested.register("patch-policy-baselines", policy_views.ExpectedPatchPolicyViewSet, basename="customer-patch-baseline")
nested.register("patch-failures", failure_views.CustomerPatchFailureViewSet, basename="customer-patch-failure")
nested.register(
    "patching-overview", overview_views.CustomerPatchingOverviewViewSet, basename="customer-patching-overview"
)

top = SimpleRouter()
top.register("patch-error-causes", cause_views.PatchErrorCauseViewSet, basename="patch-error-cause")

urlpatterns = [path("customers/<str:customer_pk>/", include(nested.urls)), *top.urls]
