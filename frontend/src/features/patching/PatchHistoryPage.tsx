import { useQuery } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { useState } from "react";
import { Link } from "react-router";

import { DataTable } from "../../components/DataTable";
import { SelectCustomer } from "../../components/SelectCustomer";
import { QueryBoundary } from "../../components/States";
import { shortDay, TrendChart } from "../../components/TrendChart";
import { Field, PageHeader } from "../../components/ui";
import { api } from "../../lib/api";
import { useCustomers } from "../../lib/customerContext";
import type { Customer, PatchInstallRow, PatchInstalls, PendingTrend } from "../../lib/types";
import { useUrlFilters } from "../../lib/useUrlFilters";
import { DeviceFilterBar, useDeviceFilters } from "../inventory/DeviceFilterBar";
import { PatchingNav } from "./PatchingNav";

const PERIODS = ["7", "30", "90"];
const LINES = 3; // TrendChart has three validated series colours; every group is in the table below it

function PendingSection({ customer, params }: { customer: Customer; params: Record<string, string> }) {
  const query = useQuery({
    queryKey: ["patch-pending-trend", customer.id, params],
    queryFn: ({ signal }) => api.get<PendingTrend>(`/customers/${customer.id}/patch-pending-trend/`, params, signal),
    placeholderData: (prev) => prev,
  });
  return (
    <section aria-labelledby="pending-trend" className="space-y-2">
      <h2 id="pending-trend" className="text-sm font-semibold text-slate-800">Devices with pending updates</h2>
      <QueryBoundary query={query} isEmpty={(d) => d.points.length === 0}
        empty={<p className="py-4 text-sm text-slate-500">No daily snapshot in this period yet. History builds up with each sync.</p>}>
        {(d) => {
          const first = d.points[0];
          const last = d.points[d.points.length - 1];
          const at = (p: PendingTrend["points"][number] | undefined, g: string) => p?.groups.find((x) => x.group === g);
          const shown = d.groups.slice(0, LINES);
          const rows = d.groups.map((g) => ({
            ...g, reporting: at(last, g.group)?.reporting ?? 0, start: at(first, g.group)?.pending ?? 0, now: at(last, g.group)?.pending ?? 0,
          }));
          return (
            <>
              <TrendChart title={`Devices with pending updates by ${d.by === "ring" ? "ring" : "patch policy"}`}
                unit="devices with at least one pending update, latest snapshot per day"
                xLabels={d.points.map((p) => p.day)}
                series={shown.map((g) => ({ key: g.group, label: g.group, values: d.points.map((p) => at(p, g.group)?.pending ?? null) }))} />
              {d.groups.length > LINES ? <p className="text-xs text-slate-500">The chart shows the {LINES} largest groups; the table lists all {d.groups.length}.</p> : null}
              {d.by === "ring" && d.groups.length === 1 && d.groups[0]?.group === "(no value)"
                ? <p className="text-xs text-slate-500">No device has a ring value. Set the ring custom field under Settings → Patching to group by ring.</p> : null}
              <DataTable caption={`Pending updates by ${d.by === "ring" ? "ring" : "patch policy"}`} rows={rows} getRowId={(r) => r.group}
                columns={[
                  { header: d.by === "ring" ? "Ring" : "Patch policy", accessorKey: "group" },
                  { header: "Devices", cell: ({ row }) => <span className="tabular-nums">{row.original.devices}</span> },
                  { header: `Reporting on ${shortDay(last?.day ?? "")}`, cell: ({ row }) => <span className="tabular-nums">{row.original.reporting}</span> },
                  { header: `Pending on ${shortDay(first?.day ?? "")}`, cell: ({ row }) => <span className="tabular-nums">{row.original.start}</span> },
                  { header: `Pending on ${shortDay(last?.day ?? "")}`, cell: ({ row }) => <span className="tabular-nums">{row.original.now}</span> },
                  { header: "Change", cell: ({ row }) => {
                    const delta = row.original.now - row.original.start;
                    return <span className={`tabular-nums ${delta > 0 ? "text-amber-800" : delta < 0 ? "text-emerald-800" : "text-slate-500"}`}>{delta > 0 ? `+${delta}` : delta}</span>;
                  } },
                ]} />
              <p className="text-xs text-slate-500">
                Today's devices, grouped by their current {d.by === "ring" ? "ring" : "patch policy"}, counted in each day's snapshot. Days without a snapshot have no point. Devices whose updates were not read that day are not counted as pending.
              </p>
            </>
          );
        }}
      </QueryBoundary>
    </section>
  );
}

/** Updates installed per day: one column per day, a readout for the day under the pointer, and a table view. */
export function InstallColumns({ days }: { days: PatchInstalls["per_day"] }) {
  const [hover, setHover] = useState<number | null>(null);
  const [table, setTable] = useState(false);
  const max = Math.max(1, ...days.map((d) => d.installs));
  const total = days.reduce((n, d) => n + d.installs, 0);
  const h = days[hover ?? -1];
  return (
    <figure className="space-y-1">
      <div className="flex items-center justify-between text-xs text-slate-500">
        <span aria-live="polite">{h ? `${shortDay(h.day)}: ${h.installs} updates on ${h.devices} devices` : `Most in one day: ${max === 1 && total === 0 ? 0 : max}`}</span>
        <button type="button" className="text-sky-800 underline" onClick={() => setTable(!table)}>{table ? "Show installs as a chart" : "Show installs as a table"}</button>
      </div>
      {table ? (
        <table className="w-full text-sm">
          <caption className="sr-only">Updates installed per day</caption>
          <thead><tr className="text-left text-xs text-slate-500"><th>Day</th><th>Updates</th><th>Devices</th></tr></thead>
          <tbody>{days.map((d) => <tr key={d.day}><td>{d.day}</td><td className="tabular-nums">{d.installs}</td><td className="tabular-nums">{d.devices}</td></tr>)}</tbody>
        </table>
      ) : (
        <div role="img" aria-label={`Updates installed per day: ${total} in ${days.length} days`} className="flex h-28 items-end gap-0.5 border-b border-slate-300"
          onPointerLeave={() => setHover(null)}>
          {days.map((d, i) => (
            <div key={d.day} className="flex h-full flex-1 items-end" onPointerEnter={() => setHover(i)}>
              <div className={`w-full rounded-t ${hover === i ? "opacity-80" : ""}`}
                style={{ height: d.installs ? `${Math.max(3, (d.installs / max) * 100)}%` : 0, background: "var(--color-chart-1)" }} />
            </div>
          ))}
        </div>
      )}
      {!table && days.length ? (
        <figcaption className="flex justify-between text-[11px] text-slate-500"><span>{shortDay(days[0]?.day ?? "")}</span><span>{shortDay(days[days.length - 1]?.day ?? "")}</span></figcaption>
      ) : null}
    </figure>
  );
}

