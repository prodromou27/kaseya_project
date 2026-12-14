import { useQuery } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { Link } from "react-router";

import { DataTable } from "../../components/DataTable";
import { KpiTile } from "../../components/frame";
import { InfoTip } from "../../components/InfoTip";
import { SelectCustomer } from "../../components/SelectCustomer";
import { QueryBoundary } from "../../components/States";
import { Field, Notice, PageHeader } from "../../components/ui";
import { ageText } from "../../lib/age";
import { api } from "../../lib/api";
import { useCustomers } from "../../lib/customerContext";
import type { Customer, PatchStatus, PatchStatusRow, PatchStatusSummary } from "../../lib/types";
import { useUrlFilters } from "../../lib/useUrlFilters";
import { DeviceFilterBar, useDeviceFilters } from "../inventory/DeviceFilterBar";
import { PatchingNav } from "./PatchingNav";

const SHOW = [
  { value: "", label: "All devices" },
  { value: "failing", label: "Failing updates" },
  { value: "reboot", label: "Reboot pending" },
  { value: "overdue", label: "Updates pending 30+ days" },
  { value: "not_collected", label: "Script data missing" },
];

const REASONS: Record<string, string> = {
  ComponentServicing: "Windows servicing (CBS) needs a restart",
  WindowsUpdate: "Windows Update needs a restart",
  FileRename: "Files waiting to be replaced at restart (often left by installers; not counted on its own)",
};

const SCRIPT_STATE: Record<PatchStatusRow["script"], string> = {
  collected: "", never_run: "Script has not run", failed: "Could not be read", not_read: "Not read yet",
};

function day(iso: string) {
  return iso.slice(0, 10);
}

function Reboot({ r }: { r: PatchStatusRow }) {
  if (r.reboot_pending === null) return <span className="text-slate-400">Not collected</span>;
  if (!r.reboot_pending) return <span className="text-slate-600">No</span>;
  return (
    <span className="inline-flex items-center gap-1">
      <span className="font-medium text-amber-800">Yes{r.reboot_days !== null ? `, ${r.reboot_days} d` : ""}</span>
      <InfoTip label={`Why ${r.hostname} needs a restart`}>
        {`${r.reboot_reasons.map((x) => REASONS[x] ?? x).join("\n")}${r.reboot_since ? `\n\nFirst read as pending by the portal on ${day(r.reboot_since)}. Windows does not record when it started.` : ""}`}
      </InfoTip>
    </span>
  );
}

function Failure({ r }: { r: PatchStatusRow }) {
  if (r.failed_attempts_30d === null && !r.failing_updates.length) return <span className="text-slate-400">Not collected</span>;
  const f = r.last_failure;
  if (!f) return <span className="text-slate-600">None{r.failed_attempts_30d ? ` (${r.failed_attempts_30d} earlier attempts, later fixed)` : ""}</span>;
  const more = r.failing_updates.length - 1;
  return (
    <span className="inline-flex items-start gap-1">
      <span>
        <span className="font-medium text-red-800">{f.kb || "Update"}</span>{" "}
        <span className="font-mono text-xs">{f.code}</span>
        <span className="block text-xs text-slate-500">{day(f.at)}{more > 0 ? ` · +${more} more failing` : ""}</span>
      </span>
      <InfoTip label={`Failing updates on ${r.hostname}`}>
        {[
          f.meaning ? `${f.code}: ${f.meaning}` : `${f.code}: not in the cause library yet.`,
          f.likely_cause ? `Likely cause: ${f.likely_cause}` : "",
          f.fix ? `Fix: ${f.fix}` : "",
          more > 0 ? `\nAlso failing:\n${r.failing_updates.slice(1).map((x) => `${x.kb || "Update"} ${x.code} on ${day(x.at)}`).join("\n")}` : "",
          r.failed_attempts_30d !== null ? `\n${r.failed_attempts_30d} failed attempts in 30 days.` : "",
        ].filter(Boolean).join("\n")}
      </InfoTip>
    </span>
  );
}

const COLUMNS: ColumnDef<PatchStatusRow>[] = [
  { header: "Device", cell: ({ row }) => (
    <span>
      <Link to={`/assets/${row.original.asset_id}`} className="font-medium text-sky-800 hover:underline">{row.original.hostname}</Link>
      <span className="block text-xs text-slate-500">{[row.original.group_name || row.original.group_external_id, row.original.ring].filter(Boolean).join(" · ") || row.original.site_name}</span>
    </span>
  ) },
  { header: "Policy", cell: ({ row }) => row.original.policy || <span className="text-slate-400">None</span> },
  { header: "Pending", cell: ({ row }) => {
    const r = row.original;
    if (r.pending === null) return <span className="text-slate-400">Not reporting</span>;
    if (!r.pending) return <span className="text-slate-600">0</span>;
    return (
      <span className="tabular-nums">
        {r.pending}{r.critical ? <span className="text-red-800"> ({r.critical} critical)</span> : null}
        {r.oldest_days !== null ? <span className={`block text-xs ${r.oldest_days >= 30 ? "font-medium text-amber-800" : "text-slate-500"}`}>oldest {r.oldest_days} d</span> : null}
      </span>
    );
  } },
  { header: "Reboot pending", cell: ({ row }) => <Reboot r={row.original} /> },
  { header: "Failing updates", cell: ({ row }) => <Failure r={row.original} /> },
  { header: "Last install", cell: ({ row }) => {
    const r = row.original;
    if (!r.last_install_at) return <span className="text-slate-400">Unknown</span>;
    return <span className="tabular-nums">{day(r.last_install_at)}<span className="block text-xs text-slate-500">{r.last_install_source === "script" ? "Windows history" : "VSA X"}</span></span>;
  } },
  { header: "Script ran", cell: ({ row }) => {
    const r = row.original;
    if (r.script !== "collected") return <span className="text-xs text-slate-500">{SCRIPT_STATE[r.script]}</span>;
    return r.script_ran_at
      ? <span className={`text-xs ${r.script_stale ? "font-medium text-amber-800" : "text-slate-500"}`}>{ageText(r.script_ran_at)}{r.script_stale ? " (stale)" : ""}</span>
      : <span className="text-xs text-slate-500">—</span>;
  } },
];

