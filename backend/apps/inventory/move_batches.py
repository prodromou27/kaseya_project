"""Durable, customer-scoped batches. A claimed item is never automatically sent a second time."""

import time
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.accounts import scope
from apps.accounts.roles import Cap
from apps.audit.services import record_event

from . import move_execution, moves, placement
from .models import GroupMoveBatch, GroupMoveBatchItem, GroupMoveRequest, GroupNode
from .queries import current_generations, current_observations, stale_cutoff

ACTIVE = ("queued", "running")


def capability(mode):
    return Cap.CUSTOMER_PROPOSE_MOVE if mode == "suggest" else Cap.CUSTOMER_APPROVE_MOVE


def audit(batch, action, actor=None, **metadata):
    record_event(
        action=f"group_move.batch_{action}",
        outcome="success",
        actor=actor or batch.requested_by,
        customer=batch.customer,
        target_type="group_move_batch",
        target_id=str(batch.id),
        metadata=metadata,
    )


def dispatch(batch_id):
    from .tasks import run_move_batch

    try:
        run_move_batch.delay(str(batch_id))
    except Exception:
        # The periodic dispatcher will retry queued intent. No vendor request has been made.
        GroupMoveBatch.objects.filter(pk=batch_id, state="queued").update(error_code="waiting_for_worker")


@transaction.atomic
def create(customer, user, mode, origin, reason, items):
    if not scope.has_customer_capability(user, customer.id, capability(mode)):
        raise ValidationError({"detail": "Your role cannot start this operation."})
    batch = GroupMoveBatch.objects.create(customer=customer, requested_by=user, mode=mode, origin=origin, reason=reason)
    rows = []
    seen = set()
    direct = mode in ("move", "suggest")
    observations = {
        str(o.asset_id): o
        for o in current_observations(customer.id).filter(
            asset_id__in=[i.get("asset") for i in items] if direct else []
        )
    }
    targets = {
        str(g.pk): g
        for g in GroupNode.objects.filter(
            customer=customer,
            generation__in=current_generations(customer.id),
            is_active=True,
            pk__in=[i.get("target_group") for i in items] if direct else [],
        )
    }
    proposals = {
        str(p.pk): p
        for p in GroupMoveRequest.objects.filter(
            customer=customer, pk__in=[i.get("proposal") for i in items] if not direct else []
        ).select_related("target_group")
    }
    for position, item in enumerate(items):
        proposal = None
        if direct:
            observation = observations.get(str(item.get("asset")))
            target = targets.get(str(item.get("target_group")))
            if (
                observation is None
                or target is None
                or target.generation_id != observation.generation_id
                or target.organization_external_id != observation.organization_external_id
                or target.external_id == observation.group_external_id
                or not observation.group_external_id
                or observation.generation.published_at < stale_cutoff()
            ):
                raise ValidationError(
                    {"items": "Choose fresh devices and active destinations in their source and organization."}
                )
            asset_id, hostname = observation.asset_id, observation.hostname
        else:
            proposal = proposals.get(str(item.get("proposal")))
            if proposal is None:
                raise ValidationError({"items": "Choose proposals belonging to this customer."})
            asset_id, target, hostname = proposal.asset_id, proposal.target_group, proposal.device_name
        if asset_id in seen:
            raise ValidationError({"items": "A device can occur only once in a batch."})
        seen.add(asset_id)
        rows.append(
            GroupMoveBatchItem(
                batch=batch,
                customer=customer,
                asset_id=asset_id,
                target_group=target,
                proposal=proposal,
                hostname=hostname,
                position=position,
            )
        )
    if origin == "placement":
        wanted = [{"asset": str(row.asset_id), "target_group": str(row.target_group_id)} for row in rows]
        if len(placement.chosen_moves(customer, wanted)) != len(rows):
            raise ValidationError({"items": "Placement evidence changed or is stale. Refresh the plan."})
    GroupMoveBatchItem.objects.bulk_create(rows)
    audit(batch, "created", mode=mode, devices=len(rows), origin=origin)
    transaction.on_commit(lambda: dispatch(batch.id))
    return batch


@transaction.atomic
def cancel(batch, user):
    batch = GroupMoveBatch.objects.select_for_update().get(pk=batch.pk, customer=batch.customer)
    if batch.state in ACTIVE:
        batch.cancel_requested = True
        if batch.state == "queued":
            batch.state, batch.finished_at = "cancelled", timezone.now()
            batch.items.filter(state="pending").update(state="not_run", message="Cancelled before sending.")
        batch.save()
        audit(batch, "cancel_requested", actor=user)
    return batch


@transaction.atomic
def finish(batch, state, code=""):
    batch = GroupMoveBatch.objects.select_for_update().get(pk=batch.pk)
    if batch.state not in ACTIVE:
        return
    batch.items.filter(state="pending").update(state="not_run", message="Not sent: batch stopped.")
    GroupMoveBatch.objects.filter(pk=batch.pk).update(state=state, error_code=code, finished_at=timezone.now())
    audit(batch, state, error_code=code)


