"""Safe sync engine: stage → validate → atomically publish (ARCHITECTURE.md §4, DATABASE.md §5).

* A run collects ONE approved mapping (one vendor organisation → one customer). Unmapped organisations are
  never requested; any record whose OrganizationId differs from the mapping is quarantined.
* Every page is committed together with its checkpoint (``next_skip``), so an interrupted run resumes from the
  last committed page and replays are idempotent (unique (asset, generation) and (asset, generation, row_hash)).
* The new generation becomes current only if the crawl completed and consistency checks pass; otherwise the
  previous published generation stays current and the run is marked ``partial`` (resumable) or ``failed``.
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from collections import Counter
from collections.abc import Callable
from datetime import timedelta
from typing import Any

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone

from apps.accounts import scope
from apps.accounts.roles import Cap
from apps.audit.services import record_event
from apps.customers.models import Customer, CustomerSourceMapping
from apps.inventory.ingest import collect_hierarchy, collect_scope_custom_fields, record_details
from apps.patching.ingest import (
    carry_forward,
    pending_installed,
    record_installed,
    record_installed_failure,
    record_list_sections,
)

from . import allowance
from .http import ConnectorError, VendorAuthError, VendorBadResponse, VendorRateLimited, VendorUnavailable
from .models import DatasetGeneration, IntegrationInstance, SyncQuarantine, SyncRun
from .secrets import CredentialUnavailable
from .vsa.adapter import AssetPage, VsaXAdapter, validate_org_id
from .vsa.schema import PageInvalid, RecordInvalid, VsaAsset, normalize_asset, normalize_installed_updates

logger = logging.getLogger("portal.sync")

DATASET_VSA_ASSETS = "vsa_assets"
MAX_ATTEMPTS = 5

AdapterFactory = Callable[[IntegrationInstance], VsaXAdapter]


class SyncRefused(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class InstanceBusy(Exception):
    pass


# A device added or removed in the organisation while its pages are read shifts $skip paging; the crawl starts over
# (fresh staged snapshot) up to this many times before the run fails. Published data is never touched meanwhile.
CRAWL_RESTARTS = 2


class ConsistencyError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


# ---------------------------------------------------------------------------------------------- requesting


def _preflight(mapping: CustomerSourceMapping) -> None:
    if mapping.mapping_status != CustomerSourceMapping.Status.APPROVED:
        raise SyncRefused("mapping_not_approved", "Only approved source mappings can be synchronised.")
    instance = mapping.integration_instance
    if instance.provider != IntegrationInstance.Provider.VSA_X:
        raise SyncRefused("provider_not_supported", "Only VSA X collection is implemented.")
    if not instance.enabled:
        raise SyncRefused("integration_disabled", "The integration instance is disabled.")
    customer = mapping.customer
    if customer.status not in (Customer.Status.ACTIVE, Customer.Status.ONBOARDING):
        raise SyncRefused("customer_inactive", "Customer is suspended or archived.")
    if customer.restricted_data:
        raise SyncRefused(
            "restricted_customer", "Restricted-data customers require a separately approved deployment (SECURITY §6)."
        )
    try:
        validate_org_id(mapping.external_org_id)
    except ValueError as exc:
        raise SyncRefused("invalid_external_org_id", str(exc)) from exc


def request_sync(
    mapping: CustomerSourceMapping,
    *,
    requested_by: Any,
    trigger: str = SyncRun.Trigger.MANUAL,
    idempotency_key: str | None = None,
) -> tuple[SyncRun, bool]:
    """Create (or return the existing active) run for the mapping's scope. Returns (run, created)."""
    _preflight(mapping)
    if idempotency_key:
        existing = SyncRun.objects.filter(idempotency_key=idempotency_key).first()
        if existing is not None:
            if existing.mapping_id != mapping.id:
                raise SyncRefused("idempotency_conflict", "Idempotency key already used for another scope.")
            return existing, False
    active = SyncRun.objects.filter(
        integration_instance=mapping.integration_instance,
        customer=mapping.customer,
        dataset=DATASET_VSA_ASSETS,
        state__in=SyncRun.ACTIVE_STATES,
    ).first()
    if active is not None:
        _requeue_if_lost(active, requested_by)
        return active, False
    try:
        with transaction.atomic():
            run = SyncRun.objects.create(
                integration_instance=mapping.integration_instance,
                customer=mapping.customer,
                mapping=mapping,
                dataset=DATASET_VSA_ASSETS,
                trigger=trigger,
                requested_by=requested_by if getattr(requested_by, "is_authenticated", False) else None,
                idempotency_key=idempotency_key or f"{mapping.id}:{uuid.uuid4().hex}",
            )
    except IntegrityError:
        run = SyncRun.objects.get(
            integration_instance=mapping.integration_instance,
            customer=mapping.customer,
            dataset=DATASET_VSA_ASSETS,
            state__in=SyncRun.ACTIVE_STATES,
        )
        return run, False
    record_event(
        action="sync.requested",
        outcome="success",
        actor=requested_by,
        customer=mapping.customer,
        target_type="sync_run",
        target_id=str(run.id),
        metadata={"integration": str(mapping.integration_instance_id), "trigger": trigger},
    )
    from .tasks import run_sync

    # robust: a broker outage must not turn the request into a 500; the run stays queued and is re-sent later.
    transaction.on_commit(lambda: run_sync.delay(str(run.id)), robust=True)
    return run, True


