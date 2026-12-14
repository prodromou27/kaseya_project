import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";

import { ComplianceTrend } from "../../components/ComplianceTrend";
import { KpiTile, Widget } from "../../components/frame";
import { SelectCustomer } from "../../components/SelectCustomer";
import { QueryBoundary } from "../../components/States";
import { PageHeader } from "../../components/ui";
import { api } from "../../lib/api";
import { useCustomers } from "../../lib/customerContext";
import type { Customer, PatchingBreakdownRow, PatchingOverview } from "../../lib/types";
import { DeviceFilterBar, useDeviceFilters } from "../inventory/DeviceFilterBar";
import { PatchingNav } from "./PatchingNav";

type By = "site" | "group" | "ring" | "policy";
const BY: { id: By; label: string }[] = [
  { id: "site", label: "Site" }, { id: "group", label: "Group" }, { id: "ring", label: "Ring" }, { id: "policy", label: "Policy" },
];
/** The pending list filter for a breakdown row (ring and policy have no device filter of their own). */
const pendingLink = (by: By, row: PatchingBreakdownRow) =>
  by === "site" && row.key ? `/patching/pending?site=${encodeURIComponent(row.key)}`
    : by === "group" && row.key ? `/patching/pending?group_id=${encodeURIComponent(row.key)}` : undefined;
const pct = (v: number | null) => (v === null ? "—" : `${v}%`);

function KeyFigures({ data }: { data: PatchingOverview }) {
  const k = data.kpis;
  const below = k.compliance_pct !== null && k.compliance_pct < k.target_pct;
  return (
    <>
    <section aria-label="Patching key figures" className="grid grid-cols-2 gap-3 lg:grid-cols-3 xl:grid-cols-6">
      <KpiTile label="Compliance" value={pct(k.compliance_pct)} hint={`target ${k.target_pct}% · ${k.reporting} of ${k.devices} reporting`}
        to="/windows-updates?state=available"
        status={k.compliance_pct === null ? "unknown" : below ? "warn" : "ok"}
        statusLabel={k.compliance_pct === null ? "No update data" : below ? "Below target" : "On target"} />
      <KpiTile label="Up to date" value={k.up_to_date} hint="nothing available" status="ok" statusLabel="Up to date" />
      <KpiTile label="Pending" value={k.pending} hint="updates available" to="/patching/pending" status={k.pending ? "warn" : "ok"} statusLabel={k.pending ? "Updates pending" : "None pending"} />
      <KpiTile label="Failed" value={k.failed} hint="patch error in 7 days" to="/patching/errors?days=7" status={k.failed ? "fail" : "ok"} statusLabel={k.failed ? "Failures" : "No failures"} />
      <KpiTile label="Not reporting" value={k.not_reporting} hint="no OS update data" status="unknown" statusLabel="Not reporting" />
      {k.reboot_required === null
        ? <KpiTile label="Reboot required" value="—" hint="needs the Patch state script" to="/patching/status" status="unknown" statusLabel="Not collected" />
        : <KpiTile label="Reboot required" value={k.reboot_required} hint="from the Patch state script" to="/patching/status?show=reboot" status={k.reboot_required ? "warn" : "ok"} statusLabel={k.reboot_required ? "Reboots pending" : "None pending"} />}
    </section>
    <p className="text-xs text-slate-500">
      Each device is counted in one tile: <em>Failed</em> first (a patch error in the last 7 days), then <em>Up to date</em> or{" "}
      <em>Pending</em>, or <em>Not reporting</em>. Compliance looks only at updates: it is the share of reporting devices with nothing
      available, failed devices included, so it can differ from Up to date ÷ reporting.
    </p>
    </>
  );
}

