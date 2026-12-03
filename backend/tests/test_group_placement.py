"""GMP-01: group moves proposed from device custom fields (site field + group field). Fixture-based - NOT live."""

from __future__ import annotations

import pytest
from django.utils import timezone

from apps.audit.models import AuditEvent
from apps.inventory import placement
from apps.inventory.models import (
    CustomFieldAllowlist,
    DeviceCustomField,
    DeviceDetailFetch,
    GroupNode,
    PlacementAlias,
    SiteNode,
)
from apps.inventory.queries import current_observations

from .test_patch_report import synced  # noqa: F401 - fixture
from .test_patching import vsa  # noqa: F401 - fixture

pytestmark = pytest.mark.django_db


def url(world, tail: str) -> str:
    return f"/api/v1/customers/{world.customer_a.id}/group-placement/{tail}"


def approve(world, *names: str) -> None:
    for name in names:
        CustomFieldAllowlist.objects.create(
            customer=world.customer_a,
            name=name,
            name_key=name.casefold(),
            reason="t",
            state="approved",
            proposed_by=world.admin_a,
            reviewed_by=world.super_admin,
        )


@pytest.fixture
def layout(world, synced):  # noqa: F811
    """Two sites (Greek name with accents, and Finance) with groups, and Ministry/Department values per device."""
    current = current_observations(world.customer_a.id)
    current.update(group_external_id="8001", group_name="Onboarding", site_external_id="800", site_name="New devices")
    obs = {o.hostname: o for o in current.select_related("generation")}
    any_obs = next(iter(obs.values()))
    gen, org = any_obs.generation, any_obs.organization_external_id

    def site(ext, name):
        return SiteNode.objects.create(
            generation=gen, customer=world.customer_a, external_id=ext, name=name, organization_external_id=org
        )

    def group(ext, name, site_ext):
        return GroupNode.objects.create(
            generation=gen,
            customer=world.customer_a,
            external_id=ext,
            name=name,
            is_active=True,
            site_external_id=site_ext,
            organization_external_id=org,
        )

    site("901", "Υπουργείο Υγείας")
    site("902", "Ministry of Finance")
    groups = {
        "acc": group("9011", "Λογιστήριο", "901"),
        "it_health": group("9012", "IT", "901"),
        "it_fin": group("9021", "IT", "902"),
    }
    approve(world, "Ministry", "Department")
    values = {
        "PC1": {"Ministry": "ΥΠΟΥΡΓΕΙΟ  ΥΓΕΙΑΣ", "Department": "λογιστήριο"},  # accents, case and spaces ignored
        "PC2": {"Ministry": "Υπουργείο Υγείας"},  # no Department
        "PC3": {"Ministry": "MoF", "Department": "it"},  # abbreviation: needs a mapping
        "PC4": {"Department": "IT"},  # no Ministry
    }
    for host, fields in values.items():
        o = obs[host]
        fetch, _ = DeviceDetailFetch.objects.update_or_create(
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
        for name, value in fields.items():
            DeviceCustomField.objects.create(
                fetch=fetch, customer=o.customer, asset=o.asset, generation=o.generation, name=name, value=value
            )
    return {"obs": obs, "groups": groups}


def by_host(plan):
    return {r["hostname"]: r for r in plan["rows"]}


def test_rule_needs_approved_fields_and_an_administrator(world, layout):
    admin = world.client(world.admin_a)
    assert admin.get(url(world, "plan/")).status_code == 400  # no rule yet
    bad = admin.post(url(world, "rule/"), {"site_field": "Secret"}, format="json")
    assert bad.status_code == 400 and "site_field" in bad.json()["error"]["details"]
    assert world.client(world.viewer_a).post(
        url(world, "rule/"), {"site_field": "Ministry"}, format="json"
    ).status_code in (
        403,
        404,
    )
    ok = admin.post(url(world, "rule/"), {"site_field": "ministry", "group_field": "Department"}, format="json")
    assert ok.status_code == 200 and ok.json()["site_field"] == "Ministry"
    assert AuditEvent.objects.filter(action="group_move.placement_rule_saved").exists()
    assert world.client(world.viewer_a).get(url(world, "rule/")).json()["group_field"] == "Department"


def test_plan_matches_site_then_group_and_offers_the_site_groups_without_department(world, layout):
    world.client(world.admin_a).post(
        url(world, "rule/"), {"site_field": "Ministry", "group_field": "Department"}, format="json"
    )
    plan = world.client(world.engineer_a).get(url(world, "plan/")).json()
    rows = by_host(plan)
    g = layout["groups"]
    assert rows["PC1"]["status"] == "move" and rows["PC1"]["target"]["id"] == str(g["acc"].id)
    assert rows["PC2"]["status"] == "pick_group"
    assert {c["name"] for c in rows["PC2"]["choices"]} == {"IT", "Λογιστήριο"}  # only the site's groups
    assert rows["PC3"]["status"] == "site_not_found"
    assert rows["PC4"]["status"] == "no_site_value"
    assert plan["unmatched_sites"] == [
        {"value": "MoF", "instance": rows["PC3"]["instance"], "devices": 1, "status": "site_not_found"}
    ]
    # Map "MoF" once; Department "it" then matches the Finance site's "IT" group (not the Health one).
    inst = rows["PC3"]["instance"]
    saved = world.client(world.admin_a).post(
        url(world, "aliases/"), {"kind": "site", "value": "MoF", "instance": inst, "target": "902"}, format="json"
    )
    assert saved.status_code == 201, saved.content
    rows = by_host(world.client(world.engineer_a).get(url(world, "plan/")).json())
    assert rows["PC3"]["status"] == "move" and rows["PC3"]["target"]["id"] == str(g["it_fin"].id)


def test_group_mapping_and_validation(world, layout):
    world.client(world.admin_a).post(
        url(world, "rule/"), {"site_field": "Ministry", "group_field": "Department"}, format="json"
    )
    GroupNode.objects.filter(pk=layout["groups"]["acc"].pk).update(name="Accounts")  # Department no longer matches
    rows = by_host(placement.plan(world.customer_a))
    assert rows["PC1"]["status"] == "group_not_found" and len(rows["PC1"]["choices"]) == 2
    inst = rows["PC1"]["instance"]
    admin = world.client(world.admin_a)
    # A group mapping needs its site, and the group must belong to that site.
    assert (
        admin.post(
            url(world, "aliases/"),
            {"kind": "group", "value": "λογιστήριο", "instance": inst, "target": str(layout["groups"]["acc"].id)},
            format="json",
        ).status_code
        == 400
    )
    wrong_site = admin.post(
        url(world, "aliases/"),
        {
            "kind": "group",
            "value": "λογιστήριο",
            "instance": inst,
            "site": "902",
            "target": str(layout["groups"]["acc"].id),
        },
        format="json",
    )
    assert wrong_site.status_code == 400
    ok = admin.post(
        url(world, "aliases/"),
        {
            "kind": "group",
            "value": "Λογιστήριο",
            "instance": inst,
            "site": "901",
            "target": str(layout["groups"]["acc"].id),
        },
        format="json",
    )
    assert ok.status_code == 201
    assert by_host(placement.plan(world.customer_a))["PC1"]["status"] == "move"
    # Engineers may not change mappings; deleting is audited.
    alias_id = ok.json()["id"]
    assert world.client(world.engineer_a).delete(url(world, "")[:-1] + f"-aliases/{alias_id}/").status_code in (
        403,
        404,
    )
    assert admin.delete(url(world, "")[:-1] + f"-aliases/{alias_id}/").status_code == 204
    assert not PlacementAlias.objects.exists()
    assert AuditEvent.objects.filter(action="group_move.placement_alias_deleted").exists()


def test_already_in_place_and_site_only_devices(world, layout):
    world.client(world.admin_a).post(
        url(world, "rule/"), {"site_field": "Ministry", "group_field": "Department"}, format="json"
    )
    obs = layout["obs"]
    type(obs["PC1"]).objects.filter(pk=obs["PC1"].pk).update(group_external_id="9011")
    type(obs["PC2"]).objects.filter(pk=obs["PC2"].pk).update(site_external_id="901")
    rows = by_host(placement.plan(world.customer_a))
    assert rows["PC1"]["status"] == "already_there"
    assert rows["PC2"]["status"] == "in_site"  # right site, no Department: stays in its group


def test_script_moves_each_device_to_its_own_group_and_checks_choices(world, layout):
    world.client(world.admin_a).post(
        url(world, "rule/"), {"site_field": "Ministry", "group_field": "Department"}, format="json"
    )
    rows = by_host(placement.plan(world.customer_a))
    g = layout["groups"]
    admin = world.client(world.admin_a)
    moves = [
        {"asset": rows["PC1"]["asset_id"], "target_group": str(g["acc"].id)},
        {"asset": rows["PC2"]["asset_id"], "target_group": str(g["it_health"].id)},  # picked from the site's groups
        {"asset": rows["PC4"]["asset_id"], "target_group": str(g["it_fin"].id)},  # not movable: dropped
    ]
    resp = admin.post(url(world, "script/"), {"moves": moves}, format="json")
    assert resp.status_code == 200, resp.content
    body = resp.content.decode()
    assert '"group_id": "9011"' in body and '"group_id": "9012"' in body and "9021" not in body
    assert "TOKEN_SECRET" in body and "verify=True" in body
    # A group outside the row's choices is refused.
    other = [{"asset": rows["PC2"]["asset_id"], "target_group": str(g["it_fin"].id)}]
    assert admin.post(url(world, "script/"), {"moves": other}, format="json").status_code == 400
    assert world.client(world.engineer_a).post(url(world, "script/"), {"moves": moves}, format="json").status_code in (
        403,
        404,
    )


def test_other_customers_cannot_read_the_plan_or_mappings(world, layout):
    for tail in ("plan/", "rule/", "aliases/"):
        assert world.client(world.engineer_b).get(url(world, tail)).status_code == 404, tail


def test_key_normalizes_greek_accents_case_and_punctuation():
    assert placement.key("ΥΠΟΥΡΓΕΙΟ  Υγείας.") == placement.key("υπουργείο υγειας") == placement.key("Υπουργειο Υγειασ")
    assert placement.key("I.T. / Support") == "i t support"


# GMP-02: map a combination of values straight to an agent group, with suggestions; read coverage.


def test_similarity_suggests_abbreviations_greek_and_close_names():
    assert placement.similarity("DRCOR", "Department of Registrar of Companies and Official Receiver") == (
        0.95,
        "abbreviation",
    )
    assert placement.similarity("PWD", "Public Works Department")[0] == 0.95
    assert placement.similarity("Logistirio", "Λογιστήριο")[0] == 1.0  # Greek compared in Latin letters too
    assert placement.similarity("IT", "IT Support")[1] == "name contains it"
    assert placement.similarity("Finance", "Λογιστήριο")[0] < placement.SUGGEST_FROM


def test_pair_mapping_sends_a_combination_to_any_agent_group_and_plan_lists_it(world, layout):
    world.client(world.admin_a).post(
        url(world, "rule/"), {"site_field": "Ministry", "group_field": "Department"}, format="json"
    )
    plan = world.client(world.engineer_a).get(url(world, "plan/")).json()
    assert plan["coverage"] == {"devices": plan["coverage"]["devices"], "read": 4, "budget": plan["coverage"]["budget"],
                                "refresh_hours": plan["coverage"]["refresh_hours"]}  # fmt: skip
    assert plan["coverage"]["devices"] >= 4
    combos = {(c["site_value"], c["group_value"]): c for c in plan["to_map"]}
    # MoF/it (site not matched), Health with no Department (pick), and no Ministry with Department IT.
    assert set(combos) == {("MoF", "it"), ("Υπουργείο Υγείας", ""), ("", "IT")}
    assert {g["site_name"] for g in plan["groups"]} >= {"Υπουργείο Υγείας", "Ministry of Finance"}
    g = layout["groups"]
    inst = combos[("MoF", "it")]["instance"]
    admin = world.client(world.admin_a)
    saved = admin.post(
        url(world, "aliases/"),
        {"kind": "pair", "value": "MoF", "group_value": "it", "instance": inst, "target": str(g["it_fin"].id)},
        format="json",
    )
    assert saved.status_code == 201, saved.content
    assert saved.json()["target_name"] == "Ministry of Finance / IT" and saved.json()["group_value"] == "it"
    # A device with no Ministry, only Department "IT": mapped as a pair too.
    assert (
        admin.post(
            url(world, "aliases/"),
            {"kind": "pair", "value": "", "group_value": "IT", "instance": inst, "target": str(g["it_health"].id)},
            format="json",
        ).status_code
        == 201
    )
    rows = by_host(world.client(world.engineer_a).get(url(world, "plan/")).json())
    assert rows["PC3"]["status"] == "move" and rows["PC3"]["target"]["id"] == str(g["it_fin"].id)
    assert rows["PC4"]["status"] == "move" and rows["PC4"]["target"]["id"] == str(g["it_health"].id)
    # Engineers cannot save mappings; an empty pair is refused.
    assert world.client(world.engineer_a).post(
        url(world, "aliases/"),
        {"kind": "pair", "value": "MoF", "group_value": "x", "instance": inst, "target": str(g["it_fin"].id)},
        format="json",
    ).status_code in (403, 404)
    assert (
        admin.post(
            url(world, "aliases/"),
            {"kind": "pair", "value": " ", "group_value": "", "instance": inst, "target": str(g["it_fin"].id)},
            format="json",
        ).status_code
        == 400
    )


def test_suggestions_use_names_and_where_the_devices_are_now(world, layout):
    world.client(world.admin_a).post(
        url(world, "rule/"), {"site_field": "Ministry", "group_field": "Department"}, format="json"
    )
    combos = {(c["site_value"], c["group_value"]): c for c in placement.plan(world.customer_a)["to_map"]}
    s = combos[("MoF", "it")]["suggestion"]  # "MoF" is the initials of Ministry of Finance, "it" = IT
    assert s and s["id"] == str(layout["groups"]["it_fin"].id) and "abbreviation" in s["why"]
    assert combos[("Υπουργείο Υγείας", "")]["suggestion"] is None  # site only, two groups, no evidence: no guess
    # Where most devices with the same values already are is a suggestion too.
    obs = layout["obs"]
    for host in ("PC1", "PC2"):
        DeviceCustomField.objects.filter(asset=obs[host].asset, name="Department").delete()
        fetch = DeviceDetailFetch.objects.get(observation=obs[host], kind="custom_fields")
        DeviceCustomField.objects.filter(fetch=fetch, name="Ministry").update(value="Υπουργείο Υγείας")
    type(obs["PC1"]).objects.filter(pk=obs["PC1"].pk).update(group_external_id="9011")
    type(obs["PC2"]).objects.filter(pk=obs["PC2"].pk).update(group_external_id="9011")
    combos = {(c["site_value"], c["group_value"]): c for c in placement.plan(world.customer_a)["to_map"]}
    s = combos[("Υπουργείο Υγείας", "")]["suggestion"]  # both are in Λογιστήριο now (still in the old site "800")
    assert combos[("Υπουργείο Υγείας", "")]["devices"] == 2
    assert s and s["id"] == str(layout["groups"]["acc"].id) and "2 of 2" in s["why"]