def _requeue_if_lost(run: SyncRun, requested_by: Any) -> None:
    """A run still *queued* long after it was requested never reached a worker (e.g. the broker was unreachable when
    it was published). Send it again; ``_begin`` locks the row and ignores duplicates, so this cannot run it twice."""
    from django.conf import settings

    if run.state != SyncRun.State.QUEUED or run.started_at is not None:
        return
    if timezone.now() - run.created_at < timedelta(minutes=settings.SYNC_REQUEUE_AFTER_MINUTES):
        return
    from .tasks import run_sync

    record_event(
        action="sync.requeued",
        outcome="success",
        actor=requested_by if getattr(requested_by, "is_authenticated", False) else None,
        actor_label="" if getattr(requested_by, "is_authenticated", False) else "system:scheduler",
        customer=run.customer,
        target_type="sync_run",
        target_id=str(run.id),
        metadata={"queued_since": run.created_at.isoformat()},
    )
    transaction.on_commit(lambda: run_sync.delay(str(run.id)), robust=True)


# ---------------------------------------------------------------------------------------------- executing


def default_adapter_factory(instance: IntegrationInstance) -> VsaXAdapter:
    return VsaXAdapter(instance)


def execute(run_id: str, *, adapter_factory: AdapterFactory = default_adapter_factory) -> SyncRun:
    run = _begin(run_id)
    if run.state != SyncRun.State.RUNNING:
        return run
    generation = run.generation
    if generation is None:  # explicit check (asserts are stripped under python -O)
        raise ConsistencyError("missing_generation")
    try:
        adapter = adapter_factory(run.integration_instance)
        for restart in range(CRAWL_RESTARTS + 1):
            try:
                for page in adapter.iter_asset_pages(run.mapping.external_org_id, start_skip=run.next_skip):
                    _ingest_page(run, generation, page)
                break
            except ConsistencyError as exc:
                if exc.code != "source_changed_during_crawl" or restart == CRAWL_RESTARTS:
                    raise
                run, generation = _restart_crawl(run, generation)
        for collect in (_collect_installed_updates, _collect_applied_policies, _collect_device_details):
            try:
                collect(run, generation, adapter)
            except DetailsAbandoned as exc:
                _details_incomplete(run, exc.kind)
        collect_hierarchy(run, generation, adapter)
        try:
            SyncRun.objects.filter(pk=run.pk).update(
                api_requests=F("api_requests") + collect_scope_custom_fields(run, generation, adapter)
            )
        except Exception:  # best effort: scope custom fields never block publishing
            logger.exception("scope_custom_fields_failed", extra={"sync_run_id": str(run.id)})
        _finalize(run, generation)
        _collect_tenant_context(run, adapter)
    except VendorAuthError:
        return _fail(run, "auth_failed", instance_status=IntegrationInstance.Status.FAILED)
    except (VendorRateLimited, VendorUnavailable) as exc:
        return _pause(run, exc.code)
    except ConsistencyError as exc:
        return _fail(run, exc.code)
    except (ConnectorError, PageInvalid, CredentialUnavailable) as exc:
        code = getattr(exc, "code", None) or (
            "credential_unavailable" if isinstance(exc, CredentialUnavailable) else "malformed_page"
        )
        endpoint = getattr(exc, "endpoint", "")
        logger.warning("sync_failed", extra={"sync_run_id": str(run.id), "error_code": code, "endpoint": endpoint})
        return _fail(
            run,
            code,
            instance_status=IntegrationInstance.Status.FAILED,
            details={"endpoint": endpoint} if endpoint else None,
        )
    except Exception:
        logger.exception("sync_internal_error", extra={"sync_run_id": str(run.id)})
        return _fail(run, "internal_error")
    return run


