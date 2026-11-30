from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register("integrations", views.IntegrationInstanceViewSet, basename="integration")
router.register("sync-quarantine", views.SyncQuarantineViewSet, basename="sync-quarantine")
router.register("sync-schedules", views.SyncScheduleViewSet, basename="sync-schedule")
router.register("connector-hosts", views.ConnectorHostViewSet, basename="connector-host")
router.register("retention", views.RetentionView, basename="retention")

urlpatterns = router.urls
