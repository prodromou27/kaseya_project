"""MOV-02: move a pasted or uploaded device list to one group. The check records and sends nothing."""

from __future__ import annotations

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.audit.models import AuditEvent
from apps.integrations.vsa import fixtures
from apps.inventory.models import GroupMoveRequest, GroupNode
from apps.inventory.queries import current_observations

from .test_automation import demo  # noqa: F401
from .test_group_move_execution import enabled, single_admin  # noqa: F401

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _clean_fixture_moves():
    fixtures.FIXTURE_MOVES.clear()
    yield
    fixtures.FIXTURE_MOVES.clear()


def url(world, path):
    return f"/api/v1/customers/{world.customer_a.id}/group-moves/{path}/"


def setup_list(world):
    obs = list(current_observations(world.customer_a.id).exclude(group_external_id="").order_by("hostname"))
    target = (
        GroupNode.objects.filter(
            customer=world.customer_a,
            generation=obs[0].generation,
            organization_external_id=obs[0].organization_external_id,
            is_active=True,
        )
        .exclude(external_id=obs[0].group_external_id)
        .first()
    )
    inside = next(o for o in obs if o.group_external_id == target.external_id)
    outside = [o for o in obs if o.group_external_id != target.external_id]
    return target, inside, outside


def test_check_list_says_what_moves_and_skips_devices_not_in_vsa(world, demo):  # noqa: F811
    target, inside, outside = setup_list(world)
    text = "\n".join(
        [
            outside[0].hostname,
            outside[1].hostname.lower(),
            inside.hostname,
            "GHOST-PC-404",
            outside[0].hostname,
            "bad name!",
        ]
    )
    before = (GroupMoveRequest.objects.count(), AuditEvent.objects.count())
    resp = world.client(world.engineer_a).post(
        url(world, "check-list"), {"text": text, "target_group": str(target.id)}, format="json"
    )
    assert resp.status_code == 200, resp.content
    body = resp.json()
    assert [r["status"] for r in body["rows"]] == [
        "move",
        "move",
        "already_there",
        "not_in_vsa",
        "duplicate",
        "invalid",
    ]
    assert body["to_move"] == 2 and body["counts"]["not_in_vsa"] == 1
    assert body["rows"][3]["note"].startswith("Not in VSA X (not onboarded)")
    assert body["rows"][0]["asset_id"] == str(outside[0].asset_id)
    assert body["target"]["id"] == str(target.id)
    assert (GroupMoveRequest.objects.count(), AuditEvent.objects.count()) == before  # nothing recorded


def test_uploaded_file_with_or_without_a_header(world, demo):  # noqa: F811
    target, _inside, outside = setup_list(world)
    for content in (f"Hostname,Owner\n{outside[0].hostname},x\n", f"{outside[0].hostname}\n{outside[1].hostname}\n"):
        upload = SimpleUploadedFile("devices.csv", content.encode(), content_type="text/csv")
        resp = world.client(world.engineer_a).post(
            url(world, "check-list"), {"file": upload, "target_group": str(target.id)}, format="multipart"
        )
        assert resp.status_code == 200, resp.content
        assert all(r["status"] == "move" for r in resp.json()["rows"])


def test_destinations_and_permissions_and_tenant_isolation(world, demo):  # noqa: F811
    target, _inside, outside = setup_list(world)
    groups = world.client(world.viewer_a).get(url(world, "destinations")).json()["groups"]
    assert str(target.id) in {g["id"] for g in groups}
    body = {"text": outside[0].hostname, "target_group": str(target.id)}
    assert world.client(world.viewer_a).post(url(world, "check-list"), body, format="json").status_code in (403, 404)
    other = world.client(world.engineer_b).post(
        f"/api/v1/customers/{world.customer_b.id}/group-moves/check-list/", body, format="json"
    )
    assert other.status_code == 400 and "target_group" in other.json()["error"]["details"]
    assert world.client(world.engineer_b).post(url(world, "check-list"), body, format="json").status_code in (403, 404)


def test_admin_list_check_allows_one_step_moves_and_each_move_uses_the_normal_step(world, enabled, single_admin):  # noqa: F811
    target, _inside, outside = setup_list(world)
    body = (
        world.client(world.admin_a)
        .post(url(world, "check-list"), {"text": outside[0].hostname, "target_group": str(target.id)}, format="json")
        .json()
    )
    assert body["move_now_allowed"] is True
    eng = (
        world.client(world.engineer_a)
        .post(url(world, "check-list"), {"text": outside[0].hostname, "target_group": str(target.id)}, format="json")
        .json()
    )
    assert eng["move_now_allowed"] is False
    row = body["rows"][0]
    moved = world.client(world.admin_a).post(
        url(world, "move-now"), {"asset": row["asset_id"], "target_group": target.id.hex}, format="json"
    )
    assert moved.status_code == 200 and moved.json()["execution"]["state"] == "succeeded"


