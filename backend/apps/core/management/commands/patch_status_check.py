"""Explain a customer's patch status and device-scope import (read-only, for support).

    python manage.py patch_status_check --customer CODE [--scope NAME] [--probe-scopes]

Prints counts only: why devices are Failed / Pending / Up to date / Not reported, the most common pending OS updates
(titles, category, severity), outdated third-party programs, patch-failure message patterns (stored text is already
redacted), and the state of the VSA X scope import. ``--probe-scopes`` makes read-only GET calls to VSA X
(``/api/v3/scopes`` and ``/api/v3/devices?scopeId=`` for at most 5 scopes) and prints counts or error types - never
tokens, headers or response bodies.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Explain patch status counts and the VSA X scope import for one customer (read-only)."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("--customer", required=True, help="Customer code, e.g. DMRID.")
        parser.add_argument("--scope", help="Only the devices of this device scope (name).")
        parser.add_argument("--probe-scopes", action="store_true", help="Read-only VSA X calls to test the import.")

    def handle(self, *args: Any, **options: Any) -> None:
        from apps.customers.models import Customer, CustomerSourceMapping
        from apps.integrations.models import SyncRun
        from apps.inventory.models import DeviceScope
        from apps.patching import failures, patch_report
        from apps.reporting.registry import _pin_software

        customer = Customer.objects.filter(code__iexact=options["customer"]).first()
        if customer is None:
            raise CommandError(f"No customer with code {options['customer']!r}.")
        out = self.stdout.write
        filters: dict[str, Any] = {}
        if options["scope"]:
            scope = DeviceScope.objects.filter(customer=customer, name=options["scope"]).order_by("-source").first()
            if scope is None:
                raise CommandError(f"No device scope {options['scope']!r} for {customer.code}.")
            filters["device_scope"] = scope.id
            out(f"Scope: {scope.name} ({scope.source})")
        pins = _pin_software(customer, None)
        rows = patch_report.rows(customer, filters, pins)
        col = {name: i for i, name in enumerate(patch_report.COLUMNS)}

        out(f"\n== Patch status of {customer.code}: {len(rows)} devices ==")
        status = Counter(r[col["patch_status"]] for r in rows)
        for s in patch_report.STATUSES:
            out(f"  {s:<13} {status[s]}")
        why: Counter[str] = Counter()
        for r in rows:
            if r[col["patch_status"]] == "Failed":
                kinds = [k for k in ("os_patch_failures", "third_party_failures") if r[col[k]]]
                why[
                    "Failed: " + " + ".join(k.replace("_patch_failures", "").replace("_failures", "") for k in kinds)
                ] += 1
            elif r[col["patch_status"]] == "Pending":
                level = "incl. critical" if r[col["pending_critical"]] else "no critical"
                why[f"Pending: approved OS updates waiting ({level})"] += 1
            elif r[col["patch_status"]] == "Up to date":
                extra = [
                    label
                    for key, label in (
                        ("os_updates_optional", "optional OS updates"),
                        ("third_party_outdated", "outdated third-party"),
                    )
                    if r[col[key]]
                ]
                why["Up to date" + (f" (but {' and '.join(extra)}, not counted)" if extra else "")] += 1
        out("\nWhy:")
        for reason, n in why.most_common():
            out(f"  {n:>5}  {reason}")

        self._pending_updates(customer, rows, col, out)
        self._outdated_software(customer, rows, col, pins, out)
        out("\n== Patch-failure message patterns (current snapshot) ==")
        patterns: Counter[tuple[str, str]] = Counter()
        hosts = {r[col["device_id"]] for r in rows}
        for msg, ext in failures.failures(customer.id).values_list("message", "asset__external_id"):
            if ext in hosts:
                patterns[(failures.classify(msg) or "third_party", failures.message_pattern(msg)[:140])] += 1
        for (kind, pattern), n in patterns.most_common(12):
            out(f"  {n:>5}  [{kind}] {pattern}")
        if not patterns:
            out("  none")

        mappings = list(CustomerSourceMapping.objects.filter(customer=customer, mapping_status="approved"))
        self._policies(customer, mappings, out)

        out("\n== VSA X scope import ==")
        for m in mappings:
            run = SyncRun.objects.filter(mapping=m).order_by("-created_at").first()
            when = run.ended_at or run.created_at if run else None
            out(
                f"  mapping org {m.external_org_id} on {m.integration_instance.name}: last sync "
                + (f"{run.state} {when:%Y-%m-%d %H:%M} UTC {run.error_code}" if run else "never")
            )
        vsa = DeviceScope.objects.filter(customer=customer, source="vsa")
        out(f"  imported VSA X scopes: {vsa.count()}")
        for s in vsa[:20]:
            out(f"    {s.name}: {s.members.count()} devices (updated {s.synced_at:%Y-%m-%d %H:%M} UTC)")
        from apps.automation.models import AutomationScope

        for m in mappings:
            known = AutomationScope.objects.filter(integration_instance=m.integration_instance).count()
            out(f"  scopes seen tenant-wide on {m.integration_instance.name}: {known}")
        if options["probe_scopes"]:
            self._probe(mappings, out)
        out("\nNo values, tokens or headers were printed.")

    def _policies(self, customer: Any, mappings: list, out: Any) -> None:
        """Why a policy can show fewer devices than VSA X: devices whose policy was never read (budget used up or
        off), read failures, and responses without a Patch Management entry."""
        from django.conf import settings

        from apps.integrations import allowance
        from apps.integrations.models import SyncRun
        from apps.inventory.queries import current_generations
        from apps.patching import policy_status
        from apps.patching.models import AppliedPolicyObservation, PatchPolicyState

        out("\n== Patch policy assignment (current snapshot) ==")
        st = policy_status.status(customer.id)
        out(f"  devices: {st['devices']}")
        for p in st["policies"]:
            out(f"  {p['devices']:>5}  {p['name']}" + (f" (ID {p['policy_id']})" if p["policy_id"] else ""))
        rows = AppliedPolicyObservation.objects.filter(
            customer=customer, generation__in=current_generations(customer.id)
        )
        read = Counter(rows.values_list("status", flat=True))
        out("  read status: " + ", ".join(f"{k}: {n}" for k, n in sorted(read.items())))
        unknown = rows.filter(patch_state=PatchPolicyState.UNKNOWN).count()
        out(f"  Not collected (policy never read for the device): {unknown}")
        out(
            f"  policy refreshed every {settings.DETAIL_REFRESH_HOURS_APPLIED_POLICIES} h once the device was online "
            f"(at most {settings.DETAIL_REFRESH_MAX_HOURS} h)"
        )
        for m in mappings:
            inst = m.integration_instance
            run = SyncRun.objects.filter(mapping=m).order_by("-created_at").first()
            budget = inst.applied_policies_budget
            used = budget - allowance.remaining(run, "applied_policies") if run is not None and budget else 0
            out(
                f"  Applied policies per hour on {inst.name}: {budget} (used in the last hour: {used}); "
                f"last sync read {run.applied_policies_requested if run else 0} device policies"
            )

    def _pending_updates(self, customer: Any, rows: list, col: dict, out: Any) -> None:
        from apps.inventory.queries import current_observations
        from apps.patching.models import DeviceOsUpdate

        ids = {r[col["device_id"]] for r in rows}
        obs = current_observations(customer.id).filter(asset__external_id__in=ids).values("id")
        pending = DeviceOsUpdate.objects.filter(patch_observation__observation_id__in=obs, state="available")
        out("\n== Most common pending OS updates (devices) ==")
        by_cat = Counter((c or "(none)", s or "(none)") for c, s in pending.values_list("category", "severity"))
        out("  by category / severity: " + ", ".join(f"{c}/{s}: {n}" for (c, s), n in by_cat.most_common(10)))
        top = Counter(pending.values_list("os_update__title", "os_update__category", "severity"))
        for (title, cat, sev), n in top.most_common(15):
            out(f"  {n:>5}  {title[:90]} [{cat or '-'} / {sev or '-'}]")
        if not top:
            out("  none")

    def _outdated_software(self, customer: Any, rows: list, col: dict, pins: dict, out: Any) -> None:
        from apps.software.models import ComplianceResult

        ids = {r[col["device_id"]] for r in rows}
        res = ComplianceResult.objects.filter(
            evaluation_id__in=pins.get("evaluation_ids", []), state="outdated", asset__external_id__in=ids
        )
        out("\n== Most common outdated third-party programs (devices) ==")
        top = Counter(res.values_list("installation__raw_name", flat=True))
        for name, n in top.most_common(15):
            out(f"  {n:>5}  {name[:90]}")
        if not top:
            out("  none")

    def _probe(self, mappings: list, out: Any) -> None:
        from apps.integrations.http import ConnectorError
        from apps.integrations.vsa.adapter import VsaXAdapter

        for m in mappings:
            inst = m.integration_instance
            out(f"  probe {inst.name} (org {m.external_org_id}):")
            try:
                adapter = VsaXAdapter(inst)
                scopes = adapter.list_scopes()
            except Exception as exc:  # report the error type only
                out(f"    GET /api/v3/scopes failed: {type(exc).__name__} {getattr(exc, 'code', '')}")
                continue
            out(f"    GET /api/v3/scopes: {len(scopes)} scopes")
            for row in scopes[:5]:
                sid = str(row.get("Id", ""))
                try:
                    n = len(adapter.list_scope_devices(sid, m.external_org_id))
                    out(f"    scope {sid} {str(row.get('Name', ''))[:60]}: {n} devices of this customer")
                except (ConnectorError, ValueError) as exc:
                    out(f"    scope {sid}: {type(exc).__name__} {getattr(exc, 'code', '')}")
