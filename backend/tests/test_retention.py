"""RET-01: prune the per-device telemetry of old dataset snapshots; keep current and report-pinned ones."""

from __future__ import annotations

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.audit.models import AuditEvent
from apps.integrations import retention
from apps.integrations.models import DatasetGeneration, RetentionPolicy
from apps.inventory.models import AssetObservation

from .test_p2_reporting import devices, do_sync, env  # noqa: F401

pytestmark = pytest.mark.django_db


def _old_and_current(world, env):  # noqa: F811
    """Two snapshots for customer A: an old superseded one and the current one."""
    assert do_sync(env["ma"], world.engineer_a, devices(11, "a", 4)).state == "completed"
    gens = DatasetGeneration.objects.filter(customer=world.customer_a, dataset="vsa_assets").order_by("created_at")
    old, current = gens.first(), gens.filter(is_current=True).first()
    DatasetGeneration.objects.filter(pk=old.pk).update(published_at=timezone.now() - timedelta(days=100))
    return old, current


def test_prune_removes_old_snapshot_telemetry_keeps_current(world, env):  # noqa: F811
    old, current = _old_and_current(world, env)
    assert AssetObservation.objects.filter(generation=old).exists()
    result = retention.run_retention()
    assert result["policy_days"] == 90 and result["pruned"] >= 1
    old.refresh_from_db()
    assert old.pruned_at is not None
    assert not AssetObservation.objects.filter(generation=old).exists()
    # The current snapshot is untouched.
    assert AssetObservation.objects.filter(generation=current).exists()
    assert current.pruned_at is None


def test_pinned_snapshot_is_not_pruned(world, env):  # noqa: F811
    from apps.reporting.models import ReportRun

    old, _ = _old_and_current(world, env)
    ReportRun.objects.create(
        customer=world.customer_a,
        report_type="asset_inventory",
        requested_by=world.engineer_a,
        filters_hash="x",
        as_of_generation_ids={"vsa_assets": [str(old.id)]},
    )
    retention.run_retention()
    old.refresh_from_db()
    assert old.pruned_at is None and AssetObservation.objects.filter(generation=old).exists()


def test_retention_zero_keeps_everything(world, env):  # noqa: F811
    old, _ = _old_and_current(world, env)
    RetentionPolicy.objects.update_or_create(id=1, defaults={"generation_retention_days": 0})
    assert retention.run_retention()["pruned"] == 0
    old.refresh_from_db()
    assert old.pruned_at is None and AssetObservation.objects.filter(generation=old).exists()


def test_pruned_snapshot_is_dropped_from_trends(world, env):  # noqa: F811
    _old_and_current(world, env)
    before = (
        world.client(world.engineer_a).get(f"/api/v1/customers/{world.customer_a.id}/trends/", {"days": 365}).json()
    )
    retention.run_retention()
    after = world.client(world.engineer_a).get(f"/api/v1/customers/{world.customer_a.id}/trends/", {"days": 365}).json()
    assert len(after["points"]) == len(before["points"]) - 1


def test_retention_setting_is_super_admin_only_and_audited(world, env):  # noqa: F811
    url = "/api/v1/retention/"
    assert world.client(world.engineer_a).get(url).status_code in (403, 404)
    admin = world.client(world.super_admin)
    assert admin.get(url).json()["generation_retention_days"] == 90
    resp = admin.post(url, {"generation_retention_days": 30}, format="json")
    assert resp.status_code == 200 and resp.json()["generation_retention_days"] == 30
    assert RetentionPolicy.get().generation_retention_days == 30
    assert AuditEvent.objects.filter(action="retention.updated").exists()
    # Out-of-range values are rejected.
    assert admin.post(url, {"generation_retention_days": -1}, format="json").status_code == 400
