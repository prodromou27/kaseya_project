"""OPS-01: computed issues (dashboard alerts): first-seen dates, acknowledge and snooze. Fixture-based - NOT live."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from django.utils import timezone

from apps.alerts import issues
from apps.alerts.models import IssueAck, IssueState
from apps.audit.models import AuditEvent
from apps.integrations.vsa.fixtures import FixtureVsaTransport

from .test_vsa1_hierarchy_network import asset, env, run  # noqa: F401 - env is a fixture

pytestmark = pytest.mark.django_db
RECENT = (datetime.now(UTC) - timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
OS_FAIL = "Installation of 2026-11 Cumulative Update for Windows (KB5099123) failed with error 0x80070643"


def _devices() -> list[dict]:
    a = [asset(i, 11, ip=f"10.0.1.{i}") for i in range(1, 4)]
    a[0]["Disks"] = [{"Name": "C:", "System": True, "FreePercentage": 3, "TotalValue": 1000}]  # critical
    a[1]["Disks"] = [{"Name": "C:", "System": True, "FreePercentage": 40, "TotalValue": 1000}]  # fine
    a[2]["Disks"] = [{"Name": "C:", "System": True, "FreePercentage": 12, "TotalValue": 1000}]  # warning (<15%)
    a[0]["_Notifications"] = [{"Id": 1, "Message": OS_FAIL, "DateTime": RECENT, "Priority": "elevated"}]
    return a


@pytest.fixture
def synced(world, env):  # noqa: F811
    env["inst"].notifications_budget = 10
    env["inst"].save(update_fields=["notifications_budget"])
    r = run(env["ma"], world.engineer_a, FixtureVsaTransport(_devices()))
    assert r.state == "completed", r.error_code
    return env


def _by_key(result: list[dict]) -> dict[str, dict]:
    return {i["key"]: i for i in result}


def url(customer, suffix: str = "") -> str:
    return f"/api/v1/customers/{customer.id}/issues/{suffix}"


def test_issues_from_health_rows(world, synced):
    found = _by_key(issues.compute(world.customer_a, world.engineer_a))
    assert found["low_disk"]["devices"] == 2  # below 15% free (spec default): critical and warning
    assert found["low_disk"]["category"] == "health"
    assert found["low_disk"]["link"] == "/device-health?disk=warning,critical"
    # The fixture devices were last seen on 2026-11-12, long before the snapshot.
    assert found["not_seen"]["devices"] == 3
    assert found["not_seen"]["link"] == "/device-health?connectivity=offline,stale,never_seen"
    assert "no_group" not in found  # every device reports a group


def test_patch_error_issue_from_notifications(world, synced):
    found = _by_key(issues.compute(world.customer_a, world.engineer_a))
    assert found["patch_errors:os"]["devices"] == 1
    assert found["patch_errors:os"]["category"] == "patching"
    assert found["patch_errors:os"]["link"] == "/patching/errors?kind=os&days=7"
    assert "patch_errors:third_party" not in found


def test_placement_issue_absent_without_rule(world, synced):
    keys = set(_by_key(issues.compute(world.customer_a, world.engineer_a)))
    assert "wrong_group" not in keys and "unexpected_subnet" not in keys and "stuck_onboarding" not in keys


def test_since_kept_while_present_and_restarts_after_gone(world, synced):
    issues.compute(world.customer_a, world.engineer_a)
    old = timezone.now() - timedelta(days=5)
    IssueState.objects.filter(customer=world.customer_a, key="low_disk").update(since=old)
    assert _by_key(issues.compute(world.customer_a, world.engineer_a))["low_disk"]["since"] == old.isoformat()
    # The issue disappears (no device below the threshold any more) ...
    from apps.inventory.models import DiskObservation

    DiskObservation.objects.update(free_percentage=80)
    issues.invalidate(world.customer_a)  # same snapshot, edited in place: drop the cached counts
    assert "low_disk" not in _by_key(issues.compute(world.customer_a, world.engineer_a))
    assert not IssueState.objects.filter(customer=world.customer_a, key="low_disk").exists()
    # ... and comes back with a new since date.
    DiskObservation.objects.update(free_percentage=1)
    issues.invalidate(world.customer_a)
    since = datetime.fromisoformat(_by_key(issues.compute(world.customer_a, world.engineer_a))["low_disk"]["since"])
    assert since > old + timedelta(days=4)


def test_acknowledge_hides_until_count_grows(world, synced):
    c = world.client(world.engineer_a)
    r = c.post(url(world.customer_a, "acknowledge/"), {"key": "low_disk"}, format="json")
    assert r.status_code == 200, r.content
    item = _by_key(c.get(url(world.customer_a)).json()["issues"])["low_disk"]
    assert item["acknowledged"] is True
    # A colleague still sees it.
    other = _by_key(world.client(world.admin_a).get(url(world.customer_a)).json()["issues"])["low_disk"]
    assert other["acknowledged"] is False
    # More devices than when it was acknowledged: it is shown again.
    IssueAck.objects.filter(user=world.engineer_a, key="low_disk").update(devices_at_ack=1)
    assert _by_key(c.get(url(world.customer_a)).json()["issues"])["low_disk"]["acknowledged"] is False


def test_snooze_expires(world, synced):
    c = world.client(world.engineer_a)
    r = c.post(url(world.customer_a, "snooze/"), {"key": "not_seen", "days": 7}, format="json")
    assert r.status_code == 200, r.content
    item = _by_key(c.get(url(world.customer_a)).json()["issues"])["not_seen"]
    assert item["snoozed_until"] is not None
    IssueAck.objects.filter(user=world.engineer_a, key="not_seen").update(until=timezone.now() - timedelta(minutes=1))
    assert _by_key(c.get(url(world.customer_a)).json()["issues"])["not_seen"]["snoozed_until"] is None
    assert c.post(url(world.customer_a, "snooze/"), {"key": "not_seen", "days": 31}, format="json").status_code == 400


def test_restore_removes_the_acknowledgement(world, synced):
    c = world.client(world.engineer_a)
    c.post(url(world.customer_a, "acknowledge/"), {"key": "low_disk"}, format="json")
    assert c.post(url(world.customer_a, "restore/"), {"key": "low_disk"}, format="json").status_code == 200
    assert not IssueAck.objects.filter(user=world.engineer_a).exists()


def test_ack_is_per_user_and_customer_scoped(world, synced):
    IssueAck.objects.create(user=world.engineer_b, customer=world.customer_b, key="low_disk", state="acknowledged")
    c = world.client(world.engineer_a)
    c.post(url(world.customer_a, "acknowledge/"), {"key": "low_disk"}, format="json")
    assert IssueAck.objects.get(user=world.engineer_b).customer_id == world.customer_b.id
    assert IssueAck.objects.get(user=world.engineer_a).customer_id == world.customer_a.id
    # No access to customer B: 404, nothing stored.
    assert c.get(url(world.customer_b)).status_code == 404
    assert c.post(url(world.customer_b, "acknowledge/"), {"key": "low_disk"}, format="json").status_code == 404
    assert world.client(world.outsider).get(url(world.customer_a)).status_code == 404
    assert c.post(url(world.customer_a, "acknowledge/"), {"key": "made_up"}, format="json").status_code == 400


def test_issue_actions_are_audited(world, synced):
    c = world.client(world.engineer_a)
    c.post(url(world.customer_a, "acknowledge/"), {"key": "low_disk"}, format="json")
    c.post(url(world.customer_a, "snooze/"), {"key": "not_seen", "days": 1}, format="json")
    c.post(url(world.customer_a, "restore/"), {"key": "low_disk"}, format="json")
    events = AuditEvent.objects.filter(customer=world.customer_a, action__startswith="issue.")
    assert sorted(events.values_list("action", flat=True)) == ["issue.acknowledged", "issue.restored", "issue.snoozed"]
    assert all(e.target_id in {"low_disk", "not_seen"} for e in events)


def test_no_devices_returns_empty(world):
    r = world.client(world.engineer_a).get(url(world.customer_a))
    assert r.status_code == 200
    assert r.json()["issues"] == []


def test_first_seen_insert_survives_a_concurrent_insert(world, synced, monkeypatch):
    """Two first loads at once: the other request already inserted the row this one did not see (review OPS-04)."""
    issues.compute(world.customer_a, world.engineer_a)
    old = timezone.now() - timedelta(days=3)
    IssueState.objects.filter(customer=world.customer_a).update(since=old)
    issues.invalidate(world.customer_a)
    monkeypatch.setattr(issues, "_locked_states", lambda customer: {})  # as if read before the other insert
    found = _by_key(issues.compute(world.customer_a, world.engineer_a))  # must not raise IntegrityError
    assert found["low_disk"]["since"] == old.isoformat()


def test_counts_are_cached_per_current_data(world, synced, monkeypatch):
    from apps.inventory import health

    calls = []
    real = health.device_rows
    monkeypatch.setattr(health, "device_rows", lambda *a, **k: calls.append(1) or real(*a, **k))
    issues.invalidate(world.customer_a)
    issues.compute(world.customer_a, world.engineer_a)
    issues.compute(world.customer_a, world.admin_a)
    assert len(calls) == 1  # the second load reuses the counts of the same data


def test_a_viewer_may_hide_an_alert_only_for_themselves(world, synced):
    """Read-only members may acknowledge (it is personal); nothing changes for anyone else."""
    r = world.client(world.viewer_a).post(url(world.customer_a, "acknowledge/"), {"key": "low_disk"}, format="json")
    assert r.status_code == 200
    assert list(IssueAck.objects.values_list("user_id", flat=True)) == [world.viewer_a.id]
    other = _by_key(world.client(world.engineer_a).get(url(world.customer_a)).json()["issues"])["low_disk"]
    assert other["acknowledged"] is False


def test_stuck_in_onboarding_counts_from_the_move_into_the_group(world, synced):
    """Deferred review minor: a device moved back into an onboarding group is not stuck the day it arrives."""
    from apps.integrations.models import DatasetGeneration
    from apps.inventory.models import Asset, AssetObservation, GroupSetting
    from apps.inventory.queries import current_observations

    obs = list(current_observations(world.customer_a.id).exclude(group_external_id=""))
    moved = obs[0]
    GroupSetting.objects.create(
        customer=world.customer_a,
        integration_instance=moved.generation.integration_instance,
        group_external_id=moved.group_external_id,
        is_onboarding=True,
    )
    in_group = [o for o in obs if o.group_external_id == moved.group_external_id]
    Asset.objects.filter(pk__in=[o.asset_id for o in in_group]).update(created_at=timezone.now() - timedelta(days=60))
    assert issues._stuck_onboarding(world.customer_a) == len(in_group)

    # Three days ago an older snapshot still showed the device in another group: it has been waiting only 3 days.
    gen = moved.generation
    older = DatasetGeneration.objects.get(pk=gen.pk)
    older.pk = None
    older.id = uuid.uuid4()
    older.state, older.is_current = DatasetGeneration.State.SUPERSEDED, False
    older.save()
    DatasetGeneration.objects.filter(pk=older.pk).update(created_at=timezone.now() - timedelta(days=3))
    before = AssetObservation.objects.get(pk=moved.pk)
    before.pk = None
    before.id = uuid.uuid4()
    before.generation, before.group_external_id = older, "elsewhere"
    before.save()
    assert issues._stuck_onboarding(world.customer_a) == len(in_group) - 1


def test_unexpected_subnet_alert_opens_the_devices_it_counts():
    # The count is devices in a subnet approved for another group or site: the Subnets list filtered to those.
    from apps.alerts.issues import DEFINITIONS

    assert DEFINITIONS["unexpected_subnet"][2] == "/networks?tab=subnets&subnet_outside=true"
