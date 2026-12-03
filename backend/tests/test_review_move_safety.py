"""REV-01: no live writes; all device reads and moves use synthetic transports."""

# ruff: noqa: F811

from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.integrations.vsa import fixtures
from apps.inventory import move_batches, move_execution, moves, placement
from apps.inventory.models import DeviceDetailFetch, GroupMoveBatch, GroupMoveExecution, GroupMoveRequest
from apps.inventory.queries import current_observations

from .test_automation import demo  # noqa: F401
from .test_group_move_execution import _clean_fixture_moves, approved, enabled  # noqa: F401
from .test_group_placement import layout, synced, vsa  # noqa: F401
from .test_group_suggestions import second_source

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("live_group", [None, "999999"])
def test_preflight_refuses_unreadable_or_changed_live_source(world, enabled, monkeypatch, live_group):
    proposal, _, _ = approved(world)
    monkeypatch.setattr(move_execution, "_read_back", lambda _: live_group)
    with pytest.raises(ValidationError, match="Nothing was sent"):
        move_execution.execute_move(world.customer_a, world.admin_a, proposal["id"], None)
    assert not fixtures.FIXTURE_MOVES
    execution = GroupMoveExecution.objects.get(proposal_id=proposal["id"])
    assert execution.state == "failed"
    assert execution.error_code == ("preflight_unavailable" if live_group is None else "source_group_changed")


def test_another_proposal_cannot_overlap_an_unresolved_device_send(world, enabled):
    proposal, _, _ = approved(world)
    first = GroupMoveRequest.objects.get(pk=proposal["id"])
    second = GroupMoveRequest.objects.create(
        **{f.attname: getattr(first, f.attname) for f in first._meta.fields if not f.primary_key}
    )
    move_execution._start(world.customer_a, world.admin_a, first.id, None)
    with pytest.raises(ValidationError, match="unresolved"):
        move_execution._start(world.customer_a, world.admin_a, second.id, None)
    assert GroupMoveExecution.objects.count() == 1 and not fixtures.FIXTURE_MOVES


@pytest.mark.parametrize("collected_at", [None, "old"])
def test_placement_does_not_promote_old_fields_in_a_new_snapshot(world, layout, collected_at):
    placement.save_rule(world.customer_a, world.admin_a, "Ministry", "Department")
    DeviceDetailFetch.objects.filter(customer=world.customer_a, kind="custom_fields").update(
        status="carried_forward", collected_at=timezone.now() - timedelta(days=30) if collected_at else None
    )
    data = placement.plan(world.customer_a, world.admin_a)
    assert not data["to_move"] and data["counts"]["stale_fields"] >= 4
    assert (
        placement.chosen_moves(
            world.customer_a,
            [{"asset": str(layout["obs"]["PC1"].asset_id), "target_group": str(layout["groups"]["acc"].id)}],
        )
        == []
    )


def queued(world, enabled, mode="execute", count=1):
    proposals = []
    for obs in current_observations(world.customer_a.id).exclude(group_external_id="").order_by("hostname")[:count]:
        _, groups = moves.options(world.customer_a.id, obs.asset_id)
        p = moves.propose(
            world.customer_a, world.engineer_a, obs.asset_id, groups.first().id, "Fixture test move", None
        )
        p = moves.review(world.customer_a, world.admin_a, p.id, "approved", "Fixture reviewed", None)
        proposals.append({"proposal": p.id})
    return move_batches.create(world.customer_a, world.admin_a, mode, "manual", "Fixture batch", proposals)


def test_batch_is_persistent_idempotent_and_customer_scoped(world, enabled):
    batch = queued(world, enabled, count=2)
    root = f"/api/v1/customers/{world.customer_a.id}/group-move-batches/"
    client = world.client(world.admin_a)
    assert client.get(root + str(batch.id) + "/").json()["counts"] == {"pending": 2}
    assert move_batches.run(batch.id) == "completed"
    assert move_batches.run(batch.id) == "completed"
    assert len(fixtures.FIXTURE_MOVES) == 2
    data = client.get(root + str(batch.id) + "/items/?page_size=1").json()
    assert data["count"] == 2 and len(data["results"]) == 1 and data["next"]
    assert client.get(root).json()["results"][0]["counts"] == {"succeeded": 2}
    assert world.client(world.engineer_b).get(root + str(batch.id) + "/").status_code == 404
    assert world.client(world.engineer_b).post(root + str(batch.id) + "/cancel/").status_code == 404


def test_cancelling_a_queued_batch_never_sends(world, enabled):
    batch = queued(world, enabled)
    move_batches.cancel(batch, world.admin_a)
    assert move_batches.run(batch.id) == "cancelled" and not fixtures.FIXTURE_MOVES
    assert batch.items.get().state == "not_run"


