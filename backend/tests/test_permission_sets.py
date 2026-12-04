"""USR-02: feature levels, permission sets and effective capabilities."""

from __future__ import annotations

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

from apps.accounts import features, roles
from apps.accounts.models import PermissionSet
from apps.accounts.scope import capabilities_for_customer, invalidate_cache
from apps.customers.models import CustomerMembership

from .factories import CustomerFactory, MembershipFactory, UserFactory, role

BEFORE = ("accounts", "0003_user_preferences")


def test_builtin_sets_equal_roles():
    sets = features.BUILTIN_SETS
    assert features.capabilities(sets["Read only"]) == roles.capabilities_for_role(roles.VIEWER)
    assert features.capabilities(sets["Technician"]) == roles.capabilities_for_role(roles.ENGINEER)
    assert features.capabilities(sets["Customer administrator"]) == roles.capabilities_for_role(roles.ADMIN)
    senior = features.capabilities(sets["Senior technician"])
    assert roles.capabilities_for_role(roles.ENGINEER) < senior
    assert roles.Cap.CUSTOMER_APPROVE_MOVE in senior and roles.Cap.CUSTOMER_CF_APPROVE in senior
    assert roles.Cap.CUSTOMER_MANAGE_MEMBERS not in senior


def test_levels_include_lower_levels_and_view_grants_read():
    assert features.capabilities({}) == {roles.Cap.CUSTOMER_READ}
    approve = features.capabilities({"group_moves": "approve"})
    assert {roles.Cap.CUSTOMER_PROPOSE_MOVE, roles.Cap.CUSTOMER_APPROVE_MOVE} <= approve


def test_unknown_feature_rejected():
    with pytest.raises(ValueError):
        features.validate_levels({"no_such_feature": "act"})
    with pytest.raises(ValueError):
        features.validate_levels({"patching": "none"})
    with pytest.raises(ValueError):
        features.validate_levels(["patching"])
    assert features.validate_levels({"patching": "act"}) == {"patching": "act"}


@pytest.mark.django_db
def test_overrides_raise_and_lower():
    tech = PermissionSet.objects.get(name="Technician")
    user = UserFactory(permission_set=tech, permission_overrides={"patching": "act", "group_moves": "view"})
    levels = features.effective_levels(user)
    assert levels["patching"] == "act" and levels["group_moves"] == "view" and levels["reports"] == "act"
    caps = features.capabilities(levels)
    assert roles.Cap.CUSTOMER_PATCHING_MANAGE in caps
    assert roles.Cap.CUSTOMER_PROPOSE_MOVE not in caps
    assert features.effective_levels(UserFactory()) is None  # legacy: no set


@pytest.mark.django_db
def test_set_applies_only_to_member_customers():
    admin_set = PermissionSet.objects.get(name="Customer administrator")
    a, b = CustomerFactory(code="AAA"), CustomerFactory(code="BBB")
    user = UserFactory(permission_set=admin_set)
    MembershipFactory(customer=a, user=user, role=role("viewer"))
    invalidate_cache(user)
    assert roles.Cap.CUSTOMER_MANAGE_MEMBERS in capabilities_for_customer(user, a.id)
    assert capabilities_for_customer(user, b.id) == frozenset()
    m = CustomerMembership.objects.get(customer=a, user=user)
    m.is_active = False
    m.save()
    invalidate_cache(user)
    assert capabilities_for_customer(user, a.id) == frozenset()


def _caps(apps_, user_id) -> dict:
    """Per-customer capabilities computed the legacy way from historical rows."""
    membership = apps_.get_model("customers", "CustomerMembership")
    out = {}
    for m in membership.objects.filter(user_id=user_id).select_related("role"):
        caps = set(roles.capabilities_for_role(m.role.key))
        if m.can_export:
            caps.add(roles.Cap.CUSTOMER_EXPORT)
        out[m.customer_id] = frozenset(caps)
    return out


@pytest.mark.django_db(transaction=True)
def test_migration_preserves_capabilities():
    executor = MigrationExecutor(connection)
    executor.migrate([BEFORE])
    executor = MigrationExecutor(connection)
    old = executor.loader.project_state(list(executor.loader.applied_migrations)).apps
    user_m, cust_m, mem_m, role_m = (
        old.get_model("accounts", "User"),
        old.get_model("customers", "Customer"),
        old.get_model("customers", "CustomerMembership"),
        old.get_model("accounts", "Role"),
    )
    # Transactional tests flush tables, so seeded roles may be gone when this runs after them.
    r = {
        key: role_m.objects.get_or_create(key=key, defaults={"name": key, "is_global": False})[0]
        for key in ("viewer", "engineer", "admin")
    }
    c1 = cust_m.objects.create(code="C1", name="C1")
    c2 = cust_m.objects.create(code="C2", name="C2")
    mixes = {
        "viewer": [("viewer", False)],
        "viewer-export": [("viewer", True), ("viewer", True)],
        "viewer-mixed-export": [("viewer", True), ("viewer", False)],
        "engineer": [("engineer", False), ("engineer", True)],
        "admin": [("admin", False)],
        "mixed": [("admin", False), ("viewer", False)],
        "none": [],
    }
    users = {}
    for name, ms in mixes.items():
        u = user_m.objects.create(email=f"{name}@example.test")
        for (role_key, export), cust in zip(ms, (c1, c2), strict=False):
            mem_m.objects.create(customer=cust, user=u, role=r[role_key], can_export=export)
        users[name] = u.id
    before = {name: _caps(old, uid) for name, uid in users.items()}

    executor = MigrationExecutor(connection)
    executor.migrate(executor.loader.graph.leaf_nodes())  # through AFTER and any later migration
    from apps.accounts.models import User

    expected_set = {
        "viewer": "Read only",
        "viewer-export": "Read only",
        "viewer-mixed-export": None,
        "engineer": "Technician",
        "admin": "Customer administrator",
        "mixed": None,
        "none": None,
    }
    for name, uid in users.items():
        user = User.objects.select_related("permission_set").get(id=uid)
        assert (user.permission_set.name if user.permission_set else None) == expected_set[name], name
        after = {m.customer_id: m.capabilities for m in CustomerMembership.objects.filter(user=user)}
        assert after == before[name], name
    assert User.objects.get(id=users["viewer-export"]).permission_overrides == {"reports": "act"}
    # And back: the reverse migration drops the columns and sets cleanly.
    executor = MigrationExecutor(connection)
    executor.migrate([BEFORE])
    executor = MigrationExecutor(connection)
    executor.migrate(executor.loader.graph.leaf_nodes())
