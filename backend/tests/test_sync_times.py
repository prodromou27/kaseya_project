"""DSF-02: syncs at fixed local times (default 06:00, 13:00, 19:00 portal time), plus Sync now."""

from __future__ import annotations

import importlib
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from django.apps import apps as django_apps
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.audit.models import AuditEvent
from apps.integrations import schedule_times
from apps.integrations.models import SyncSchedule
from apps.reporting.scheduling import dispatch_due_sync_schedules

from .test_vsa1_hierarchy_network import env  # noqa: F401 - env is a fixture

NIC = ZoneInfo("Asia/Nicosia")
TIMES = ["06:00", "13:00", "19:00"]


def local(*args) -> datetime:
    return datetime(*args, tzinfo=NIC)


def test_next_slot_same_day():
    assert schedule_times.next_slot(TIMES, local(2026, 12, 3, 10, 0), "Asia/Nicosia") == local(2026, 12, 3, 13, 0)


def test_next_slot_is_strictly_after():
    assert schedule_times.next_slot(TIMES, local(2026, 12, 3, 13, 0), "Asia/Nicosia") == local(2026, 12, 3, 19, 0)


def test_next_slot_wraps_to_tomorrow():
    assert schedule_times.next_slot(TIMES, local(2026, 12, 3, 20, 0), "Asia/Nicosia") == local(2026, 12, 4, 6, 0)


def test_next_slot_keeps_local_time_across_dst():
    got = schedule_times.next_slot(TIMES, local(2027, 3, 27, 20, 0), "Asia/Nicosia")
    assert got.astimezone(NIC).hour == 6 and got.astimezone(NIC).day == 28
    assert got.utcoffset() == timedelta(0)  # returned in UTC
    assert got == datetime(2027, 3, 28, 3, 0, tzinfo=ZoneInfo("UTC"))  # Nicosia is UTC+3 after the change


@pytest.mark.parametrize("bad", [["25:00"], ["6pm"], [], ["06:00"] * 7, ["6:00"], "06:00", [6]])
def test_validate_rejects_bad_times(bad):
    with pytest.raises(ValidationError):
        schedule_times.validate(bad)


def test_validate_sorts_and_deduplicates():
    assert schedule_times.validate(["13:00", "06:00", "06:00"]) == ["06:00", "13:00"]


@pytest.mark.django_db
def test_dispatch_uses_times(world, env, settings, django_capture_on_commit_callbacks):  # noqa: F811
    settings.PORTAL_TIME_ZONE = "Asia/Nicosia"
    sched = SyncSchedule.objects.create(
        mapping=env["ma"], interval_hours=24, times=TIMES, next_run_at=timezone.now() - timedelta(minutes=5)
    )
    with django_capture_on_commit_callbacks(execute=False):
        assert dispatch_due_sync_schedules() == 1
    sched.refresh_from_db()
    expected = schedule_times.next_slot(TIMES, timezone.now(), "Asia/Nicosia")
    assert abs((sched.next_run_at - expected).total_seconds()) < 5


@pytest.mark.django_db
def test_migration_sets_default_times(world, env, settings):  # noqa: F811
    settings.DEFAULT_SYNC_TIMES = TIMES
    mod = importlib.import_module("apps.integrations.migrations.0020_sync_schedule_times")
    a = SyncSchedule.objects.create(mapping=env["ma"], next_run_at=timezone.now())
    b = SyncSchedule.objects.create(mapping=env["mb"], times=["08:00"], next_run_at=timezone.now())
    mod.set_default_times(django_apps, None)
    a.refresh_from_db()
    b.refresh_from_db()
    assert a.times == TIMES and b.times == ["08:00"]


@pytest.mark.django_db
def test_approving_a_mapping_uses_default_times(world, env, settings):  # noqa: F811
    from apps.customers.views import ensure_sync_schedule

    settings.DEFAULT_SYNC_TIMES = TIMES
    SyncSchedule.objects.filter(mapping=env["ma"]).delete()
    ensure_sync_schedule(env["ma"])
    assert SyncSchedule.objects.get(mapping=env["ma"]).times == TIMES


@pytest.mark.django_db
def test_api_saves_times_and_audits(world, env, settings):  # noqa: F811
    settings.PORTAL_TIME_ZONE = "Asia/Nicosia"
    sa = world.client(world.super_admin)
    sid = sa.post("/api/v1/sync-schedules/", {"mapping": str(env["ma"].id)}, format="json").json()["id"]
    resp = sa.patch(f"/api/v1/sync-schedules/{sid}/", {"times": ["18:00", "07:00"]}, format="json")
    assert resp.status_code == 200, resp.content
    body = resp.json()
    assert body["times"] == ["07:00", "18:00"] and body["time_zone"] == "Asia/Nicosia"
    s = SyncSchedule.objects.get(pk=sid)
    expected = schedule_times.next_slot(["07:00", "18:00"], timezone.now(), "Asia/Nicosia")
    assert abs((s.next_run_at - expected).total_seconds()) < 5
    # The create and the save can share a timestamp, so look for the save's event rather than the "latest".
    events = AuditEvent.objects.filter(action="sync.schedule_saved", target_id=sid)
    assert ["07:00", "18:00"] in [e.metadata.get("times") for e in events]
    assert sa.patch(f"/api/v1/sync-schedules/{sid}/", {"times": ["24:00"]}, format="json").status_code == 400
    assert world.client(world.admin_a).patch(f"/api/v1/sync-schedules/{sid}/", {"times": TIMES}).status_code == 403
    # Clearing the times falls back to the interval.
    assert sa.patch(f"/api/v1/sync-schedules/{sid}/", {"times": []}, format="json").status_code == 200
    assert SyncSchedule.objects.get(pk=sid).times == []
