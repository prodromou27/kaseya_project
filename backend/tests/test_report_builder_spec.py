"""RPB-02: device filters, time range, grouping and chart in the builder specification. Fixture-based - NOT live."""

from __future__ import annotations

import csv
import io
from datetime import UTC

import pytest

from .test_patching_overview import synced  # noqa: F401 - synced is a fixture
from .test_vsa1_hierarchy_network import env  # noqa: F401 - env is a fixture

pytestmark = pytest.mark.django_db


def preview(world, spec, user=None, customer=None):
    customer = customer or world.customer_a
    return world.client(user or world.engineer_a).post(
        f"/api/v1/customers/{customer.id}/custom-reports/preview/", spec, format="json"
    )


def test_device_filters_narrow_rows(world, synced):  # noqa: F811
    body = preview(world, {"source": "devices", "columns": ["hostname"], "device_filters": {"group_id": "61"}}).json()
    assert body["count"] == 2 and sorted(r[0] for r in body["rows"]) == ["PC3", "PC4"]
    # Per-device rows of other data sets are narrowed the same way.
    errs = preview(world, {"source": "patch_errors", "device_filters": {"group_id": "51"}}).json()
    assert errs["count"] == 0


def test_device_filters_only_on_device_sources(world, synced):  # noqa: F811
    resp = preview(world, {"source": "subnets", "device_filters": {"group_id": "61"}})
    assert resp.status_code == 400 and "device_filters" in resp.json()["error"]["details"]


def test_invalid_device_filter_400(world, synced):  # noqa: F811
    for bad in ({"offline": "maybe"}, {"unknown_key": "x"}, ["group_id"]):
        resp = preview(world, {"source": "devices", "device_filters": bad})
        assert resp.status_code == 400, bad


def test_days_needs_time_field(world, synced):  # noqa: F811
    assert preview(world, {"source": "devices", "days": 7}).status_code == 400
    assert preview(world, {"source": "patch_errors", "days": 0}).status_code == 400
    assert preview(world, {"source": "patch_errors", "days": 7}).json()["count"] == 1
    assert preview(world, {"source": "patch_errors", "days": 365}).json()["count"] == 1


def test_group_counts_match_rows(world, synced):  # noqa: F811
    plain = preview(world, {"source": "custom_fields"}).json()
    grouped = preview(world, {"source": "custom_fields", "group_by": "value", "chart": "bar"}).json()
    assert sum(g["count"] for g in grouped["groups"]) == plain["count"] == grouped["count"]
    assert grouped["groups"] == [{"value": "Ring 1", "count": 2}, {"value": "Ring 0", "count": 1}]
    assert grouped["chart"] == "bar" and grouped["groups_truncated"] is False
    status = preview(world, {"source": "patch_status", "group_by": "policy"}).json()
    assert status["groups"] == [{"value": "(empty)", "count": 4}]  # no policy read in this fixture
    assert preview(world, {"source": "patch_status", "group_by": "offline_7d"}).json()["groups"][0]["value"] in (
        "yes",
        "no",
    )
    assert preview(world, {"source": "devices", "group_by": "nope"}).status_code == 400


def test_chart_requires_group_by(world, synced):  # noqa: F811
    assert preview(world, {"source": "devices", "chart": "bar"}).status_code == 400
    assert preview(world, {"source": "devices", "chart": "pie", "group_by": "group"}).status_code == 400
    assert preview(world, {"source": "devices", "chart": "line", "group_by": "group"}).status_code == 400
    assert preview(world, {"source": "devices"}).json()["chart"] == "table"


def test_line_groups_by_day_ascending(world, synced):  # noqa: F811
    body = preview(world, {"source": "devices", "group_by": "last_seen", "chart": "line"}).json()
    days = [g["value"] for g in body["groups"] if g["value"] != "(empty)"]
    assert days == sorted(days) and all(len(d) == 10 for d in days)


