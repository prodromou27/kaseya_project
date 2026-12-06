"""PLC-01: placement evidence per device (subnet > custom field > name). Conflicting evidence is shown, never
auto-picked. Fixture-based - NOT live."""

from __future__ import annotations

import pytest

from apps.integrations.vsa.fixtures import FixtureVsaTransport
from apps.inventory.models import ExpectedSubnet

from .test_group_placement import layout  # noqa: F401
from .test_patch_report import synced  # noqa: F401
from .test_patching import vsa  # noqa: F401
from .test_vsa1_hierarchy_network import asset, env, run  # noqa: F401

pytestmark = pytest.mark.django_db


def _a_assets():
    return [
        asset(1, 11, ip="10.0.1.10", hostname="HQPC1"),
        asset(2, 11, ip="10.0.1.11", hostname="HQPC2"),
        asset(3, 11, ip="10.0.2.10", hostname="BRPC3", site=6, group=61),
        asset(4, 11, ip="10.0.2.11", hostname="BRPC4", site=6, group=61),
        asset(5, 11, ip="10.0.2.12", hostname="BRPC5"),  # group 51, but subnet and name say 61
        asset(6, 11, ip="10.0.1.12", hostname="BRPC6"),  # group 51: subnet says 51, name says 61
    ]


def approve(world, inst, customer, group, cidr):
    ExpectedSubnet.objects.create(
        customer=customer,
        integration_instance=inst,
        scope_type="group",
        scope_external_id=group,
        cidr=cidr,
        reason="t",
        state="approved",
        proposed_by=world.admin_a,
        reviewed_by=world.super_admin,
    )


@pytest.fixture
def placed(world, env):  # noqa: F811
    assert run(env["ma"], world.engineer_a, FixtureVsaTransport(_a_assets())).state == "completed"
    b = [asset(9, 22, ip="10.0.1.20", hostname="BRPC9", site=9, group=99)]
    assert run(env["mb"], world.engineer_b, FixtureVsaTransport(b)).state == "completed"
    approve(world, env["inst"], world.customer_a, "61", "10.0.2.0/24")
    approve(world, env["inst"], world.customer_a, "51", "10.0.1.0/24")
    approve(world, env["inst"], world.customer_b, "99", "10.0.1.0/24")
    return env


def compare(client, customer, **params):
    r = client.get(f"/api/v1/customers/{customer.id}/group-placement/compare/", params)
    assert r.status_code == 200, r.content
    return r.json()


def rows(data):
    return {r["hostname"]: r for r in data["results"]}


def test_evidence_and_suggestion(world, placed):
    data = compare(world.client(world.viewer_a), world.customer_a)
    assert data["count"] == 6 and data["rule"] is None
    r = rows(data)
    pc5 = r["BRPC5"]
    assert [e["kind"] for e in pc5["evidence"]] == ["subnet", "custom_field", "name"]  # strongest first
    subnet, field, name = pc5["evidence"]
    assert (
        subnet["group"]["external_id"] == "61"
        and subnet["basis"] == "approved_subnet"
        and "10.0.2.0/24" in subnet["detail"]
    )
    assert field["group"] is None and "No placement rule" in field["detail"]
    assert name["group"]["external_id"] == "61"
    assert pc5["status"] == "move" and pc5["suggested"]["external_id"] == "61" and pc5["reason"]
    assert r["HQPC1"]["status"] == "in_place" and r["HQPC1"]["suggested"]["external_id"] == "51"


def test_conflicting_evidence_is_never_picked(world, placed):
    pc6 = rows(compare(world.client(world.viewer_a), world.customer_a))["BRPC6"]
    by_kind = {e["kind"]: e for e in pc6["evidence"]}
    assert by_kind["subnet"]["group"]["external_id"] == "51"
    assert by_kind["name"]["group"]["external_id"] == "61"
    assert pc6["status"] == "conflict" and pc6["suggested"] is None and "disagree" in pc6["reason"]