def _collect_tenant_context(run: SyncRun, adapter: VsaXAdapter) -> None:
    """Tenant-wide read-only context (automation results), throttled per integration; never affects the sync."""
    from apps.automation.collector import collect, collect_script_values

    from .environment import record_environment

    if record_environment(run.integration_instance, adapter):  # VER-01: installed version (best effort)
        SyncRun.objects.filter(pk=run.pk).update(api_requests=F("api_requests") + 1)
    try:
        collect(run.integration_instance, adapter)
    except Exception:
        logger.exception("tenant_context_collection_failed", extra={"sync_run_id": str(run.id)})
    try:
        calls = collect_script_values(run, adapter, int(getattr(settings, "SCRIPT_RESULTS_BUDGET", 200)))
        if calls:
            SyncRun.objects.filter(pk=run.pk).update(api_requests=F("api_requests") + calls)
    except Exception:
        logger.exception("script_value_collection_failed", extra={"sync_run_id": str(run.id)})
    try:
        from apps.inventory.scope_sync import sync_vsa_scopes

        calls = sync_vsa_scopes(run, adapter, int(getattr(settings, "SCOPE_MEMBERS_BUDGET", 25)))
        if calls:
            SyncRun.objects.filter(pk=run.pk).update(api_requests=F("api_requests") + calls)
    except Exception:
        logger.exception("vsa_scope_sync_failed", extra={"sync_run_id": str(run.id)})


def _begin(run_id: str) -> SyncRun:
    with transaction.atomic():
        run = (
            SyncRun.objects.select_for_update(of=("self",))
            .select_related("integration_instance", "customer", "mapping", "requested_by", "generation")
            .get(pk=run_id)
        )
        if run.state not in (SyncRun.State.QUEUED, SyncRun.State.PARTIAL):
            return run  # completed/failed/running elsewhere: idempotent no-op
        # Re-validate everything in the worker: mapping may have been revoked, requester may have lost access.
        run.mapping.refresh_from_db()
        run.customer.refresh_from_db()
        run.integration_instance.refresh_from_db()
        refusal = None
        if (
            run.mapping.customer_id != run.customer_id
            or run.mapping.integration_instance_id != run.integration_instance_id
        ):
            refusal = "mapping_scope_changed"
        else:
            try:
                _preflight(run.mapping)
            except SyncRefused as exc:
                refusal = exc.code
        if refusal is None and run.trigger == SyncRun.Trigger.MANUAL:
            requester = run.requested_by
            if requester is None:
                refusal = "requester_missing"
            else:
                scope.invalidate_cache(requester)
                if not scope.has_customer_capability(requester, run.customer_id, Cap.CUSTOMER_SYNC):
                    refusal = "authorization_revoked"
        if refusal is not None:
            return _fail(run, refusal, outcome="denied")
        if run.attempts >= MAX_ATTEMPTS:
            return _fail(run, "retry_budget_exhausted")

    try:
        with transaction.atomic():
            run = SyncRun.objects.select_for_update().get(pk=run_id)
            run.state = SyncRun.State.RUNNING
            run.attempts += 1
            run.started_at = run.started_at or timezone.now()
            if run.generation_id is None:
                run.generation = DatasetGeneration.objects.create(
                    integration_instance_id=run.integration_instance_id,
                    customer_id=run.customer_id,
                    mapping_id=run.mapping_id,
                    dataset=run.dataset,
                    data_basis="fixture" if run.integration_instance.is_fixture else "live",
                )
            run.save()
    except IntegrityError as exc:  # another run for this instance is already calling the vendor
        raise InstanceBusy(str(run_id)) from exc
    IntegrationInstance.objects.filter(pk=run.integration_instance_id).update(status=IntegrationInstance.Status.RUNNING)
    return SyncRun.objects.select_related("integration_instance", "customer", "mapping", "generation").get(pk=run_id)