def test_grouped_export_csv(world, synced, django_capture_on_commit_callbacks):  # noqa: F811
    spec = {"source": "custom_fields", "group_by": "value", "chart": "donut", "title": "Rings"}
    with django_capture_on_commit_callbacks(execute=True):
        resp = world.client(world.engineer_a).post(
            f"/api/v1/customers/{world.customer_a.id}/reports/",
            {"report_type": "custom", "format": "csv", "filters": spec},
            format="json",
        )
    assert resp.status_code == 202, resp.content
    raw = b"".join(
        world.client(world.engineer_a).get(f"/api/v1/reports/{resp.json()['id']}/download/").streaming_content
    )
    lines = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"))))
    header = next(i for i, r in enumerate(lines) if r and not r[0].startswith("# "))
    assert lines[header] == ["Value", "Rows"]
    assert lines[header + 1 :] == [["Ring 1", "2"], ["Ring 0", "1"]]
    assert any("grouped by Value" in r[0] for r in lines[:header])


def test_report_with_device_filters_checked_for_customer(world, synced):  # noqa: F811
    resp = world.client(world.engineer_a).post(
        f"/api/v1/customers/{world.customer_a.id}/reports/",
        {"report_type": "custom", "format": "csv", "filters": {"source": "devices", "device_filters": {"x": "1"}}},
        format="json",
    )
    assert resp.status_code == 400


def test_preview_scoped(world, synced):  # noqa: F811
    assert preview(world, {"source": "devices"}, user=world.engineer_b).status_code == 404
    rows = preview(world, {"source": "devices", "device_filters": {"group_id": "99"}}).json()
    assert rows["count"] == 0  # customer B's group id never matches A's devices


def test_line_keeps_newest_days():
    """Final review: a line chart past MAX_GROUPS days keeps the newest days and never adds an "Other" point."""
    from datetime import datetime, timedelta

    from apps.reporting import custom

    start = datetime(2026, 1, 1, tzinfo=UTC)
    rows = [{"occurred_at": start + timedelta(days=i)} for i in range(custom.MAX_GROUPS + 20)]
    groups, truncated = custom.grouped({"source": "patch_errors", "group_by": "occurred_at", "chart": "line"}, rows)
    values = [g["value"] for g in groups]
    assert truncated and "Other" not in values and len(values) == custom.MAX_GROUPS
    assert values[-1] == (start + timedelta(days=custom.MAX_GROUPS + 19)).date().isoformat()
    assert values == sorted(values)


def test_synthetic_groups_do_not_clash_with_real_values():
    from apps.reporting import custom

    rows = [{"group": "Other"}] + [{"group": f"G{i:02d}"} for i in range(custom.MAX_GROUPS + 5)]
    groups, truncated = custom.grouped({"source": "devices", "group_by": "group", "chart": "bar"}, rows)
    values = [g["value"] for g in groups]
    assert truncated and values.count("Other") <= 1 and values[-1] == custom.REST_GROUP
    assert custom.REST_GROUP.startswith("(") and custom.EMPTY_GROUP.startswith("(")


def test_sort_tolerates_mixed_value_types():
    """A column holding numbers and text, or dates with and without a time zone, sorts instead of failing."""
    from datetime import datetime

    from apps.reporting.custom import sort_rows

    rows = [{"v": "b"}, {"v": 3}, {"v": None}, {"v": "A"}, {"v": 1.5}, {"v": True}]
    assert [r["v"] for r in sort_rows(rows, "v", False)] == [True, 1.5, 3, "A", "b", None]
    dates = [{"d": datetime(2026, 1, 2, tzinfo=UTC)}, {"d": "2026-01-01T00:00:00"}, {"d": datetime(2026, 1, 3)}]
    out = sort_rows(dates, "d", True, dates=True)
    assert out[0]["d"] == datetime(2026, 1, 3) and out[-1]["d"] == "2026-01-01T00:00:00"