def execution_message(execution):
    if not execution:
        return "Not sent."
    if execution.state == "succeeded":
        return "Moved in VSA X."
    if execution.error_code == move_execution.NOT_APPLIED_ERROR:
        from .move_views import ExecutionSerializer

        answer = ExecutionSerializer(execution).data.get("answer") or {}
        shape = f"HTTP {execution.http_status}, {answer.get('content_type', 'no content type')}, "
        shape += f"{answer.get('content_length', 0)} bytes"
        who = f" Answered by: {answer['answered_by']}." if answer.get("answered_by") else ""
        return (
            "VSA X answered OK but did not apply the move. Check the API token and proxy/firewall. "
            f"VSA X's answer: {shape} - not the documented API answer.{who}"
        )[:500]
    return f"{execution.state}: {execution.error_code or 'Verify the device in VSA X.'}"


def run(batch_id):
    with transaction.atomic():
        batch = GroupMoveBatch.objects.select_for_update().select_related("customer", "requested_by").get(pk=batch_id)
        if batch.state != "queued":
            return batch.state
        batch.state, batch.started_at, batch.heartbeat_at = "running", timezone.now(), timezone.now()
        batch.error_code = ""
        batch.save()
    from apps.alerts.notify import quiet

    with quiet():  # NTF: one summary update at the end instead of one per device
        return _run_items(batch)


def _run_items(batch):
    for item in batch.items.select_related("proposal").order_by("position"):
        started = time.monotonic()
        batch.refresh_from_db(fields=["state", "cancel_requested"])
        if batch.state != "running":
            return batch.state
        if batch.cancel_requested:
            finish(batch, "cancelled")
            return "cancelled"
        # Fresh principal each time: revocation during a batch must stop subsequent writes.
        user = type(batch.requested_by).objects.get(pk=batch.requested_by_id)
        scope.invalidate_cache(user)
        if not scope.has_customer_capability(user, batch.customer_id, capability(batch.mode)):
            finish(batch, "failed", "permission_revoked")
            return "failed"
        if item.state != "pending":
            finish(batch, "failed", "item_already_claimed")
            return "failed"
        item.state = "running"
        item.save(update_fields=["state"])
        GroupMoveBatch.objects.filter(pk=batch.pk).update(heartbeat_at=timezone.now())
        execution = None
        try:
            if batch.origin == "placement" and not placement.chosen_moves(
                batch.customer, [{"asset": str(item.asset_id), "target_group": str(item.target_group_id)}]
            ):
                raise ValidationError("Placement evidence changed or is stale. Refresh the plan.")
            proposal = item.proposal
            if batch.mode == "move":
                proposal = moves.move_now(batch.customer, user, item.asset_id, item.target_group_id, batch.reason, None)
            elif batch.mode == "suggest":
                proposal = moves.propose(batch.customer, user, item.asset_id, item.target_group_id, batch.reason, None)
            elif batch.mode in ("approve", "reject"):
                proposal = moves.review(
                    batch.customer,
                    user,
                    proposal.id,
                    "approved" if batch.mode == "approve" else "rejected",
                    batch.reason or "Batch decision by administrator.",
                    None,
                )
            elif batch.mode == "verify":
                move_execution.verify(batch.customer, user, proposal.id, None)
            elif proposal.state == "approved":
                move_execution.execute_move(batch.customer, user, proposal.id, None)
            else:
                proposal = moves.move_now(batch.customer, user, item.asset_id, item.target_group_id, batch.reason, None)
            item.proposal = proposal
            execution = getattr(GroupMoveRequest.objects.get(pk=proposal.pk), "execution", None)
            if batch.mode in ("suggest", "approve", "reject"):
                item.state, item.message = (
                    "succeeded",
                    "Suggestion recorded." if batch.mode == "suggest" else "Decision recorded.",
                )
            elif execution and execution.state == "succeeded":
                item.state, item.message = "succeeded", "Moved in VSA X."
            else:
                item.state = "unknown" if execution and execution.state in move_execution.VERIFIABLE else "failed"
                item.message = execution_message(execution)
        except ValidationError as exc:
            item.state, item.message = "failed", str(exc.detail)[:500]
        except Exception:
            # A crash may follow a send. Preserve uncertainty and never replay this item.
            item.state, item.message = (
                "unknown",
                "Operation interrupted. Inspect and verify the device before retrying.",
            )
        item.save(update_fields=["state", "message", "proposal"])
        audit(batch, "item_finished", asset_id=str(item.asset_id), state=item.state)
        if item.state == "unknown" or (execution and execution.error_code == move_execution.NOT_APPLIED_ERROR):
            finish(batch, "failed", "verification_required")
            return "failed"
        if execution and execution.http_status == 429:
            finish(batch, "failed", "rate_limited")
            return "failed"
        instance = item.asset.integration_instance
        if not instance.is_fixture and batch.mode in ("move", "execute", "verify"):
            # Budget the live preflight, write and read-back; fixtures never sleep or contact a vendor.
            time.sleep(max(0, 3 / max(float(instance.max_rps), 0.1) - (time.monotonic() - started)))
    finish(batch, "completed")
    return "completed"


def recover():
    """Re-dispatch only unclaimed jobs. An interrupted write is never resumed automatically."""
    for batch in GroupMoveBatch.objects.filter(
        state="running", heartbeat_at__lt=timezone.now() - timedelta(minutes=15)
    ):
        batch.items.filter(state="running").update(
            state="unknown", message="Worker interrupted; verify before retrying."
        )
        finish(batch, "failed", "worker_interrupted")
    for batch_id in GroupMoveBatch.objects.filter(state="queued").values_list("id", flat=True)[:100]:
        dispatch(batch_id)
