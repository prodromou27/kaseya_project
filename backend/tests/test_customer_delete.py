"""USR-04: permanent customer delete — purge job, hidden tombstone, purge-only guard exception."""

from __future__ import annotations

import pytest
from django.db import DatabaseError, connection, transaction

from apps.audit.models import AuditEvent
from apps.customers import purge
from apps.customers.models import Customer, CustomerDeletion
from apps.inventory.models import GroupMoveRequest
from apps.reporting.models import ReportArtifact
from apps.reporting.services import storage_path

from .test_group_moves import base as moves_base
from .test_group_moves import payload
from .test_vsa1_hierarchy_network import asset, env, run, synced  # noqa: F401

pytestmark = pytest.mark.django_db


def _counts(customer) -> dict[str, int]:
    out = {}
    for model in purge.customer_models():
        q = purge.customer_filter(model, customer.id)
        out[model._meta.label] = model.objects.filter(q).count()
    return out


def _move(world) -> GroupMoveRequest:
    r = world.client(world.engineer_a).post(moves_base(world.customer_a), payload(world))
    assert r.status_code == 201, r.content
    url = f"{moves_base(world.customer_a)}{r.json()['id']}/review/"
    world.client(world.admin_a).post(url, {"decision": "rejected", "reason": "Not needed after all"})
    return GroupMoveRequest.objects.get(pk=r.json()["id"])


def _report(world, customer, user):
    r = world.client(user).post(
        f"/api/v1/customers/{customer.id}/reports/", {"report_type": "customer_audit_log", "filters": {}}, format="json"
    )
    assert r.status_code in (200, 201, 202), r.content


def _delete(world, customer, code=None):
    return world.client(world.super_admin).post(
        f"/api/v1/customers/{customer.id}/delete/", {"confirm_code": code or customer.code}, format="json"
    )


def _archive(customer):
    customer.status = Customer.Status.ARCHIVED
    customer.save()


def test_purge_removes_every_customer_owned_row(world, synced, django_capture_on_commit_callbacks):  # noqa: F811
    a, b = world.customer_a, world.customer_b
    _move(world)
    with django_capture_on_commit_callbacks(execute=True):
        _report(world, a, world.super_admin)
        _report(world, b, world.super_admin)
    files_a = [storage_path(x.storage_key) for x in ReportArtifact.objects.filter(report_run__customer=a)]
    assert files_a and all(p.exists() for p in files_a)
    b_before = _counts(b)
    a_before = _counts(a)
    assert sum(a_before.values()) > 20
    audit_a = AuditEvent.objects.filter(customer=a).count()
    _archive(a)

    with django_capture_on_commit_callbacks(execute=True):
        r = _delete(world, a)
    assert r.status_code == 202, r.content
    deletion = CustomerDeletion.objects.get(customer=a)
    assert deletion.state == "done" and deletion.done_models == deletion.total_models
    assert all(v == 0 for v in _counts(a).values()), {k: v for k, v in _counts(a).items() if v}
    assert _counts(b) == b_before
    assert not any(p.exists() for p in files_a)
    assert AuditEvent.objects.filter(customer=a).count() >= audit_a
    ev = AuditEvent.objects.get(action="customer.deleted", customer=a)
    assert ev.metadata == {"code": "ACME", "name": "Acme Ltd"}
    a.refresh_from_db()
    assert a.status == "deleted" and a.deleted_at and a.deleted_by_id == world.super_admin.id and a.notes == ""

    su = world.client(world.super_admin)
    assert str(a.id) not in [c["id"] for c in su.get("/api/v1/customers/").json()["results"]]
    assert str(a.id) not in [c["id"] for c in su.get("/api/v1/customers/?status=deleted").json()["results"]]
    assert su.get(f"/api/v1/customers/{a.id}/").status_code == 404
    assert su.get(f"/api/v1/customers/{a.id}/assets/").status_code == 404
    progress = su.get(f"/api/v1/customers/{a.id}/deletion/")
    assert progress.status_code == 200 and progress.json()["state"] == "done"
    with connection.cursor() as cur:  # the purge flag never outlives a purge step
        cur.execute("SELECT current_setting('okp.purge_customer', true)")
        assert (cur.fetchone()[0] or "") == ""


def test_delete_requires_archived_and_code(world, django_capture_on_commit_callbacks):
    a = world.customer_a
    r = _delete(world, a)
    assert r.status_code == 400 and "archive" in r.content.decode().lower()
    _archive(a)
    assert _delete(world, a, code="acme").status_code == 400  # case-sensitive
    assert _delete(world, a, code="BETA").status_code == 400
    assert (
        world.client(world.super_admin).post(f"/api/v1/customers/{a.id}/delete/", {}, format="json").status_code == 400
    )
    a.refresh_from_db()
    assert a.status == "archived" and not CustomerDeletion.objects.exists()
    assert _delete(world, a).status_code == 202  # queued; the job has not run yet
    assert AuditEvent.objects.filter(action="customer.delete_requested", customer=a).exists()
    assert _delete(world, a).status_code == 400  # one deletion at a time
    from apps.customers.tasks import delete_customer

    delete_customer(str(CustomerDeletion.objects.get(customer=a).id))
    assert _delete(world, a).status_code == 404  # gone


def test_status_cannot_be_set_to_deleted_directly(world):
    su = world.client(world.super_admin)
    r = su.patch(f"/api/v1/customers/{world.customer_a.id}/", {"status": "deleted"}, format="json")
    assert r.status_code == 400


def test_guard_exception_is_purge_and_customer_only(world, synced):  # noqa: F811
    move = _move(world)
    with pytest.raises(DatabaseError), transaction.atomic():
        GroupMoveRequest.objects.filter(pk=move.pk)._raw_delete(connection.alias)
    with pytest.raises(DatabaseError), transaction.atomic():
        with connection.cursor() as cur:
            cur.execute("SELECT set_config('okp.purge_customer', %s, true)", [str(world.customer_b.id)])
        GroupMoveRequest.objects.filter(pk=move.pk)._raw_delete(connection.alias)
    assert GroupMoveRequest.objects.filter(pk=move.pk).exists()
    with transaction.atomic():
        with connection.cursor() as cur:
            cur.execute("SELECT set_config('okp.purge_customer', %s, true)", [str(world.customer_a.id)])
        GroupMoveRequest.objects.filter(pk=move.pk)._raw_delete(connection.alias)
    assert not GroupMoveRequest.objects.filter(pk=move.pk).exists()


@pytest.mark.parametrize("who", ["admin_a", "engineer_a", "viewer_a", "outsider"])
def test_non_super_admin_cannot_delete(world, who):
    _archive(world.customer_a)
    c = world.client(getattr(world, who))
    r = c.post(f"/api/v1/customers/{world.customer_a.id}/delete/", {"confirm_code": "ACME"}, format="json")
    assert r.status_code in (403, 404)
    assert c.get(f"/api/v1/customers/{world.customer_a.id}/deletion/").status_code in (403, 404)
    assert Customer.objects.get(pk=world.customer_a.id).status == "archived"


def test_customer_models_cover_known_tables():
    labels = {m._meta.label for m in purge.customer_models()}
    assert {"inventory.Asset", "inventory.GroupMoveRequest", "customers.CustomerMembership"} <= labels
    assert "audit.AuditEvent" not in labels and "customers.CustomerDeletion" not in labels
