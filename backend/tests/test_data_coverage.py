"""DSF-03: per-kind data coverage for a customer (how many devices each detail was read for).

Fixture-based only — NOT live validation.
"""

from __future__ import annotations

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.integrations.models import IntegrationInstance, SyncSchedule
from apps.integrations.vsa.fixtures import FixtureVsaTransport
from apps.patching.models import AppliedPolicyObservation

from .test_vsa1_hierarchy_network import asset, env, run  # noqa: F401 - env is a fixture

pytestmark = pytest.mark.django_db

KINDS = {"installed_updates", "applied_policies", "notifications", "custom_fields"}


@pytest.fixture
def synced(world, env):  # noqa: F811
    IntegrationInstance.objects.filter(pk=env["inst"].pk).update(
        installed_updates_budget=3000, applied_policies_budget=3000, notifications_budget=3000
    )
    assets = [asset(i, 11, ip=f"10.0.1.{i}") for i in range(1, 6)]
    for a in assets:
        a["_AppliedPolicies"] = []
    r = run(env["ma"], world.engineer_a, FixtureVsaTransport(assets))
    assert r.state == "completed", r.error_code
    return r


def url(customer) -> str:
    return f"/api/v1/customers/{customer.id}/data-coverage/"


def test_coverage_counts_each_kind(world, synced):
    body = world.client(world.viewer_a).get(url(world.customer_a)).json()
    assert body["devices"] == 5 and set(body["kinds"]) == KINDS
    for name, k in body["kinds"].items():
        assert k["read"] + k["carried_forward"] + k["failed"] + k["never_read"] == 5, name
    pol = body["kinds"]["applied_policies"]
    assert pol["enabled"] and pol["read"] == 5 and pol["complete"] and pol["oldest_read_at"]
    assert body["last_sync"]["state"] == "completed" and body["last_sync"]["trigger"] == "manual"


def test_coverage_marks_disabled_kinds(world, synced):
    body = world.client(world.viewer_a).get(url(world.customer_a)).json()
    cf = body["kinds"]["custom_fields"]
    assert cf["enabled"] is False  # no approved custom field names
    enabled = [k for k in body["kinds"].values() if k["enabled"]]
    assert body["complete"] == all(k["complete"] for k in enabled)
    assert body["complete"] is True


def test_coverage_counts_never_read(world, synced):
    obs = AppliedPolicyObservation.objects.filter(generation_id=synced.generation_id).first()
    AppliedPolicyObservation.objects.filter(pk=obs.pk).update(status="not_requested", collected_at=None)
    body = world.client(world.viewer_a).get(url(world.customer_a)).json()
    pol = body["kinds"]["applied_policies"]
    assert pol["never_read"] == 1 and pol["read"] == 4 and pol["complete"] is False
    assert body["complete"] is False


def test_coverage_counts_failed_and_carried(world, synced):
    ids = list(AppliedPolicyObservation.objects.filter(generation_id=synced.generation_id).values_list("pk", flat=True))
    AppliedPolicyObservation.objects.filter(pk=ids[0]).update(status="failed")
    AppliedPolicyObservation.objects.filter(pk=ids[1]).update(status="carried_forward")
    pol = world.client(world.viewer_a).get(url(world.customer_a)).json()["kinds"]["applied_policies"]
    assert (pol["read"], pol["carried_forward"], pol["failed"], pol["never_read"]) == (3, 1, 1, 0)
    assert pol["complete"] is False  # a failed read is not complete


def test_coverage_is_customer_scoped(world, synced):
    assert world.client(world.engineer_b).get(url(world.customer_a)).status_code == 404
    assert world.client(world.viewer_a).get(url(world.customer_a)).status_code == 200
    assert world.client(None).get(url(world.customer_a)).status_code in (401, 403)


def test_next_sync_at_comes_from_the_schedule(world, env, synced):  # noqa: F811
    at = timezone.now() + timedelta(hours=3)
    SyncSchedule.objects.create(mapping=env["ma"], times=["06:00"], next_run_at=at)
    body = world.client(world.viewer_a).get(url(world.customer_a)).json()
    assert body["next_sync_at"][:16] == at.isoformat()[:16]


def test_customer_without_data(world):
    body = world.client(world.viewer_a).get(url(world.customer_a)).json()
    assert body["devices"] == 0 and body["last_sync"] is None and body["next_sync_at"] is None


def test_a_source_with_the_kind_switched_off_does_not_block_complete(world, synced):
    """Deferred review minor: only devices from sources that read a kind are expected to have it."""
    from django.utils import timezone as tz

    from apps.customers.models import CustomerSourceMapping

    second = IntegrationInstance.objects.create(
        name="VSA 2", provider="vsa_x", base_url="https://vsa2.invalid", is_fixture=True, enabled=True, max_rps=20
    )  # every detail budget is 0: nothing is read from this source
    mapping = CustomerSourceMapping.objects.create(
        customer=world.customer_a,
        integration_instance=second,
        external_org_id="11",
        mapping_status="approved",
        reviewed_by=world.super_admin,
        reviewed_at=tz.now(),
    )
    r = run(mapping, world.engineer_a, FixtureVsaTransport([asset(i, 11, ip=f"10.0.2.{i}") for i in range(31, 34)]))
    assert r.state == "completed", r.error_code
    body = world.client(world.viewer_a).get(url(world.customer_a)).json()
    assert body["devices"] == 8
    pol = body["kinds"]["applied_policies"]
    assert pol["enabled"] and pol["read"] == 5 and pol["never_read"] == 0 and pol["complete"]
    assert body["complete"] is True
