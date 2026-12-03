from celery import shared_task


@shared_task(acks_late=True, max_retries=0)
def run_move_batch(batch_id):
    from .move_batches import run

    return run(batch_id)


@shared_task
def dispatch_move_batches():
    from .move_batches import recover

    recover()