def _quarantine(run: SyncRun, reason: str, raw: dict[str, Any] | None, asset: VsaAsset | None = None) -> None:
    ext_id = asset.identifier if asset else str((raw or {}).get("Identifier", ""))[:128]
    org_id = asset.organization_id if asset else str((raw or {}).get("OrganizationId", ""))[:128]
    name = asset.name if asset else str((raw or {}).get("Name", ""))[:255]
    SyncQuarantine.objects.create(
        sync_run=run,
        integration_instance_id=run.integration_instance_id,
        external_id=ext_id,
        external_org_id=org_id,
        reason=reason,
        snapshot={"Identifier": ext_id, "Name": name, "OrganizationId": org_id},
    )


def _ingest_page(run: SyncRun, generation: DatasetGeneration, page: AssetPage) -> None:
    from apps.inventory.models import Asset, AssetObservation
    from apps.software.models import SoftwareInstallation

    now = timezone.now()
    if page.total_count is None:
        raise ConsistencyError("missing_total_count")
    if run.initial_total_count is not None and page.total_count != run.initial_total_count:
        # Records were added/removed while paging with $skip: positions shifted, so pages may overlap or miss rows.
        raise ConsistencyError("source_changed_during_crawl")
    with transaction.atomic():
        fetched = quarantined = 0
        for raw in page.records:
            fetched += 1
            try:
                asset_data = normalize_asset(raw)
            except RecordInvalid as exc:
                _quarantine(run, exc.reason, raw)
                quarantined += 1
                continue
            if asset_data.organization_id != run.mapping.external_org_id:
                _quarantine(run, "organization_mismatch", raw, asset_data)
                quarantined += 1
                continue
            asset, _ = Asset.objects.get_or_create(
                integration_instance_id=run.integration_instance_id,
                external_id=asset_data.identifier,
                defaults={"customer_id": run.customer_id},
            )
            if asset.customer_id != run.customer_id:
                _quarantine(run, "customer_conflict", raw, asset_data)
                quarantined += 1
                continue
            software = asset_data.installed_software
            observation, created = AssetObservation.objects.get_or_create(
                asset=asset,
                generation=generation,
                defaults={
                    "customer_id": run.customer_id,
                    "hostname": asset_data.name,
                    "description": asset_data.description,
                    "device_type": asset_data.device_type,
                    "group_name": asset_data.group_name,
                    "site_external_id": asset_data.site_id,
                    "organization_external_id": asset_data.organization_id,
                    "computer_id": asset_data.computer_id,
                    "client_version": asset_data.client_version,
                    "last_seen_online": asset_data.last_seen_online,
                    "os_name": asset_data.os_name,
                    "os_version": asset_data.os_version,
                    "manufacturer": asset_data.manufacturer,
                    "model": asset_data.model,
                    "serial_number": asset_data.serial_number,
                    "domain": asset_data.domain,
                    "tags": list(asset_data.tags),
                    "memory_total_raw": asset_data.memory_total_raw,
                    "cpu_name": asset_data.cpu_name,
                    "cpu_cores_raw": asset_data.cpu_cores_raw,
                    "logical_processors_raw": asset_data.logical_processors_raw,
                    "firewall_enabled": asset_data.firewall_enabled,
                    "uac_enabled": asset_data.uac_enabled,
                    "antivirus_enabled_raw": asset_data.antivirus_enabled_raw,
                    "antivirus_up_to_date_raw": asset_data.antivirus_up_to_date_raw,
                    "software_status": (
                        AssetObservation.SoftwareStatus.NOT_COLLECTED
                        if software is None
                        else AssetObservation.SoftwareStatus.COLLECTED
                    ),
                    "software_count": None if software is None else len(software),
                    "collected_at": now,
                },
            )
            if not created:
                continue  # replayed page or duplicate across pages: idempotent
            record_list_sections(observation, asset_data)
            record_details(observation, asset_data)
            if software:
                seen: Counter[tuple[str, str, str]] = Counter()
                rows = []
                for item in software:
                    key = (item.name, item.publisher, item.version)
                    seen[key] += 1
                    digest = hashlib.sha256("\x1f".join((*key, str(seen[key]))).encode()).hexdigest()
                    rows.append(
                        SoftwareInstallation(
                            customer_id=run.customer_id,
                            asset=asset,
                            observation=observation,
                            generation=generation,
                            raw_name=item.name,
                            raw_publisher=item.publisher,
                            raw_version=item.version,
                            row_hash=digest,
                        )
                    )
                SoftwareInstallation.objects.bulk_create(rows, ignore_conflicts=True)
        SyncRun.objects.filter(pk=run.pk).update(
            next_skip=page.skip + len(page.records),
            pages_fetched=run.pages_fetched + 1,
            fetched_count=run.fetched_count + fetched,
            accepted_count=run.accepted_count + (fetched - quarantined),
            quarantined_count=run.quarantined_count + quarantined,
            source_total_count=page.total_count,
            initial_total_count=page.total_count if run.initial_total_count is None else run.initial_total_count,
            api_requests=run.api_requests + 1,
        )
    run.refresh_from_db()