def test_export_move_script_has_no_token_keeps_tls_and_lists_only_movable_devices(world, enabled, single_admin):  # noqa: F811
    target, _inside, outside = setup_list(world)
    url = f"/api/v1/customers/{world.customer_a.id}/group-moves/list-script/"
    text = "\n".join([outside[0].hostname, outside[1].hostname, "GHOST-PC-404"])
    resp = world.client(world.admin_a).post(url, {"text": text, "target_group": str(target.id)}, format="json")
    assert resp.status_code == 200
    assert resp["Content-Type"] == "text/x-python; charset=utf-8"
    assert resp["Content-Disposition"].endswith('.py"')
    body = resp.content.decode()
    # Only the two in-VSA devices are in the script; the ghost and the token are not.
    assert outside[0].asset.external_id in body and outside[1].asset.external_id in body
    assert "GHOST-PC-404" not in body
    assert f'"target_group_id": "{target.external_id}"' in body
    assert "getpass.getpass(" in body and 'os.environ.get("VSA_TOKEN_SECRET"' in body
    assert "verify=True" in body and "verify=False" not in body
    assert "trust_env = False" in body  # ignores the machine's own HTTP proxy
    assert "/api/v3/devices/" in body and "/move" in body
    assert "Authorization" not in body
    event = AuditEvent.objects.filter(action="group_move.list_script_exported").latest("created_at")
    assert event.metadata["devices"] == 2


def test_export_move_script_requires_apply_permission(world, demo):  # noqa: F811
    target, _inside, outside = setup_list(world)
    url = f"/api/v1/customers/{world.customer_a.id}/group-moves/list-script/"
    body = {"text": outside[0].hostname, "target_group": str(target.id)}
    # An engineer may propose/suggest but not apply, so cannot export a runnable mover.
    assert world.client(world.engineer_a).post(url, body, format="json").status_code in (403, 404)
    # Another customer's user cannot reach this customer's groups.
    assert world.client(world.engineer_b).post(url, body, format="json").status_code in (403, 404)


def onboarding(world, observation):
    """Mark the observation's current group as an onboarding group (Groups & network)."""
    from apps.inventory.models import GroupSetting

    GroupSetting.objects.update_or_create(
        customer=world.customer_a,
        integration_instance=observation.asset.integration_instance,
        group_external_id=observation.group_external_id,
        defaults={"is_onboarding": True},
    )


def test_check_prefix_moves_only_devices_in_an_onboarding_group(world, demo):  # noqa: F811
    target, _inside, outside = setup_list(world)
    other = next(o for o in outside if o.group_external_id != outside[0].group_external_id)
    type(outside[0]).objects.filter(pk=outside[0].pk).update(hostname="ONBOARDTESTAB01")
    type(other).objects.filter(pk=other.pk).update(hostname="ONBOARDTESTAB02")
    client = world.client(world.engineer_a)
    body = {"text": "ONBOARDTESTAB01\nONBOARDTESTAB02", "target_group": str(target.id)}
    resp = client.post(url(world, "check-prefix"), body, format="json").json()
    assert {r["status"] for r in resp["rows"]} == {"not_onboarding"}  # no onboarding group marked yet
    assert resp["onboarding_groups"] == 0
    onboarding(world, outside[0])
    resp = client.post(url(world, "check-prefix"), body, format="json").json()
    by_host = {r["hostname"]: r for r in resp["rows"]}
    assert by_host["ONBOARDTESTAB01"]["status"] == "move"
    assert by_host["ONBOARDTESTAB02"]["status"] == "not_onboarding"
    assert by_host["ONBOARDTESTAB02"]["note"].startswith("Not in an onboarding group")
    assert resp["onboarding_groups"] == 1
    # Move a list (exact names) keeps its own rules: no onboarding check there.
    exact = client.post(
        url(world, "check-list"), {"text": "ONBOARDTESTAB02", "target_group": str(target.id)}, format="json"
    )
    assert exact.json()["rows"][0]["status"] == "move"


