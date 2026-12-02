"""VER-01: installed VSA X version from the documented GET /api/v3/environment. Fixture-based only.

The response also carries tenant-wide licence data and the tenant's own name; those are never stored or shown
(shared tenant).
"""

from __future__ import annotations

import json

import pytest

from apps.audit.models import AuditEvent
from apps.integrations.models import IntegrationInstance
from apps.integrations.vsa.adapter import ALLOWED_PATHS
from apps.integrations.vsa.fixtures import DOC_ENVIRONMENT, FakeResponse, FixtureVsaTransport
from apps.integrations.vsa.schema import RecordInvalid, normalize_environment

from .test_automation import demo  # noqa: F401

pytestmark = pytest.mark.django_db

SECRET_BITS = ("customer-instance.com", "Some Customer", "Webroot", "TotalInUse", "ExpirationDate")


def test_documented_example_keeps_only_version_server_type_and_language():
    assert normalize_environment(DOC_ENVIRONMENT) == {
        "product_version": "1.1.0 build 123 release 1001, US",
        "server_type": "SaaS",
        "language": "en",
    }
    for bad in ({"Data": []}, {}, {"Data": {"ProductVersion": 5}}, {"Data": {"ProductVersion": ""}}):
        with pytest.raises(RecordInvalid):
            normalize_environment(bad)


def test_route_is_exact():
    assert any(p.fullmatch("/api/v3/environment") for p in ALLOWED_PATHS)
    assert not any(p.fullmatch("/api/v3/environment/x") for p in ALLOWED_PATHS)


@pytest.fixture
def inst(db):
    return IntegrationInstance.objects.create(
        name="VSA demo", provider="vsa_x", base_url="https://vsa.invalid", is_fixture=True, enabled=True, max_rps=20
    )


def _test(world, inst):
    resp = world.client(world.super_admin).post(f"/api/v1/integrations/{inst.id}/test-connection/")
    assert resp.status_code == 200, resp.content
    inst.refresh_from_db()
    return resp.json()


def test_connection_test_records_the_version_and_nothing_tenant_wide(world, inst):
    body = _test(world, inst)
    assert body["outcome"] == "ok" and body["vsa_version"] == "1.1.0 build 123 release 1001, US"
    assert (inst.vsa_version, inst.vsa_server_type, inst.vsa_language) == (
        "1.1.0 build 123 release 1001, US",
        "SaaS",
        "en",
    )
    assert inst.vsa_version_checked_at is not None and inst.vsa_previous_version == ""
    listed = world.client(world.super_admin).get("/api/v1/integrations/").json()["results"][0]
    assert listed["vsa_version"] == inst.vsa_version and listed["vsa_server_type"] == "SaaS"
    dumped = json.dumps([body, listed, inst.last_test_result, [e.metadata for e in AuditEvent.objects.all()]])
    assert not any(bit in dumped for bit in SECRET_BITS)
    assert not AuditEvent.objects.filter(action="integration.vsa_version_changed").exists()


def test_a_new_version_is_flagged_and_audited(world, inst):
    IntegrationInstance.objects.filter(pk=inst.pk).update(vsa_version="1.0.0 build 99 release 900, US")
    _test(world, inst)
    assert inst.vsa_previous_version == "1.0.0 build 99 release 900, US"
    assert inst.vsa_version_changed_at is not None
    ev = AuditEvent.objects.get(action="integration.vsa_version_changed")
    assert ev.metadata == {"from": "1.0.0 build 99 release 900, US", "to": "1.1.0 build 123 release 1001, US"}
    # Same version again: nothing new.
    _test(world, inst)
    assert AuditEvent.objects.filter(action="integration.vsa_version_changed").count() == 1
    assert inst.vsa_previous_version == "1.0.0 build 99 release 900, US"


def test_environment_failure_never_fails_the_connection_test(world, inst, monkeypatch):
    original = FixtureVsaTransport.get

    def no_env(self, url, **kw):
        return FakeResponse(403) if url.endswith("/api/v3/environment") else original(self, url, **kw)

    monkeypatch.setattr(FixtureVsaTransport, "get", no_env)
    body = _test(world, inst)
    assert body["outcome"] == "ok" and body["vsa_version"] is None
    assert inst.vsa_version == "" and inst.vsa_version_checked_at is None


def test_each_sync_records_the_version(world, demo):  # noqa: F811
    demo.refresh_from_db()
    assert demo.vsa_version == "1.1.0 build 123 release 1001, US" and demo.vsa_version_checked_at is not None
