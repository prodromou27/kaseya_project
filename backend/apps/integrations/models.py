from __future__ import annotations

import uuid
from decimal import Decimal
from urllib.parse import urlsplit

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from .urlpolicy import validate_connector_base_url


class IntegrationInstance(models.Model):
    """A configured, read-only vendor connection. Holds a *reference* to a secret, never the secret."""

    class Provider(models.TextChoices):
        VSA_X = "vsa_x", "Kaseya VSA X"
        ITGLUE = "itglue", "IT Glue"
        AUTOTASK = "autotask", "Autotask PSA"

    class Status(models.TextChoices):
        IDLE = "idle", "Idle"
        QUEUED = "queued", "Queued"
        RUNNING = "running", "Running"
        PARTIAL = "partial", "Partial"
        FAILED = "failed", "Failed"
        COMPLETED = "completed", "Completed"
        DISABLED = "disabled", "Disabled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=120, unique=True)
    provider = models.CharField(max_length=16, choices=Provider.choices)
    base_url = models.CharField(max_length=500)
    region = models.CharField(max_length=32, blank=True)
    credential_ref = models.CharField(
        max_length=200,
        blank=True,
        validators=[RegexValidator(r"^[A-Za-z0-9_./:-]*$", "Secret reference name only (no secret values).")],
        help_text="Name of the secret in the approved secret store, e.g. 'vault:kv/portal/vsa-prod'.",
    )
    enabled = models.BooleanField(default=False)
    # VSA5-EXEC: both are needed in addition to the server switch VSA_GROUP_MOVE_EXECUTION_ENABLED.
    group_move_execution_enabled = models.BooleanField(
        default=False, help_text="Allow approved group moves to be executed in VSA X (super admin, audited)."
    )
    write_credential_ref = models.CharField(
        max_length=80,
        blank=True,
        validators=[RegexValidator(r"^(env:VSA_WRITE_[A-Z0-9_]{1,50})?$", "Use env:VSA_WRITE_<NAME> (server secret).")],
        help_text="Separate VSA X write token (TOKEN_ID:TOKEN_SECRET) as a server secret reference; never stored here.",
    )
    # CFA (ADR-031): custom field assignment. Needs the server switch VSA_CUSTOM_FIELD_WRITES_ENABLED as well.
    custom_field_writes_enabled = models.BooleanField(
        default=False, help_text="Allow confirmed custom field assignments to be written to VSA X (super admin)."
    )
    custom_field_write_route = models.CharField(
        max_length=24,
        blank=True,
        choices=[("customfields", "/api/v3/customfields/{id}/…"), ("automation/customfields", "/api/v3/automation/…")],
        help_text="Documented route form confirmed on a test workstation (vsa_custom_field_validate). Blank = none.",
    )
    custom_field_route_validated_at = models.DateTimeField(null=True, blank=True)
    custom_field_approval_threshold = models.PositiveIntegerField(
        default=0,
        validators=[MaxValueValidator(100000)],
        help_text="Jobs changing more devices than this need a second administrator's approval (0 = never).",
    )
    verify_tls = models.BooleanField(default=True, editable=False)
    max_rps = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        default=Decimal("5.00"),
        validators=[MinValueValidator(Decimal("0.01")), MaxValueValidator(Decimal("20"))],
        help_text="VSA X calls per second for this integration (documented budget ~3,000 per 5 minutes per token).",
    )
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.IDLE)
    installed_updates_budget = models.PositiveIntegerField(
        default=0,
        validators=[MaxValueValidator(3000)],
        help_text="Max per-device GET /api/v3/assets/:id calls per hour for InstalledUpdates, shared by all syncs "
        "(0 = disabled). Documented limit 3,600/hour per token and endpoint; keep at or below 3,000.",
    )
    applied_policies_budget = models.PositiveIntegerField(
        default=0,
        validators=[MaxValueValidator(3000)],
        help_text="Max per-device GET /api/v3/devices/:id/appliedpolicies calls per hour, shared by all syncs "
        "(0 = disabled). Documented limit 3,600/hour per token and endpoint; keep at or below 3,000.",
    )
    notifications_budget = models.PositiveIntegerField(
        default=0,
        validators=[MaxValueValidator(3000)],
        help_text="Max per-device GET /api/v3/devices/:id/notifications calls per hour, shared by all syncs "
        "(0 = disabled). Documented limit 3,600/hour per token and endpoint; keep at or below 3,000.",
    )
    custom_fields_budget = models.PositiveIntegerField(
        default=0,
        validators=[MaxValueValidator(3000)],
        help_text="Max per-device GET /api/v3/devices/:id/customfields calls per hour, shared by all syncs "
        "(0 = disabled). Used only for customers with approved custom field names. Keep at or below 3,000.",
    )
    # VSA1-01: result of the last administrator connection test (no credentials or raw bodies are stored).
    last_test_at = models.DateTimeField(null=True, blank=True)
    last_test_outcome = models.CharField(max_length=32, blank=True)
    last_test_result = models.JSONField(default=dict, blank=True)
    # VER-01: installed VSA X version from GET /environment (test connection and each sync). No licence data.
    vsa_version = models.CharField(max_length=120, blank=True)
    vsa_server_type = models.CharField(max_length=16, blank=True)
    vsa_language = models.CharField(max_length=8, blank=True)
    vsa_version_checked_at = models.DateTimeField(null=True, blank=True)
    vsa_previous_version = models.CharField(max_length=120, blank=True)
    vsa_version_changed_at = models.DateTimeField(null=True, blank=True)
    is_fixture = models.BooleanField(
        default=False, help_text="True for demo/fixture-backed instances. Never mixed with live data."
    )
    # API token entered in the portal by a super admin: Fernet ciphertext only (apps.integrations.secrets). The key is a
    # host secret file, not in the DB. Never serialised, logged or audited. Cleared when the base URL changes.
    credential_ciphertext = models.TextField(blank=True, default="", editable=False)
    credential_set_at = models.DateTimeField(null=True, blank=True, editable=False)
    credential_set_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+", editable=False
    )
    # Separate VSA X WRITE token entered in the portal (super admin): same Fernet encryption, bound to this integration
    # AND the purpose "write", so the read blob can never be used as the write token or vice versa. Takes precedence
    # over ``write_credential_ref``. Cleared when the base URL changes.
    write_credential_ciphertext = models.TextField(blank=True, default="", editable=False)
    write_credential_set_at = models.DateTimeField(null=True, blank=True, editable=False)
    write_credential_set_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+", editable=False
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["provider", "name"]
        constraints = [
            # TLS verification can never be disabled (AGENTS.md: do not disable TLS verification).
            models.CheckConstraint(condition=Q(verify_tls=True), name="integrations_verify_tls_always_true"),
            models.CheckConstraint(condition=Q(base_url__startswith="https://"), name="integrations_https_only"),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.provider})"

    def clean(self) -> None:
        if self.is_fixture:
            # Fixture instances never touch the network. Require an RFC 2606 reserved `.invalid` host so a
            # fixture record can never be pointed at a real endpoint.
            host = urlsplit(self.base_url or "").hostname or ""
            if not (self.base_url or "").startswith("https://") or not host.endswith(".invalid"):
                raise ValidationError({"base_url": "Fixture instances must use an https://<name>.invalid URL."})
            if self.credential_ref:
                raise ValidationError({"credential_ref": "Fixture instances must not reference credentials."})
            return
        try:
            self.base_url = validate_connector_base_url(self.base_url, self.provider)
        except ValidationError as exc:
            raise ValidationError({"base_url": exc.messages}) from exc


