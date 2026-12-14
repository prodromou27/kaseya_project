"""PST-01/PST-02: pending reboots and failing updates from the VSA X "Patch state" script (fixture data only)."""

from __future__ import annotations

from datetime import timedelta

import pytest
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.audit.models import AuditEvent
from apps.integrations.vsa.demo_data import PATCH_STATE_SCRIPT
from apps.patching import patch_state
from apps.patching.models import DevicePatchState

from .test_automation import demo  # noqa: F401  (demo tenant synced for customer A)
from .test_script_values import resync

pytestmark = pytest.mark.django_db


def v(**values):
    return {k: {"value": x, "type": "Text"} for k, x in values.items()}


def test_parse_reads_the_documented_format_and_skips_malformed_entries():
    parsed = patch_state.parse(
        v(
            PatchStateVersion="1",
            RebootPending="Yes",
            RebootReasons="WindowsUpdate, Bogus,ComponentServicing",
            LastInstallAt="2026-12-01T03:00:00Z",
            FailedAttempts30d="4",
            FailingUpdates="2026-12-02T03:00:00Z|KB5099002|800F0922;garbage;"
            "2026-12-05T03:00:00Z|KB5099001|0x80070643;2026-12-06T03:00:00Z|KB1|nonsense;"
            "2026-12-07T03:00:00Z|-|aborted",
        )
    )
    assert parsed["reboot_pending"] is True
    assert parsed["reboot_reasons"] == ["ComponentServicing", "WindowsUpdate"]
    assert parsed["last_install_at"].isoformat() == "2026-12-01T03:00:00+00:00"
    assert parsed["failed_attempts_30d"] == 4
    assert [(f["kb"], f["code"]) for f in parsed["failing_updates"]] == [
        ("", "aborted"),
        ("KB5099001", "0x80070643"),
        ("KB5099002", "0x800f0922"),
    ]
    # Missing or unreadable values stay unknown: never "no reboot" or "no failures".
    empty = patch_state.parse(v(RebootPending="maybe", FailedAttempts30d="-1"))
    assert empty["reboot_pending"] is None and empty["failed_attempts_30d"] is None and empty["last_install_at"] is None
    assert patch_state.parse(v(RebootPending="No", RebootReasons="FileRename"))["reboot_pending"] is False
    assert all(f["attempts"] is None for f in parsed["failing_updates"])  # format 1: count unknown


def test_parse_format_2_reads_attempts_per_update():
    failing = patch_state.parse(
        v(
            PatchStateVersion="2",
            FailingUpdates="2026-12-05T03:00:00Z|KB5099001|0x80070643|3;2026-12-04T03:00:00Z|KB5099002|0x800f0922|1;"
            "2026-12-03T03:00:00Z|KB5099003|0x800f0922|x;2026-12-02T03:00:00Z|KB5099004|0x800f0922|1|9",
        )
    )["failing_updates"]
    assert [(f["kb"], f["attempts"]) for f in failing] == [("KB5099001", 3), ("KB5099002", 1)]  # bad counts skipped
    assert [f["kb"] for f in patch_state.repeated(failing)] == ["KB5099001"]
    assert patch_state.repeated([{"kb": "KB1", "code": "0x80070643", "at": "", "attempts": None}]) == []


def make_patch_collector(world, demo, **extra):  # noqa: F811
    return world.client(world.super_admin).post(
        "/api/v1/script-collectors/",
        {
            "integration_instance": str(demo.id),
            "script_external_id": PATCH_STATE_SCRIPT,
            "label": "Patch state",
            "allowed_variables": ["RebootPending"],
            "purpose": "patch_state",
            **extra,
        },
        format="json",
    )


def test_patch_status_page_counts_reboots_and_failures(world, demo):  # noqa: F811
    url = f"/api/v1/customers/{world.customer_a.id}/patch-status/"
    before = world.client(world.viewer_a).get(url).json()
    assert before["summary"]["configured"] is False and before["summary"]["reboot_pending"] == 0
    assert all(r["reboot_pending"] is None and r["script"] == "not_read" for r in before["results"])
    issues = world.client(world.viewer_a).get(f"/api/v1/customers/{world.customer_a.id}/assets/issues/").json()
    assert issues["pending_reboot"] is None  # not configured: unknown, never 0

    created = make_patch_collector(world, demo)
    assert created.status_code == 201, created.content
    assert created.json()["allowed_variables"] == patch_state.VARIABLES  # names fixed by the portal's script
    assert make_patch_collector(world, demo).status_code == 400  # one Patch state collector per source
    resync(world, demo)

    body = world.client(world.viewer_a).get(url).json()
    s = body["summary"]
    assert s["configured"] is True and s["devices"] == 130
    assert (s["script_collected"], s["script_never_run"]) == (32, 98)
    assert (s["reboot_pending"], s["failing"], s["failed_attempts_30d"]) == (8, 5, 15)
    assert s["repeat_failing"] == 5
    first = body["results"][0]
    assert first["failing_updates"] and first["last_failure"]["kb"] == "KB5099001"
    assert [(f["kb"], f["attempts"]) for f in first["failing_updates"]] == [("KB5099001", 3), ("KB5099002", 1)]
    assert first["repeat_failing"] is True
    assert first["last_failure"]["code"] == "0x80070643" and first["last_failure"]["fix"]  # cause library
    rebooting = [r for r in body["results"] if r["reboot_pending"]]
    assert all(r["reboot_reasons"] == ["ComponentServicing", "WindowsUpdate"] and r["reboot_since"] for r in rebooting)
    assert all(r["last_install_source"] == "script" for r in body["results"] if r["script"] == "collected")

    assert world.client(world.viewer_a).get(url, {"show": "reboot"}).json()["count"] == 8
    assert world.client(world.viewer_a).get(url, {"show": "failing"}).json()["count"] == 5
    assert world.client(world.viewer_a).get(url, {"show": "not_collected"}).json()["count"] == 98
    assert world.client(world.viewer_a).get(url, {"show": "repeat"}).json()["count"] == 5
    assert world.client(world.viewer_a).get(url, {"show": "nope"}).status_code == 400
    one = world.client(world.viewer_a).get(url, {"asset": first["asset_id"]}).json()
    assert one["count"] == 1 and one["results"][0]["hostname"] == first["hostname"]
    assert world.client(world.viewer_a).get(url, {"asset": "nope"}).status_code == 400
    from apps.inventory.models import Asset

    other = Asset.objects.filter(customer=world.customer_b).first()
    if other is not None:  # another customer's device is never shown through customer A
        assert world.client(world.viewer_a).get(url, {"asset": str(other.id)}).json()["count"] == 0
    assert world.client(world.engineer_b).get(url).status_code == 404

    csv = world.client(world.viewer_a).get(url, {"show": "failing", "type": "csv"})
    assert csv.status_code == 200 and csv["Content-Type"].startswith("text/csv")
    lines = csv.content.decode().strip().splitlines()
    assert lines[0].startswith("Device,Site,Group") and len(lines) == 6 and "0x80070643" in lines[1]
    assert AuditEvent.objects.filter(action="patch_status.exported", customer=world.customer_a).exists()

    overview = world.client(world.viewer_a).get(f"/api/v1/customers/{world.customer_a.id}/patching-overview/").json()
    assert overview["kpis"]["reboot_required"] == 8 and "Patch state script" in overview["reboot_note"]
    issues = world.client(world.viewer_a).get(f"/api/v1/customers/{world.customer_a.id}/assets/issues/").json()
    assert issues["pending_reboot"] == 8


