import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";

import { DataTable } from "../../components/DataTable";
import { QueryBoundary } from "../../components/States";
import { TrendChart } from "../../components/TrendChart";
import { Badge, Field, Notice } from "../../components/ui";
import { api } from "../../lib/api";
import { formatUtc } from "../../lib/format";
import { CAP, type Customer, type Paginated } from "../../lib/types";
import { useDebouncedValue } from "../../lib/useDebouncedValue";
import { useUrlFilters } from "../../lib/useUrlFilters";
import { SavedViewChips, SavedViews } from "../inventory/SavedViews";
import { ExportButton } from "../reports/ExportButton";
import { DeviceFilterBar, useDeviceFilters } from "../inventory/DeviceFilterBar";

type Kind = "os" | "third_party";
export type FailureRow = {
  id: string; asset: string; hostname: string; kind: Kind; priority: string;
  occurred_at: string | null; occurred_raw: string; message: string; patch_policy: string;
};
type FailureSummary = {
  days: number; window_days: number; failures: number; devices_affected: number;
  by_kind: Record<Kind, number>; devices_by_kind: Record<Kind, number>;
  by_day: { day: string; os: number; third_party: number }[];
  top_devices: { asset_id: string; hostname: string; failures: number; patch_policy: string }[];
  top_messages: { kind: Kind; message: string; count: number }[];
  by_policy: { patch_policy: string; devices: number }[];
  coverage: { devices: number; notifications_collected: number };
  note: string;
};

export const KIND_LABEL: Record<Kind, string> = { os: "OS", third_party: "Third-party" };
const KIND_TONE: Record<Kind, "info" | "warn"> = { os: "info", third_party: "warn" };
const FILTER_DEFAULTS = { kind: "", q: "", days: "", policy: "", device_scope: "", sv: "" };

function Stat({ label, value, hint }: { label: string; value: string | number; hint?: string }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white px-3 py-2.5 shadow-card">
      <div className="text-xs font-medium text-slate-600">{label}</div>
      <div className="text-2xl font-semibold tabular-nums tracking-tight text-slate-900">{value}</div>
      {hint ? <div className="truncate text-xs text-slate-500" title={hint}>{hint}</div> : null}
    </div>
  );
}

