"""USR-04: permanently remove one customer's data, leaving a hidden tombstone row.

Every concrete model with a foreign key to ``Customer`` is purged for that customer, except the audit trail
(append-only; it keeps its link to the tombstone) and the deletion job itself. Rows of models without a customer
key that block a delete (PROTECT/RESTRICT children such as report artifacts) are removed with their parent.
Each model is deleted in its own transaction with the transaction-local flag ``okp.purge_customer`` set to the
customer id, which is the only way the group-move guard allows a DELETE. Models still blocked by another model's
rows are retried on later passes. A failure leaves what was already removed removed (documented).
"""

from __future__ import annotations

import logging
import uuid
from pathlib import Path
from typing import Any

from django.apps import apps
from django.db import connection, models, transaction
from django.db.models import ProtectedError, Q, RestrictedError
from django.utils import timezone

logger = logging.getLogger("portal.customers.purge")

_EXCLUDED = {"audit.AuditEvent", "customers.CustomerDeletion", "customers.Customer"}


def _customer_fields(model: type[models.Model]) -> list[str]:
    from .models import Customer

    return [
        f.attname
        for f in model._meta.concrete_fields
        if f.is_relation and (f.many_to_one or f.one_to_one) and f.related_model is Customer
    ]


def customer_models() -> list[type[models.Model]]:
    """Every concrete model holding customer-owned rows (a FK to Customer), audit trail and job excluded."""
    found = [
        m
        for m in apps.get_models()
        if not m._meta.abstract and not m._meta.proxy and m._meta.label not in _EXCLUDED and _customer_fields(m)
    ]
    return sorted(found, key=lambda m: m._meta.label)


def customer_filter(model: type[models.Model], customer_id: uuid.UUID | str) -> Q:
    q = Q()
    for attname in _customer_fields(model):
        q |= Q(**{attname: customer_id})
    return q


def _blocking_children(model: type[models.Model], owned: set[type[models.Model]]) -> list[tuple[Any, str]]:
    """(child model, fk name) for non-customer models whose PROTECT/RESTRICT FK points at ``model``."""
    out = []
    for rel in model._meta.related_objects:
        child = rel.related_model
        if child in owned or child._meta.label in _EXCLUDED:
            continue
        if rel.on_delete in (models.PROTECT, models.RESTRICT):
            out.append((child, rel.field.name))
    return out


def _set_flag(value: str) -> None:
    with connection.cursor() as cur:
        cur.execute("SELECT set_config('okp.purge_customer', %s, true)", [value])


def _purge_model(model: type[models.Model], customer_id: str, owned: set[type[models.Model]]) -> None:
    with transaction.atomic():
        _set_flag(customer_id)  # a rollback also discards it
        rows = model._default_manager.filter(customer_filter(model, customer_id))
        for child, fk in _blocking_children(model, owned):
            child._default_manager.filter(**{f"{fk}__in": rows.values("pk")}).delete()
        rows.delete()
        _set_flag("")


def _stored_files(customer_id: str) -> list[Path]:
    from apps.onboarding.models import ExpectedInventoryUpload
    from apps.onboarding.services import _storage_path
    from apps.reporting.models import ReportArtifact
    from apps.reporting.services import storage_path

    paths = [
        storage_path(k)
        for k in ReportArtifact.objects.filter(report_run__customer_id=customer_id).values_list(
            "storage_key", flat=True
        )
    ]
    paths += [
        _storage_path(k)
        for k in ExpectedInventoryUpload.objects.filter(customer_id=customer_id).values_list("storage_key", flat=True)
    ]
    return paths


class NotArchiveError(Exception):
    pass


class SyncInProgressError(Exception):
    pass


class PurgeIncompleteError(Exception):
    pass


_ERROR_CODES = {
    NotArchiveError: "NotArchived",
    SyncInProgressError: "SyncInProgress",
    PurgeIncompleteError: "PurgeIncomplete",
}
_ROUNDS = 3