function Tiles({ s }: { s: PatchStatusSummary }) {
  const noScript = !s.configured;
  return (
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
      <KpiTile label="Failing updates" value={noScript ? "—" : s.failing}
        hint={noScript ? "needs the Patch state script" : `devices · ${s.failed_attempts_30d} failed attempts in 30 days`}
        status={noScript ? "unknown" : s.failing ? "fail" : "ok"} statusLabel={noScript ? "Not collected" : s.failing ? "Failures" : "No failures"} />
      <KpiTile label="Reboot pending" value={noScript ? "—" : s.reboot_pending}
        hint={noScript ? "needs the Patch state script" : `devices · ${s.reboot_over_7d} for 7+ days`}
        status={noScript ? "unknown" : s.reboot_pending ? "warn" : "ok"} statusLabel={noScript ? "Not collected" : s.reboot_pending ? "Reboots pending" : "None pending"} />
      <KpiTile label="Updates pending" value={s.pending} hint={`devices of ${s.pending_reporting} reporting · ${s.overdue_30d} for 30+ days`}
        status={s.pending ? "warn" : "ok"} statusLabel={s.pending ? "Updates pending" : "None pending"} />
      <KpiTile label="Script data" value={noScript ? "Off" : `${s.script_collected} / ${s.devices}`}
        hint={noScript ? "not set up" : s.oldest_script_run ? `oldest run ${ageText(s.oldest_script_run)}${s.script_stale ? ` · ${s.script_stale} stale` : ""}` : "no run read yet"}
        status={noScript || s.script_collected < s.devices ? "unknown" : "ok"} statusLabel={noScript ? "Not set up" : "Coverage"} />
    </div>
  );
}

function SetupNotice({ s }: { s: PatchStatusSummary }) {
  if (s.configured && s.script_collected) return null;
  return (
    <Notice tone="info" title={s.configured ? "Waiting for the Patch state script" : "Reboots and failures need the Patch state script"}>
      <p>VSA X reports pending updates but not pending restarts or failed installs. A short read-only PowerShell script, run by VSA X on each device, reports both from Windows itself.</p>
      <ol className="mt-2 list-decimal space-y-0.5 pl-5">
        <li><a className="text-sky-800 underline" href="/api/v1/patch-state-script/">Download PatchState.ps1</a> and follow the steps at its top: create it in VSA X with six Text outputs and paste VSA X's output-variable code where marked.</li>
        <li>Schedule it daily on the patched devices (for example a Task on the ring scopes).</li>
        <li>A super administrator adds it under Settings → Script collectors with “Patch state” ticked.</li>
      </ol>
      {s.configured ? <p className="mt-2">The collector is set up. Values appear after the script runs and the next sync reads them.</p> : null}
    </Notice>
  );
}

function Status({ customer }: { customer: Customer }) {
  const { filters, update, page, setPage } = useUrlFilters({ show: "", search: "" });
  const devices = useDeviceFilters();
  const params: Record<string, string> = { ...devices.params };
  if (filters.show) params.show = filters.show;
  if (filters.search) params.search = filters.search;
  const query = useQuery({
    queryKey: ["patch-status", customer.id, params, page],
    queryFn: ({ signal }) => api.get<PatchStatus>(`/customers/${customer.id}/patch-status/`, { ...params, page }, signal),
    placeholderData: (prev) => prev,
  });
  const csv = `/api/v1/customers/${customer.id}/patch-status/?${new URLSearchParams({ ...params, type: "csv" }).toString()}`;
  return (
    <div className="space-y-4">
      <DeviceFilterBar customer={customer} state={devices} />
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Show">
          {(id, describedBy) => (
            <select id={id} aria-describedby={describedBy} className="input w-56" value={filters.show} onChange={(e) => update({ show: e.target.value })}>
              {SHOW.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
            </select>
          )}
        </Field>
        <Field label="Device name">
          {(id, describedBy) => (
            <input id={id} aria-describedby={describedBy} className="input w-56" type="search" value={filters.search} maxLength={100} onChange={(e) => update({ search: e.target.value }, true)} />
          )}
        </Field>
        <a className="btn-secondary" href={csv}>Export CSV</a>
      </div>
      <QueryBoundary query={query}>
        {(data) => (
          <>
            <Tiles s={data.summary} />
            <SetupNotice s={data.summary} />
            <DataTable caption="Patch status per device" columns={COLUMNS} rows={data.results} total={data.count} page={page} onPageChange={setPage}
              getRowId={(r) => r.asset_id} emptyTitle="No device matches." />
            <p className="text-xs text-slate-500">
              Pending updates come from VSA X. Reboot pending, failing updates and the Windows install history come from the Patch state script's latest run on each device; “Not collected” means no value was read, never “no”.
            </p>
          </>
        )}
      </QueryBoundary>
    </div>
  );
}

/** PST-01: Patching → Status: per device, pending updates, pending restart, failing updates and the last install. */
export function PatchStatusPage() {
  const { selected } = useCustomers();
  return (
    <>
      <PageHeader title="Patch status" subtitle="Per device: updates pending, restarts pending, updates failing to install." />
      <PatchingNav />
      {!selected ? <SelectCustomer /> : <Status key={selected.id} customer={selected} />}
    </>
  );
}
