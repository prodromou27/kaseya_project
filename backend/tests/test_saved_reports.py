"""RPB-03: saved reports (private or shared), widget data and builder templates. Fixture-based - NOT live."""

from __future__ import annotations

import pytest

from apps.audit.models import AuditEvent
from apps.reporting import custom
from apps.reporting.models import ReportDefinition
from apps.reporting.registry import REPORT_TYPES

from .test_patching_overview import synced  # noqa: F401 - synced is a fixture
from .test_vsa1_hierarchy_network import env  # noqa: F401 - env is a fixture

pytestmark = pytest.mark.django_db
SPEC = {"source": "custom_fields", "group_by": "value", "chart": "bar", "title": "Rings"}


def base(world, customer=None):
    return f"/api/v1/customers/{(customer or world.customer_a).id}/report-definitions/"


def save(world, user, shared, spec=None, name="Rings"):
    resp = world.client(user).post(
        base(world),
        {"name": name, "report_type": "custom", "format": "csv", "filters": spec or SPEC, "shared": shared},
        format="json",
    )
    assert resp.status_code == 201, resp.content
    return resp.json()


def names(world, user):
    return {d["name"]: d for d in world.client(user).get(base(world)).json()["results"]}


def test_shared_definition_visible_to_other_exporter(world, synced):  # noqa: F811
    save(world, world.engineer_a, True, name="Team rings")
    seen = names(world, world.admin_a)
    assert seen["Team rings"]["shared"] is True and seen["Team rings"]["is_mine"] is False
    assert names(world, world.engineer_a)["Team rings"]["is_mine"] is True


def test_private_definition_hidden(world, synced):  # noqa: F811
    d = save(world, world.engineer_a, False, name="Mine only")
    assert "Mine only" not in names(world, world.admin_a)
    assert world.client(world.admin_a).get(f"{base(world)}{d['id']}/").status_code == 404


def test_only_owner_edits_or_deletes(world, synced):  # noqa: F811
    shared = save(world, world.engineer_a, True, name="Team")
    private = save(world, world.engineer_a, False, name="Private")
    admin = world.client(world.admin_a)
    assert admin.patch(f"{base(world)}{shared['id']}/", {"name": "x"}, format="json").status_code == 403
    assert admin.delete(f"{base(world)}{shared['id']}/").status_code == 403
    assert admin.patch(f"{base(world)}{private['id']}/", {"name": "x"}, format="json").status_code == 404
    owner = world.client(world.engineer_a)
    assert owner.patch(f"{base(world)}{shared['id']}/", {"shared": False}, format="json").status_code == 200
    assert owner.delete(f"{base(world)}{private['id']}/").status_code == 204


def test_share_audited(world, synced):  # noqa: F811
    d = save(world, world.engineer_a, False)
    world.client(world.engineer_a).patch(f"{base(world)}{d['id']}/", {"shared": True}, format="json")
    world.client(world.engineer_a).patch(f"{base(world)}{d['id']}/", {"shared": False}, format="json")
    actions = list(
        AuditEvent.objects.filter(target_id=d["id"], action__startswith="report_definition.")
        .order_by("created_at", "id")
        .values_list("action", flat=True)
    )
    assert actions == ["report_definition.shared", "report_definition.unshared"]


def test_data_action_viewer_can_read_shared_custom(world, synced):  # noqa: F811
    shared = save(world, world.engineer_a, True)
    private = save(world, world.engineer_a, False, name="P")
    fixed = ReportDefinition.objects.create(
        customer=world.customer_a, owner=world.engineer_a, name="F", report_type="asset_inventory", filters={}
    )
    viewer = world.client(world.viewer_a)
    body = viewer.get(f"{base(world)}{shared['id']}/data/").json()
    assert body["name"] == "Rings" and body["groups"] == [
        {"value": "Ring 1", "count": 2},
        {"value": "Ring 0", "count": 1},
    ]
    assert body["chart"] == "bar" and body["count"] == 3
    assert viewer.get(f"{base(world)}{private['id']}/data/").status_code == 404
    assert viewer.get(f"{base(world)}{fixed.id}/data/").status_code == 404
    assert world.client(world.engineer_a).get(f"{base(world)}{private['id']}/data/").status_code == 200
    assert not ReportDefinition.objects.get(pk=shared["id"]).schedules.exists()


