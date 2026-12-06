import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";

import { DataTable } from "../../components/DataTable";
import { EmptyState, ErrorState, LoadingState, QueryBoundary } from "../../components/States";
import { Badge, Field, Notice, PageHeader } from "../../components/ui";
import { useDebouncedValue } from "../../lib/useDebouncedValue";
import { useUrlFilters } from "../../lib/useUrlFilters";
import { api } from "../../lib/api";
import { useCustomers } from "../../lib/customerContext";
import { formatUtc } from "../../lib/format";
import type { ChangeDevice, ChangeItem, ChangeKind, ChangeSummary, ComparableSnapshot, Customer, Paginated } from "../../lib/types";
import { SelectCustomer } from "../../components/SelectCustomer";
import { DevicesNav } from "../devices/DevicesNav";

export const CHANGE_LABEL: Record<ChangeKind, string> = {
  device_added: "Newly observed devices",
  device_removed: "No longer observed",
  hostname: "Hostname changed",
  group: "Group changed",
  site: "Site changed",
  os: "OS changed",
  agent_version: "Agent version changed",
  agent_installed: "Agent installed state changed",
  ip_addresses: "IP addresses changed",
  software: "Software changed",
};

function describe(c: ChangeItem): string {
  if (c.kind === "device_added" || c.kind === "device_removed") return "";
  if ("from" in c) return `${String(c.from ?? "—") || "—"} → ${String(c.to ?? "—") || "—"}`;
  const parts = [c.added?.length ? `+ ${c.added.join(", ")}` : "", c.removed?.length ? `− ${c.removed.join(", ")}` : ""];
  return parts.filter(Boolean).join("  ");
}

