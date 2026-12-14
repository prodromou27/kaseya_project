"""PST-02: installed updates per day and pending updates over time per policy or ring (fixture data only)."""

from __future__ import annotations

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.audit.models import AuditEvent
from apps.patching.models import DeviceOsUpdate
from apps.patching.queries import current_device_updates, pending_by_device

from .test_automation import demo  # noqa: F401  (demo tenant synced for customer A)

pytestmark = pytest.mark.django_db


def installed_rows(world, n):
    """Installed-update reading is off by default: add ``n`` installed rows to the current snapshot (copies of
    pending rows of four different devices)."""
    pending = current_device_updates(world.customer_a.id).filter(state=DeviceOsUpdate.State.AVAILABLE)
    picked = {}
    for row in pending.order_by("id"):
        picked.setdefault(row.asset_id, row)
    rows = []
    for row in list(picked.values())[:n]:
        row.pk = None
        row.id = None
        row.state = DeviceOsUpdate.State.INSTALLED
        row.save()
        rows.append(row)
    assert len(rows) == n
    return rows


def test_installs_in_the_period_by_reported_date(world, demo):  # noqa: F811
    rows = installed_rows(world, 4)
    today = timezone.now().date()
    dates = [f"{today - timedelta(days=1)}T10:00:00", f"{today - timedelta(days=1)}T11:00:00", f"{today}T00:30:00"]
    for r, raw in zip(rows[:3], dates, strict=True):
        DeviceOsUpdate.objects.filter(pk=r.pk).update(installed_at_raw=raw)
    DeviceOsUpdate.objects.filter(pk=rows[3].pk).update(installed_at_raw=f"{today - timedelta(days=40)}T10:00:00")

    url = f"/api/v1/customers/{world.customer_a.id}/patch-installs/"
    body = world.client(world.viewer_a).get(url, {"days": 30}).json()
    assert body["count"] == 3 and len(body["per_day"]) == 30
    assert body["first_day"] == (today - timedelta(days=29)).isoformat()
    by_day = {d["day"]: d for d in body["per_day"]}
    assert by_day[str(today - timedelta(days=1))]["installs"] == 2 and by_day[str(today)]["installs"] == 1
    assert sum(d["installs"] for d in body["per_day"]) == 3
    assert [r["installed_at"] for r in body["results"]] == sorted(dates, reverse=True)  # newest first, as reported
    assert world.client(world.viewer_a).get(url, {"days": 90}).json()["count"] == 4

    kb = next(r["kb_article"] for r in body["results"] if r["kb_article"])
    found = world.client(world.viewer_a).get(url, {"days": 30, "search": f"KB{kb}"}).json()
    assert found["count"] >= 1 and all(r["kb_article"] == kb for r in found["results"])
    assert found["per_day"] == body["per_day"]  # the chart is for the period, the search narrows the list

    assert world.client(world.viewer_a).get(url, {"days": 14}).status_code == 400
    assert world.client(world.engineer_b).get(url).status_code == 404

    csv = world.client(world.viewer_a).get(url, {"days": 30, "type": "csv"})
    assert csv.status_code == 200 and csv["Content-Disposition"].startswith('attachment; filename="patch-installs-')
    lines = csv.content.decode().strip().splitlines()
    assert lines[0].startswith("Installed (as reported),Device,KB") and len(lines) == 4
    assert AuditEvent.objects.filter(action="patch_installs.exported", customer=world.customer_a).exists()


def test_pending_trend_per_policy_matches_the_current_pending_devices(world, demo):  # noqa: F811
    url = f"/api/v1/customers/{world.customer_a.id}/patch-pending-trend/"
    body = world.client(world.viewer_a).get(url, {"days": 30, "by": "policy"}).json()
    assert body["by"] == "policy" and sum(g["devices"] for g in body["groups"]) == 130
    assert [g["devices"] for g in body["groups"]] == sorted((g["devices"] for g in body["groups"]), reverse=True)
    assert body["points"], "the demo sync published a snapshot today"
    latest = body["points"][-1]
    assert [v["group"] for v in latest["groups"]] == [g["group"] for g in body["groups"]]
    assert sum(v["pending"] for v in latest["groups"]) == len(pending_by_device(world.customer_a.id))
    assert all(v["pending"] <= v["reporting"] for v in latest["groups"])

    ring = world.client(world.viewer_a).get(url, {"by": "ring"}).json()  # no ring field set: one group
    assert [g["group"] for g in ring["groups"]] == ["(no value)"]
    assert world.client(world.viewer_a).get(url, {"by": "site"}).status_code == 400
    assert world.client(world.viewer_a).get(url, {"days": "abc"}).status_code == 400
    assert world.client(world.engineer_b).get(url).status_code == 404


def test_pending_trend_follows_the_device_filters(world, demo):  # noqa: F811
    from apps.inventory.queries import current_observations

    site = (
        current_observations(world.customer_a.id)
        .exclude(site_external_id="")
        .values_list("site_external_id", flat=True)[0]
    )
    url = f"/api/v1/customers/{world.customer_a.id}/patch-pending-trend/"
    narrowed = world.client(world.viewer_a).get(url, {"site": site}).json()
    expected = current_observations(world.customer_a.id).filter(site_external_id=site).count()
    assert 0 < sum(g["devices"] for g in narrowed["groups"]) == expected < 130
