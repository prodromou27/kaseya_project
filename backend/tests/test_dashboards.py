"""DSH-01: custom dashboards (spec §8.1) and the Dashboards feature permission (§8.7)."""

from __future__ import annotations

import pytest

from apps.accounts import features, roles
from apps.accounts.models import PermissionSet
from apps.accounts.roles import Cap
from apps.audit.models import AuditEvent
from apps.dashboards.models import Dashboard
from apps.reporting.models import ReportDefinition

pytestmark = pytest.mark.django_db
KPI = {"id": "w1", "type": "kpi", "size": "s", "title": "", "config": {"metric": "devices"}}


def base(customer):
    return f"/api/v1/customers/{customer.id}/dashboards/"


def create(world, user=None, customer=None, **body):
    customer = customer or world.customer_a
    payload = {"name": "Morning check", "visibility": "private", "widgets": [KPI], **body}
    return world.client(user or world.engineer_a).post(base(customer), payload, format="json")


def definition(world, owner, shared, customer=None, report_type="custom"):
    return ReportDefinition.objects.create(
        customer=customer or world.customer_a,
        owner=owner,
        name="Rings",
        report_type=report_type,
        filters={"source": "devices", "columns": ["hostname"]},
        shared=shared,
    )


def report_widget(d):
    return {"id": "r1", "type": "report", "size": "m", "title": "Rings", "config": {"definition": str(d.id)}}


def test_create_and_list_visibility(world):
    mine = create(world).json()
    assert mine["is_mine"] is True and mine["can_edit"] is True and mine["pinned"] is False
    shared = create(world, name="Team", visibility="shared").json()
    names = lambda u: [d["name"] for d in world.client(u).get(base(world.customer_a)).json()]  # noqa: E731
    assert names(world.engineer_a) == ["Morning check", "Team"]
    assert names(world.admin_a) == ["Team"]  # another user's private dashboard is never listed
    assert names(world.viewer_a) == ["Team"]
    world.client(world.admin_a).post(f"{base(world.customer_a)}{shared['id']}/pin/")
    rows = world.client(world.viewer_a).get(base(world.customer_a)).json()
    assert rows[0]["pinned"] is True and rows[0]["can_edit"] is False and rows[0]["owner_name"]
    assert world.client(world.admin_a).get(f"{base(world.customer_a)}{mine['id']}/").status_code == 404


def test_dashboard_permissions(world):
    assert create(world, user=world.viewer_a).status_code in (403, 404)
    assert create(world, user=world.engineer_b).status_code == 404  # customer A is not theirs
    d = create(world, visibility="shared").json()
    url = f"{base(world.customer_a)}{d['id']}/"
    viewer = world.client(world.viewer_a)
    assert viewer.get(url).status_code == 200
    assert viewer.patch(url, {"name": "x"}, format="json").status_code in (403, 404)
    admin = world.client(world.admin_a)
    assert admin.patch(url, {"name": "x"}, format="json").status_code == 403  # not the owner
    assert admin.delete(url).status_code == 403
    assert world.client(world.engineer_b).get(url).status_code == 404
    assert world.client(world.engineer_a).patch(url, {"name": "Renamed"}, format="json").status_code == 200
    assert world.client(world.engineer_a).patch(url, {"pinned": True}, format="json").json()["pinned"] is False
    assert world.client(world.engineer_a).delete(url).status_code == 204


@pytest.mark.parametrize(
    "widgets",
    [
        [{**KPI, "type": "nope"}],
        [{**KPI, "config": {"metric": "secret"}}],
        [{**KPI, "size": "xl"}],
        [{**KPI, "id": "x" * 41}],
        [KPI, KPI],  # repeated id
        [{**KPI, "id": f"w{i}"} for i in range(25)],
        [{**KPI, "type": "alerts", "config": {"category": "other"}}],
        "not a list",
    ],
)
def test_widget_validation(world, widgets):
    assert create(world, widgets=widgets).status_code == 400