function Breakdown({ data }: { data: PatchingOverview }) {
  const [by, setBy] = useState<By>("site");
  const rows = data.breakdown[by];
  const name = `Compliance by ${by}`;
  return (
    <Widget title="Compliance by">
      <div role="group" aria-label="Break down by" className="mb-3 inline-flex rounded-md border border-slate-200 p-0.5 text-xs">
        {BY.map((b) => (
          <button key={b.id} type="button" aria-pressed={by === b.id} onClick={() => setBy(b.id)}
            className={`rounded px-2.5 py-1 font-medium ${by === b.id ? "bg-slate-100 text-slate-900" : "text-slate-500 hover:text-slate-800"}`}>{b.label}</button>
        ))}
      </div>
      {by === "ring" && !data.ring_field ? (
        <p className="text-sm text-slate-600">No ring custom field is set. A super administrator can choose it under Settings → Portal → Dashboard &amp; alerts.</p>
      ) : rows.length ? (
        <div className="overflow-x-auto">
          <table className="w-full text-sm" aria-label={name}>
            <thead className="text-left text-xs text-slate-500">
              <tr>
                <th scope="col" className="py-1">{BY.find((b) => b.id === by)?.label}</th>
                <th scope="col" className="py-1 text-right">Devices</th>
                <th scope="col" className="py-1 text-right">Up to date</th>
                <th scope="col" className="py-1 text-right">Pending</th>
                <th scope="col" className="py-1 text-right">Failed</th>
                <th scope="col" className="py-1 text-right">Not reporting</th>
                <th scope="col" className="py-1 text-right">Compliance</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {rows.map((r) => {
                const to = pendingLink(by, r);
                return (
                  <tr key={r.key || r.label}>
                    <th scope="row" className="py-1.5 text-left font-normal">
                      {to ? <Link to={to} className="text-sky-800 hover:underline">{r.label}</Link> : r.label}
                    </th>
                    <td className="py-1.5 text-right tabular-nums">{r.devices}</td>
                    <td className="py-1.5 text-right tabular-nums">{r.up_to_date}</td>
                    <td className="py-1.5 text-right tabular-nums">{r.pending}</td>
                    <td className="py-1.5 text-right tabular-nums">{r.failed}</td>
                    <td className="py-1.5 text-right tabular-nums">{r.not_reporting}</td>
                    <td className="py-1.5 text-right font-semibold tabular-nums">{pct(r.compliance_pct)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : <p className="text-sm text-slate-600">No devices.</p>}
      {by === "ring" && data.ring_field ? <p className="mt-2 text-xs text-slate-500">Ring = the custom field “{data.ring_field}”.</p> : null}
    </Widget>
  );
}

function Overview({ customer }: { customer: Customer }) {
  const devices = useDeviceFilters();
  const query = useQuery({
    queryKey: ["patching-overview", customer.id, devices.key],
    queryFn: ({ signal }) => api.get<PatchingOverview>(`/customers/${customer.id}/patching-overview/`, devices.params, signal),
    placeholderData: (prev) => prev,
  });
  return (
    <div className="space-y-4">
      <DeviceFilterBar customer={customer} state={devices} />
      <QueryBoundary query={query}>
        {(data) => (
          <>
            <KeyFigures data={data} />
            <div className="grid gap-4 xl:grid-cols-2">
              <Breakdown data={data} />
              <Widget title="Compliance trend" detailsTo="/windows-updates">
                {devices.active.length ? <p className="text-xs text-slate-500">The trend is shown for all devices only (clear the device filters to see it).</p>
                  : <ComplianceTrend points={data.trend} target={data.kpis.target_pct} />}
              </Widget>
            </div>
          </>
        )}
      </QueryBoundary>
    </div>
  );
}

/** PAT-05: Patching → Overview (spec §8.2). */
export function PatchingOverviewPage() {
  const { selected } = useCustomers();
  return (
    <>
      <PageHeader title="Patching" subtitle="Patch compliance, pending updates and failures for the selected customer." />
      <PatchingNav />
      {!selected ? <SelectCustomer /> : <Overview key={selected.id} customer={selected} />}
    </>
  );
}
