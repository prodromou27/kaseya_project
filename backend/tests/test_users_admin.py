"""USR-03: users & permissions API, permission sets, user delete / anonymise."""

from __future__ import annotations

import pytest

from apps.accounts.models import PermissionSet, User
from apps.accounts.roles import Cap
from apps.accounts.scope import capabilities_for_customer
from apps.audit.models import AuditEvent
from apps.customers.models import CustomerMembership

from .factories import UserFactory, role

pytestmark = pytest.mark.django_db

SETS = "/api/v1/permission-sets/"
USERS = "/api/v1/users/"


def su(world):
    return world.client(world.super_admin)


def test_permission_set_crud_is_audited_and_validated(world):
    c = su(world)
    r = c.post(
        SETS, {"name": "Patch team", "description": "Patching only", "levels": {"patching": "act"}}, format="json"
    )
    assert r.status_code == 201, r.content
    sid = r.json()["id"]
    assert r.json()["builtin"] is False and r.json()["users"] == 0
    assert c.post(SETS, {"name": "Bad", "levels": {"no_such_feature": "act"}}, format="json").status_code == 400
    assert c.post(SETS, {"name": "Bad", "levels": {"patching": "none"}}, format="json").status_code == 400
    assert c.post(SETS, {"name": "Patch team", "levels": {}}, format="json").status_code == 400  # unique
    r = c.patch(f"{SETS}{sid}/", {"levels": {"patching": "act", "networks": "act"}}, format="json")
    assert r.status_code == 200
    ev = AuditEvent.objects.filter(action="permission_set.updated").latest("created_at")
    assert ev.metadata["changed_features"] == ["networks"] and ev.metadata["name"] == "Patch team"
    assert AuditEvent.objects.filter(action="permission_set.created", target_id=sid).exists()
    names = [s["name"] for s in c.get(SETS).json()]
    assert {"Read only", "Technician", "Senior technician", "Customer administrator", "Patch team"} <= set(names)
    assert c.delete(f"{SETS}{sid}/").status_code == 204
    assert AuditEvent.objects.filter(action="permission_set.deleted", target_id=sid).exists()


def test_permission_set_in_use_or_builtin_cannot_be_deleted(world):
    c = su(world)
    builtin = PermissionSet.objects.get(name="Technician")
    r = c.delete(f"{SETS}{builtin.id}/")
    assert r.status_code == 400
    assert c.patch(f"{SETS}{builtin.id}/", {"description": "Edited"}, format="json").status_code == 200
    custom = PermissionSet.objects.create(name="Custom", levels={})
    world.viewer_a.permission_set = custom
    world.viewer_a.save()
    r = c.delete(f"{SETS}{custom.id}/")
    assert r.status_code == 400 and "1 user" in r.content.decode()
    assert PermissionSet.objects.filter(id=custom.id).exists()


def test_patch_user_set_and_overrides_changes_effective_caps(world):
    c = su(world)
    tech = PermissionSet.objects.get(name="Technician")
    url = f"{USERS}{world.viewer_a.id}/"
    before = c.get(url).json()
    assert before["permission_set"] is None and before["effective_levels"] is None
    assert [m["code"] for m in before["customers"]] == ["ACME"] and before["customers"][0]["role"] == "viewer"
    r = c.patch(url, {"permission_set": str(tech.id), "permission_overrides": {"patching": "act"}}, format="json")
    assert r.status_code == 200, r.content
    body = r.json()
    assert body["effective_levels"]["patching"] == "act" and body["effective_levels"]["reports"] == "act"
    user = User.objects.get(id=world.viewer_a.id)
    caps = capabilities_for_customer(user, world.customer_a.id)
    assert {Cap.CUSTOMER_PATCHING_MANAGE, Cap.CUSTOMER_SYNC} <= caps
    assert capabilities_for_customer(user, world.customer_b.id) == frozenset()
    ev = AuditEvent.objects.filter(action="user.updated", target_id=str(user.id)).latest("created_at")
    assert set(ev.metadata["changed"]) == {"permission_set", "permission_overrides"}
    assert c.patch(url, {"permission_overrides": {"bogus": "act"}}, format="json").status_code == 400
    # Back to legacy roles.
    assert (
        c.patch(url, {"permission_set": None, "permission_overrides": {}}, format="json").json()["effective_levels"]
        is None
    )


def test_delete_without_history_removes_the_row(world):
    c = su(world)
    fresh = UserFactory(email="fresh@example.test")
    r = c.post(f"{USERS}{fresh.id}/delete/")
    assert r.status_code == 200 and r.json() == {"mode": "removed"}
    assert not User.objects.filter(id=fresh.id).exists()
    ev = AuditEvent.objects.get(action="user.deleted", target_id=str(fresh.id))
    assert ev.metadata == {"mode": "removed"}


