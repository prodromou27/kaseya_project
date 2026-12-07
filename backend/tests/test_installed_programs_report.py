"""SW-RPT-01: Installed programs report - every program the source reported, per version, with device counts.

Fixture-based (VSA X fixture transport), NOT live.
"""

from __future__ import annotations

import pytest

from .test_p2_reporting import csv_rows, devices, do_sync, download, env, request  # noqa: F401

pytestmark = pytest.mark.django_db

CHROME, ZIP = ("Google Chrome", "Google LLC"), ("7-Zip 23.01 (x64)", "Igor Pavlov")


def sw(name_publisher, version):
    return {"Name": name_publisher[0], "Publisher": name_publisher[1], "Version": version}


@pytest.fixture
def installed(world, env):  # noqa: F811
    a = devices(11, "a", 3)
    a[0]["InstalledSoftware"] = [sw(CHROME, "1.0"), sw(ZIP, "23.01")]
    a[1]["InstalledSoftware"] = [sw(CHROME, "2.0")]
    # The same program listed twice on one device is still one device.
    a[2]["InstalledSoftware"] = [
        sw(CHROME, "2.0"),
        {**sw(CHROME, "2.0"), "InstallDate": "x"},
        # Microsoft and Windows components: left out unless asked for.
        sw(("Microsoft Edge", "Microsoft Corporation"), "131.0"),
        sw(("Microsoft Visual C++ 2015-2022 Redistributable (x64)", "Microsoft Corporation"), "14.40"),
        sw(("Windows Driver Package - Intel", ""), "1.0"),
        sw(("Teams Machine-Wide Installer", "Microsoft"), "1.5"),
    ]
    assert do_sync(env["ma"], world.engineer_a, a).state == "completed"
    b = devices(22, "b", 2)
    b[0]["InstalledSoftware"] = [sw(("Other Tenant App", "B Corp"), "9")]
    assert do_sync(env["mb"], world.engineer_b, b).state == "completed"
    return env


def export(world, capture, filters=None, fmt="csv"):
    run = request(world, world.engineer_a, world.customer_a, capture, "installed_programs", fmt=fmt, filters=filters)
    return run, download(world, world.engineer_a, run["id"])


def test_lists_each_program_version_with_device_counts(world, installed, django_capture_on_commit_callbacks):
    _, raw = export(world, django_capture_on_commit_callbacks)
    _, rows = csv_rows(raw)
    assert rows == [
        ["Google Chrome", "Google LLC", "2.0", "2", "3"],
        ["Google Chrome", "Google LLC", "1.0", "1", "3"],
        ["7-Zip 23.01 (x64)", "Igor Pavlov", "23.01", "1", "1"],
    ]
    assert not any("Other Tenant App" in r[0] for r in rows)  # never another customer's software


def test_microsoft_and_windows_components_only_when_asked(world, installed, django_capture_on_commit_callbacks):
    _, raw = export(world, django_capture_on_commit_callbacks, {"include_microsoft": True})
    programs = {r[0] for r in csv_rows(raw)[1]}
    assert {"Microsoft Edge", "Windows Driver Package - Intel", "Teams Machine-Wide Installer"} <= programs
    assert len(programs) == 6
    meta, _ = csv_rows(export(world, django_capture_on_commit_callbacks)[1])
    assert any("Microsoft" in line for line in meta)  # the export says what was left out


def test_search_narrows_by_name_or_publisher(world, installed, django_capture_on_commit_callbacks):
    _, raw = export(world, django_capture_on_commit_callbacks, {"search": "pavlov"})
    assert [r[0] for r in csv_rows(raw)[1]] == ["7-Zip 23.01 (x64)"]


@pytest.mark.parametrize("report_type", ["installed_programs", "installed_programs_summary"])
@pytest.mark.parametrize("fmt", ["xlsx", "pdf", "docx"])
def test_other_formats_build(world, installed, django_capture_on_commit_callbacks, fmt, report_type):
    run = request(world, world.engineer_a, world.customer_a, django_capture_on_commit_callbacks, report_type, fmt=fmt)
    assert download(world, world.engineer_a, run["id"])


def test_other_customers_cannot_export_it(world, installed, django_capture_on_commit_callbacks):
    resp = world.client(world.engineer_b).post(
        f"/api/v1/customers/{world.customer_a.id}/reports/", {"report_type": "installed_programs", "format": "csv"}
    )
    assert resp.status_code == 404


def test_one_row_per_program_with_all_versions_in_one_cell(world, installed, django_capture_on_commit_callbacks):
    run = request(
        world, world.engineer_a, world.customer_a, django_capture_on_commit_callbacks, "installed_programs_summary"
    )
    _, rows = csv_rows(download(world, world.engineer_a, run["id"]))
    assert rows == [
        ["Google Chrome", "Google LLC", "3", "2.0 · 2; 1.0 · 1"],
        ["7-Zip 23.01 (x64)", "Igor Pavlov", "1", "23.01 · 1"],
    ]
    run = request(
        world,
        world.engineer_a,
        world.customer_a,
        django_capture_on_commit_callbacks,
        "installed_programs_summary",
        filters={"include_microsoft": True, "search": "edge"},
    )
    assert csv_rows(download(world, world.engineer_a, run["id"]))[1] == [
        ["Microsoft Edge", "Microsoft Corporation", "1", "131.0 · 1"]
    ]