def _restart_crawl(run: SyncRun, generation: DatasetGeneration) -> tuple[SyncRun, DatasetGeneration]:
    """Discard what this run staged and read the organisation's devices again from the first page."""
    with transaction.atomic():
        DatasetGeneration.objects.filter(pk=generation.pk, state=DatasetGeneration.State.STAGED).update(
            state=DatasetGeneration.State.DISCARDED
        )
        fresh = DatasetGeneration.objects.create(
            integration_instance_id=run.integration_instance_id,
            customer_id=run.customer_id,
            mapping_id=run.mapping_id,
            dataset=run.dataset,
            data_basis=generation.data_basis,
        )
        SyncQuarantine.objects.filter(sync_run=run).delete()  # recorded again by the new pass
        SyncRun.objects.filter(pk=run.pk).update(
            generation=fresh,
            next_skip=0,
            pages_fetched=0,
            fetched_count=0,
            accepted_count=0,
            quarantined_count=0,
            initial_total_count=None,
            source_total_count=None,
        )
    logger.info("sync_crawl_restarted", extra={"sync_run_id": str(run.id)})
    record_event(
        action="sync.crawl_restarted",
        outcome="success",
        actor_label="system:sync",
        customer=run.customer,
        target_type="sync_run",
        target_id=str(run.id),
        metadata={"reason": "source_changed_during_crawl", "mapping": str(run.mapping_id)},
    )
    run = SyncRun.objects.select_related("integration_instance", "customer", "mapping", "generation").get(pk=run.pk)
    return run, fresh


class DetailsAbandoned(Exception):
    """VSA X keeps failing one kind of per-device detail call; stop that kind and carry on with the rest."""

    def __init__(self, kind: str) -> None:
        super().__init__(kind)
        self.kind = kind


class _DetailGuard:
    """One slow or failing device must not stop the sync: a timeout/5xx marks only that item failed. Several in a
    row mean VSA X itself is struggling, so detail collection stops (the inventory is still published and the
    remaining details are collected on the next sync). Rate limiting still pauses the whole run."""

    LIMIT = 3

    def __init__(self, kind: str) -> None:
        self.kind = kind
        self.consecutive = 0

    def ok(self) -> None:
        self.consecutive = 0

    def unavailable(self) -> None:
        self.consecutive += 1
        if self.consecutive >= self.LIMIT:
            raise DetailsAbandoned(self.kind)


