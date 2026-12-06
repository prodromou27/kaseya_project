"""OPS-02: operations summary for the dashboard, and portal settings. Fixture-based - NOT live."""

from __future__ import annotations

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.alerts import issues
from apps.audit.models import AuditEvent
from apps.core.models import PortalSettings
from apps.integrations.vsa.fixtures import FixtureVsaTransport
from apps.inventory.models import Asset

from .test_issues import _devices
from .test_vsa1_hierarchy_network import asset, env, run  # noqa: F401 - env is a fixture

pytestmark = pytest.mark.django_db


def url(customer) -> str:
    return f"/api/v1/customers/{customer.id}/operations-summary/"


@pytest.fixture
def synced(world, env):  # noqa: F811
    env["inst"].notifications_budget = 10
    env["inst"].save(update_fields=["notifications_budget"])
    data = [*_devices(), asset(4, 11, site=6, group=61, ip="10.0.2.4")]
    assert run(env["ma"], world.engineer_a, FixtureVsaTransport(data)).state == "completed"
    # Customer B has devices too: none of them may appear in A's summary.
    assert run(env["mb"], world.engineer_b, FixtureVsaTransport([asset(9, 22, site=9, group=99)])).state == "completed"
    return env


def test_summary_kpis(world, synced):
    Asset.objects.filter(customer=world.customer_a, external_id="11-dev-004").update(
        created_at=timezone.now() - timedelta(days=60)
    )
    r = world.client(world.engineer_a).get(url(world.customer_a))
    assert r.status_code == 200, r.content
    k = r.json()["kpis"]
    assert k["devices"] == 4
    assert k["online"] + k["offline"] == 4
    assert k["failed_patch_devices"] == 1
    assert k["new_devices_30d"] == 3
    assert k["patch_target_pct"] == 95


def test_compliance_null_when_no_reporting(world, synced):
    body = world.client(world.engineer_a).get(url(world.customer_a)).json()
    assert body["kpis"]["patch_compliance_pct"] is None  # the fixture reports no OS update data
    assert set(body["update_status"]["os"]) == {"compliant", "missing_critical", "missing_other", "not_reporting"}
    assert body["update_status"]["os"]["not_reporting"] == 4
    assert set(body["update_status"]["third_party"]) == {"current", "outdated", "unknown"}
    assert isinstance(body["compliance_trend"], list)
    assert body["top_errors"][0]["kind"] == "os" and body["top_errors"][0]["count"] == 1


def test_sites_needing_attention_sorted_and_scoped(world, synced):
    sites = world.client(world.engineer_a).get(url(world.customer_a)).json()["sites"]
    assert [s["site_external_id"] for s in sites] == ["5", "6"]  # 3 devices with issues in site 5, 1 in site 6
    assert sites[0]["low_disk"] == 2 and sites[0]["issues"] == 3
    assert all(s["site_external_id"] != "9" for s in sites)  # customer B's site


def test_summary_requires_customer_read(world, synced):
    assert world.client(world.engineer_b).get(url(world.customer_a)).status_code == 404
    assert world.client(world.outsider).get(url(world.customer_a)).status_code == 404
    assert world.client(None).get(url(world.customer_a)).status_code in (401, 403)


def test_empty_customer_summary(world):
    body = world.client(world.engineer_a).get(url(world.customer_a)).json()
    assert body["kpis"]["devices"] == 0 and body["kpis"]["patch_compliance_pct"] is None
    assert body["sites"] == [] and body["top_errors"] == [] and body["compliance_trend"] == []


def test_portal_settings_super_admin_only_and_validated(world):
    path = "/api/v1/system/portal-settings/"
    assert world.client(world.admin_a).get(path).status_code == 403
    c = world.client(world.super_admin)
    assert c.get(path).json() == {"patch_target_pct": 95, "onboarding_stuck_days": 14, "ring_field_name": ""}
    assert c.patch(path, {"patch_target_pct": 40}, format="json").status_code == 400
    assert c.patch(path, {"onboarding_stuck_days": 0}, format="json").status_code == 400
    r = c.patch(path, {"patch_target_pct": 90, "onboarding_stuck_days": 21}, format="json")
    assert r.status_code == 200 and r.json()["patch_target_pct"] == 90 and r.json()["onboarding_stuck_days"] == 21
    assert issues.onboarding_stuck_days() == 21
    assert PortalSettings.load().patch_target_pct == 90
    event = AuditEvent.objects.get(action="system.portal_settings_saved")
    assert event.metadata["changed"] == ["onboarding_stuck_days", "patch_target_pct"]


def test_trend_has_one_point_per_day_across_sources(world, synced, monkeypatch):
    from apps.reporting import trends

    def os(reporting, available):
        return {"devices_reporting": reporting, "devices_with_available": available}

    points = [
        {"day": "2026-12-01", "os_updates": os(10, 2)},
        {"day": "2026-12-01", "os_updates": os(30, 3)},  # a second VSA source, same day
        {"day": "2026-12-02", "os_updates": os(4, 9)},  # more devices with updates than reporting: clamp at 0
        {"day": "2026-12-03", "os_updates": os(0, 0)},
    ]
    monkeypatch.setattr(trends, "trend_points", lambda customer_id, days: {"points": points})
    from apps.alerts import operations

    operations.invalidate(world.customer_a)
    trend = world.client(world.engineer_a).get(url(world.customer_a)).json()["compliance_trend"]
    assert trend == [
        {"day": "2026-12-01", "pct": 87.5},
        {"day": "2026-12-02", "pct": 0.0},
        {"day": "2026-12-03", "pct": None},
    ]


def test_third_party_unknown_excludes_excluded_and_unsupported(world, synced, monkeypatch):
    from apps.alerts import operations
    from apps.software import queries

    totals = {"current": 5, "outdated": 2, "newer": 1, "unknown": 3, "unsupported": 4, "excluded": 7}
    monkeypatch.setattr(queries, "summary", lambda customer_id: {"totals": totals})
    operations.invalidate(world.customer_a)
    tp = world.client(world.engineer_a).get(url(world.customer_a)).json()["update_status"]["third_party"]
    assert tp == {"current": 6, "outdated": 2, "unknown": 3}


@pytest.mark.parametrize(
    ("devices", "reporting", "compliant", "critical"),
    [
        (40, 35, 30, 2),  # consistent counts
        (40, 35, 30, 9),  # critical counted on devices whose update list is not complete
        (10, 12, 8, 6),  # more reporting than devices in the list
    ],
)
def test_os_slices_never_add_up_to_more_than_the_devices(devices, reporting, compliant, critical):
    """Deferred review minor: the OS ring's slices always add up to the device count."""
    from apps.alerts.operations import os_slices

    s = os_slices(devices, reporting, compliant, critical)
    assert sum(s.values()) == devices
    assert min(s.values()) >= 0
    assert s["compliant"] == min(compliant, reporting, devices)


def test_sites_with_the_same_id_in_two_sources_stay_apart():
    """Deferred review minor: site "5" of one source is not merged with site "5" of another."""
    from apps.alerts.operations import _sites

    def row(instance, site, name):
        return {
            "instance_id": instance,
            "site_external_id": site,
            "site_name": name,
            "disk": "ok",
            "connectivity": "online",
            "group_external_id": "",
        }

    out = _sites([row("i1", "5", "Head office"), row("i2", "5", "Warehouse"), row("i2", "5", "Warehouse")])
    assert sorted((s["instance_id"], s["site_name"], s["devices"]) for s in out) == [
        ("i1", "Head office", 1),
        ("i2", "Warehouse", 2),
    ]
