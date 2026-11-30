"""SCP-01: device scopes (mirrors of VSA X scopes such as ``_Ring0``). Fixture-based - NOT live."""

from __future__ import annotations

import pytest

from apps.audit.models import AuditEvent
from apps.inventory.models import CustomFieldAllowlist, DeviceCustomField, DeviceDetailFetch, DeviceScope
from apps.inventory.queries import current_observations

from .test_patch_report import _csv, synced  # noqa: F401 - synced is a fixture
from .test_patching import vsa  # noqa: F401 - fixture

pytestmark = pytest.mark.django_db


def url(world, *parts: str) -> str:
    return "/".join([f"/api/v1/customers/{world.customer_a.id}/device-scopes", *parts, ""]).replace("//", "/")


def tag(world) -> None:
    """PC1, PC2 carry Ring0; PC2, PC3 carry Pilot; PC1, PC2 in site S1, PC3 in group G9, PC4 nowhere."""
    for o in current_observations(world.customer_a.id):
        n = int(o.hostname[2:])
        o.tags = [t for t, hosts in (("Ring0", (1, 2)), ("Pilot", (2, 3))) if n in hosts]
        o.site_external_id = "S1" if n in (1, 2) else "S2"
        o.group_external_id = "G9" if n == 3 else "G1"
        o.description = "finance laptop" if n == 4 else ""
        o.save(update_fields=["tags", "site_external_id", "group_external_id", "description"])


def preview(world, criteria, user=None) -> list[str]:
    resp = world.client(user or world.engineer_a).post(url(world, "preview"), criteria, format="json")
    assert resp.status_code == 200, resp.content
    body = resp.json()
    assert body["device_count"] == len(body["sample"])
    return body["sample"]


def test_rules_mirror_the_vsa_scope_sections(world, synced):  # noqa: F811
    tag(world)
    assert preview(world, {"tags": ["Ring0"]}) == ["PC1", "PC2"]
    assert preview(world, {"tags": ["Ring0", "Pilot"]}) == ["PC1", "PC2", "PC3"]  # any tag
    assert preview(world, {"tags": ["Ring0", "Pilot"], "tags_match_all": True}) == ["PC2"]
    assert preview(world, {"system_types": ["linux"]}) == []
    assert preview(world, {"system_types": ["windows"]}) == ["PC1", "PC2", "PC3", "PC4"]
    assert preview(world, {"description_contains": ["pc3", "finance"]}) == ["PC3", "PC4"]
    assert preview(world, {"sites": ["S1"], "groups": ["G9"]}) == ["PC1", "PC2", "PC3"]  # site or group
    # Filled-in sections all apply.
    assert preview(world, {"tags": ["Pilot"], "sites": ["S1"]}) == ["PC2"]


def test_custom_field_rules_any_or_all(world, synced):  # noqa: F811
    tag(world)
    resp = world.client(world.engineer_a).post(
        url(world, "preview"), {"custom_fields": [{"field": "Ring", "value": "0"}]}, format="json"
    )
    assert resp.status_code == 400 and "not collected" in str(resp.json())  # field not approved
    CustomFieldAllowlist.objects.create(
        customer=world.customer_a,
        name="Ring",
        name_key="ring",
        reason="t",
        state="approved",
        proposed_by=world.admin_a,
        reviewed_by=world.super_admin,
    )
    for o in current_observations(world.customer_a.id):
        fetch, _ = DeviceDetailFetch.objects.update_or_create(
            observation=o,
            kind="custom_fields",
            defaults={"customer": o.customer, "asset": o.asset, "generation": o.generation, "status": "collected"},
        )
        DeviceCustomField.objects.create(
            fetch=fetch, customer=o.customer, asset=o.asset, generation=o.generation, name="Ring", value=o.hostname[2:]
        )
    one = {"field": "Ring", "value": "1"}
    four = {"field": "Ring", "value": "4"}
    assert preview(world, {"custom_fields": [one]}) == ["PC1"]
    assert preview(world, {"custom_fields": [one, four], "custom_fields_match_all": False}) == ["PC1", "PC4"]
    assert preview(world, {"custom_fields": [one, four]}) == []  # match all (default)
    bad = world.client(world.engineer_a).post(
        url(world, "preview"), {"custom_fields": [{"field": "Ring", "state": "equals"}]}, format="json"
    )
    assert bad.status_code == 400


