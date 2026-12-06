"""DEV-01: device issue filters and counts (low disk, offline, no agent, no group, missing data)."""

from __future__ import annotations

import pytest

from apps.inventory.models import AssetObservation, DiskObservation
from apps.inventory.queries import current_observations

from .test_vsa1_hierarchy_network import asset, env, run, synced  # noqa: F401

pytestmark = pytest.mark.django_db


def url(customer, extra=""):
    return f"/api/v1/customers/{customer.id}/assets/{extra}"


def names(client, customer, **params):
    r = client.get(url(customer), {**params, "page_size": 200})
    assert r.status_code == 200, r.content
    return sorted(row["hostname"] for row in r.json()["results"])


def obs(world, hostname):
    return current_observations(world.customer_a.id).get(hostname=hostname)


def test_each_issue_returns_the_right_devices(world, synced):  # noqa: F811
    c = world.client(world.viewer_a)
    a = world.customer_a
    # Fixture devices all report C: (system) at 12 % free: below the default 15 % warning → all low disk.
    assert len(names(c, a, issue="low_disk")) == 5
    healthy = obs(world, "PC2")
    DiskObservation.objects.filter(observation=healthy).update(free_percentage=40)
    nodisk = obs(world, "PC4")
    DiskObservation.objects.filter(observation=nodisk).delete()  # no disks reported → not low disk
    low = names(c, a, issue="low_disk")
    assert "PC2" not in low and "PC4" not in low and len(low) == 3

    AssetObservation.objects.filter(pk=obs(world, "PC5").pk).update(is_agent_installed=False)
    assert names(c, a, issue="no_agent") == ["PC5"]

    AssetObservation.objects.filter(pk=obs(world, "PC2").pk).update(group_external_id="")
    AssetObservation.objects.filter(pk=obs(world, "PC4").pk).update(group_external_id="999")  # not in hierarchy
    assert names(c, a, issue="no_group") == ["PC2", "PC4"]

    AssetObservation.objects.filter(pk=obs(world, "PC5").pk).update(last_seen_online=None)
    assert names(c, a, issue="offline") == names(c, a, offline="true")
    assert "PC5" in names(c, a, issue="offline")

    AssetObservation.objects.filter(pk=obs(world, "PC2").pk).update(software_status="not_collected")
    assert "PC2" in names(c, a, issue="missing_data")


def test_counts_equal_list_counts(world, synced):  # noqa: F811
    c = world.client(world.viewer_a)
    AssetObservation.objects.filter(pk=obs(world, "PC5").pk).update(is_agent_installed=False, last_seen_online=None)
    r = c.get(url(world.customer_a, "issues/"), {"offline_days": 7})
    assert r.status_code == 200, r.content
    body = r.json()
    assert body["pending_reboot"] is None and body["note"]
    for item in body["issues"]:
        listed = c.get(url(world.customer_a), {"issue": item["key"], "offline_days": 7}).json()["count"]
        assert item["count"] == listed, item
    keys = [i["key"] for i in body["issues"]]
    assert keys == ["low_disk", "offline", "no_agent", "no_group", "missing_data"]


def test_issue_counts_scoped(world, synced):  # noqa: F811
    b_low = names(world.client(world.engineer_b), world.customer_b, issue="low_disk")
    assert b_low == ["SHARED-NAME"]
    a_counts = world.client(world.viewer_a).get(url(world.customer_a, "issues/")).json()
    assert {i["key"]: i["count"] for i in a_counts["issues"]}["low_disk"] == 5
    assert world.client(world.engineer_b).get(url(world.customer_a, "issues/")).status_code == 404


def test_unknown_issue_is_rejected(world, synced):  # noqa: F811
    assert world.client(world.viewer_a).get(url(world.customer_a), {"issue": "pending_reboot"}).status_code == 400


def test_low_disk_says_how_many_devices_did_not_report_disks(world, synced):  # noqa: F811
    # A device whose disks were never collected is neither low on disk nor healthy: the tile says it is unknown.
    AssetObservation.objects.filter(pk=obs(world, "PC4").pk).update(disks_status="not_collected")
    body = world.client(world.viewer_a).get(url(world.customer_a, "issues/")).json()
    by_key = {i["key"]: i for i in body["issues"]}
    assert by_key["low_disk"]["not_reported"] == 1
    assert all(i["not_reported"] == 0 for k, i in by_key.items() if k != "low_disk")
