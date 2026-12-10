"""PAT-02: patch errors grouped by cause (fingerprint) with the cause library. Fixture-based - NOT live."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from apps.integrations.vsa.fixtures import FixtureVsaTransport
from apps.patching import error_groups, failures

from .test_vsa1_hierarchy_network import asset, env, run  # noqa: F401 - env is a fixture

pytestmark = pytest.mark.django_db


def _at(hours: int) -> str:
    return (datetime.now(UTC) - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")


CODE_A = "Installation of 2026-11 Cumulative Update for Windows (KB5099123) failed with error 0x80070643"
CODE_B = "Installation of Security Update for Windows (KB5099999) failed with error 0X80070643"
TP_1 = "Third-party patch for 'Google Chrome' could not be installed on 'PC3' at 2026-12-01 10:15 (attempt 2)"
TP_2 = "Third-party patch for 'Google Chrome' could not be installed on 'PC4' at 2026-12-02 11:40 (attempt 5)"


def _assets() -> list[dict]:
    a = [
        asset(1, 11, ip="10.0.1.1"),
        asset(2, 11, ip="10.0.1.2", site=6, group=61),
        asset(3, 11, ip="10.0.1.3"),
        asset(4, 11, ip="10.0.1.4", group=52),
    ]
    a[0]["_Notifications"] = [{"Id": 1, "Message": CODE_A, "DateTime": _at(30), "Priority": "elevated"}]
    a[1]["_Notifications"] = [
        {"Id": 2, "Message": CODE_B, "DateTime": _at(3), "Priority": "elevated"},
        {"Id": 3, "Message": CODE_A, "DateTime": _at(5), "Priority": "elevated"},
    ]
    a[2]["_Notifications"] = [{"Id": 4, "Message": TP_1, "DateTime": _at(4), "Priority": "elevated"}]
    a[3]["_Notifications"] = [{"Id": 5, "Message": TP_2, "DateTime": _at(2), "Priority": "elevated"}]
    return a


@pytest.fixture
def synced(world, env):  # noqa: F811
    env["inst"].notifications_budget = 10
    env["inst"].save(update_fields=["notifications_budget"])
    r = run(env["ma"], world.engineer_a, FixtureVsaTransport(_assets()))
    assert r.state == "completed", r.error_code
    return env


def url(customer, suffix: str = "groups/") -> str:
    return f"/api/v1/customers/{customer.id}/patch-failures/{suffix}"


def test_fingerprint_normalizes_names_dates_numbers_and_case():
    assert failures.fingerprint(CODE_A) == failures.fingerprint(CODE_B) == ("code:0x80070643", "0x80070643")
    fp1, code1 = failures.fingerprint(TP_1)
    assert code1 == "" and fp1.startswith("msg:")
    assert failures.fingerprint(TP_2)[0] == fp1
    assert failures.fingerprint("Patch for Adobe Reader failed")[0] != fp1
    assert "2026" not in failures.normalized(TP_1)
    # Review fix: the device's own name is removed (quoted or not); other quoted text such as the product stays.
    assert failures.fingerprint(TP_1, "PC3")[0] == failures.fingerprint(TP_2, "pc4")[0]
    assert "google chrome" in failures.normalized(TP_1, "PC3") and "pc3" not in failures.normalized(TP_1, "PC3")
    zoom = TP_1.replace("Google Chrome", "Zoom")
    assert failures.fingerprint(zoom, "PC3")[0] != failures.fingerprint(TP_1, "PC3")[0]
    unquoted_a = "Patch for Adobe Reader failed on DESKTOP-7H3K2"
    unquoted_b = "Patch for Adobe Reader failed on LAPTOP-QQ9"
    assert failures.fingerprint(unquoted_a, "DESKTOP-7H3K2")[0] == failures.fingerprint(unquoted_b, "laptop-qq9")[0]
    assert failures.extract_kbs(CODE_A + " and kb5011111") == ["KB5099123", "KB5011111"]


def test_success_code_is_not_a_failure():
    """0x80070bc2 is ERROR_SUCCESS_REBOOT_REQUIRED: a restart is needed, nothing failed."""
    assert failures.classify("Security Update for Windows (KB5099999) installed, result 0x80070BC2") is None
    assert failures.classify("Security Update for Windows (KB5099999) failed, result 0x80070BC2") == "os"
    assert failures.classify("Security Update for Windows (KB5099999) result 0x80070643") == "os"


def test_failure_list_by_fingerprint_keeps_filters(world, synced):
    c = world.client(world.viewer_a)
    assert len(c.get(url(world.customer_a, ""), {"fingerprint": "code:0x80070643"}).json()["results"]) == 3
    rows = c.get(url(world.customer_a, ""), {"fingerprint": "code:0x80070643", "site": "6"}).json()["results"]
    assert sorted(r["hostname"] for r in rows) == ["PC2", "PC2"]
    rows = c.get(url(world.customer_a, ""), {"fingerprint": "code:0x80070643", "days": 1}).json()["results"]
    assert len(rows) == 2  # the failure 30 hours ago is outside the day


def test_groups_by_code_with_cause(world, synced):
    data = error_groups.groups(world.customer_a.id, days=7)
    by_fp = {g["fingerprint"]: g for g in data["groups"]}
    g = by_fp["code:0x80070643"]
    assert g["code"] == "0x80070643" and g["kind"] == "os"
    assert g["failures"] == 3 and g["devices"] == 2
    assert sorted(g["kbs"]) == ["KB5099123", "KB5099999"]
    assert "installation" in g["cause"]["meaning"].lower()
    assert g["cause"]["reference_url"].startswith("https://learn.microsoft.com/")
    assert len(g["trend"]) == 8 and sum(p["failures"] for p in g["trend"]) == 3  # 7 x 24 h touch 8 days
    assert g["first_seen"] < g["last_seen"]
    assert data["groups"][0]["fingerprint"] == "code:0x80070643"  # most devices first (tie on devices: failures)
    assert data["coverage"]["devices"] == 4


def test_groups_without_code_by_message(world, synced):
    data = error_groups.groups(world.customer_a.id, days=7)
    tp = [g for g in data["groups"] if g["kind"] == "third_party"]
    assert len(tp) == 1
    assert tp[0]["code"] == "" and tp[0]["cause"] is None
    assert tp[0]["devices"] == 2 and tp[0]["kbs"] == []
    assert tp[0]["sample_message"] in (TP_1, TP_2)


def test_groups_sites_and_groups(world, synced):
    g = next(g for g in error_groups.groups(world.customer_a.id, days=7)["groups"] if g["code"])
    assert sorted((s["site_external_id"], s["devices"]) for s in g["sites"]) == [("5", 1), ("6", 1)]
    assert sorted((x["group_external_id"], x["group_name"], x["devices"]) for x in g["groups"]) == [
        ("51", "G51", 1),
        ("61", "G61", 1),
    ]


def test_groups_filters_kind_kb_code(world, synced):
    c = world.client(world.viewer_a)
    assert [g["kind"] for g in c.get(url(world.customer_a), {"kind": "third_party"}).json()["groups"]] == [
        "third_party"
    ]
    r = c.get(url(world.customer_a), {"kb": "kb5099999"}).json()["groups"]
    assert len(r) == 1 and r[0]["failures"] == 1  # only the failure that names the KB
    assert [g["code"] for g in c.get(url(world.customer_a), {"code": "80070643"}).json()["groups"]] == ["0x80070643"]
    assert c.get(url(world.customer_a), {"code": "nonsense"}).status_code == 400
    one_day = c.get(url(world.customer_a), {"days": 1}).json()
    # The last 24 hours reach into yesterday, so the trend shows yesterday and today.
    assert one_day["days"] == 1 and len(one_day["groups"][0]["trend"]) == 2
    code_group = next(g for g in one_day["groups"] if g["code"])
    assert code_group["failures"] == 2  # the one 30 hours ago is outside the day


def test_failure_list_filters_by_fingerprint(world, synced):
    c = world.client(world.viewer_a)
    fp = failures.fingerprint(TP_1, "PC3")[0]
    rows = c.get(url(world.customer_a, ""), {"fingerprint": fp}).json()["results"]
    assert sorted(r["hostname"] for r in rows) == ["PC3", "PC4"]
    rows = c.get(url(world.customer_a, ""), {"fingerprint": "code:0x80070643"}).json()["results"]
    assert len(rows) == 3
    assert c.get(url(world.customer_a, ""), {"fingerprint": "msg:" + "0" * 16}).json()["results"] == []
    assert c.get(url(world.customer_a, ""), {"fingerprint": "msg:zz"}).status_code == 400


def test_groups_device_filters_scoped(world, synced):
    c = world.client(world.viewer_a)
    r = c.get(url(world.customer_a), {"site": "6"}).json()["groups"]
    assert [(g["code"], g["devices"]) for g in r] == [("0x80070643", 1)]
    assert world.client(world.engineer_b).get(url(world.customer_a)).status_code in (403, 404)
    assert c.get(url(world.customer_b)).status_code in (403, 404)


def test_kb_filter_matches_the_whole_number(world, synced):
    """Deferred review minor: KB509912 is not KB5099123."""
    c = world.client(world.viewer_a)
    assert c.get(url(world.customer_a), {"kb": "KB509912"}).json()["groups"] == []
    assert c.get(url(world.customer_a, ""), {"kb": "KB509912"}).json()["results"] == []
    assert len(c.get(url(world.customer_a, ""), {"kb": "KB5099123"}).json()["results"]) == 2


def test_errors_of_another_customer_are_not_readable(world, synced):
    """Deferred review minor: the grouped errors, the failure list and a group's failures stay with their customer."""
    other = world.client(world.engineer_b)
    for suffix, params in (("groups/", {}), ("", {}), ("", {"fingerprint": "code:0x80070643"})):
        assert other.get(url(world.customer_a, suffix), params).status_code in (403, 404)
    mine = world.client(world.engineer_b).get(url(world.customer_b)).json()
    assert mine["groups"] == [] and mine["coverage"]["devices"] == 0


