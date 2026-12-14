"""Per-user watchlists and in-portal alerts (OPS-04). Portal-owned; nothing is sent to or changed in VSA X."""

from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models


class AlertSubscription(models.Model):
    class Kind(models.TextChoices):
        NEW_DEVICE = "new_device", "New device appears"
        OFFLINE = "offline", "Device not seen for more than N days"
        DISK_CRITICAL = "disk_critical", "System disk becomes critical"
        FORBIDDEN_SOFTWARE = "forbidden_software", "Program appears on a device"
        COMPLIANCE_BELOW = "compliance_below", "Compliance score falls below a threshold"
        WORKFLOW_FAILED = "workflow_failed", "An automation workflow fails on a device"
        # PST-02: from the Patch state script (no data, no alert).
        REBOOT_PENDING = "reboot_pending", "Restart pending for more than N days"
        UPDATE_FAILING_REPEATEDLY = "update_failing_repeatedly", "The same update fails twice on a device"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="alert_subscriptions")
    customer = models.ForeignKey("customers.Customer", on_delete=models.CASCADE, related_name="+")
    kind = models.CharField(max_length=32, choices=Kind.choices)
    params = models.JSONField(default=dict, blank=True)
    enabled = models.BooleanField(default=True)
    # Keys currently matching (e.g. asset IDs); only keys that newly match raise an alert. None = not primed yet.
    state = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self) -> str:
        return f"{self.user_id}:{self.customer_id}:{self.kind}"


class Alert(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="alerts")
    customer = models.ForeignKey("customers.Customer", on_delete=models.CASCADE, related_name="+")
    subscription = models.ForeignKey(AlertSubscription, null=True, on_delete=models.SET_NULL, related_name="alerts")
    kind = models.CharField(max_length=32)
    title = models.CharField(max_length=200)
    body = models.TextField(blank=True)
    link = models.CharField(max_length=300, blank=True, help_text="Portal path, e.g. /device-health?disk=critical")
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)
    # NTF-02: when this update went out in an email digest (None = not yet).
    emailed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "read_at"], name="alerts_user_read_idx")]

    def __str__(self) -> str:
        return self.title


class IssueState(models.Model):
    """OPS-01: when a computed issue (dashboard alert) was first seen for a customer. Deleted when it disappears, so
    a returning issue gets a new date."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    customer = models.ForeignKey("customers.Customer", on_delete=models.CASCADE, related_name="+")
    key = models.CharField(max_length=64)
    since = models.DateTimeField()
    devices = models.PositiveIntegerField(default=0)
    # NTF-01: when followers were told about it (None = not yet), so a dashboard view cannot swallow the update.
    notified_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["customer", "key"], name="alerts_issue_state_unique")]

    def __str__(self) -> str:
        return f"{self.customer_id}:{self.key}"


class IssueAck(models.Model):
    """OPS-01: one user's acknowledgement or snooze of a computed issue for one customer."""

    class State(models.TextChoices):
        ACKNOWLEDGED = "acknowledged", "Acknowledged"
        SNOOZED = "snoozed", "Snoozed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    customer = models.ForeignKey("customers.Customer", on_delete=models.CASCADE, related_name="+")
    key = models.CharField(max_length=64)
    state = models.CharField(max_length=16, choices=State.choices)
    until = models.DateTimeField(null=True, blank=True)
    devices_at_ack = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "customer", "key"], name="alerts_issue_ack_unique")]

    def __str__(self) -> str:
        return f"{self.user_id}:{self.customer_id}:{self.key}:{self.state}"


class NotificationPreference(models.Model):
    """NTF-01: which status updates a user follows (for every customer they can read) and the email digest choice."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notification_pref")
    follows = models.JSONField(default=list, blank=True)
    email_digest = models.BooleanField(default=False)
    last_digest_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"{self.user_id}: {', '.join(self.follows)}"


class SyncFailureLatch(models.Model):
    """NTF-01: a failed-sync update was sent for this customer; cleared by the next successful sync, so a sync that
    keeps failing is announced once."""

    customer = models.ForeignKey("customers.Customer", on_delete=models.CASCADE, related_name="+")
    source = models.CharField(max_length=64, blank=True, help_text="Source mapping ID: each VSA X source on its own.")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["customer", "source"], name="alerts_sync_latch_unique")]

    def __str__(self) -> str:
        return f"sync failure notified: {self.customer_id}"