def test_cancel_after_current_device_preserves_its_result(world, enabled, monkeypatch):
    batch = queued(world, enabled, count=2)
    execute = move_execution.execute_move

    def cancel_after(*args):
        result = execute(*args)
        move_batches.cancel(batch, world.admin_a)
        return result

    monkeypatch.setattr(move_execution, "execute_move", cancel_after)
    assert move_batches.run(batch.id) == "cancelled"
    assert list(batch.items.values_list("state", flat=True)) == ["succeeded", "not_run"]
    assert len(fixtures.FIXTURE_MOVES) == 1


def test_permission_is_rechecked_after_enqueue(world, enabled):
    batch = queued(world, enabled)
    type(world.admin_a).objects.filter(pk=world.admin_a.id).update(is_active=False)
    assert move_batches.run(batch.id) == "failed" and not fixtures.FIXTURE_MOVES
    batch.refresh_from_db()
    assert batch.error_code == "permission_revoked"


def test_stalled_worker_is_not_resent(world, enabled):
    batch = queued(world, enabled)
    batch.state, batch.heartbeat_at = "running", timezone.now() - timedelta(minutes=20)
    batch.save()
    batch.items.update(state="running")
    move_batches.recover()
    assert move_batches.run(batch.id) == "failed" and not fixtures.FIXTURE_MOVES
    assert batch.items.get().state == "unknown"


def test_bad_batch_input_rolls_back_without_dispatch(world, enabled):
    root = f"/api/v1/customers/{world.customer_a.id}/group-move-batches/"
    client = world.client(world.admin_a)
    assert client.post(root, {"mode": "move", "items": []}, format="json").status_code == 400
    assert (
        client.post(
            root, {"mode": "execute", "items": [{"proposal": str(world.customer_b.id)}]}, format="json"
        ).status_code
        == 400
    )
    assert not GroupMoveBatch.objects.exists() and not fixtures.FIXTURE_MOVES


def test_placement_availability_is_computed_per_source(world, layout, settings, monkeypatch):
    settings.CATALOG_REQUIRE_SEPARATE_REVIEWER = False
    placement.save_rule(world.customer_a, world.admin_a, "Ministry", "Department")
    other = second_source(world)
    monkeypatch.setattr(move_execution, "availability", lambda instance: (instance.pk == other.pk, "Source disabled"))
    data = placement.plan(world.customer_a, world.admin_a)
    assert data["move_now_allowed"] is True
    assert {row["move_now_allowed"] for row in data["sources"]} == {True, False}
    assert all(row["move_now_allowed"] == (row["instance"] == str(other.pk)) for row in data["rows"])


def test_unknown_batch_outcome_stops_remaining_devices_and_replay(world, enabled, monkeypatch):
    batch = queued(world, enabled, count=2)

    def interrupted(*args):
        raise RuntimeError("Synthetic worker interruption")

    monkeypatch.setattr(move_execution, "execute_move", interrupted)
    assert move_batches.run(batch.id) == "failed"
    assert list(batch.items.values_list("state", flat=True)) == ["unknown", "not_run"]
    assert move_batches.run(batch.id) == "failed" and not fixtures.FIXTURE_MOVES


def test_rate_limited_batch_stops_without_retrying_or_sending_the_next_device(world, enabled, monkeypatch):
    batch = queued(world, enabled, count=2)
    execute = move_execution.execute_move
    attempts = []

    def limited(customer, user, proposal_id, request):
        attempts.append(proposal_id)
        return execute(customer, user, proposal_id, request, transport=fixtures.FixtureWriteTransport(enabled, 429))

    monkeypatch.setattr(move_execution, "execute_move", limited)
    assert move_batches.run(batch.id) == "failed"
    batch.refresh_from_db()
    assert batch.error_code == "rate_limited"
    assert list(batch.items.values_list("state", flat=True)) == ["failed", "not_run"]
    assert move_batches.run(batch.id) == "failed"
    assert len(attempts) == 1 and not fixtures.FIXTURE_MOVES


def test_batch_api_dispatches_after_commit_and_enforces_mode_permissions(
    world, enabled, django_capture_on_commit_callbacks
):
    proposal, _, _ = approved(world)
    root = f"/api/v1/customers/{world.customer_a.id}/group-move-batches/"
    body = {"mode": "execute", "items": [{"proposal": proposal["id"]}]}
    assert world.client(world.engineer_a).post(root, body, format="json").status_code == 403
    assert not GroupMoveBatch.objects.exists()
    with django_capture_on_commit_callbacks(execute=True):
        response = world.client(world.admin_a).post(root, body, format="json")
    assert response.status_code == 202
    fetched = world.client(world.admin_a).get(root + response.json()["id"] + "/").json()
    assert fetched["state"] == "completed" and fetched["counts"] == {"succeeded": 1}
    assert len(fixtures.FIXTURE_MOVES) == 1
