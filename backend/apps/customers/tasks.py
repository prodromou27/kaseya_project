from __future__ import annotations

from celery import shared_task


@shared_task(name="apps.customers.tasks.delete_customer", acks_late=True, max_retries=0)
def delete_customer(deletion_id: str) -> None:
    """USR-04: purge one customer's data and leave the tombstone (see ``customers.purge``)."""
    from .purge import purge

    purge(deletion_id)