def test_reboot_first_seen_is_kept_while_pending_and_cleared_after(world, demo):  # noqa: F811
    from apps.inventory.models import Asset

    collector = make_patch_collector(world, demo).json()
    from apps.automation.models import ScriptCollector

    c = ScriptCollector.objects.get(pk=collector["id"])
    asset = Asset.objects.filter(customer=world.customer_a).first()
    t0 = timezone.now() - timedelta(days=3)
    patch_state.record(c, asset, world.customer_a, v(RebootPending="Yes"), t0)
    patch_state.record(c, asset, world.customer_a, v(RebootPending="Yes"), t0 + timedelta(days=1))
    assert DevicePatchState.objects.get(asset=asset).reboot_first_seen_at == t0
    patch_state.record(c, asset, world.customer_a, v(RebootPending="No"), t0 + timedelta(days=2))
    assert DevicePatchState.objects.get(asset=asset).reboot_first_seen_at is None


def test_patch_state_row_must_carry_its_devices_customer(world, demo):  # noqa: F811
    from apps.automation.models import ScriptCollector
    from apps.inventory.models import Asset

    c = ScriptCollector.objects.get(pk=make_patch_collector(world, demo).json()["id"])
    asset = Asset.objects.filter(customer=world.customer_a).first()
    with pytest.raises(IntegrityError), transaction.atomic():
        DevicePatchState.objects.create(asset=asset, customer=world.customer_b, collector=c, read_at=timezone.now())


def test_script_download_lists_the_variables_the_parser_reads(world, client):
    assert client.get("/api/v1/patch-state-script/").status_code in (401, 403)
    r = world.client(world.viewer_a).get("/api/v1/patch-state-script/")
    assert r.status_code == 200 and r["Content-Disposition"].endswith('PatchState.ps1"')
    text = r.content.decode()
    assert all(f"Set-PortalOutput '{name}'" in text for name in patch_state.VARIABLES)


def test_patch_state_alerts_reboot_over_n_days_and_repeated_failures(world, demo):  # noqa: F811
    from rest_framework.exceptions import ValidationError

    from apps.alerts import engine
    from apps.alerts.models import Alert, AlertSubscription

    with pytest.raises(ValidationError):
        engine.clean_params("reboot_pending", {"days": 91})
    assert engine.clean_params("reboot_pending", {"days": 7}) == {"days": 7}
    make_patch_collector(world, demo)
    resync(world, demo)
    reboot = AlertSubscription.objects.create(
        user=world.viewer_a, customer=world.customer_a, kind="reboot_pending", params={"days": 7}, state=[]
    )
    repeat = AlertSubscription.objects.create(
        user=world.viewer_a, customer=world.customer_a, kind="update_failing_repeatedly", params={}, state=[]
    )
    assert engine.evaluate_customer(world.customer_a.id) == 1  # repeated failures only: no reboot is 7 days old
    alert = Alert.objects.get(subscription=repeat)
    assert alert.title.endswith("The same update fails twice on a device (5)") and "(KB5099001)" in alert.body
    assert alert.link == "/patching/status?show=repeat" and "KB5099002" not in alert.body  # failed once only

    old = DevicePatchState.objects.filter(customer=world.customer_a, reboot_pending=True)[:2]
    DevicePatchState.objects.filter(pk__in=[o.pk for o in old]).update(
        reboot_first_seen_at=timezone.now() - timedelta(days=8)
    )
    assert engine.evaluate_customer(world.customer_a.id) == 1  # nothing new for the repeat watch
    alert = Alert.objects.get(subscription=reboot)
    assert "Restart pending for more than 7 days (2)" in alert.title and alert.link == "/patching/status?show=reboot"
    assert engine.evaluate_customer(world.customer_a.id) == 0  # already alerted
