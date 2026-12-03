"""DSF-01: hourly allowance for per-device VSA X detail calls.

Each detail kind has its own VSA X endpoint, and VSA X documents a limit of 3,600 requests an hour per token and
endpoint. The instance's ``<kind>_budget`` is therefore a per-hour allowance per endpoint, shared by every sync run of
that integration (a scheduled sync followed by Sync now within the hour does not get the allowance twice).
"""

from __future__ import annotations

from datetime import timedelta

from django.db.models import Sum
from django.utils import timezone

from .models import SyncRun

WINDOW = timedelta(hours=1)

# kind -> (budget field on IntegrationInstance, request counter on SyncRun)
KIND_FIELDS: dict[str, tuple[str, str]] = {
    "installed_updates": ("installed_updates_budget", "installed_updates_requested"),
    "applied_policies": ("applied_policies_budget", "applied_policies_requested"),
    "notifications": ("notifications_budget", "notifications_requested"),
    "custom_fields": ("custom_fields_budget", "custom_fields_requested"),
}


def remaining(run: SyncRun, kind: str) -> int:
    """Calls of ``kind`` this run may still make: the hourly budget minus what this integration's runs used in the
    last hour (this run included). Never below 0; a budget of 0 means the kind is off."""
    budget_field, counter = KIND_FIELDS[kind]
    budget = getattr(run.integration_instance, budget_field)
    if budget <= 0:
        return 0
    since = timezone.now() - WINDOW
    used = (
        SyncRun.objects.filter(integration_instance_id=run.integration_instance_id, started_at__gte=since)
        .exclude(pk=run.pk)
        .aggregate(n=Sum(counter))["n"]
        or 0
    )
    current = SyncRun.objects.filter(pk=run.pk).values_list(counter, flat=True).first() or 0
    return max(0, budget - used - current)