def _collect_installed_updates(run: SyncRun, generation: DatasetGeneration, adapter: VsaXAdapter) -> None:
    """Budgeted per-device ``GET /api/v3/assets/:id?include=InstalledUpdates`` (only documented source).

    Auth/rate-limit/unavailable errors propagate (fail or pause the run); a per-device 4xx or malformed body
    marks only that device ``failed``. Devices outside the budget keep ``not_requested`` and are carried forward.
    """
    from .http import VendorClientError

    remaining = allowance.remaining(run, "installed_updates")
    guard = _DetailGuard("installed_updates")
    try:
        for po in allowance.guarded(run, "installed_updates", pending_installed(generation, remaining)):
            SyncRun.objects.filter(pk=run.pk).update(
                installed_updates_requested=F("installed_updates_requested") + 1, api_requests=F("api_requests") + 1
            )
            try:
                body = adapter.get_installed_updates(po.asset.external_id)
                record_installed(po, normalize_installed_updates(body, po.asset.external_id))
                guard.ok()
            except (VendorClientError, RecordInvalid, ValueError):
                record_installed_failure(po)
            except (VendorUnavailable, VendorBadResponse):
                record_installed_failure(po)
                guard.unavailable()
    finally:
        # POL-05: also when VSA X stops answering (collection abandoned), devices keep their last known updates.
        carry_forward(generation)
    run.refresh_from_db()


def _collect_applied_policies(run: SyncRun, generation: DatasetGeneration, adapter: VsaXAdapter) -> None:
    """VSA3-04: budgeted ``GET /devices/:id/appliedpolicies`` + one ``GET /patchmanagement/policies/:id`` per
    referenced policy. Per-device/per-policy 4xx or malformed bodies mark only that item ``failed``.
    """
    from apps.patching import policies

    from .http import VendorClientError
    from .vsa.schema import normalize_applied_policies, normalize_patch_policy

    policies.ensure_observations(generation)
    remaining = allowance.remaining(run, "applied_policies")
    guard = _DetailGuard("applied_policies")
    abandoned: DetailsAbandoned | None = None
    try:
        for po in allowance.guarded(run, "applied_policies", policies.pending(generation, remaining)):
            SyncRun.objects.filter(pk=run.pk).update(
                applied_policies_requested=F("applied_policies_requested") + 1, api_requests=F("api_requests") + 1
            )
            try:
                policies.record(po, normalize_applied_policies(adapter.get_applied_policies(po.asset.external_id)))
                guard.ok()
            except (VendorClientError, RecordInvalid, PageInvalid, ValueError):
                policies.record_failure(po)
            except (VendorUnavailable, VendorBadResponse):
                policies.record_failure(po)
                guard.unavailable()
    except DetailsAbandoned as exc:
        abandoned = exc
    finally:
        # POL-05: also when VSA X stops answering (collection abandoned), devices keep their last known policy
        # instead of every device showing "Not collected" on Device scopes, the patch report and Policy status.
        policies.carry_forward(generation)
    if abandoned is None:
        try:
            for policy_id in policies.referenced_policy_ids(generation):
                SyncRun.objects.filter(pk=run.pk).update(api_requests=F("api_requests") + 1)
                try:
                    policies.record_definition(
                        generation, normalize_patch_policy(adapter.get_patch_policy(policy_id), policy_id)
                    )
                    guard.ok()
                except (VendorClientError, RecordInvalid, ValueError):
                    policies.record_definition_failure(generation, policy_id)
                except (VendorUnavailable, VendorBadResponse):
                    policies.record_definition_failure(generation, policy_id)
                    guard.unavailable()
        except DetailsAbandoned as exc:
            abandoned = exc
    policies.carry_forward_definitions(generation)
    run.refresh_from_db()
    if abandoned is not None:
        raise abandoned