def test_data_overrides_filters(world, synced):  # noqa: F811
    d = save(world, world.engineer_a, True)
    viewer = world.client(world.viewer_a)
    narrowed = viewer.get(f"{base(world)}{d['id']}/data/", {"group_id": "51"}).json()
    assert narrowed["count"] == 2 and narrowed["filters_applied"] == {"devices": True, "days": False}
    assert viewer.get(f"{base(world)}{d['id']}/data/", {"offline": "maybe"}).status_code == 400
    # A data set without devices ignores dashboard device filters and says so.
    groups = save(world, world.engineer_a, True, spec={"source": "groups"}, name="G")
    body = viewer.get(f"{base(world)}{groups['id']}/data/", {"group_id": "51", "days": "7"}).json()
    assert body["filters_applied"] == {"devices": False, "days": False} and body["count"] == 2
    errs = save(world, world.engineer_a, True, spec={"source": "patch_errors"}, name="E")
    body = viewer.get(f"{base(world)}{errs['id']}/data/", {"days": "7"}).json()
    assert body["filters_applied"]["days"] is True and body["count"] == 1
    assert viewer.get(f"{base(world)}{errs['id']}/data/", {"days": "0"}).status_code == 400


def test_data_scoped(world, synced):  # noqa: F811
    d = save(world, world.engineer_a, True)
    assert world.client(world.engineer_b).get(f"{base(world)}{d['id']}/data/").status_code == 404
    other = f"{base(world, world.customer_b)}{d['id']}/data/"
    assert world.client(world.super_admin).get(other).status_code == 404


def test_builder_presets_are_valid_specs(world):
    templates = {t["key"]: t for t in world.client(world.engineer_a).get("/api/v1/report-templates/").json()}
    presets = {k: t["builder_preset"] for k, t in templates.items() if t["builder_preset"]}
    assert {"asset_inventory", "stale_devices", "patch_failures", "patch_policy_coverage"} <= set(presets)
    for key, spec in presets.items():
        assert key in REPORT_TYPES
        assert custom.clean_spec(spec)["source"] == spec["source"]
    assert presets["patch_policy_coverage"]["chart"] == "donut"


def test_data_dashboard_filters_narrow_saved_filters(world, synced):  # noqa: F811
    """Final review: dashboard filters narrow a saved report further; they never replace its own filters."""
    spec = {"source": "devices", "columns": ["hostname"], "device_filters": {"group_id": "61"}, "days": None}
    d = save(world, world.engineer_a, True, spec=spec, name="Group 61")
    viewer = world.client(world.viewer_a)
    assert viewer.get(f"{base(world)}{d['id']}/data/").json()["count"] == 2
    # Group 51 on the dashboard and group 61 in the report: no device is in both.
    assert viewer.get(f"{base(world)}{d['id']}/data/", {"group_id": "51"}).json()["count"] == 0
    errs = save(world, world.engineer_a, True, spec={"source": "patch_errors", "days": 7}, name="E7")
    body = viewer.get(f"{base(world)}{errs['id']}/data/", {"days": "90"}).json()
    assert body["spec"]["days"] == 7  # the shorter range wins


def test_departed_owners_shared_report_can_be_removed_by_reports_approver(world, synced):  # noqa: F811
    d = save(world, world.engineer_a, True)
    url = f"{base(world)}{d['id']}/"
    assert world.client(world.admin_a).delete(url).status_code == 403
    world.engineer_a.is_active = False
    world.engineer_a.save(update_fields=["is_active"])
    assert world.client(world.admin_a).patch(url, {"name": "x"}, format="json").status_code == 403
    assert world.client(world.admin_a).delete(url).status_code == 204
    from apps.audit.models import AuditEvent

    ev = AuditEvent.objects.get(action="report_definition.deleted", target_id=d["id"])
    assert ev.actor_id == world.admin_a.pk and ev.metadata == {"owner_departed": True}


def test_only_custom_reports_can_be_shared(world, synced):  # noqa: F811
    resp = world.client(world.engineer_a).post(
        base(world),
        {"name": "Stale", "report_type": "stale_devices", "format": "csv", "filters": {}, "shared": True},
        format="json",
    )
    assert resp.status_code == 400 and "shared" in resp.json()["error"]["details"]


def test_report_can_delete_flag(world, synced):  # noqa: F811
    d = save(world, world.engineer_a, True)
    assert d["can_delete"] is True
    assert names(world, world.admin_a)["Rings"]["can_delete"] is False
    world.engineer_a.is_active = False
    world.engineer_a.save(update_fields=["is_active"])
    assert names(world, world.admin_a)["Rings"]["can_delete"] is True
