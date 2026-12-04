"""SIT-01: hierarchy health counts per group, site and organisation. Each count equals the device list filtered the
same way, for the same customer and stale days. Fixture-based - NOT live."""

from __future__ import annotations

import pytest

from apps.inventory import placement
from apps.inventory.models import AssetObservation, DiskObservation
from apps.inventory.queries import current_observations

from .test_group_placement import layout  # noqa: F401
from .test_patch_report import synced as report_synced  # noqa: F401
from .test_patching import vsa  # noqa: F401
from .test_patching_overview import synced  # noqa: F401
from .test_vsa1_hierarchy_network import env  # noqa: F401

pytestmark = pytest.mark.django_db

# count key -> the device-list filter its link uses (plus group_id / site / organization and offline_days).
FILTERS = {
    "low_disk": {"issue": "low_disk"},
    "offline": {"offline": "true"},
    "agent_not_installed": {"issue": "no_agent"},
    "patch_failed": {"patch_failure": "any"},
    "patch_compliant": {"missing_updates": "none"},
}


def tree(client, customer, **params):
    r = client.get(f"/api/v1/customers/{customer.id}/hierarchy/", params)
    assert r.status_code == 200, r.content
    return r.json()


def listed(client, customer, **params):
    r = client.get(f"/api/v1/customers/{customer.id}/assets/", {**params, "page_size": 1})
    assert r.status_code == 200, r.content
    return r.json()["count"]


def nodes(data):
    for o in data["organizations"]:
        yield "organization", o["external_id"], o["counts"]
        for s in o["sites"]:
            yield "site", s["external_id"], s["counts"]
            for g in s["groups"]:
                yield "group_id", g["external_id"], g["counts"]


def test_counts_match_device_filters(world, synced):  # noqa: F811
    a = world.customer_a
    obs = {o.hostname: o for o in current_observations(a.id)}
    DiskObservation.objects.filter(observation=obs["PC2"]).update(free_percentage=40)
    AssetObservation.objects.filter(pk=obs["PC4"].pk).update(last_seen_online=None, is_agent_installed=False)
    c = world.client(world.viewer_a)
    for days in (7, 30):
        data = tree(c, a, stale_days=days)
        seen = 0
        for param, ext, counts in nodes(data):
            for key, f in FILTERS.items():
                want = listed(c, a, **{param: ext, "offline_days": days, **f})
                assert counts[key] == want, (param, ext, key, counts[key], want)
            assert counts["offline"] == counts["stale"] + counts["never_seen"]
            assert counts["patch_known"] >= counts["patch_compliant"]
            seen += 1
        assert seen >= 5  # 1 organisation, 2 sites, 2 groups


def test_health_values(world, synced):  # noqa: F811
    data = tree(world.client(world.viewer_a), world.customer_a)
    org = data["organizations"][0]["counts"]
    # PC1 up to date, PC2 pending, PC3 failed (nothing available), PC4 not reporting.
    assert (org["devices"], org["patch_known"], org["patch_compliant"], org["patch_failed"]) == (4, 3, 2, 1)
    assert org["low_disk"] == 4  # fixture disks report 12 % free, below the default 15 % warning
    assert org["wrong_placement"] is None  # no placement rule saved
    groups = {g["external_id"]: g["counts"] for s in data["organizations"][0]["sites"] for g in s["groups"]}
    assert groups["61"]["patch_failed"] == 1 and groups["51"]["patch_failed"] == 0


def test_health_counts_scoped(world, synced):  # noqa: F811
    a = tree(world.client(world.viewer_a), world.customer_a)
    assert sum(o["counts"]["devices"] for o in a["organizations"]) + a["unassigned"]["devices"] == 4
    b = tree(world.client(world.engineer_b), world.customer_b)
    assert sum(o["counts"]["low_disk"] for o in b["organizations"]) + b["unassigned"]["low_disk"] == 1
    assert world.client(world.engineer_b).get(f"/api/v1/customers/{world.customer_a.id}/hierarchy/").status_code == 404


def test_wrong_placement_from_the_placement_plan(world, layout):  # noqa: F811
    placement.save_rule(world.customer_a, world.admin_a, "Ministry", "Department")
    expected = placement.plan(world.customer_a, suggestions=False)["to_move"]
    assert expected >= 1
    data = tree(world.client(world.viewer_a), world.customer_a)
    total = sum(o["counts"]["wrong_placement"] for o in data["organizations"]) + data["unassigned"]["wrong_placement"]
    assert total == expected