def test_filters_validation(world):
    ok = create(world, filters={"device_filters": {"site": "5"}, "days": 30})
    assert ok.status_code == 201 and ok.json()["filters"] == {"device_filters": {"site": "5"}, "days": 30}
    assert create(world, filters={"device_filters": {"software": "x"}}).status_code == 400  # not a dashboard filter
    assert create(world, filters={"days": 999}).status_code == 400


def test_widget_references_scoped_and_shared(world):
    own_private = definition(world, world.engineer_a, shared=False)
    other_private = definition(world, world.admin_a, shared=False)
    other_shared = definition(world, world.admin_a, shared=True)
    b_def = definition(world, world.engineer_b, shared=True, customer=world.customer_b)
    fixed = definition(world, world.engineer_a, shared=True, report_type="asset_inventory")
    assert create(world, widgets=[report_widget(own_private)]).status_code == 201
    assert create(world, widgets=[report_widget(other_shared)]).status_code == 201
    assert create(world, widgets=[report_widget(other_private)]).status_code == 400
    assert create(world, widgets=[report_widget(b_def)]).status_code == 400
    assert create(world, widgets=[report_widget(fixed)]).status_code == 400
    bad = {**report_widget(own_private), "config": {"definition": "not-a-uuid"}}
    assert create(world, widgets=[bad]).status_code == 400
    # A shared dashboard can only show shared reports: others could not open a private one.
    resp = create(world, visibility="shared", widgets=[report_widget(own_private)])
    assert resp.status_code == 400 and "shared" in str(resp.json()).lower()
    assert create(world, visibility="shared", widgets=[report_widget(other_shared)]).status_code == 201


def test_pin_requires_shared_and_cap(world):
    private = create(world).json()
    shared = create(world, name="Team", visibility="shared").json()
    admin = world.client(world.admin_a)
    assert admin.post(f"{base(world.customer_a)}{private['id']}/pin/").status_code == 404  # not visible to admin
    own = world.client(world.engineer_a)
    assert own.post(f"{base(world.customer_a)}{private['id']}/pin/").status_code in (403, 404)  # no pin cap
    assert admin.post(f"{base(world.customer_a)}{shared['id']}/pin/").status_code == 200
    # Making a pinned dashboard private unpins it.
    own.patch(f"{base(world.customer_a)}{shared['id']}/", {"visibility": "private"}, format="json")
    assert Dashboard.objects.get(pk=shared["id"]).pinned is False
    own.patch(f"{base(world.customer_a)}{shared['id']}/", {"visibility": "shared"}, format="json")
    admin.post(f"{base(world.customer_a)}{shared['id']}/pin/")
    assert admin.post(f"{base(world.customer_a)}{shared['id']}/unpin/").status_code == 200
    priv = Dashboard.objects.create(customer=world.customer_a, owner=world.admin_a, name="Mine", visibility="private")
    assert admin.post(f"{base(world.customer_a)}{priv.id}/pin/").status_code == 400


def test_audit_events(world):
    d = create(world, visibility="shared").json()
    url = f"{base(world.customer_a)}{d['id']}/"
    world.client(world.engineer_a).patch(url, {"name": "Renamed"}, format="json")
    world.client(world.admin_a).post(f"{url}pin/")
    world.client(world.admin_a).post(f"{url}unpin/")
    world.client(world.engineer_a).delete(url)
    events = AuditEvent.objects.filter(target_id=d["id"]).order_by("created_at", "id")
    assert [e.action for e in events] == [
        "dashboard.created",
        "dashboard.updated",
        "dashboard.pinned",
        "dashboard.unpinned",
        "dashboard.deleted",
    ]
    assert all(e.customer_id == world.customer_a.id for e in events)
    assert all("widgets" not in (e.metadata or {}) for e in events)


