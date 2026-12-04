"""PAT-03: Patching overview (statuses, compliance, breakdowns by site, group, policy and ring). Fixture-based - NOT
live."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from apps.audit.models import AuditEvent
from apps.core.models import PortalSettings
from apps.integrations.vsa.fixtures import FixtureVsaTransport
from apps.inventory.models import CustomFieldAllowlist
from apps.patching import overview

from .test_patching import upd
from .test_vsa1_hierarchy_network import asset, env, run  # noqa: F401 - env is a fixture

pytestmark = pytest.mark.django_db
RECENT = (datetime.now(UTC) - timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
FAIL = "Installation of Security Update for Windows (KB5099999) failed with error 0x80070643"


def _assets() -> list[dict]:
    a = [
        asset(1, 11, ip="10.0.1.1"),  # site 5, group 51: up to date
        asset(2, 11, ip="10.0.1.2"),  # site 5, group 51: pending
        asset(3, 11, ip="10.0.1.3", site=6, group=61),  # failed (and nothing available)
        asset(4, 11, ip="10.0.1.4", site=6, group=61),  # not reporting
    ]
    a[0]["AvailableUpdates"] = []
    a[1]["AvailableUpdates"] = [upd("5099001", "Critical")]
    a[2]["AvailableUpdates"] = []
    a[2]["_Notifications"] = [{"Id": 1, "Message": FAIL, "DateTime": RECENT, "Priority": "elevated"}]
    for i, x in enumerate(a[:3]):
        x["_CustomFields"] = [{"Id": 1, "Name": "Patch Ring", "Value": "Ring 1" if i else "Ring 0", "Type": "Text"}]
    return a


@pytest.fixture
def synced(world, env):  # noqa: F811
    env["inst"].notifications_budget = 10
    env["inst"].custom_fields_budget = 10
    env["inst"].save(update_fields=["notifications_budget", "custom_fields_budget"])
    CustomFieldAllowlist.objects.create(
        customer=world.customer_a,
        name="Patch Ring",
        name_key="patch ring",
        reason="rings",
        state="approved",
        proposed_by=world.admin_a,
        reviewed_by=world.super_admin,
    )
    assert run(env["ma"], world.engineer_a, FixtureVsaTransport(_assets())).state == "completed"
    assert run(env["mb"], world.engineer_b, FixtureVsaTransport([asset(9, 22, site=9, group=99)])).state == "completed"
    return env


def url(customer) -> str:
    return f"/api/v1/customers/{customer.id}/patching-overview/"


def test_overview_statuses_and_compliance(world, synced):
    r = world.client(world.viewer_a).get(url(world.customer_a))
    assert r.status_code == 200, r.content
    k = r.json()["kpis"]
    assert (k["devices"], k["reporting"]) == (4, 3)
    assert (k["up_to_date"], k["pending"], k["failed"], k["not_reporting"]) == (1, 1, 1, 1)
    assert k["compliance_pct"] == 66.7  # 2 of 3 reporting devices have nothing available
    assert k["target_pct"] == 95
    assert k["reboot_required"] is None and r.json()["reboot_note"]
    assert isinstance(r.json()["trend"], list)


def test_overview_not_reporting_is_not_up_to_date(world, env):  # noqa: F811
    assert run(env["ma"], world.engineer_a, FixtureVsaTransport([asset(1, 11)])).state == "completed"
    k = overview.overview(world.customer_a)["kpis"]
    assert (k["up_to_date"], k["not_reporting"], k["compliance_pct"]) == (0, 1, None)


def test_overview_breakdowns_site_group_policy(world, synced):
    b = overview.overview(world.customer_a)["breakdown"]
    sites = {row["key"]: row for row in b["site"]}
    assert set(sites) == {"5", "6"}
    assert (sites["5"]["devices"], sites["5"]["up_to_date"], sites["5"]["pending"], sites["5"]["compliance_pct"]) == (
        2,
        1,
        1,
        50.0,
    )
    assert (sites["6"]["failed"], sites["6"]["not_reporting"], sites["6"]["compliance_pct"]) == (1, 1, 100.0)
    assert [row["key"] for row in b["site"]] == ["5", "6"]  # lowest compliance first
    assert {row["label"] for row in b["group"]} == {"G51", "G61"}
    assert [(row["label"], row["devices"]) for row in b["policy"]] == [("(no policy)", 4)]
    assert b["ring"] == [] and overview.overview(world.customer_a)["ring_field"] == ""


def test_overview_ring_breakdown_uses_setting(world, synced):
    PortalSettings.objects.update_or_create(pk=1, defaults={"ring_field_name": "patch ring"})
    data = overview.overview(world.customer_a)
    assert data["ring_field"] == "patch ring"
    assert sorted((row["label"], row["devices"]) for row in data["breakdown"]["ring"]) == [
        ("(no value)", 1),
        ("Ring 0", 1),
        ("Ring 1", 2),
    ]


def test_overview_device_filters_scoped(world, synced):
    c = world.client(world.viewer_a)
    k = c.get(url(world.customer_a), {"site": "6"}).json()["kpis"]
    assert (k["devices"], k["failed"], k["not_reporting"]) == (2, 1, 1)
    assert c.get(url(world.customer_a), {"site": "9"}).json()["kpis"]["devices"] == 0  # customer B's site
    assert world.client(world.engineer_b).get(url(world.customer_a)).status_code == 404
    assert world.client(None).get(url(world.customer_a)).status_code in (401, 403)


def test_portal_settings_ring_field(world):
    c = world.client(world.super_admin)
    path = "/api/v1/system/portal-settings/"
    r = c.patch(path, {"ring_field_name": "Patch Ring"}, format="json")
    assert r.status_code == 200 and r.json()["ring_field_name"] == "Patch Ring"
    assert PortalSettings.load().ring_field_name == "Patch Ring"
    assert AuditEvent.objects.filter(action="system.portal_settings_saved").latest("created_at").metadata[
        "changed"
    ] == ["ring_field_name"]