function View({ customer }: { customer: Customer }) {
  // The snapshot pair, kind, device search and page live in the URL, so Back from a device returns to the same view.
  const { filters: { q: typed, from, to, kind: rawKind }, update, page, setPage } = useUrlFilters({ q: "", from: "", to: "", kind: "" }); // DEV-03: ?q=<hostname>
  const kind = rawKind as ChangeKind | "";
  const q = useDebouncedValue(typed);
  const pair = { from, to };
  const snaps = useQuery({
    queryKey: ["change-snapshots", customer.id],
    queryFn: ({ signal }) => api.get<ComparableSnapshot[]>(`/customers/${customer.id}/changes/snapshots/`, undefined, signal),
  });
  const summary = useQuery({
    enabled: snaps.isSuccess && snaps.data.length >= 2,
    queryKey: ["changes", customer.id, from, to],
    queryFn: ({ signal }) => api.get<ChangeSummary>(`/customers/${customer.id}/changes/`, pair, signal),
    retry: false,
  });
  const devices = useQuery({
    queryKey: ["changes", customer.id, from, to, "devices", kind, q, page],
    queryFn: ({ signal }) => api.get<Paginated<ChangeDevice>>(`/customers/${customer.id}/changes/devices/`, { ...pair, kind, q, page }, signal),
    enabled: summary.isSuccess,
    retry: false,
  });
  const options = snaps.data ?? [];
  const label = (s: ComparableSnapshot) => `${formatUtc(s.published_at)} · ${s.instance} · ${s.row_count} devices${s.is_current ? " (current)" : ""}`;
  // "From" must be older than "To" (by default the current snapshot): impossible pairs are not offered.
  const at = (id: string) => options.find((s) => s.id === id)?.published_at ?? "";
  const toAt = at(to) || options.find((s) => s.is_current)?.published_at || "";
  const fromAt = at(from);

  if (snaps.isPending) return <LoadingState label="Loading complete snapshots..." />;
  if (snaps.isError) return <ErrorState error={snaps.error} onRetry={() => void snaps.refetch()} />;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <Field label="From snapshot">{(id) => (
          <select id={id} className="input" value={from} onChange={(e) => update({ from: e.target.value }, true)}>
            <option value="">Previous complete snapshot</option>
            {options.map((s) => <option key={s.id} value={s.id} disabled={Boolean(toAt) && (s.published_at ?? "") >= toAt}>{label(s)}</option>)}
          </select>)}</Field>
        <Field label="To snapshot">{(id) => (
          <select id={id} className="input" value={to} onChange={(e) => {
            const next = e.target.value;
            const nextAt = at(next) || options.find((s) => s.is_current)?.published_at || "";
            update({ to: next, ...(fromAt && nextAt && fromAt >= nextAt ? { from: "" } : {}) }, true); // keep the pair valid
          }}>
            <option value="">Current snapshot</option>
            {options.map((s) => <option key={s.id} value={s.id} disabled={Boolean(fromAt) && (s.published_at ?? "") <= fromAt}>{label(s)}</option>)}
          </select>)}</Field>
        <Field label="Device" hint="Part of the hostname">{(id) => (
          <input id={id} type="search" className="input" maxLength={100} value={typed}
                 onChange={(e) => update({ q: e.target.value }, true)} />)}</Field>
      </div>
      {options.length < 2 ? <EmptyState title="A second complete snapshot is needed.">
        Inventory changes compare two successful snapshots of the same VSA source. Run another sync before comparing.
      </EmptyState> : <QueryBoundary query={summary}>
        {(s) => (
          <>
            <Notice tone="info">{s.note}</Notice>
            <p className="text-sm text-slate-600">
              Observed between {formatUtc(s.from.published_at)} ({s.from.devices} devices) and {formatUtc(s.to.published_at)} ({s.to.devices} devices) ·{" "}
              {s.devices_compared} devices in both · data basis {s.to.data_basis}
            </p>
            {s.not_compared.ip_addresses || s.not_compared.software ? (
              <p className="text-xs text-slate-500">Not compared (section missing in either snapshot): IP addresses {s.not_compared.ip_addresses} device(s), software {s.not_compared.software} device(s).</p>
            ) : null}
            <div role="group" aria-label="Change kinds" className="grid grid-cols-2 gap-2 text-sm md:grid-cols-5">
              {(Object.keys(s.counts) as ChangeKind[]).map((k) => (
                <button key={k} type="button" aria-pressed={kind === k} disabled={s.counts[k] === 0}
                  className={`rounded border px-3 py-2 text-left ${kind === k ? "border-sky-700 bg-sky-50" : "border-slate-200 bg-white"} disabled:opacity-50`}
                  onClick={() => update({ kind: kind === k ? "" : k }, true)}>
                  <span className="block text-xs text-slate-500">{CHANGE_LABEL[k]}</span>
                  <span className="text-lg font-semibold">{s.counts[k]}</span>
                </button>
              ))}
            </div>
            <QueryBoundary query={devices}>
              {(d) => (
                <DataTable caption="Changed devices" rows={d.results} total={d.count} page={page} onPageChange={setPage} getRowId={(r) => r.asset_id}
                  emptyTitle="No differences between these snapshots."
                  columns={[
                    { header: "Device", cell: ({ row }) => <Link className="text-sky-800 hover:underline" to={`/assets/${row.original.asset_id}`}>{row.original.hostname}</Link> },
                    { header: "Group", cell: ({ row }) => row.original.group_external_id || "—" },
                    { header: "Observed differences", cell: ({ row }) => (
                      <ul className="space-y-0.5 text-xs">
                        {row.original.changes.map((c, i) => (
                          <li key={`${c.kind}-${i}`}><Badge tone={c.kind === "device_removed" ? "warn" : c.kind === "device_added" ? "info" : "neutral"}>{CHANGE_LABEL[c.kind]}</Badge> <span className="break-all">{describe(c)}</span></li>
                        ))}
                      </ul>
                    ) },
                  ]} />
              )}
            </QueryBoundary>
          </>
        )}
      </QueryBoundary>}
    </div>
  );
}

export function ChangesPage() {
  const { selected } = useCustomers();
  return (
    <>
      <PageHeader title="Inventory changes" subtitle="What differs between two complete VSA X snapshots: devices, placement, OS, agent, IP addresses and software." />
      <DevicesNav />
      {!selected ? <SelectCustomer /> : <View key={selected.id} customer={selected} />}
    </>
  );
}