def test_delete_with_history_anonymises_and_keeps_audit(world):
    c = su(world)
    user = world.engineer_a
    world.client(user).get(f"/api/v1/customers/{world.customer_a.id}/")  # any activity
    AuditEvent.objects.create(action="test.event", outcome="success", actor=user, actor_label=user.email)
    r = c.post(f"{USERS}{user.id}/delete/")
    assert r.status_code == 200 and r.json() == {"mode": "anonymised"}
    user.refresh_from_db()
    assert user.email == f"deleted-{user.id}@deleted.invalid"
    assert user.display_name == f"Deleted user #{str(user.id)[:8]}"
    assert user.is_active is False and not user.has_usable_password()
    assert user.oidc_subject is None and user.deleted_at is not None and user.preferences == {}
    m = CustomerMembership.objects.get(user=user)
    assert m.is_active is False and m.revoked_at is not None
    assert AuditEvent.objects.filter(action="test.event", actor=user).exists()
    ev = AuditEvent.objects.get(action="user.deleted", target_id=str(user.id))
    assert ev.metadata == {"mode": "anonymised"}
    assert str(user.id) not in [u["id"] for u in c.get(USERS).json()["results"]]
    assert c.get(f"{USERS}{user.id}/").status_code == 404
    assert c.post(f"{USERS}{user.id}/delete/").status_code == 404


def test_cannot_delete_self_or_last_super_admin(world):
    c = su(world)
    r = c.post(f"{USERS}{world.super_admin.id}/delete/")
    assert r.status_code == 400
    other = UserFactory(email="other.su@example.test", global_role=role("super_admin"))
    r = world.client(other).post(f"{USERS}{world.super_admin.id}/delete/")
    assert r.status_code == 200  # two super admins: one may go
    lone = UserFactory(email="third.su@example.test", global_role=role("super_admin"), is_active=False)
    r = world.client(other).post(f"{USERS}{lone.id}/delete/")
    assert r.status_code == 200  # inactive super admin is not "the last active" one
    assert User.objects.filter(global_role__key="super_admin", is_active=True).count() == 1


def test_last_active_super_admin_cannot_be_deleted_by_anyone(world):
    # Only one active super admin exists; the request comes from that same admin → self refusal; there is no
    # other active super admin who could ask. Guard is still checked server-side for the target.
    assert User.objects.filter(global_role__key="super_admin", is_active=True).count() == 1
    from apps.accounts.views import is_last_active_super_admin

    assert is_last_active_super_admin(world.super_admin)
    assert not is_last_active_super_admin(world.admin_a)


@pytest.mark.parametrize("who", ["admin_a", "engineer_a", "viewer_a", "outsider"])
def test_non_super_admin_refused(world, who):
    c = world.client(getattr(world, who))
    sid = PermissionSet.objects.get(name="Technician").id
    assert c.get(SETS).status_code == 403
    assert c.post(SETS, {"name": "x", "levels": {}}, format="json").status_code == 403
    assert c.patch(f"{SETS}{sid}/", {"description": "x"}, format="json").status_code == 403
    assert c.delete(f"{SETS}{sid}/").status_code == 403
    assert c.post(f"{USERS}{world.viewer_a.id}/delete/").status_code == 403
    assert c.patch(f"{USERS}{world.viewer_a.id}/", {"permission_overrides": {}}, format="json").status_code == 403


@pytest.mark.parametrize("change", ["delete", "demote", "deactivate"])
def test_removing_a_super_admin_locks_the_super_admin_rows(world, change):
    """Deferred review minor (M1): two super admins removing each other at the same moment cannot leave none. The
    check runs with the active super administrators locked, so the second request waits and then sees the first."""
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    other = UserFactory(email="other.su@example.test", global_role=role("super_admin"))
    c = world.client(other)
    with CaptureQueriesContext(connection) as q:
        if change == "delete":
            r = c.post(f"{USERS}{world.super_admin.id}/delete/")
        elif change == "demote":
            r = c.patch(f"{USERS}{world.super_admin.id}/", {"global_role": None}, format="json")
        else:
            r = c.patch(f"{USERS}{world.super_admin.id}/", {"is_active": False}, format="json")
    assert r.status_code == 200, r.content
    assert any("FOR UPDATE" in x["sql"] and "accounts_user" in x["sql"] for x in q.captured_queries)


def test_clearing_the_set_clears_its_adjustments(world):
    """Deferred review minor (M2): adjustments belong to a set; they must not come back when a set is given later."""
    c = su(world)
    tech = PermissionSet.objects.get(name="Technician")
    url = f"{USERS}{world.viewer_a.id}/"
    c.patch(url, {"permission_set": str(tech.id), "permission_overrides": {"patching": "approve"}}, format="json")
    assert c.patch(url, {"permission_set": None}, format="json").json()["permission_overrides"] == {}
    again = c.patch(url, {"permission_set": str(tech.id)}, format="json").json()
    assert again["permission_overrides"] == {} and again["effective_levels"]["patching"] != "approve"


def test_set_user_count_separates_inactive_users(world):
    """Deferred review minor (M5): the Users column counts active users; deactivated ones are shown apart."""
    c = su(world)
    custom = PermissionSet.objects.create(name="Custom", levels={})
    UserFactory(email="active.one@example.test", permission_set=custom)
    UserFactory(email="gone.one@example.test", permission_set=custom, is_active=False)
    row = next(s for s in c.get(SETS).json() if s["id"] == str(custom.id))
    assert (row["users"], row["inactive_users"]) == (1, 1)
    r = c.delete(f"{SETS}{custom.id}/")
    assert r.status_code == 400 and "2 users use this set (1 inactive)" in r.content.decode()
