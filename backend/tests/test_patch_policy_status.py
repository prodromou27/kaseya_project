"""PPS-01: patch policy status per policy, derived from collected evidence. Fixture-based - NOT live."""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime, timedelta

import pytest

from apps.integrations.models import IntegrationInstance
from apps.integrations.vsa.fixtures import FixtureVsaTransport

from .test_p2_reporting import download
from .test_p2_reporting import request as report_request
from .test_patch_policies import DOC_POLICY, PM_NONE, pm
from .test_patching import device, run, upd, vsa  # noqa: F401 - vsa is a fixture

pytestmark = pytest.mark.django_db

NOW = datetime.now(UTC)


def _iso(delta: timedelta, z: bool = True) -> str:
    return (NOW - delta).strftime("%Y-%m-%dT%H:%M:%S") + ("Z" if z else "")


def installed(days: int) -> list[dict]:
    return [{**upd(f"40{days:05d}", "Unspecified", f"inst-{days}"), "InstalledAt": _iso(timedelta(days=days), False)}]


def dev(i: int, policy: dict | None, *, available=None, installed_days: int | None = 2, seen_days: float = 0.05):
    d = device(i, available=available, installed=installed(installed_days) if installed_days is not None else None)
    d["LastSeenOnline"] = _iso(timedelta(days=seen_days))
    d["_AppliedPolicies"] = [policy] if policy else []
    return d


@pytest.fixture
def synced(world, vsa):  # noqa: F811
    inst, mapping = vsa
    IntegrationInstance.objects.filter(pk=inst.pk).update(
        applied_policies_budget=20, installed_updates_budget=20, notifications_budget=20
    )
    failing = dev(5, pm(304, "Failing"), available=[])
    failing["_Notifications"] = [
        {
            "Id": 1,
            "Message": "Cumulative Update KB5099009 failed with error 0x80070643",
            "DateTime": _iso(timedelta(hours=3)),
            "Priority": "elevated",
        }
    ]
    data = [
        dev(1, pm(301, "WS weekly"), available=[upd("5099001", "Critical")]),
        dev(2, pm(301, "WS weekly"), available=[]),
        dev(3, pm(302, "Servers monthly"), available=[upd("5099002", "Important")], installed_days=60, seen_days=20),
        dev(4, pm(303, "Quiet"), available=[]),
        failing,
        dev(6, PM_NONE, available=[]),
        dev(7, None, available=[]),  # no Patch Management entry
        dev(8, pm(305, "No data"), available=None, installed_days=None),
    ]
    policies = {
        str(n): {**DOC_POLICY, "Id": n, "Name": name}
        for n, name in (
            (301, "WS weekly"),
            (302, "Servers monthly"),
            (303, "Quiet"),
            (304, "Failing"),
            (305, "No data"),
        )
    }
    r = run(mapping, world.engineer_a, FixtureVsaTransport(data, patch_policies=policies))
    assert r.state == "completed", r.error_code
    return mapping


def _status(world, user=None, customer=None):
    customer = customer or world.customer_a
    resp = world.client(user or world.viewer_a).get(f"/api/v1/customers/{customer.id}/patch-policies/status/")
    return resp


def test_verdict_per_policy_with_reasons(world, synced):
    resp = _status(world)
    assert resp.status_code == 200, resp.content
    body = resp.json()
    rows = {r["key"]: r for r in body["policies"]}
    assert {k: r["verdict"] for k, r in rows.items()} == {
        "policy:301": "at_risk",
        "policy:302": "attention",
        "policy:303": "healthy",
        "policy:304": "at_risk",
        "policy:305": "not_enough_data",
        "explicit_none": "no_policy",
        "not_reported": "unknown",
    }
    assert [r["key"] for r in body["policies"]][:2] == ["policy:301", "policy:304"]  # worst first
    ws = rows["policy:301"]
    assert (ws["name"], ws["devices"], ws["missing_critical"], ws["up_to_date"]) == ("WS weekly", 2, 1, 1)
    assert any("Critical" in reason for reason in ws["reasons"])
    assert ws["configuration"]["status"] == "collected" and ws["configuration"]["os_rules"] == 1
    srv = rows["policy:302"]
    assert (srv["missing_important"], srv["no_install_30d"], srv["offline_7d"]) == (1, 1, 1)
    assert len(srv["reasons"]) == 3
    assert rows["policy:304"]["failures_7d"] == 1 and rows["policy:304"]["failed_devices_7d"] == 1
    assert rows["policy:305"]["not_collected"] == 1
    assert rows["policy:303"]["reasons"] == [] and rows["policy:303"]["last_install"] == _iso(timedelta(days=2))[:10]
    assert body["thresholds"] == {"offline_days": 7, "no_install_days": 30, "failure_days": 7, "failure_share": 20}
    assert "derived" in body["note"]