def test_crud_permissions_isolation_and_audit(world, synced):  # noqa: F811
    tag(world)
    eng, viewer = world.client(world.engineer_a), world.client(world.viewer_a)
    body = {"name": "_Ring0", "description": "first ring", "criteria": {"tags": ["Ring0"]}}
    assert viewer.post(url(world), body, format="json").status_code in (403, 404)
    assert eng.post(url(world), {"name": "x", "criteria": {}}, format="json").status_code == 400  # no condition
    resp = eng.post(url(world), body, format="json")
    assert resp.status_code == 201, resp.content
    scope = resp.json()
    assert scope["device_count"] == 2 and scope["created_by"] == world.engineer_a.email
    assert eng.post(url(world), body, format="json").status_code == 400  # duplicate name
    # Viewers read; other customers' users do not see it.
    assert [s["name"] for s in viewer.get(url(world)).json()] == ["_Ring0"]
    other = world.client(world.engineer_b)
    assert other.get(url(world)).status_code in (403, 404)
    assert other.get(f"/api/v1/customers/{world.customer_b.id}/device-scopes/").json() == []
    # Edit and delete.
    assert viewer.patch(url(world, scope["id"]), {"name": "y"}, format="json").status_code in (403, 404)
    resp = eng.patch(url(world, scope["id"]), {"criteria": {"tags": ["Ring0", "Pilot"]}}, format="json")
    assert resp.status_code == 200 and resp.json()["device_count"] == 3
    assert eng.delete(url(world, scope["id"])).status_code == 204
    assert not DeviceScope.objects.exists()
    actions = set(AuditEvent.objects.filter(target_type="device_scope").values_list("action", flat=True))
    assert actions == {"device_scope.created", "device_scope.updated", "device_scope.deleted"}


def test_scope_filters_devices_patch_status_failures_and_report(
    world,
    synced,  # noqa: F811
    django_capture_on_commit_callbacks,
):
    tag(world)
    eng = world.client(world.engineer_a)
    # PC1 pending, PC4 failed (see the synced fixture); a scope of both.
    scope = DeviceScope.objects.create(
        customer=world.customer_a,
        name="_Ring0",
        criteria={"description_contains": ["PC1", "finance"]},
        created_by=world.engineer_a,
    )
    base = f"/api/v1/customers/{world.customer_a.id}"
    devices = eng.get(f"{base}/assets/", {"device_scope": str(scope.id)}).json()["results"]
    assert sorted(d["hostname"] for d in devices) == ["PC1", "PC4"]
    status = eng.get(url(world, str(scope.id), "patch-status")).json()
    assert status["devices"] == 2
    assert status["by_status"] == {"Failed": 1, "Pending": 1, "Up to date": 0, "Not reported": 0}
    assert status["updates_pending"] == 2 and status["pending_critical"] == 1 and status["patch_failures"] == 1
    assert [a["hostname"] for a in status["attention"]] == ["PC4", "PC1"]  # failed first
    failures = eng.get(f"{base}/patch-failures/", {"device_scope": str(scope.id)}).json()
    assert failures["count"] == 1
    summary = eng.get(f"{base}/patch-failures/summary/", {"device_scope": str(scope.id)}).json()
    assert summary["coverage"]["devices"] == 2
    _, rows = _csv(world, django_capture_on_commit_callbacks, {"device_scope": str(scope.id)})
    assert sorted(r[1] for r in rows) == ["PC1", "PC4"]
    # Another customer's scope id is refused.
    foreign = DeviceScope.objects.create(
        customer=world.customer_b, name="x", criteria={"tags": ["Ring0"]}, created_by=world.engineer_b
    )
    assert eng.get(f"{base}/assets/", {"device_scope": str(foreign.id)}).status_code == 400
