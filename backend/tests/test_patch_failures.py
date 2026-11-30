"""PFL-01: patch failures (OS / third-party) from VSA X device notifications. Fixture-based - NOT live."""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime, timedelta

import pytest

from apps.integrations.vsa.fixtures import FixtureVsaTransport
from apps.patching import failures
from apps.reporting.models import SavedView

from .test_p2_reporting import download
from .test_p2_reporting import request as report_request
from .test_vsa1_hierarchy_network import asset, env, run  # noqa: F401 - env is a fixture

pytestmark = pytest.mark.django_db
RECENT = (datetime.now(UTC) - timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
OS_FAIL = "Installation of 2026-11 Cumulative Update for Windows (KB5099123) failed with error 0x80070643"
TP_FAIL = "Third-party patch for Google Chrome could not be installed (exit code 1603)"


@pytest.mark.parametrize(
    ("message", "kind"),
    [
        (OS_FAIL, "os"),
        ("Windows Update failed to install security update", "os"),
        (TP_FAIL, "third_party"),
        ("Patch for Adobe Reader failed", "third_party"),
        ("Logon failure for CORP\\svc", None),  # a failure, but not a patch
        ("The free space on disk drive C: is below 9%", None),
        ("Cumulative Update KB5099123 installed successfully", None),  # a patch, but not a failure
    ],
)
def test_classification(message, kind):
    assert failures.classify(message) == kind


def _assets() -> list[dict]:
    a = [asset(i, 11, ip=f"10.0.1.{i}") for i in range(1, 4)]
    a[0]["_Notifications"] = [
        {"Id": 1, "Message": OS_FAIL, "DateTime": RECENT, "Priority": "elevated"},
        {"Id": 2, "Message": "Logon failure for CORP\\svc", "DateTime": RECENT, "Priority": "critical"},
    ]
    a[1]["_Notifications"] = [{"Id": 3, "Message": TP_FAIL, "DateTime": RECENT, "Priority": "elevated"}]
    a[2]["_Notifications"] = [{"Id": 4, "Message": "Disk low", "DateTime": RECENT, "Priority": "normal"}]
    return a


@pytest.fixture
def synced(world, env):  # noqa: F811
    env["inst"].notifications_budget = 10
    env["inst"].save(update_fields=["notifications_budget"])
    r = run(env["ma"], world.engineer_a, FixtureVsaTransport(_assets()))
    assert r.state == "completed", r.error_code
    return env


def base(world):
    return f"/api/v1/customers/{world.customer_a.id}/patch-failures/"


def test_list_filters_and_tenant_isolation(world, synced):
    client = world.client(world.engineer_a)
    rows = client.get(base(world)).json()["results"]
    assert sorted((r["hostname"], r["kind"]) for r in rows) == [("PC1", "os"), ("PC2", "third_party")]
    assert [r["kind"] for r in client.get(base(world), {"kind": "os"}).json()["results"]] == ["os"]
    assert [r["kind"] for r in client.get(base(world), {"kind": "third_party"}).json()["results"]] == ["third_party"]
    assert client.get(base(world), {"q": "chrome"}).json()["count"] == 1
    assert client.get(base(world), {"kind": "bogus"}).status_code == 400
    # Another customer's user cannot read these.
    assert world.client(world.engineer_b).get(base(world)).status_code == 404


def test_summary_counts_by_kind_day_and_device(world, synced):
    s = world.client(world.engineer_a).get(f"{base(world)}summary/", {"days": 7}).json()
    assert s["failures"] == 2 and s["devices_affected"] == 2
    assert s["by_kind"] == {"os": 1, "third_party": 1}
    assert len(s["by_day"]) == 7 and sum(d["os"] + d["third_party"] for d in s["by_day"]) == 2
    assert {d["hostname"] for d in s["top_devices"]} == {"PC1", "PC2"}
    assert s["coverage"]["notifications_collected"] == 3


def test_devices_filter_by_patch_failure(world, synced):
    url = f"/api/v1/customers/{world.customer_a.id}/assets/"
    client = world.client(world.engineer_a)

    def hosts(value):
        return sorted(r["hostname"] for r in client.get(url, {"patch_failure": value}).json()["results"])

    assert hosts("any") == ["PC1", "PC2"]
    assert hosts("os") == ["PC1"]
    assert hosts("third_party") == ["PC2"]
    assert hosts("none") == ["PC3"]  # collected, no patch failure


def test_saved_view_and_report(world, synced, django_capture_on_commit_callbacks):
    client = world.client(world.engineer_a)
    resp = client.post(
        f"/api/v1/customers/{world.customer_a.id}/saved-views/",
        {"name": "OS failures", "view_type": "patch_failures", "filters": {"kind": "os", "days": "7"}},
        format="json",
    )
    assert resp.status_code == 201, resp.content
    assert SavedView.objects.get(pk=resp.json()["id"]).filters == {"kind": "os", "days": "7"}
    bad = client.post(
        f"/api/v1/customers/{world.customer_a.id}/saved-views/",
        {"name": "x", "view_type": "patch_failures", "filters": {"evil": "1"}},
        format="json",
    )
    assert bad.status_code == 400

    run = report_request(
        world,
        world.engineer_a,
        world.customer_a,
        django_capture_on_commit_callbacks,
        "patch_failures",
        filters={"kind": "third_party"},
    )
    lines = [r for r in csv.reader(io.StringIO(download(world, world.engineer_a, run["id"]).decode("utf-8-sig")))]
    data = [r for r in lines if r and not r[0].startswith("# ")]
    assert data[0][:3] == ["device_id", "hostname", "patch_type"]
    assert [r[2] for r in data[1:]] == ["Third-party"] and "Chrome" in data[1][6]