class DatasetGeneration(models.Model):
    """One complete, validated snapshot of a dataset for one customer from one integration instance.

    Rows are staged under a new generation; only after every page is fetched and consistency checks pass is
    the generation atomically flipped to ``is_current`` (one current generation per scope, DB-enforced). A
    failed or interrupted sync leaves the previous current generation untouched.
    """

    class State(models.TextChoices):
        STAGED = "staged", "Staged"
        PUBLISHED = "published", "Published (current)"
        SUPERSEDED = "superseded", "Superseded"
        DISCARDED = "discarded", "Discarded"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    integration_instance = models.ForeignKey(IntegrationInstance, on_delete=models.PROTECT, related_name="generations")
    customer = models.ForeignKey("customers.Customer", on_delete=models.PROTECT, related_name="generations")
    mapping = models.ForeignKey("customers.CustomerSourceMapping", on_delete=models.PROTECT, related_name="generations")
    dataset = models.CharField(max_length=32)
    state = models.CharField(max_length=16, choices=State.choices, default=State.STAGED)
    is_current = models.BooleanField(default=False)
    data_basis = models.CharField(max_length=16, help_text="fixture | live")
    row_count = models.PositiveIntegerField(default=0)
    software_row_count = models.PositiveIntegerField(default=0)
    source_total_count = models.PositiveIntegerField(null=True, blank=True)
    hierarchy_status = models.CharField(max_length=16, default="not_collected", help_text="sites/groups/devices crawl")
    device_list_count = models.PositiveIntegerField(null=True, blank=True)
    devices_without_asset = models.PositiveIntegerField(null=True, blank=True)
    validation_hash = models.CharField(max_length=64, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    published_at = models.DateTimeField(null=True, blank=True)
    # RET-01: set when the bulk per-device telemetry of this old snapshot was pruned by retention. The lightweight
    # generation row is kept; pruned snapshots are excluded from history/trends.
    pruned_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["integration_instance", "customer", "dataset"],
                condition=Q(is_current=True),
                name="integrations_one_current_generation_per_scope",
            ),
            models.CheckConstraint(
                condition=~Q(is_current=True) | Q(state="published"), name="integrations_current_is_published"
            ),
        ]
        indexes = [models.Index(fields=["customer", "dataset", "is_current"], name="integrations_gen_cur_idx")]

    def __str__(self) -> str:
        return f"{self.dataset}:{self.id} ({self.state})"


