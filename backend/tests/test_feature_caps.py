"""USR-01: the old "manage exceptions" capability is split into one settings capability per feature area."""

from __future__ import annotations

import pytest

from apps.accounts import roles
from apps.accounts.roles import Cap
from apps.customers.models import CustomerMembership

from .test_vsa1_hierarchy_network import asset, env, run, synced  # noqa: F401

pytestmark = pytest.mark.django_db

AREA_CAPS = {
    "patching": Cap.CUSTOMER_PATCHING_MANAGE,
    "devices": Cap.CUSTOMER_DEVICES_MANAGE,
    "sites": Cap.CUSTOMER_SITES_MANAGE,
    "networks": Cap.CUSTOMER_NETWORKS_MANAGE,
}
# One settings write per area; an empty body is enough: allowed → 400/201/200, refused → 403/404.
AREA_WRITES = {
    "patching": ["compliance-baselines/", "patch-policy-baselines/"],
    "devices": ["health-thresholds/", "custom-field-allowlist/", "software-exceptions/"],
    "sites": ["groups/51/settings/?instance={inst}"],
    "networks": ["expected-subnets/"],
}


@pytest.fixture
def only_caps(monkeypatch):
    holder: dict[str, frozenset[str]] = {"caps": frozenset({Cap.CUSTOMER_READ})}
    monkeypatch.setattr(CustomerMembership, "capabilities", property(lambda self: holder["caps"]))
    return holder


@pytest.mark.parametrize("area", sorted(AREA_CAPS))
def test_each_settings_write_needs_its_feature_cap(world, synced, only_caps, area):  # noqa: F811
    only_caps["caps"] = frozenset({Cap.CUSTOMER_READ, AREA_CAPS[area]})
    client = world.client(world.viewer_a)
    base = f"/api/v1/customers/{world.customer_a.id}/"
    for path in AREA_WRITES[area]:
        status = client.post(base + path.format(inst=synced["inst"].id), {}, format="json").status_code
        assert status not in (403, 404), (area, path, status)
    for other, paths in AREA_WRITES.items():
        if other == area:
            continue
        for path in paths:
            status = client.post(base + path.format(inst=synced["inst"].id), {}, format="json").status_code
            assert status in (403, 404), (area, other, path, status)


def test_admin_role_has_all_four():
    for key in (roles.SUPER_ADMIN, roles.ADMIN):
        assert set(AREA_CAPS.values()) <= roles.capabilities_for_role(key)


def test_engineer_has_none():
    for key in (roles.ENGINEER, roles.VIEWER):
        assert not set(AREA_CAPS.values()) & roles.capabilities_for_role(key)


def test_manage_exceptions_is_gone():
    assert not hasattr(Cap, "CUSTOMER_MANAGE_EXCEPTIONS")