def _remaining(targets: list[type[models.Model]], customer_id: str) -> list[type[models.Model]]:
    return [m for m in targets if m._default_manager.filter(customer_filter(m, customer_id)).exists()]


def _preconditions(customer_id: str) -> None:
    """The customer must still be archived and no sync may be writing for it (queued runs re-check and refuse)."""
    from apps.integrations.models import SyncRun

    from .models import Customer

    with transaction.atomic():
        customer = Customer.objects.select_for_update().get(pk=customer_id)
        if customer.status != Customer.Status.ARCHIVED:
            raise NotArchiveError()
    if SyncRun.objects.filter(customer_id=customer_id, state=SyncRun.State.RUNNING).exists():
        raise SyncInProgressError()


def purge(deletion_id: str) -> None:
    from apps.audit.services import record_event

    from .models import Customer, CustomerDeletion

    targets = customer_models()
    owned = set(targets)
    # Claim the job: only one worker moves it from queued to running (redelivery or a second send does nothing).
    claimed = CustomerDeletion.objects.filter(pk=deletion_id, state=CustomerDeletion.State.QUEUED).update(
        state=CustomerDeletion.State.RUNNING,
        total_models=len(targets),
        done_models=0,
        step="",
        updated_at=timezone.now(),
    )
    if not claimed:
        return
    deletion = CustomerDeletion.objects.select_related("customer", "requested_by").get(pk=deletion_id)
    customer = deletion.customer
    cid = str(customer.pk)
    try:
        _preconditions(cid)
        files = _stored_files(cid)
        remaining = list(targets)
        rounds = 0
        while remaining:
            blocked = []
            for model in remaining:
                try:
                    _purge_model(model, cid, owned)
                except (ProtectedError, RestrictedError):
                    blocked.append(model)
                    continue
                deletion.done_models = min(deletion.done_models + 1, deletion.total_models)
                deletion.step = model._meta.verbose_name_plural[:120]
                deletion.save(update_fields=["done_models", "step", "updated_at"])
            if len(blocked) == len(remaining):
                raise RuntimeError("Purge blocked by: " + ", ".join(m._meta.label for m in blocked))
            remaining = blocked
            if not remaining:
                # Verify: rows written meanwhile (e.g. by a job that started before the archive) are purged again.
                remaining = _remaining(targets, cid)
                rounds += 1
                if remaining and rounds >= _ROUNDS:
                    raise PurgeIncompleteError()
        for path in files:
            path.unlink(missing_ok=True)
        with transaction.atomic():
            if Customer.objects.select_for_update().get(pk=customer.pk).status != Customer.Status.ARCHIVED:
                raise NotArchiveError()
            Customer.objects.filter(pk=customer.pk).update(
                status=Customer.Status.DELETED,
                deleted_at=timezone.now(),
                deleted_by=deletion.requested_by,
                notes="",
                updated_at=timezone.now(),
            )
            deletion.state = CustomerDeletion.State.DONE
            deletion.step = ""
            deletion.finished_at = timezone.now()
            deletion.save(update_fields=["state", "step", "finished_at", "updated_at"])
            record_event(
                action="customer.deleted",
                outcome="success",
                actor=deletion.requested_by,
                customer=customer,
                target_type="customer",
                target_id=cid,
                metadata={"code": customer.code, "name": customer.name},
            )
    except Exception as exc:
        logger.exception("customer purge failed", extra={"deletion_id": str(deletion.pk)})
        deletion.state = CustomerDeletion.State.FAILED
        deletion.error = _ERROR_CODES.get(type(exc), type(exc).__name__)[:120]
        deletion.finished_at = timezone.now()
        deletion.save(update_fields=["state", "error", "finished_at", "updated_at"])
        record_event(
            action="customer.delete_failed",
            outcome="failure",
            actor=deletion.requested_by,
            customer=customer,
            target_type="customer",
            target_id=cid,
            metadata={"error": deletion.error, "done_models": deletion.done_models},
        )
