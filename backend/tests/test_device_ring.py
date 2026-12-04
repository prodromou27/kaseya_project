"""DEV-03: the device page shows the device's ring (portal ring custom field). Fixture-based - NOT live."""

from __future__ import annotations

import pytest

from apps.core.models import PortalSettings
from apps.inventory.models import Asset

from .test_patching_overview import synced  # noqa: F401
from .test_vsa1_hierarchy_network import env  # noqa: F401

pytestmark = pytest.mark.django_db


def detail(world, hostname, user=None):
    a = Asset.objects.get(
        customer=world.customer_a, observations__hostname=hostname, observations__generation__is_current=True
    )
    r = world.client(user or world.viewer_a).get(f"/api/v1/assets/{a.id}/")
    assert r.status_code == 200, r.content
    return r.json()


def test_ring_is_null_without_a_ring_field(world, synced):  # noqa: F811
    assert detail(world, "PC1")["ring"] is None


def test_ring_value_from_the_ring_field(world, synced):  # noqa: F811
    PortalSettings.objects.update_or_create(pk=1, defaults={"ring_field_name": "patch ring"})
    assert detail(world, "PC1")["ring"] == {"field": "patch ring", "value": "Ring 0", "status": "collected"}
    assert detail(world, "PC2")["ring"]["value"] == "Ring 1"
    # Custom fields collected but no ring field on this device: empty value, not "Ring 0".
    assert detail(world, "PC4")["ring"] == {"field": "patch ring", "value": "", "status": "collected"}
