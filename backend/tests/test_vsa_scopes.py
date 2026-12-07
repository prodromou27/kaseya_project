"""SCP-02: VSA X device scopes imported read-only with their members. Fixture-based - NOT live."""

from __future__ import annotations

import pytest

from apps.customers.models import CustomerSourceMapping
from apps.integrations import sync
from apps.integrations.vsa import fixtures
from apps.inventory.models import DeviceScope

from .test_automation import demo  # noqa: F401 - fixture

pytestmark = pytest.mark.django_db


def scopes(world, user=None, customer=None):
    customer = customer or world.customer_a
    resp = world.client(user or world.viewer_a).get(f"/api/v1/customers/{customer.id}/device-scopes/")
    assert resp.status_code == 200, resp.content
    return {s["name"]: s for s in resp.json()}


def test_vsa_scopes_are_imported_with_exact_members(world, demo):  # noqa: F811
    found = scopes(world)
    ring0 = found["_Ring0"]
    assert ring0["source"] == "vsa" and ring0["synced_at"]
    # WS001-WS009 except index 7 (a server): VSA X reported the members, the portal did not evaluate rules.
    assert ring0["device_count"] == 8
    assert {"type": "Organization", "identifier": "1001", "label": "this customer"} in ring0["vsa_criteria"]
    devices = (
        world.client(world.viewer_a)
        .get(f"/api/v1/customers/{world.customer_a.id}/assets/", {"device_scope": ring0["id"], "page_size": 50})
        .json()["results"]
    )
    assert sorted(d["hostname"] for d in devices) == [f"DEMOA-WS00{i}" for i in (1, 2, 3, 4, 5, 6, 8, 9)]
    status = world.client(world.viewer_a).get(
        f"/api/v1/customers/{world.customer_a.id}/device-scopes/{ring0['id']}/patch-status/"
    )
    assert status.status_code == 200 and status.json()["devices"] == 8


def test_vsa_scopes_are_read_only_and_customer_scoped(world, demo):  # noqa: F811
    ring0 = scopes(world)["_Ring0"]
    eng = world.client(world.engineer_a)
    url = f"/api/v1/customers/{world.customer_a.id}/device-scopes/{ring0['id']}/"
    assert eng.patch(url, {"name": "x"}, format="json").status_code == 403
    assert eng.delete(url).status_code == 403
    # A portal scope may use the same name.
    resp = eng.post(
        f"/api/v1/customers/{world.customer_a.id}/device-scopes/",
        {"name": "_Ring0", "criteria": {"tags": ["demo"]}},
        format="json",
    )
    assert resp.status_code == 201, resp.content
    # Another customer sees none of customer A's scopes.
    assert scopes(world, world.engineer_b, world.customer_b) == {}


def test_scopes_removed_in_vsa_disappear_on_next_sync(world, demo, monkeypatch):  # noqa: F811
    assert "_Ring0" in scopes(world)
    real_init = fixtures.FixtureVsaTransport.__init__

    def without_ring0(self, *args, **kwargs):
        real_init(self, *args, **kwargs)
        self.automation = {**self.automation, "scopes": [s for s in self.automation["scopes"] if s["Name"] != "_Ring0"]}

    monkeypatch.setattr(fixtures.FixtureVsaTransport, "__init__", without_ring0)
    mapping = CustomerSourceMapping.objects.get(customer=world.customer_a)
    run, _ = sync.request_sync(mapping, requested_by=world.engineer_a)
    assert sync.execute(str(run.id)).state == "completed"
    assert "_Ring0" not in scopes(world)
    assert not DeviceScope.objects.filter(name="_Ring0", source="vsa").exists()


def test_patch_status_check_explains_counts(world, demo):  # noqa: F811
    from io import StringIO

    from django.core.management import call_command

    out = StringIO()
    call_command("patch_status_check", customer=world.customer_a.code, scope="_Ring0", probe_scopes=True, stdout=out)
    text = out.getvalue()
    assert "Patch status of" in text and ": 8 devices" in text
    assert "imported VSA X scopes:" in text and "_Ring0: 8 devices of this customer" in text


def test_patch_status_check_explains_policy_counts(world, demo):  # noqa: F811
    """Support: why a policy shows fewer devices than VSA X (devices not read, read failed, budget used up)."""
    from io import StringIO

    from django.core.management import call_command

    from apps.patching.models import AppliedPolicyObservation, PatchPolicyState
    from apps.patching.policy_status import status

    out = StringIO()
    call_command("patch_status_check", customer=world.customer_a.code, stdout=out)
    text = out.getvalue()
    assert "== Patch policy assignment (current snapshot) ==" in text
    rows = AppliedPolicyObservation.objects.filter(customer=world.customer_a)
    assigned = status(world.customer_a.id)["policies"][0]
    assert f"{assigned['devices']:>5}  {assigned['name']}" in text
    unknown = rows.filter(patch_state=PatchPolicyState.UNKNOWN).count()
    assert f"Not collected (policy never read for the device): {unknown}" in text
    assert "Applied policies per hour on" in text and "used in the last hour" in text
    assert "refreshed every" in text