def test_feature_levels_grant_caps():
    assert features.FEATURES[0] == ("dashboards", "Dashboards")
    assert Cap.CUSTOMER_DASHBOARDS_MANAGE in features.capabilities({"dashboards": "act"})
    assert Cap.CUSTOMER_DASHBOARDS_PIN not in features.capabilities({"dashboards": "act"})
    assert Cap.CUSTOMER_DASHBOARDS_PIN in features.capabilities({"dashboards": "approve"})
    assert Cap.CUSTOMER_DASHBOARDS_MANAGE in roles.capabilities_for_role(roles.ENGINEER)
    assert Cap.CUSTOMER_DASHBOARDS_PIN not in roles.capabilities_for_role(roles.ENGINEER)
    assert Cap.CUSTOMER_DASHBOARDS_PIN in roles.capabilities_for_role(roles.ADMIN)
    assert Cap.CUSTOMER_DASHBOARDS_PIN in roles.capabilities_for_role(roles.SUPER_ADMIN)
    assert Cap.CUSTOMER_DASHBOARDS_MANAGE not in roles.capabilities_for_role(roles.VIEWER)


def test_builtin_sets_in_database_include_dashboards():
    levels = {s.name: s.levels for s in PermissionSet.objects.filter(builtin=True)}
    assert levels["Technician"]["dashboards"] == "act"
    assert levels["Senior technician"]["dashboards"] == "act"
    assert levels["Customer administrator"]["dashboards"] == "approve"
    assert "dashboards" not in levels["Read only"]


def test_customer_purge_removes_dashboards(world, django_capture_on_commit_callbacks):
    from .test_customer_delete import _archive, _delete

    create(world)
    create(world, user=world.engineer_b, customer=world.customer_b)
    _archive(world.customer_a)
    with django_capture_on_commit_callbacks(execute=True):
        assert _delete(world, world.customer_a).status_code == 202
    assert not Dashboard.objects.filter(customer=world.customer_a).exists()
    assert Dashboard.objects.filter(customer=world.customer_b).count() == 1


# --- stage 7 review follow-ups --------------------------------------------------------------------------------------


def test_owner_can_save_after_a_report_was_unshared(world):
    d = definition(world, world.admin_a, shared=True)
    board = create(world, visibility="shared", widgets=[KPI, report_widget(d)]).json()
    d.shared = False
    d.save()
    url = f"{base(world.customer_a)}{board['id']}/"
    client = world.client(world.engineer_a)
    # Renaming (the UI sends every widget back) keeps the stored report widget as it was.
    resp = client.patch(url, {"name": "Renamed", "widgets": board["widgets"]}, format="json")
    assert resp.status_code == 200, resp.content
    # A newly added widget for that report is still checked.
    extra = {**report_widget(d), "id": "r2"}
    assert client.patch(url, {"widgets": [*board["widgets"], extra]}, format="json").status_code == 400
    # The kept widget never shows the private report to others.
    data = f"/api/v1/customers/{world.customer_a.id}/report-definitions/{d.id}/data/"
    assert world.client(world.viewer_a).get(data).status_code == 404


def test_departed_owners_shared_dashboard_can_be_removed_by_approver(world):
    board = create(world, visibility="shared").json()
    url = f"{base(world.customer_a)}{board['id']}/"
    assert world.client(world.admin_a).delete(url).status_code == 403  # owner still active
    world.engineer_a.is_active = False
    world.engineer_a.save(update_fields=["is_active"])
    assert world.client(world.viewer_a).delete(url).status_code in (403, 404)  # no pin permission
    assert world.client(world.admin_a).patch(url, {"name": "x"}, format="json").status_code == 403  # delete only
    assert world.client(world.admin_a).delete(url).status_code == 204
    assert AuditEvent.objects.filter(action="dashboard.deleted", actor=world.admin_a).exists()


def test_can_delete_flag(world):
    board = create(world, visibility="shared").json()
    assert board["can_delete"] is True
    url = f"{base(world.customer_a)}{board['id']}/"
    assert world.client(world.admin_a).get(url).json()["can_delete"] is False
    world.engineer_a.is_active = False
    world.engineer_a.save(update_fields=["is_active"])
    assert world.client(world.admin_a).get(url).json()["can_delete"] is True
    assert world.client(world.viewer_a).get(url).json()["can_delete"] is False