def _collect_device_details(run: SyncRun, generation: DatasetGeneration, adapter: VsaXAdapter) -> None:
    """VSA4-03: budgeted per-device notifications and (only for customers with approved names) custom fields.

    Per-device 4xx/malformed responses mark only that device ``failed``; auth/rate/outage errors propagate.
    """
    from django.conf import settings as dj_settings

    from apps.inventory import details

    from .http import VendorClientError
    from .vsa.schema import normalize_custom_fields, normalize_notifications

    details.ensure_fetches(generation, "notifications")
    remaining = allowance.remaining(run, "notifications")
    guard = _DetailGuard("notifications")
    try:
        for fetch in allowance.guarded(run, "notifications", details.pending(generation, "notifications", remaining)):
            SyncRun.objects.filter(pk=run.pk).update(
                notifications_requested=F("notifications_requested") + 1, api_requests=F("api_requests") + 1
            )
            try:
                rows = adapter.get_notifications(fetch.asset.external_id, dj_settings.NOTIFICATIONS_PER_DEVICE)
                details.record_notifications(fetch, normalize_notifications(rows))
                guard.ok()
            except (VendorClientError, RecordInvalid, PageInvalid, ValueError):
                details.record_failure(fetch)
            except (VendorUnavailable, VendorBadResponse):
                details.record_failure(fetch)
                guard.unavailable()
    except DetailsAbandoned as exc:  # notifications failing must not skip custom fields
        _details_incomplete(run, exc.kind)
    details.carry_forward(generation, "notifications")

    details.ensure_fetches(generation, "custom_fields")
    approved = details.approved_field_keys(run.customer_id)
    if approved:  # data minimisation: nothing is requested unless the customer approved specific field names
        remaining = allowance.remaining(run, "custom_fields")
        guard = _DetailGuard("custom_fields")
        try:
            for fetch in allowance.guarded(
                run, "custom_fields", details.pending(generation, "custom_fields", remaining)
            ):
                SyncRun.objects.filter(pk=run.pk).update(
                    custom_fields_requested=F("custom_fields_requested") + 1, api_requests=F("api_requests") + 1
                )
                try:
                    rows = adapter.get_custom_fields(fetch.asset.external_id)
                    details.record_custom_fields(fetch, normalize_custom_fields(rows), approved)
                    guard.ok()
                except (VendorClientError, RecordInvalid, PageInvalid, ValueError):
                    details.record_failure(fetch)
                except (VendorUnavailable, VendorBadResponse):
                    details.record_failure(fetch)
                    guard.unavailable()
        finally:
            details.carry_forward(generation, "custom_fields", approved)
            run.refresh_from_db()
        return
    details.carry_forward(generation, "custom_fields", approved)
    run.refresh_from_db()


def _finalize(run: SyncRun, generation: DatasetGeneration) -> None:
    from apps.inventory.models import Asset, AssetObservation
    from apps.software.models import SoftwareInstallation

    observed_ids = list(
        AssetObservation.objects.filter(generation=generation).values_list("asset__external_id", flat=True)
    )
    quarantined_ids = set(
        SyncQuarantine.objects.filter(sync_run=run).exclude(external_id="").values_list("external_id", flat=True)
    )
    unidentified = SyncQuarantine.objects.filter(sync_run=run, external_id="").count()
    total = run.source_total_count
    if total is None:
        raise ConsistencyError("missing_total_count")
    unique_seen = len(set(observed_ids) | quarantined_ids) + unidentified
    if unique_seen != total:
        # Source changed during the crawl ($skip paging shifted) or pages were missed: never publish partially.
        raise ConsistencyError("count_mismatch")

    previous = DatasetGeneration.objects.filter(
        integration_instance_id=run.integration_instance_id,
        customer_id=run.customer_id,
        dataset=run.dataset,
        is_current=True,
    ).first()
    ratio = float(getattr(settings, "SYNC_MAX_DROP_RATIO", 0.5))
    if previous and previous.row_count >= 20 and len(observed_ids) < previous.row_count * (1 - ratio):
        raise ConsistencyError("row_count_drop_guard")

    with transaction.atomic():
        DatasetGeneration.objects.select_for_update().filter(
            integration_instance_id=run.integration_instance_id, customer_id=run.customer_id, dataset=run.dataset
        ).exclude(pk=generation.pk).filter(is_current=True).update(
            is_current=False, state=DatasetGeneration.State.SUPERSEDED
        )
        generation.state = DatasetGeneration.State.PUBLISHED
        generation.is_current = True
        generation.published_at = timezone.now()
        generation.row_count = len(observed_ids)
        generation.software_row_count = SoftwareInstallation.objects.filter(generation=generation).count()
        generation.source_total_count = total
        generation.validation_hash = hashlib.sha256("\n".join(sorted(observed_ids)).encode()).hexdigest()
        generation.save()
        scope_assets = Asset.objects.filter(
            integration_instance_id=run.integration_instance_id, customer_id=run.customer_id
        )
        scope_assets.filter(observations__generation=generation).update(active=True, last_generation=generation)
        # Tombstoning only after a complete, consistent inventory.
        scope_assets.exclude(observations__generation=generation).update(active=False)
        SyncRun.objects.filter(pk=run.pk).update(state=SyncRun.State.COMPLETED, ended_at=timezone.now(), error_code="")
        IntegrationInstance.objects.filter(pk=run.integration_instance_id).update(
            status=IntegrationInstance.Status.COMPLETED
        )
    run.refresh_from_db()
    record_event(
        action="sync.completed",
        outcome="success",
        actor_label="system:sync",
        customer=run.customer,
        target_type="sync_run",
        target_id=str(run.id),
        metadata={
            "mapping": str(run.mapping_id),
            "generation": str(generation.id),
            "assets": generation.row_count,
            "quarantined": run.quarantined_count,
            "api_requests": run.api_requests,
        },
    )
    from apps.software.services import evaluate_generation

    try:
        evaluate_generation(generation)
    except Exception:  # published data stays valid; classification can be re-run
        logger.exception("compliance_evaluation_failed", extra={"generation_id": str(generation.id)})
    from apps.alerts.engine import evaluate_customer

    try:
        evaluate_customer(run.customer_id)
    except Exception:  # alerts are best-effort; the published inventory is unaffected
        logger.exception("alert_evaluation_failed", extra={"generation_id": str(generation.id)})
    from apps.alerts.notify import new_issues

    try:
        new_issues(run.customer)  # NTF-01: dashboard alerts that appeared with this sync
    except Exception:  # status updates are best-effort too
        logger.exception("issue_notification_failed", extra={"generation_id": str(generation.id)})


