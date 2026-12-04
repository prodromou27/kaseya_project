"""Stage 6 final review fixes (placement ring hint, wrong-placement link, hierarchy plan cost). Fixture-based."""

from __future__ import annotations

from unittest import mock

import pytest
from django.utils import timezone

from apps.core.models import PortalSettings
from apps.inventory import placement
from apps.inventory.models import DeviceCustomField, DeviceDetailFetch
from apps.inventory.queries import current_observations

from .test_group_placement import layout  # noqa: F401
from .test_patch_report import synced  # noqa: F401
from .test_patching import vsa  # noqa: F401
from .test_placement_compare import compare, placed, rows  # noqa: F401
from .test_vsa1_hierarchy_network import env  # noqa: F401

pytestmark = pytest.mark.django_db


def _ring(o, value):
    fetch, _ = DeviceDetailFetch.objects.get_or_create(
        observation=o,
        kind="custom_fields",
        defaults={
            "customer": o.customer,
            "asset": o.asset,
            "generation": o.generation,
            "status": "collected",
            "collected_at": timezone.now(),
        },
    )
    DeviceCustomField.objects.create(
        fetch=fetch, customer=o.customer, asset=o.asset, generation=o.generation, name="Patch Ring", value=value
    )


def test_ring_hint_does_not_depend_on_the_page(world, placed):  # noqa: F811
    PortalSettings.objects.update_or_create(pk=1, defaults={"ring_field_name": "patch ring"})
    obs = {o.hostname: o for o in current_observations(world.customer_a.id)}
    _ring(obs["BRPC3"], "Ring 1")
    _ring(obs["BRPC4"], "Ring 1")
    # Only group 51 devices are on this page; BRPC5's evidence points to group 61.
    pc5 = rows(compare(world.client(world.viewer_a), world.customer_a, group_id="51"))["BRPC5"]
    assert pc5["status"] == "move"
    assert pc5["ring"]["suggested"] == "Ring 1" and "2 of 2" in pc5["ring"]["reason"]


def test_wrong_placement_link_lists_exactly_the_counted_devices(world, layout):  # noqa: F811
    placement.save_rule(world.customer_a, world.admin_a, "Ministry", "Department")
    c = world.client(world.viewer_a)
    tree = c.get(f"/api/v1/customers/{world.customer_a.id}/hierarchy/").json()
    total = sum(o["counts"]["wrong_placement"] for o in tree["organizations"]) + tree["unassigned"]["wrong_placement"]
    data = compare(c, world.customer_a, placement="wrong")
    assert data["count"] == total >= 1
    assert all(next(e for e in r["evidence"] if e["kind"] == "custom_field")["group"] for r in data["results"])
    no_rule = c.get(f"/api/v1/customers/{world.customer_b.id}/group-placement/compare/", {"placement": "wrong"})
    assert no_rule.status_code in (400, 404)
    bad = c.get(f"/api/v1/customers/{world.customer_a.id}/group-placement/compare/", {"placement": "x"})
    assert bad.status_code == 400


def test_hierarchy_reuses_the_placement_plan(world, layout):  # noqa: F811
    placement.save_rule(world.customer_a, world.admin_a, "Ministry", "Department")
    c = world.client(world.viewer_a)
    url = f"/api/v1/customers/{world.customer_a.id}/hierarchy/"
    with mock.patch("apps.inventory.placement.plan", wraps=placement.plan) as spy:
        first = c.get(url, {"stale_days": 7}).json()
        second = c.get(url, {"stale_days": 30}).json()
    assert spy.call_count == 1
    assert first["unassigned"]["wrong_placement"] == second["unassigned"]["wrong_placement"]
    # A changed rule is a new plan.
    placement.save_rule(world.customer_a, world.admin_a, "Ministry", "")
    with mock.patch("apps.inventory.placement.plan", wraps=placement.plan) as spy:
        c.get(url)
    assert spy.call_count == 1
