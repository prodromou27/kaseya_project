"""PAT-01: the patch error cause library (global data; super administrators edit). Fixture-based - NOT live."""

from __future__ import annotations

import pytest

from apps.audit.models import AuditEvent
from apps.patching import cause_seed
from apps.patching.models import PatchErrorCause

pytestmark = pytest.mark.django_db
PATH = "/api/v1/patch-error-causes/"


def test_seed_present(world):
    assert PatchErrorCause.objects.count() >= 25
    row = PatchErrorCause.objects.get(code="0x80070643")
    assert "installation" in row.meaning.lower()
    assert row.seeded
    assert all(r.reference_url.startswith("https://learn.microsoft.com/") for r in PatchErrorCause.objects.all())


def test_normalize_code():
    assert cause_seed.normalize_code("80070643") == "0x80070643"
    assert cause_seed.normalize_code(" 0X80070643 ") == "0x80070643"
    assert cause_seed.normalize_code("0x123") is None
    assert cause_seed.normalize_code("hello") is None


def test_cause_library_write_requires_super_admin(world):
    assert world.client(world.viewer_a).get(PATH).status_code == 200
    body = {"code": "0x8024ffff", "meaning": "Test", "likely_cause": "", "fix": ""}
    for user in (world.viewer_a, world.admin_a, world.engineer_a):
        c = world.client(user)
        assert c.post(PATH, body, format="json").status_code == 403
        assert c.patch(f"{PATH}0x80070643/", {"fix": "x"}, format="json").status_code == 403
        assert c.delete(f"{PATH}0x80070643/").status_code == 403
    assert world.client(None).get(PATH).status_code in (401, 403)


def test_cause_code_validated(world):
    c = world.client(world.super_admin)
    r = c.post(PATH, {"code": "8024FFFF", "meaning": "Test meaning"}, format="json")
    assert r.status_code == 201, r.json()
    assert r.json()["code"] == "0x8024ffff"
    assert c.post(PATH, {"code": "0x123", "meaning": "Bad"}, format="json").status_code == 400
    assert c.post(PATH, {"code": "0X8024FFFF", "meaning": "Duplicate"}, format="json").status_code == 400
    assert c.post(PATH, {"code": "0x8024fffe", "meaning": ""}, format="json").status_code == 400
    assert AuditEvent.objects.filter(action="patch_cause.created").count() == 1


def test_cause_edit_audited(world):
    c = world.client(world.super_admin)
    r = c.patch(f"{PATH}0x80070643/", {"fix": "Our own fix."}, format="json")
    assert r.status_code == 200, r.json()
    row = PatchErrorCause.objects.get(code="0x80070643")
    assert row.fix == "Our own fix." and not row.seeded and row.updated_by == world.super_admin
    event = AuditEvent.objects.get(action="patch_cause.updated")
    assert event.metadata == {"code": "0x80070643", "fields": ["fix"]}  # which parts changed, not the text
    # The code itself cannot be changed by an edit.
    c.patch(f"{PATH}0x80070643/", {"code": "0x80070644"}, format="json")
    assert PatchErrorCause.objects.filter(code="0x80070643").exists()
    assert c.delete(f"{PATH}0x80070643/").status_code == 204
    assert AuditEvent.objects.filter(action="patch_cause.deleted").exists()


def test_seed_does_not_overwrite_edits(world):
    PatchErrorCause.objects.filter(code="0x80070643").update(fix="Edited", seeded=False)
    PatchErrorCause.objects.filter(code="0x80070070").delete()
    cause_seed.apply(PatchErrorCause)
    assert PatchErrorCause.objects.get(code="0x80070643").fix == "Edited"
    assert PatchErrorCause.objects.filter(code="0x80070070").exists()


def test_only_failure_codes_can_be_added(world):
    """Deferred review minor: groups only carry 0x8... codes, so any other code could never match."""
    r = world.client(world.super_admin).post(PATH, {"code": "0x00000001", "meaning": "Never matched"}, format="json")
    assert r.status_code == 400
    assert "0x8" in str(r.json())


def test_deleted_built_in_causes_can_be_restored(world):
    """Deferred review minor: a deleted seeded cause can be brought back; edited ones are left as they are."""
    c = world.client(world.super_admin)
    PatchErrorCause.objects.filter(code="0x80070643").update(fix="Edited", seeded=False)
    assert c.delete(f"{PATH}0x80070070/").status_code == 204
    assert world.client(world.admin_a).post(f"{PATH}restore-built-in/").status_code == 403
    r = c.post(f"{PATH}restore-built-in/")
    assert r.status_code == 200 and r.json() == {"restored": 1}
    assert PatchErrorCause.objects.get(code="0x80070070").seeded
    assert PatchErrorCause.objects.get(code="0x80070643").fix == "Edited"
    assert AuditEvent.objects.get(action="patch_cause.restored").metadata == {"restored": 1}