def test_trend_covers_the_first_partial_day(world, synced):
    """Deferred review minor: a failure early in the window (yesterday, for "last day") is in the trend too."""
    from django.utils import timezone

    from apps.inventory.models import DeviceNotification

    early = timezone.now() - timedelta(hours=23, minutes=59)
    DeviceNotification.objects.filter(customer=world.customer_a, message=TP_2).update(occurred_at=early)
    body = world.client(world.viewer_a).get(url(world.customer_a), {"days": 1}).json()
    for g in body["groups"]:
        assert sum(t["failures"] for t in g["trend"]) == g["failures"], g["fingerprint"]


def test_coverage_follows_the_one_device_filter(world, synced):
    """Deferred review minor: with one device selected, coverage counts that device only."""
    from apps.inventory.queries import current_observations

    one = current_observations(world.customer_a.id).get(hostname="PC2")
    body = world.client(world.viewer_a).get(url(world.customer_a), {"asset": str(one.asset_id)}).json()
    assert body["coverage"]["devices"] == 1


def test_coverage_says_whether_notifications_arrived(world, env):  # noqa: F811
    """GV1 2026-12-07: only 'System registered.' notifications arrived, so the page must say so, not just 'none'."""
    env["inst"].notifications_budget = 10
    env["inst"].save(update_fields=["notifications_budget"])
    a = _assets()
    for d in a:
        d["_Notifications"] = [{"Id": 9, "Message": "System registered.", "DateTime": _at(2), "Priority": "normal"}]
    a[3]["_Notifications"] = []
    run(env["ma"], world.engineer_a, FixtureVsaTransport(a))
    body = world.client(world.viewer_a).get(url(world.customer_a)).json()
    assert body["groups"] == []
    assert body["coverage"] == {
        "devices": 4,
        "notifications_collected": 4,
        "notifications": 3,
        "notifications_enabled": True,
    }


def test_coverage_says_when_notifications_are_not_read(world, env):  # noqa: F811
    run(env["ma"], world.engineer_a, FixtureVsaTransport(_assets()))
    cov = world.client(world.viewer_a).get(url(world.customer_a)).json()["coverage"]
    assert cov["notifications_enabled"] is False and cov["notifications_collected"] == 0