class SyncRun(models.Model):
    class State(models.TextChoices):
        QUEUED = "queued", "Queued"
        RUNNING = "running", "Running"
        PARTIAL = "partial", "Partial (resumable)"
        FAILED = "failed", "Failed"
        COMPLETED = "completed", "Completed"

    ACTIVE_STATES = (State.QUEUED, State.RUNNING, State.PARTIAL)

    class Trigger(models.TextChoices):
        MANUAL = "manual", "Manual"
        SCHEDULE = "schedule", "Schedule"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    integration_instance = models.ForeignKey(IntegrationInstance, on_delete=models.PROTECT, related_name="sync_runs")
    customer = models.ForeignKey("customers.Customer", on_delete=models.PROTECT, related_name="sync_runs")
    mapping = models.ForeignKey("customers.CustomerSourceMapping", on_delete=models.PROTECT, related_name="sync_runs")
    dataset = models.CharField(max_length=32)
    state = models.CharField(max_length=16, choices=State.choices, default=State.QUEUED)
    trigger = models.CharField(max_length=16, choices=Trigger.choices, default=Trigger.MANUAL)
    requested_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    idempotency_key = models.CharField(max_length=128, unique=True)
    generation = models.OneToOneField(
        DatasetGeneration, null=True, blank=True, on_delete=models.PROTECT, related_name="sync_run"
    )
    next_skip = models.PositiveIntegerField(default=0, help_text="Checkpoint: next $skip to fetch.")
    pages_fetched = models.PositiveIntegerField(default=0)
    fetched_count = models.PositiveIntegerField(default=0)
    accepted_count = models.PositiveIntegerField(default=0)
    quarantined_count = models.PositiveIntegerField(default=0)
    source_total_count = models.PositiveIntegerField(null=True, blank=True)
    installed_updates_requested = models.PositiveIntegerField(default=0)
    applied_policies_requested = models.PositiveIntegerField(default=0)
    notifications_requested = models.PositiveIntegerField(default=0)
    custom_fields_requested = models.PositiveIntegerField(default=0)
    initial_total_count = models.PositiveIntegerField(
        null=True, blank=True, help_text="TotalCount reported by the first page; every later page must match."
    )
    api_requests = models.PositiveIntegerField(default=0)
    attempts = models.PositiveIntegerField(default=0)
    error_code = models.CharField(max_length=64, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    ended_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            # One active run per (instance, customer, dataset) scope.
            models.UniqueConstraint(
                fields=["integration_instance", "customer", "dataset"],
                condition=Q(state__in=["queued", "running", "partial"]),
                name="integrations_one_active_run_per_scope",
            ),
            # Per-instance concurrency cap: one run actively calling a vendor instance at a time.
            models.UniqueConstraint(
                fields=["integration_instance"],
                condition=Q(state="running"),
                name="integrations_one_running_run_per_instance",
            ),
        ]
        indexes = [
            models.Index(
                fields=["integration_instance", "customer", "dataset", "-created_at"], name="integrations_run_scope_idx"
            ),
            # DSF-01 hourly allowance: runs of one integration started within the last hour.
            models.Index(fields=["integration_instance", "started_at"], name="integrations_run_started_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.dataset} {self.customer_id} {self.state}"


class SyncQuarantine(models.Model):
    """Source records that could not be safely attributed or validated. Visible to super admins only."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    sync_run = models.ForeignKey(SyncRun, on_delete=models.PROTECT, related_name="quarantined")
    integration_instance = models.ForeignKey(IntegrationInstance, on_delete=models.PROTECT, related_name="+")
    external_id = models.CharField(max_length=128, blank=True)
    external_org_id = models.CharField(max_length=128, blank=True)
    reason = models.CharField(max_length=64)
    snapshot = models.JSONField(default=dict, help_text="Minimal redacted identifiers only.")
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["integration_instance", "reason"], name="integrations_quar_reason_idx")]

    def __str__(self) -> str:
        return f"{self.external_id} ({self.reason})"


class SyncSchedule(models.Model):
    """Periodic read-only collection for one approved mapping (Celery Beat dispatcher, P2-05)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    mapping = models.OneToOneField("customers.CustomerSourceMapping", on_delete=models.PROTECT, related_name="schedule")
    interval_hours = models.PositiveSmallIntegerField(
        default=24, validators=[MinValueValidator(1), MaxValueValidator(168)]
    )
    times = models.JSONField(
        default=list,
        blank=True,
        help_text="DSF-02: daily local times (HH:MM, portal time zone). Empty = every interval_hours instead.",
    )
    enabled = models.BooleanField(default=True)
    next_run_at = models.DateTimeField()
    last_run_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["enabled", "next_run_at"], name="integrations_sync_sched_due")]

    def __str__(self) -> str:
        return f"sync {self.mapping_id} every {self.interval_hours}h"