/** PFL-01: OS and third-party patch failures reported by VSA X notifications - status, charts, search and export. */
export function PatchFailures({ customer }: { customer: Customer }) {
  const { filters, update, page, setPage } = useUrlFilters(FILTER_DEFAULTS);
  const kind = filters.kind === "os" || filters.kind === "third_party" ? filters.kind : "";
  const q = useDebouncedValue(filters.q);
  const summary = useQuery({
    queryKey: ["patch-failures", customer.id, "summary", filters.days, filters.device_scope],
    queryFn: ({ signal }) => api.get<FailureSummary>(`/customers/${customer.id}/patch-failures/summary/`,
      Object.fromEntries(Object.entries({ days: filters.days, device_scope: filters.device_scope }).filter(([, v]) => v)), signal),
  });
  const windowDays = summary.data?.window_days ?? 14;
  const days = filters.days || String(windowDays);
  const devices = useDeviceFilters();
  const params = { ...devices.params, kind, q, days, policy: filters.policy, device_scope: filters.device_scope };
  const list = useQuery({
    queryKey: ["patch-failures", customer.id, params, page],
    queryFn: ({ signal }) => api.get<Paginated<FailureRow>>(`/customers/${customer.id}/patch-failures/`, { ...params, page }, signal),
    placeholderData: (prev) => prev,
  });
  const set = (next: Partial<typeof FILTER_DEFAULTS>) => update({ ...next, sv: "" });
  const loadView = (f: Record<string, string>, _layout: unknown, id: string) => update({ kind: "", q: "", days: "", policy: "", device_scope: "", ...f, sv: id });
  const dayOptions = Array.from(new Set([1, 7, windowDays])).filter((d) => d <= windowDays);

  return (
    <div className="space-y-4">
      <QueryBoundary query={summary}>
        {(s) => (
          <>
            <Notice title="How patch failures are found">{s.note} Notifications are kept for the last {s.window_days} days.</Notice>
            <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
              <Stat label="Patch failures" value={s.failures} hint={`last ${s.days} day${s.days === 1 ? "" : "s"}`} />
              <Stat label="Devices affected" value={s.devices_affected} hint={`of ${s.coverage.devices} devices`} />
              <Stat label="OS patch failures" value={s.by_kind.os} hint={`${s.devices_by_kind.os ?? 0} device(s)`} />
              <Stat label="Third-party failures" value={s.by_kind.third_party} hint={`${s.devices_by_kind.third_party ?? 0} device(s)`} />
              <Stat label="Notifications collected" value={`${s.coverage.notifications_collected}/${s.coverage.devices}`} hint="devices covered" />
            </div>
            <div className="grid gap-3 xl:grid-cols-3">
              <section aria-label="Patch failures per day" className="rounded-xl border border-slate-200 bg-white p-4 shadow-card xl:col-span-2">
                <h2 className="mb-2 text-sm font-semibold text-slate-900">Failures per day</h2>
                <TrendChart title="Patch failures" unit="failure alerts per day" xLabels={s.by_day.map((d) => d.day)}
                  series={[
                    { key: "os", label: "OS", values: s.by_day.map((d) => d.os) },
                    { key: "third_party", label: "Third-party", values: s.by_day.map((d) => d.third_party) },
                  ]} />
              </section>
              <section aria-label="Failures by patch policy" className="rounded-xl border border-slate-200 bg-white p-4 shadow-card">
                <h2 className="mb-2 text-sm font-semibold text-slate-900">Affected devices by patch policy</h2>
                {s.by_policy.length ? (
                  <ul className="space-y-1.5 text-sm">
                    {s.by_policy.map((p) => (
                      <li key={p.patch_policy || "none"} className="flex items-baseline justify-between gap-3">
                        <button type="button" className="truncate text-left text-sky-800 hover:underline" onClick={() => set({ policy: p.patch_policy || "__none__" })}>
                          {p.patch_policy || "No policy / not collected"}
                        </button>
                        <span className="shrink-0 tabular-nums font-semibold">{p.devices}</span>
                      </li>
                    ))}
                  </ul>
                ) : <p className="text-sm text-slate-500">No patch failures in this period.</p>}
              </section>
            </div>
            <div className="grid gap-3 lg:grid-cols-2">
              <section aria-label="Devices with the most patch failures" className="rounded-xl border border-slate-200 bg-white p-4 shadow-card">
                <h2 className="mb-2 text-sm font-semibold text-slate-900">Devices with the most failures</h2>
                {s.top_devices.length ? (
                  <ul className="space-y-1.5 text-sm">
                    {s.top_devices.map((d) => (
                      <li key={d.asset_id} className="flex items-baseline justify-between gap-3">
                        <span className="min-w-0 truncate"><Link className="text-sky-800 hover:underline" to={`/assets/${d.asset_id}?tab=notifications`}>{d.hostname}</Link>
                          <span className="ml-2 text-xs text-slate-500">{d.patch_policy || "no policy"}</span></span>
                        <span className="shrink-0 tabular-nums font-semibold">{d.failures}</span>
                      </li>
                    ))}
                  </ul>
                ) : <p className="text-sm text-slate-500">None.</p>}
              </section>
              <section aria-label="Most common failure messages" className="rounded-xl border border-slate-200 bg-white p-4 shadow-card">
                <h2 className="mb-2 text-sm font-semibold text-slate-900">Most common failures</h2>
                {s.top_messages.length ? (
                  <ul className="space-y-2 text-sm">
                    {s.top_messages.map((m) => (
                      <li key={`${m.kind}:${m.message}`} className="flex items-start justify-between gap-3">
                        <span className="min-w-0"><Badge tone={KIND_TONE[m.kind]}>{KIND_LABEL[m.kind]}</Badge> <span className="break-words text-slate-700">{m.message}</span></span>
                        <span className="shrink-0 tabular-nums font-semibold">{m.count}</span>
                      </li>
                    ))}
                  </ul>
                ) : <p className="text-sm text-slate-500">None.</p>}
              </section>
            </div>
          </>
        )}
      </QueryBoundary>

      <section aria-label="Patch failure search" className="list-workspace space-y-3">
        <div className="flex flex-wrap items-end gap-3">
          <div className="segmented" role="group" aria-label="Patch type">
            {([["", "All"], ["os", "OS"], ["third_party", "Third-party"]] as const).map(([v, label]) => (
              <button key={v || "all"} type="button" aria-pressed={kind === v} onClick={() => set({ kind: v })}>{label}</button>
            ))}
          </div>
          <div className="segmented" role="group" aria-label="Period">
            {dayOptions.map((d) => (
              <button key={d} type="button" aria-pressed={days === String(d)} onClick={() => set({ days: d === windowDays ? "" : String(d) })}>
                {d === 1 ? "24 hours" : `${d} days`}
              </button>
            ))}
          </div>
          <Field label="Search messages">{(id) => <input id={id} className="input w-64" type="search" maxLength={100} value={filters.q} placeholder="e.g. KB5034441, Chrome, 0x80070643" onChange={(e) => set({ q: e.target.value })} />}</Field>
          <Field label="Patch policy">{(id) => (
            <select id={id} className="input max-w-56" value={filters.policy} onChange={(e) => set({ policy: e.target.value })}>
              <option value="">All policies</option>
              {(summary.data?.by_policy ?? []).filter((p) => p.patch_policy).map((p) => <option key={p.patch_policy} value={p.patch_policy}>{p.patch_policy}</option>)}
              <option value="__none__">No policy / not collected</option>
            </select>
          )}</Field>
          <button type="button" className="btn-secondary" onClick={() => update({ kind: "", q: "", days: "", policy: "", device_scope: "", sv: "" })}>Clear filters</button>
          {customer.my_capabilities.includes(CAP.export) ? (
            <ExportButton customer={customer} reportType="patch_failures" label="Export failures"
              filters={Object.fromEntries(Object.entries({ ...devices.params, kind, q: filters.q, days: filters.days, policy: filters.policy, device_scope: filters.device_scope }).filter(([, v]) => v))} />
          ) : null}
          <Link className="text-xs text-sky-800 underline" to={`/assets?${new URLSearchParams({ ...devices.params, patch_failure: kind || "any" })}`}>Open these devices in Devices</Link>
        </div>
        <SavedViews customer={customer} viewType="patch_failures" current={{ kind, q: filters.q, days: filters.days, policy: filters.policy, device_scope: filters.device_scope }} selectedId={filters.sv} onLoad={loadView} />
      </section>
      <DeviceFilterBar customer={customer} state={devices} note="Device filters narrow the list below to failures on these devices. The charts count every device in the device scope." />
      <SavedViewChips customer={customer} viewType="patch_failures" selectedId={filters.sv} onApply={(v) => loadView(v.filters, {}, v.id)} onClear={() => update({ sv: "" }, false, false)} />

      <QueryBoundary query={list}>
        {(data) => (
          <DataTable caption="Patch failures" rows={data.results} total={data.count} page={page} pageSize={50} onPageChange={setPage}
            getRowId={(r) => r.id} loading={list.isFetching || q !== filters.q} emptyTitle="No patch failures match."
            columns={[
              { header: "Device", cell: ({ row }) => <Link className="font-medium text-sky-800 hover:underline" to={`/assets/${row.original.asset}?tab=notifications`}>{row.original.hostname}</Link> },
              { header: "Type", cell: ({ row }) => <span className="nowrap"><Badge tone={KIND_TONE[row.original.kind]}>{KIND_LABEL[row.original.kind]}</Badge></span> },
              { header: "When", cell: ({ row }) => <span className="nowrap text-xs">{row.original.occurred_at ? formatUtc(row.original.occurred_at) : row.original.occurred_raw || "unknown"}</span> },
              { header: "Priority", cell: ({ row }) => <span className="text-xs">{row.original.priority}</span> },
              { header: "Patch policy", cell: ({ row }) => <span className="text-xs">{row.original.patch_policy || "—"}</span> },
              { header: "Message", cell: ({ row }) => <span className="text-xs text-slate-700">{row.original.message}</span> },
            ]} />
        )}
      </QueryBoundary>
    </div>
  );
}