const INSTALL_COLUMNS: ColumnDef<PatchInstallRow>[] = [
  { header: "Installed (as reported)", cell: ({ row }) => <span className="tabular-nums">{row.original.installed_at.replace("T", " ")}</span> },
  { header: "Device", cell: ({ row }) => <Link to={`/assets/${row.original.asset_id}?tab=patching`} className="font-medium text-sky-800 hover:underline">{row.original.hostname}</Link> },
  { header: "KB", cell: ({ row }) => (row.original.kb_article ? `KB${row.original.kb_article}` : "—") },
  { header: "Title", cell: ({ row }) => <span className="break-words">{row.original.title}</span> },
  { header: "Severity", cell: ({ row }) => row.original.severity || "—" },
];

function InstallsSection({ customer, params }: { customer: Customer; params: Record<string, string> }) {
  const { filters, update, page, setPage } = useUrlFilters({ q: "" });
  const all = { ...params, ...(filters.q ? { search: filters.q } : {}) };
  const query = useQuery({
    queryKey: ["patch-installs", customer.id, all, page],
    queryFn: ({ signal }) => api.get<PatchInstalls>(`/customers/${customer.id}/patch-installs/`, { ...all, page }, signal),
    placeholderData: (prev) => prev,
  });
  const csv = `/api/v1/customers/${customer.id}/patch-installs/?${new URLSearchParams({ ...all, type: "csv" }).toString()}`;
  return (
    <section aria-labelledby="installs" className="space-y-2">
      <h2 id="installs" className="text-sm font-semibold text-slate-800">Installed updates</h2>
      <QueryBoundary query={query}>
        {(d) => {
          const total = d.per_day.reduce((n, x) => n + x.installs, 0);
          return (
            <>
              <p className="text-sm text-slate-600">{total} updates installed in the last {d.days} days, from VSA X's installed-update lists.</p>
              <InstallColumns days={d.per_day} />
              <div className="flex flex-wrap items-end gap-3">
                <Field label="Device, KB or title">
                  {(id, describedBy) => <input id={id} aria-describedby={describedBy} className="input w-64" type="search" maxLength={100}
                    value={filters.q} onChange={(e) => update({ q: e.target.value }, true)} />}
                </Field>
                <a className="btn-secondary" href={csv}>Export CSV</a>
              </div>
              <DataTable caption="Installed updates" columns={INSTALL_COLUMNS} rows={d.results} total={d.count} page={page} onPageChange={setPage}
                getRowId={(r) => `${r.asset_id}:${r.kb_article}:${r.installed_at}:${r.title}`}
                emptyTitle={filters.q ? "No installed update matches." : "No update with an install date in this period."} />
              <p className="text-xs text-slate-500">
                Install dates are VSA X's InstalledAt values as reported (VSA X documents no timezone). VSA X lists what is installed now, so an update removed later is not shown. Failed installs are on Patching → Status (Patch state script).
              </p>
            </>
          );
        }}
      </QueryBoundary>
    </section>
  );
}

function History({ customer }: { customer: Customer }) {
  const { filters, update } = useUrlFilters({ days: "30", by: "policy" });
  const devices = useDeviceFilters();
  const days = PERIODS.includes(filters.days) ? filters.days : "30";
  const by = filters.by === "ring" ? "ring" : "policy";
  return (
    <div className="space-y-6">
      <DeviceFilterBar customer={customer} state={devices} />
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Period">
          {(id, describedBy) => (
            <select id={id} aria-describedby={describedBy} className="input w-40" value={days} onChange={(e) => update({ days: e.target.value })}>
              {PERIODS.map((p) => <option key={p} value={p}>Last {p} days</option>)}
            </select>
          )}
        </Field>
        <Field label="Group pending by">
          {(id, describedBy) => (
            <select id={id} aria-describedby={describedBy} className="input w-40" value={by} onChange={(e) => update({ by: e.target.value })}>
              <option value="policy">Patch policy</option>
              <option value="ring">Ring</option>
            </select>
          )}
        </Field>
      </div>
      <PendingSection customer={customer} params={{ ...devices.params, days, by }} />
      <InstallsSection customer={customer} params={{ ...devices.params, days }} />
    </div>
  );
}

/** PST-02: Patching → History: pending updates over time per policy or ring, and the updates installed per day. */
export function PatchHistoryPage() {
  const { selected } = useCustomers();
  return (
    <>
      <PageHeader title="Patch history" subtitle="Pending updates over time, and what was installed when." />
      <PatchingNav />
      {!selected ? <SelectCustomer /> : <History key={selected.id} customer={selected} />}
    </>
  );
}
