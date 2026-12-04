"""Stage 5 final review fixes: delegation vs permission sets, purge safety, job claiming."""

from __future__ import annotations

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.accounts.models import PermissionSet
from apps.customers.models import Customer, CustomerDeletion, CustomerMembership
from apps.customers.purge import purge
from apps.integrations.models import SyncRun
from apps.inventory.models import Asset

from .factories import UserFactory
from .test_vsa1_hierarchy_network import asset, env, run, synced  # noqa: F401

pytestmark = pytest.mark.django_db


def members_url(world):
    return f"/api/v1/customers/{world.customer_a.id}/memberships/"


# ---------------------------------------------------------------- I1: delegation


def test_customer_admin_cannot_grant_access_to_a_user_whose_set_exceeds_delegable(world):
    boss = UserFactory(
        email="boss@example.test", permission_set=PermissionSet.objects.get(name="Customer administrator")
    )
    UserFactory(email="reader@example.test", permission_set=PermissionSet.objects.get(name="Read only"))
    c = world.client(world.admin_a)
    assert c.post(members_url(world), {"email": "boss@example.test", "role": "viewer"}).status_code == 403
    assert not CustomerMembership.objects.filter(user=boss).exists()
    assert c.post(members_url(world), {"email": "reader@example.test", "role": "viewer"}).status_code == 201
    # A super administrator may still do it.
    assert (
        world.client(world.super_admin)
        .post(members_url(world), {"email": "boss@example.test", "role": "viewer"})
        .status_code
        == 201
    )
    m = CustomerMembership.objects.get(user=boss)
    assert world.client(world.admin_a).delete(f"{members_url(world)}{m.id}/").status_code == 403
    assert (
        world.client(world.admin_a)
        .patch(f"{members_url(world)}{m.id}/", {"role": "engineer"}, format="json")
        .status_code
        == 403
    )


# ---------------------------------------------------------------- I2: status frozen and re-checked


def test_status_cannot_change_while_a_delete_is_queued(world):
    a = world.customer_a
    a.status = Customer.Status.ARCHIVED
    a.save()
    su = world.client(world.super_admin)
    assert su.post(f"/api/v1/customers/{a.id}/delete/", {"confirm_code": "ACME"}, format="json").status_code == 202
    r = su.patch(f"/api/v1/customers/{a.id}/", {"status": "active"}, format="json")
    assert r.status_code == 400
    a.refresh_from_db()
    assert a.status == "archived"


def test_purge_refuses_a_customer_that_is_no_longer_archived(world, synced):  # noqa: F811
    a = world.customer_a
    deletion = CustomerDeletion.objects.create(customer=a, requested_by=world.super_admin)
    before = Asset.objects.filter(customer=a).count()
    assert a.status == "active" and before > 0
    purge(str(deletion.id))
    deletion.refresh_from_db()
    a.refresh_from_db()
    assert deletion.state == "failed" and deletion.error == "NotArchived"
    assert a.status == "active" and Asset.objects.filter(customer=a).count() == before


# ---------------------------------------------------------------- I3: running sync


def test_purge_waits_for_a_running_sync(world, synced):  # noqa: F811
    a = world.customer_a
    SyncRun.objects.filter(customer=a).update(state=SyncRun.State.RUNNING)
    a.status = Customer.Status.ARCHIVED
    a.save()
    deletion = CustomerDeletion.objects.create(customer=a, requested_by=world.super_admin)
    before = Asset.objects.filter(customer=a).count()
    purge(str(deletion.id))
    deletion.refresh_from_db()
    assert deletion.state == "failed" and deletion.error == "SyncInProgress"
    assert Asset.objects.filter(customer=a).count() == before


# ---------------------------------------------------------------- I4: claiming and stale jobs


def test_a_job_is_claimed_once(world):
    a = world.customer_a
    a.status = Customer.Status.ARCHIVED
    a.save()
    deletion = CustomerDeletion.objects.create(customer=a, requested_by=world.super_admin, state="running")
    purge(str(deletion.id))  # another worker owns it: nothing happens
    deletion.refresh_from_db()
    a.refresh_from_db()
    assert deletion.state == "running" and a.status == "archived"


@pytest.mark.parametrize("state", ["queued", "running"])
def test_a_stale_job_can_be_requested_again(world, state, django_capture_on_commit_callbacks):
    a = world.customer_a
    a.status = Customer.Status.ARCHIVED
    a.save()
    old = timezone.now() - timedelta(hours=2)
    deletion = CustomerDeletion.objects.create(customer=a, requested_by=world.super_admin, state=state)
    CustomerDeletion.objects.filter(pk=deletion.pk).update(created_at=old, updated_at=old)
    su = world.client(world.super_admin)
    with django_capture_on_commit_callbacks(execute=True):
        r = su.post(f"/api/v1/customers/{a.id}/delete/", {"confirm_code": "ACME"}, format="json")
    assert r.status_code == 202, r.content
    assert r.json()["id"] == str(deletion.id)
    deletion.refresh_from_db()
    assert deletion.state == "done"


def test_a_fresh_running_job_is_not_restarted(world):
    a = world.customer_a
    a.status = Customer.Status.ARCHIVED
    a.save()
    CustomerDeletion.objects.create(customer=a, requested_by=world.super_admin, state="running")
    r = world.client(world.super_admin).post(
        f"/api/v1/customers/{a.id}/delete/", {"confirm_code": "ACME"}, format="json"
    )
    assert r.status_code == 400