def _details_incomplete(run: SyncRun, kind: str) -> None:
    """Carry forward what is not collected and record why; the run continues and publishes the inventory."""
    from apps.inventory import details
    from apps.patching import policies

    generation = run.generation
    if generation is not None:
        carry_forward(generation)
        policies.ensure_observations(generation)
        policies.carry_forward(generation)
        for fetch_kind in ("notifications", "custom_fields"):
            details.ensure_fetches(generation, fetch_kind)
        details.carry_forward(generation, "notifications")
        details.carry_forward(generation, "custom_fields", details.approved_field_keys(run.customer_id))
    logger.warning("sync_details_incomplete", extra={"sync_run_id": str(run.id), "kind": kind})
    record_event(
        action="sync.details_incomplete",
        outcome="failure",
        actor_label="system:sync",
        customer=run.customer,
        target_type="sync_run",
        target_id=str(run.id),
        metadata={"reason": "vendor_unavailable", "kind": kind, "detail": "this detail type stopped for this sync"},
    )
    run.refresh_from_db()


def _pause(run: SyncRun, code: str) -> SyncRun:
    SyncRun.objects.filter(pk=run.pk).update(state=SyncRun.State.PARTIAL, error_code=code)
    IntegrationInstance.objects.filter(pk=run.integration_instance_id).update(status=IntegrationInstance.Status.PARTIAL)
    run.refresh_from_db()
    record_event(
        action="sync.paused",
        outcome="failure",
        actor_label="system:sync",
        customer=run.customer,
        target_type="sync_run",
        target_id=str(run.id),
        metadata={"error_code": code, "next_skip": run.next_skip},
    )
    return run


def _fail(
    run: SyncRun,
    code: str,
    *,
    outcome: str = "failure",
    instance_status: str | None = None,
    details: dict[str, str] | None = None,
) -> SyncRun:
    SyncRun.objects.filter(pk=run.pk).update(state=SyncRun.State.FAILED, error_code=code, ended_at=timezone.now())
    if run.generation_id:
        DatasetGeneration.objects.filter(pk=run.generation_id, state=DatasetGeneration.State.STAGED).update(
            state=DatasetGeneration.State.DISCARDED
        )
    if instance_status:
        IntegrationInstance.objects.filter(pk=run.integration_instance_id).update(status=instance_status)
    run.refresh_from_db()
    record_event(
        action="sync.failed",
        outcome=outcome,
        actor_label="system:sync",
        customer=run.customer,
        target_type="sync_run",
        target_id=str(run.id),
        metadata={"error_code": code, "mapping": str(run.mapping_id), **(details or {})},
    )
    return run