def test_devices_of_one_policy(world, synced):
    url = f"/api/v1/customers/{world.customer_a.id}/patch-policies/status-devices/"
    body = world.client(world.viewer_a).get(url, {"policy": "policy:301"}).json()
    rows = {r["hostname"]: r for r in body["results"]}
    assert set(rows) == {"PC1", "PC2"}
    assert (rows["PC1"]["missing_critical"], rows["PC1"]["update_data"]) == (1, "collected")
    assert rows["PC2"]["last_install"] == _iso(timedelta(days=2))[:10]
    srv = world.client(world.viewer_a).get(url, {"policy": "policy:302"}).json()["results"][0]
    assert srv["offline_7d"] and srv["no_install_30d"] and srv["missing_important"] == 1
    flt = world.client(world.viewer_a).get(url, {"policy": "policy:301", "issue": "missing_critical"}).json()
    assert [r["hostname"] for r in flt["results"]] == ["PC1"]
    assert world.client(world.viewer_a).get(url, {"policy": "bad"}).status_code == 400


def test_other_customers_see_nothing(world, synced):
    assert _status(world, world.engineer_b).status_code == 404
    other = _status(world, world.engineer_b, world.customer_b).json()
    assert other["policies"] == []


def test_report_lists_policies_and_devices(world, synced, django_capture_on_commit_callbacks):
    run_ = report_request(
        world, world.engineer_a, world.customer_a, django_capture_on_commit_callbacks, "patch_policy_status"
    )
    lines = list(csv.reader(io.StringIO(download(world, world.engineer_a, run_["id"]).decode("utf-8-sig"))))
    data = [r for r in lines if r and not r[0].startswith("# ")]
    header, rows = data[0], data[1:]
    col = {name: i for i, name in enumerate(header)}
    by_host = {r[col["hostname"]]: r for r in rows}
    assert by_host["PC1"][col["policy"]] == "WS weekly" and by_host["PC1"][col["policy_verdict"]] == "At risk"
    assert by_host["PC6"][col["policy"]] == "No policy (explicitly configured)"
    assert len(rows) == 8


def test_rows_say_how_old_the_policy_reads_are(world, synced):
    """NOT-EMPTY: a 'No Patch Management entry' row read a week ago must look stale (GV1, 2026-12-07)."""
    from apps.patching.models import AppliedPolicyObservation

    old = NOW - timedelta(days=6)
    AppliedPolicyObservation.objects.filter(asset__external_id="d-007").update(collected_at=old)
    rows = {r["key"]: r for r in _status(world).json()["policies"]}
    assert rows["not_reported"]["oldest_read_at"][:10] == old.date().isoformat()
    assert rows["policy:301"]["oldest_read_at"] is not None


def test_re_read_one_row(world, synced, django_capture_on_commit_callbacks):
    from apps.audit.models import AuditEvent
    from apps.integrations.models import SyncRun
    from apps.inventory.models import Asset

    url = f"/api/v1/customers/{world.customer_a.id}/patch-policies/re-read/"
    assert world.client(world.viewer_a).post(url, {"policy": "not_reported"}, format="json").status_code == 403
    assert world.client(world.engineer_b).post(url, {"policy": "not_reported"}, format="json").status_code == 404
    eng = world.client(world.engineer_a)
    assert eng.post(url, {"policy": "nope"}, format="json").status_code == 400
    before = SyncRun.objects.count()
    with django_capture_on_commit_callbacks(execute=False):
        resp = eng.post(url, {"policy": "not_reported"}, format="json")
    assert resp.status_code == 202, resp.content
    assert resp.json()["devices"] == 1
    marked = Asset.objects.filter(customer=world.customer_a, details_refresh_requested_at__isnull=False)
    assert [a.external_id for a in marked] == ["d-007"]
    assert SyncRun.objects.count() == before + 1
    ev = AuditEvent.objects.filter(action="patch_policy.re_read_requested", customer=world.customer_a)
    assert [e.metadata["devices"] for e in ev] == [1]