def test_device_filters_and_paging(world, placed):
    c = world.client(world.viewer_a)
    data = compare(c, world.customer_a, group_id="61")
    assert sorted(rows(data)) == ["BRPC3", "BRPC4"]
    assert compare(c, world.customer_a, page_size=2)["count"] == 6
    assert len(compare(c, world.customer_a, page_size=2)["results"]) == 2


def test_evidence_scoped(world, placed):
    a = compare(world.client(world.viewer_a), world.customer_a)
    cited = {e["group"]["external_id"] for row in a["results"] for e in row["evidence"] if e["group"]}
    assert "99" not in cited
    b = compare(world.client(world.engineer_b), world.customer_b)
    assert [row["hostname"] for row in b["results"]] == ["BRPC9"]
    cited_b = {e["group"]["external_id"] for row in b["results"] for e in row["evidence"] if e["group"]}
    assert cited_b <= {"99"}  # never A's group 61 although the name prefix matches A's devices
    r = world.client(world.engineer_b).get(f"/api/v1/customers/{world.customer_a.id}/group-placement/compare/")
    assert r.status_code == 404


def test_custom_field_evidence_from_the_placement_rule(world, layout):  # noqa: F811
    from apps.inventory import placement

    placement.save_rule(world.customer_a, world.admin_a, "Ministry", "Department")
    data = compare(world.client(world.viewer_a), world.customer_a)
    assert data["rule"] == {"site_field": "Ministry", "group_field": "Department"}
    pc1 = rows(data)["PC1"]
    field = next(e for e in pc1["evidence"] if e["kind"] == "custom_field")
    assert field["group"]["external_id"] == "9011"  # Λογιστήριο
    assert pc1["suggested"] is None or pc1["suggested"]["external_id"] == "9011"
    pc4 = rows(data)["PC4"]
    assert next(e for e in pc4["evidence"] if e["kind"] == "custom_field")["group"] is None


@pytest.fixture
def unapproved(world, env):  # noqa: F811
    assert run(env["ma"], world.engineer_a, FixtureVsaTransport(_a_assets())).state == "completed"
    return env


def test_a_subnet_used_only_by_its_own_group_supports_it(world, unapproved):
    # No approved subnets: HQPC1's subnet 10.0.1.0/24 is seen only on devices of its own group 51.
    subnet = rows(compare(world.client(world.viewer_a), world.customer_a))["HQPC1"]["evidence"][0]
    assert subnet["group"]["external_id"] == "51" and subnet["basis"] == "observed_subnet"
    assert not subnet["ambiguous"]


def test_own_group_subnets_count_only_derived_networks(world, unapproved):
    # Same rules as the suggestions: an address whose network was not derived from a reported mask is not evidence.
    from apps.inventory.models import IpAddressObservation
    from apps.inventory.network import CidrStatus

    IpAddressObservation.objects.filter(customer=world.customer_a, address="10.0.1.11").update(
        network_cidr="10.0.2.0/24", cidr_status=CidrStatus.PREFIX_NOT_REPORTED
    )
    subnet = rows(compare(world.client(world.viewer_a), world.customer_a))["BRPC5"]["evidence"][0]
    assert not subnet["ambiguous"] and subnet["group"]["external_id"] == "61"


def test_its_own_group_name_counts_as_name_evidence_like_other_groups_names():
    # FINPC1 is alone in "Finance"; another group is called "Finland". Both names start like the device name, so the
    # name evidence is ambiguous - it must not point to Finland just because the own group's name was not compared.
    from types import SimpleNamespace

    from apps.inventory.placement_compare import _name

    finland = {"external_id": "2", "name": "Finland", "naming_strength": 3, "naming_evidence": ["Finland name"]}
    o = SimpleNamespace(hostname="FINPC1", site_name="")
    name = _name(o, {"external_id": "1", "name": "Finance"}, {"suggestions": [finland]}, {})
    assert name["group"] is None and name["ambiguous"]
    alone = _name(o, {"external_id": "1", "name": "Finance"}, {"suggestions": []}, {})
    assert alone["group"] == {"external_id": "1", "name": "Finance"}
