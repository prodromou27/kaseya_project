"""PAT-04: pending (available) OS updates per device, with age, severity and KBs. Fixture-based - NOT live."""

from __future__ import annotations

import pytest

from apps.integrations.vsa.fixtures import FixtureVsaTransport

from .test_patching import upd
from .test_vsa1_hierarchy_network import asset, env, run  # noqa: F401 - env is a fixture

pytestmark = pytest.mark.django_db


def _old(kb: str, sev: str, date: str) -> dict:
    return {**upd(kb, sev), "ReleaseDate": date}


def _assets() -> list[dict]:
    a = [
        asset(1, 11, ip="10.0.1.1"),
        asset(2, 11, ip="10.0.1.2", site=6, group=61),
        asset(3, 11, ip="10.0.1.3"),
        asset(4, 11, ip="10.0.1.4"),
    ]
    a[0]["AvailableUpdates"] = [_old("5099001", "Critical", "2026-10-14"), _old("5099002", "Important", "2026-11-11")]
    a[1]["AvailableUpdates"] = [_old("5099003", "Important", "2026-09-09")]
    a[2]["AvailableUpdates"] = []  # nothing pending
    return a  # device 4 reports no OS update data


@pytest.fixture
def synced(world, env):  # noqa: F811
    assert run(env["ma"], world.engineer_a, FixtureVsaTransport(_assets())).state == "completed"
    assert run(env["mb"], world.engineer_b, FixtureVsaTransport([asset(9, 22, site=9, group=99)])).state == "completed"
    return env


def url(customer) -> str:
    return f"/api/v1/customers/{customer.id}/os-updates/pending/"


def test_pending_rows_age_severity_kbs(world, synced):
    r = world.client(world.viewer_a).get(url(world.customer_a))
    assert r.status_code == 200, r.content
    rows = r.json()["results"]
    assert [x["hostname"] for x in rows] == ["PC1", "PC2"]  # critical first
    pc1 = rows[0]
    assert (pc1["available"], pc1["critical"], pc1["important"]) == (2, 1, 1)
    assert pc1["oldest_release"] == "2026-10-14" and pc1["age_days"] > 0
    assert pc1["kbs"] == ["KB5099002", "KB5099001"]  # newest first
    assert pc1["site_name"] is not None and pc1["group_external_id"] == "51"
    assert rows[1]["oldest_release"] == "2026-09-09"


def test_pending_excludes_zero_available(world, synced):
    hosts = [x["hostname"] for x in world.client(world.viewer_a).get(url(world.customer_a)).json()["results"]]
    assert "PC3" not in hosts and "PC4" not in hosts


def test_pending_severity_filter(world, synced):
    c = world.client(world.viewer_a)
    rows = c.get(url(world.customer_a), {"severity": "Critical"}).json()["results"]
    assert [x["hostname"] for x in rows] == ["PC1"]
    assert rows[0]["kbs"] == ["KB5099001"] and rows[0]["available"] == 1
    assert c.get(url(world.customer_a), {"severity": "Nope"}).status_code == 400


def test_pending_device_filters_scoped(world, synced):
    c = world.client(world.viewer_a)
    assert [x["hostname"] for x in c.get(url(world.customer_a), {"site": "6"}).json()["results"]] == ["PC2"]
    assert c.get(url(world.customer_a), {"site": "9"}).json()["results"] == []
    assert world.client(world.engineer_b).get(url(world.customer_a)).status_code == 404


def test_pending_order_puts_a_release_from_today_before_an_unknown_age():
    """Deferred review minor: age 0 (released today) is a known age, not "unknown"."""
    from apps.patching.queries import pending_order

    rows = [
        {"critical": 0, "age_days": None, "hostname": "A-unknown"},
        {"critical": 0, "age_days": 0, "hostname": "B-today"},
        {"critical": 0, "age_days": 9, "hostname": "C-older"},
        {"critical": 1, "age_days": None, "hostname": "D-critical"},
    ]
    assert [r["hostname"] for r in sorted(rows, key=pending_order)] == ["D-critical", "C-older", "B-today", "A-unknown"]
