"""DSF-01: per-device detail calls are an hourly allowance per VSA X endpoint, shared by every sync run.

Fixture-based only — NOT live validation.
"""

from __future__ import annotations

import importlib
import uuid
from datetime import timedelta

import pytest
from django.apps import apps as django_apps
from django.utils import timezone

from apps.integrations import allowance
from apps.integrations.models import SyncRun
from apps.integrations.vsa.fixtures import FixtureVsaTransport
from apps.patching.models import AppliedPolicyObservation

from .test_vsa1_hierarchy_network import asset, env, run  # noqa: F401 - env is a fixture

pytestmark = pytest.mark.django_db


def _run_row(env, minutes_ago: int, **counts) -> SyncRun:  # noqa: F811
    return SyncRun.objects.create(
        integration_instance=env["inst"],
        customer=env["ma"].customer,
        mapping=env["ma"],
        dataset="assets",
        state="running" if minutes_ago == 0 else "completed",
        idempotency_key=str(uuid.uuid4()),
        started_at=timezone.now() - timedelta(minutes=minutes_ago),
        **counts,
    )


def _budget(env, kind: str, n: int):  # noqa: F811
    setattr(env["inst"], f"{kind}_budget", n)
    env["inst"].save(update_fields=[f"{kind}_budget"])


def test_allowance_is_shared_by_runs_in_the_same_hour(world, env):  # noqa: F811
    _budget(env, "custom_fields", 100)
    _run_row(env, 20, custom_fields_requested=70)
    current = _run_row(env, 0, custom_fields_requested=10)
    assert allowance.remaining(current, "custom_fields") == 20


def test_runs_older_than_an_hour_do_not_count(world, env):  # noqa: F811
    _budget(env, "applied_policies", 100)
    _run_row(env, 61, applied_policies_requested=100)
    current = _run_row(env, 0, applied_policies_requested=5)
    assert allowance.remaining(current, "applied_policies") == 95


def test_other_instances_do_not_count(world, env):  # noqa: F811
    from apps.integrations.models import IntegrationInstance

    _budget(env, "notifications", 50)
    other = IntegrationInstance.objects.create(
        name="Other", provider="vsa_x", base_url="https://other.invalid", is_fixture=True, enabled=True
    )
    SyncRun.objects.create(
        integration_instance=other,
        customer=env["ma"].customer,
        mapping=env["ma"],
        dataset="assets",
        state="completed",
        idempotency_key=str(uuid.uuid4()),
        started_at=timezone.now(),
        notifications_requested=50,
    )
    current = _run_row(env, 0)
    assert allowance.remaining(current, "notifications") == 50


def test_zero_budget_disables_the_kind(world, env):  # noqa: F811
    _budget(env, "installed_updates", 0)
    assert allowance.remaining(_run_row(env, 0), "installed_updates") == 0


def test_all_due_devices_are_read_in_one_sync(world, env):  # noqa: F811
    _budget(env, "applied_policies", 3000)
    assets = [asset(i, 11, ip=f"10.0.1.{i}") for i in range(1, 8)]
    for a in assets:
        a["_AppliedPolicies"] = []
    r = run(env["ma"], world.engineer_a, FixtureVsaTransport(assets))
    assert r.state == "completed", r.error_code
    statuses = set(
        AppliedPolicyObservation.objects.filter(generation_id=r.generation_id).values_list("status", flat=True)
    )
    assert statuses == {"collected"}
    assert r.applied_policies_requested == 7


def test_second_sync_in_the_hour_reads_only_what_is_left(world, env, settings):  # noqa: F811
    settings.DETAIL_REFRESH_HOURS_APPLIED_POLICIES = 0
    settings.DETAIL_REFRESH_MAX_HOURS = 0
    _budget(env, "applied_policies", 5)
    assets = [asset(i, 11, ip=f"10.0.1.{i}") for i in range(1, 5)]
    for a in assets:
        a["_AppliedPolicies"] = []
    r1 = run(env["ma"], world.engineer_a, FixtureVsaTransport(assets))
    assert r1.applied_policies_requested == 4
    r2 = run(env["ma"], world.engineer_a, FixtureVsaTransport(assets))
    assert r2.applied_policies_requested == 1


def test_migration_raises_small_budgets(world, env):  # noqa: F811
    mod = importlib.import_module("apps.integrations.migrations.0019_hourly_detail_allowance")
    inst = env["inst"]
    inst.installed_updates_budget = 100
    inst.applied_policies_budget = 0
    inst.notifications_budget = 2999
    inst.custom_fields_budget = 3000
    inst.save()
    mod.raise_small_budgets(django_apps, None)
    inst.refresh_from_db()
    assert (
        inst.installed_updates_budget,
        inst.applied_policies_budget,
        inst.notifications_budget,
        inst.custom_fields_budget,
    ) == (3000, 0, 3000, 3000)


def test_guard_stops_when_a_parallel_run_uses_the_allowance(world, env):  # noqa: F811
    """Review fix: two runs starting together both see the full allowance; the loop re-checks and stops."""
    _budget(env, "notifications", 100)
    other = _run_row(env, 5)
    current = _run_row(env, 0)
    taken = []
    for item in allowance.guarded(current, "notifications", range(50), check_every=5):
        taken.append(item)
        if item == 7:  # the parallel run spends the whole hour's allowance meanwhile
            SyncRun.objects.filter(pk=other.pk).update(notifications_requested=100)
    assert taken == list(range(10))  # stops at the next check after the allowance is gone


def test_guard_passes_everything_while_allowance_lasts(world, env):  # noqa: F811
    _budget(env, "notifications", 100)
    current = _run_row(env, 0)
    assert list(allowance.guarded(current, "notifications", range(30), check_every=5)) == list(range(30))
