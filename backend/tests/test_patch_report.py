"""PRP-01: full patch status report for a device scope. Fixture-based - NOT live."""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime, timedelta

import pytest
from openpyxl import load_workbook

from apps.integrations.vsa.fixtures import FixtureVsaTransport

from .test_p2_reporting import download
from .test_p2_reporting import request as report_request
from .test_patching import device, run, upd, vsa  # noqa: F401 - vsa is a fixture

pytestmark = pytest.mark.django_db
RECENT = (datetime.now(UTC) - timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")


@pytest.fixture
def synced(world, vsa):  # noqa: F811
    inst, mapping = vsa
    inst.notifications_budget = 10
    inst.save(update_fields=["notifications_budget"])
    failing = device(4, available=[])
    failing["_Notifications"] = [
        {
            "Id": 1,
            "Message": "Cumulative Update KB5099009 failed with error 0x80070643",
            "DateTime": RECENT,
            "Priority": "elevated",
        }
    ]
    data = [
        device(1, available=[upd("5099001", "Critical"), upd("5099002", "Important")]),  # Pending
        device(2, available=[]),  # Up to date (collected, nothing available)
        device(3),  # Not reported (update data not collected)
        failing,  # Failed (patch failure alert)
    ]
    r = run(mapping, world.engineer_a, FixtureVsaTransport(data))
    assert r.state == "completed", r.error_code
    return mapping


def _csv(world, capture, filters=None):
    run_ = report_request(world, world.engineer_a, world.customer_a, capture, "patch_status", filters=filters)
    lines = list(csv.reader(io.StringIO(download(world, world.engineer_a, run_["id"]).decode("utf-8-sig"))))
    data = [r for r in lines if r and not r[0].startswith("# ")]
    return data[0], data[1:]


def test_status_per_device_and_counts(world, synced, django_capture_on_commit_callbacks):
    header, rows = _csv(world, django_capture_on_commit_callbacks)
    col = {name: i for i, name in enumerate(header)}
    by_host = {r[col["hostname"]]: r for r in rows}
    assert {h: r[col["patch_status"]] for h, r in by_host.items()} == {
        "PC1": "Pending",
        "PC2": "Up to date",
        "PC3": "Not reported",
        "PC4": "Failed",
    }
    pc1 = by_host["PC1"]
    assert (pc1[col["os_updates_pending"]], pc1[col["pending_critical"]], pc1[col["pending_important"]]) == (
        "2",
        "1",
        "1",
    )
    assert by_host["PC4"][col["os_patch_failures"]] == "1" and by_host["PC4"][col["last_failure_utc"]]


def test_scope_filters_limit_the_devices(world, synced, django_capture_on_commit_callbacks):
    _, rows = _csv(world, django_capture_on_commit_callbacks, {"missing_updates": "critical"})
    assert [r[1] for r in rows] == ["PC1"]
    _, rows = _csv(world, django_capture_on_commit_callbacks, {"patch_failure": "any"})
    assert [r[1] for r in rows] == ["PC4"]


def test_excel_has_scope_summary_totals_and_detail_sheets(world, synced, django_capture_on_commit_callbacks):
    run_ = report_request(
        world, world.engineer_a, world.customer_a, django_capture_on_commit_callbacks, "patch_status", fmt="xlsx"
    )
    wb = load_workbook(io.BytesIO(download(world, world.engineer_a, run_["id"])), read_only=True)
    assert wb.sheetnames == [
        "Report",
        "Scope",
        "Summary by status",
        "By site",
        "By group",
        "Devices",
        "Patch failures",
        "Pending updates",
        "Installed updates",
    ]
    summary = {r[0]: r[1] for r in wb["Summary by status"].iter_rows(min_row=2, values_only=True)}
    assert summary == {"Failed": "1", "Pending": "1", "Up to date": "1", "Not reported": "1"}
    pending = list(wb["Pending updates"].iter_rows(min_row=2, values_only=True))
    assert sorted(r[3] for r in pending) == ["5099001", "5099002"]


def test_pdf_renders_and_templates_offer_scope_filters(world, synced, django_capture_on_commit_callbacks):
    run_ = report_request(
        world, world.engineer_a, world.customer_a, django_capture_on_commit_callbacks, "patch_status", fmt="pdf"
    )
    assert download(world, world.engineer_a, run_["id"]).startswith(b"%PDF")
    templates = {t["key"]: t for t in world.client(world.engineer_a).get("/api/v1/report-templates/").json()}
    assert set(templates["patch_status"]["filters"]) == {
        "device_scope",
        "site",
        "group_id",
        "instance",
        "role",
        "os",
        "patch_policy",
        "patch_failure",
        "missing_updates",
    }
    # Another customer's user cannot create it for this customer.
    resp = world.client(world.engineer_b).post(
        f"/api/v1/customers/{world.customer_a.id}/reports/", {"report_type": "patch_status", "format": "csv"}
    )
    assert resp.status_code == 404


def test_only_policy_approved_updates_make_a_device_pending(world, vsa, django_capture_on_commit_callbacks):  # noqa: F811
    from apps.patching.patch_report import approved_severities

    _, mapping = vsa
    data = [
        device(1, available=[upd("5099101", "Unspecified"), upd("5099102", "Moderate")]),  # optional only
        device(2, available=[upd("5099103", "Critical")]),
    ]
    r = run(mapping, world.engineer_a, FixtureVsaTransport(data))
    assert r.state == "completed", r.error_code
    header, rows = _csv(world, django_capture_on_commit_callbacks)
    col = {name: i for i, name in enumerate(header)}
    by_host = {r[col["hostname"]]: r for r in rows}
    assert by_host["PC1"][col["patch_status"]] == "Up to date"
    assert (by_host["PC1"][col["os_updates_pending"]], by_host["PC1"][col["os_updates_optional"]]) == ("0", "2")
    assert by_host["PC2"][col["patch_status"]] == "Pending"
    # The policy's approve rules decide (documented OsRules shape).
    rules = [
        {"Field": "SEVERITY", "Operator": "CONTAINS", "Severity": "CRITICAL", "Action": "APPROVE_AND_INSTALL"},
        {"Field": "SEVERITY", "Operator": "CONTAINS", "Severity": "OPTIONAL", "Action": "SKIP_AND_REVIEW"},
    ]
    assert approved_severities(rules) == {"critical"}
    assert approved_severities([]) == {"critical", "important"}
    assert approved_severities([{**rules[1], "Action": "APPROVE_AND_INSTALL"}]) == {"*"}
