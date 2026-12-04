"""DSH-01: custom dashboards (spec §8.1). Customer-scoped; private to the owner, shared with the team, or pinned."""

from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models


class Dashboard(models.Model):
    class Visibility(models.TextChoices):
        PRIVATE = "private", "Private"
        SHARED = "shared", "Shared with the team"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    customer = models.ForeignKey("customers.Customer", on_delete=models.PROTECT, related_name="dashboards")
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    name = models.CharField(max_length=120)
    visibility = models.CharField(max_length=8, choices=Visibility.choices, default=Visibility.PRIVATE)
    pinned = models.BooleanField(
        default=False, help_text="Shown first for everyone on the customer (needs the pin cap)."
    )
    widgets = models.JSONField(default=list, blank=True, help_text="Validated by apps.dashboards.widgets.clean.")
    filters = models.JSONField(default=dict, blank=True, help_text="Dashboard filters applied to report widgets.")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-pinned", "name", "id"]
        indexes = [models.Index(fields=["customer", "visibility"])]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(pinned=False) | models.Q(visibility="shared"), name="dashboards_pinned_is_shared"
            )
        ]

    def __str__(self) -> str:
        return self.name