class ConnectorHost(models.Model):
    """Vendor API hostname approved by a super admin in the portal (connector egress allowlist).

    Combined with the deployment list (``CONNECTOR_ALLOWED_HOSTS_*``). Exact DNS names only: no wildcards and no IP
    literals (those still need ``CONNECTOR_APPROVED_PRIVATE_CIDRS`` on the server). Every request re-checks the list,
    so removing a host stops the connector at its next call. Loopback/link-local/metadata and private resolved
    addresses stay blocked regardless.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    provider = models.CharField(max_length=16, choices=IntegrationInstance.Provider.choices)
    hostname = models.CharField(max_length=253)
    reason = models.CharField(max_length=500, blank=True)
    added_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+", editable=False
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["provider", "hostname"]
        constraints = [
            models.UniqueConstraint(fields=["provider", "hostname"], name="integrations_connector_host_unique"),
            models.CheckConstraint(condition=Q(hostname=Lower("hostname")), name="integrations_host_lower"),
        ]

    def __str__(self) -> str:
        return f"{self.provider}: {self.hostname}"


class RetentionPolicy(models.Model):
    """RET-01: how long old dataset snapshots keep their per-device telemetry. A single row (super admin edits it).

    0 means keep everything (never prune). A background job prunes snapshots older than this, never the current one
    and never one a report pinned.
    """

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    generation_retention_days = models.PositiveIntegerField(default=90)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+", editable=False
    )
    updated_at = models.DateTimeField(auto_now=True)
    last_run_at = models.DateTimeField(null=True, blank=True)
    last_pruned_count = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(id=1), name="integrations_retention_singleton")]

    def __str__(self) -> str:
        return f"retention {self.generation_retention_days}d"

    @classmethod
    def get(cls) -> RetentionPolicy:
        return cls.objects.get_or_create(id=1)[0]