def test_check_prefix_matches_only_the_whole_name(world, demo):  # noqa: F811
    """NPS-04 (product owner 2026-12-02): "insrasprou" must not match INSRASPROU1."""
    target, inside, outside = setup_list(world)
    type(inside).objects.filter(pk=inside.pk).update(hostname="MCWDCAL2CKALAPODAS")
    type(outside[0]).objects.filter(pk=outside[0].pk).update(hostname="MCWDCAL2CKALAXX")
    onboarding(world, outside[0])
    before = (GroupMoveRequest.objects.count(), AuditEvent.objects.count())
    resp = world.client(world.engineer_a).post(
        url(world, "check-prefix"),
        {"text": "mcwdcal2ckalapodas\nmcwdcal2ckala\nNOPE-NOT-THERE-1", "target_group": str(target.id)},
        format="json",
    )
    assert resp.status_code == 200, resp.content
    body = resp.json()
    devices = {r["hostname"]: r for r in body["rows"] if r["asset_id"]}
    assert set(devices) == {"MCWDCAL2CKALAPODAS"}  # not MCWDCAL2CKALAXX, which only shares the start
    assert devices["MCWDCAL2CKALAPODAS"]["status"] == "already_there"
    assert devices["MCWDCAL2CKALAPODAS"]["key"] == "mcwdcal2ckalapodas"
    assert [r["status"] for r in body["rows"] if not r["asset_id"]] == ["not_in_vsa", "not_in_vsa"]
    assert (GroupMoveRequest.objects.count(), AuditEvent.objects.count()) == before  # nothing recorded


def test_check_prefix_rejects_bad_length_and_short_lines_are_reported(world, demo):  # noqa: F811
    target, _inside, _outside = setup_list(world)
    client = world.client(world.engineer_a)
    for bad in (0, 200, "abc"):
        resp = client.post(
            url(world, "check-prefix"),
            {"text": "X", "target_group": str(target.id), "prefix_length": bad},
            format="json",
        )
        assert resp.status_code == 400 and "prefix_length" in resp.json()["error"]["details"]
    resp = client.post(url(world, "check-prefix"), {"text": "PC", "target_group": str(target.id)}, format="json")
    assert resp.json()["rows"][0]["status"] == "not_in_vsa"  # no device is named exactly "PC"


def test_check_prefix_permissions_and_tenant_isolation(world, demo):  # noqa: F811
    target, _inside, outside = setup_list(world)
    body = {"text": outside[0].hostname, "target_group": str(target.id)}
    assert world.client(world.viewer_a).post(url(world, "check-prefix"), body, format="json").status_code in (403, 404)
    assert world.client(world.engineer_b).post(url(world, "check-prefix"), body, format="json").status_code in (
        403,
        404,
    )
    other = world.client(world.engineer_b).post(
        f"/api/v1/customers/{world.customer_b.id}/group-moves/check-prefix/", body, format="json"
    )
    assert other.status_code == 400 and "target_group" in other.json()["error"]["details"]


def test_export_move_script_for_match_by_name_has_only_ticked_onboarding_devices(world, enabled, single_admin):  # noqa: F811
    target, _inside, outside = setup_list(world)
    same = [o for o in outside if o.group_external_id == outside[0].group_external_id][:2]
    other = next(o for o in outside if o.group_external_id != outside[0].group_external_id)
    for o, name in zip([*same, other], ["SCRIPTPREFIX01", "SCRIPTPREFIX02", "SCRIPTPREFIX03"], strict=True):
        type(o).objects.filter(pk=o.pk).update(hostname=name)
    onboarding(world, same[0])
    url = f"/api/v1/customers/{world.customer_a.id}/group-moves/list-script/"
    body = {
        "text": "SCRIPTPREFIX01\nSCRIPTPREFIX02\nSCRIPTPREFIX03",
        "target_group": str(target.id),
        "prefix_length": 13,
        "assets": [str(same[0].asset_id)],
    }
    resp = world.client(world.admin_a).post(url, body, format="json")
    assert resp.status_code == 200, resp.content
    text = resp.content.decode()
    assert same[0].asset.external_id in text
    assert same[1].asset.external_id not in text  # in an onboarding group, but not ticked
    assert other.asset.external_id not in text  # not in an onboarding group
    assert (
        AuditEvent.objects.filter(action="group_move.list_script_exported").latest("created_at").metadata["devices"]
        == 1
    )
    # The ticked devices also arrive as a comma-separated form field (file upload).
    upload = SimpleUploadedFile(
        "list.txt", b"SCRIPTPREFIX01\nSCRIPTPREFIX02\nSCRIPTPREFIX03\n", content_type="text/plain"
    )
    form = {"file": upload, "target_group": str(target.id), "prefix_length": "13", "assets": str(same[1].asset_id)}
    text = world.client(world.admin_a).post(url, form, format="multipart").content.decode()
    assert same[1].asset.external_id in text and same[0].asset.external_id not in text
