import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";

import { KpiTile, StatusIcon, Widget } from "../../components/frame";
import { ErrorState, LoadingState } from "../../components/States";
import { api } from "../../lib/api";
import type { Customer, OperationsSummary } from "../../lib/types";
import { AlertsWidget } from "./AlertsWidget";
import { UpdateStatusWidget } from "./UpdateStatusWidget";

export type KpiMetric = "devices" | "patch_compliance" | "failed_patches" | "onboarded_30d";
export const KPI_LABELS: Record<KpiMetric, string> = {
  devices: "Devices", patch_compliance: "Patch compliance", failed_patches: "Failed patches", onboarded_30d: "New in 30 days",
};

/** One key figure of the Operations summary (also a custom dashboard widget). */
export function KpiFigure({ metric, data }: { metric: KpiMetric; data: OperationsSummary }) {
  const k = data.kpis;
  if (metric === "devices") {
    return <KpiTile label="Devices" value={k.devices} hint={`${k.online} online · ${k.offline} offline`} to="/assets"
      status={k.offline ? "warn" : "ok"} statusLabel={k.offline ? "Some offline" : "All online"} />;
  }
  if (metric === "patch_compliance") {
    const pct = k.patch_compliance_pct;
    const below = pct !== null && pct < k.patch_target_pct;
    return <KpiTile label="Patch compliance" value={pct === null ? "—" : `${pct}%`} hint={`target ${k.patch_target_pct}%`}
      to="/windows-updates?state=available"
      status={pct === null ? "unknown" : below ? "warn" : "ok"} statusLabel={pct === null ? "No update data" : below ? "Below target" : "On target"} />;
  }
  if (metric === "failed_patches") {
    return <KpiTile label="Failed patches" value={k.failed_patch_devices} hint="devices, last 7 days" to="/patching/errors?days=7"
      status={k.failed_patch_devices ? "fail" : "ok"} statusLabel={k.failed_patch_devices ? "Failures" : "No failures"} />;
  }
  return <KpiTile label="New in 30 days" value={k.new_devices_30d} hint="devices first seen" to="/assets" />;
}

function KeyFigures({ data }: { data: OperationsSummary }) {
  return (
    <section aria-label="Key figures" className="grid grid-cols-2 gap-3 xl:grid-cols-4">
      {(Object.keys(KPI_LABELS) as KpiMetric[]).map((m) => <KpiFigure key={m} metric={m} data={data} />)}
    </section>
  );
}

/** The Operations summary of one customer, shared by the Operations dashboard and custom dashboard widgets. */
export function useOperationsSummary(customer: Customer) {
  return useQuery({
    queryKey: ["operations-summary", customer.id],
    queryFn: ({ signal }) => api.get<OperationsSummary>(`/customers/${customer.id}/operations-summary/`, undefined, signal),
    staleTime: 60_000,
  });
}

export function SitesWidget({ data, title }: { data: OperationsSummary; title?: string }) {
  // With more than one source, a site ID is only unique per source, so the link names the source too.
  const manySources = new Set(data.sites.map((s) => s.instance_id)).size > 1;
  return (
    <Widget title={title || "Sites needing attention"} detailsTo="/groups">
      {data.sites.length ? (
        <table className="w-full text-sm">
          <caption className="sr-only">Sites with devices that need attention</caption>
          <thead className="text-left text-xs text-slate-500">
            <tr>
              <th scope="col" className="py-1">Site</th>
              <th scope="col" className="py-1 text-right">Devices</th>
              <th scope="col" className="py-1 text-right">Low disk</th>
              <th scope="col" className="py-1 text-right">Not seen</th>
              <th scope="col" className="py-1 text-right">No group</th>
              <th scope="col" className="py-1 text-right">Need attention</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {data.sites.map((s) => (
              <tr key={`${s.instance_id}:${s.site_external_id || "__none__"}`}>
                <th scope="row" className="py-1.5 text-left font-normal">
                  <Link to={`/assets?site=${encodeURIComponent(s.site_external_id || "__none__")}${manySources ? `&instance=${encodeURIComponent(s.instance_id)}` : ""}`} className="text-sky-800 hover:underline">{s.site_name || s.site_external_id || "(no site)"}</Link>
                </th>
                <td className="py-1.5 text-right tabular-nums">{s.devices}</td>
                <td className="py-1.5 text-right tabular-nums">{s.low_disk}</td>
                <td className="py-1.5 text-right tabular-nums">{s.not_seen}</td>
                <td className="py-1.5 text-right tabular-nums">{s.no_group}</td>
                <td className="py-1.5 text-right font-semibold tabular-nums">{s.issues}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : <p className="flex items-center gap-2 text-sm text-slate-600"><StatusIcon status="ok" label="No sites" />No site needs attention.</p>}
    </Widget>
  );
}

export function TopErrorsWidget({ data, title }: { data: OperationsSummary; title?: string }) {
  return (
    <Widget title={title || "Top patch errors"} detailsTo="/patching/errors?days=7">
      {data.top_errors.length ? (
        <ul className="divide-y divide-slate-100 text-sm">
          {data.top_errors.map((e) => (
            <li key={`${e.kind}:${e.message}`} className="flex items-start gap-3 py-1.5">
              <span className="w-20 shrink-0 text-xs font-medium text-slate-500">{e.kind === "os" ? "OS" : "Third-party"}</span>
              <span className="min-w-0 flex-1 break-words text-slate-800">{e.message}</span>
              <span className="shrink-0 font-semibold tabular-nums">{e.count}</span>
            </li>
          ))}
        </ul>
      ) : <p className="flex items-center gap-2 text-sm text-slate-600"><StatusIcon status="ok" label="No errors" />No patch errors in the last 7 days.</p>}
      <p className="mt-2 text-xs text-slate-500">Last 7 days, grouped by message. Only devices whose notifications were read are counted.</p>
    </Widget>
  );
}

/** OPS-03: the default Operations dashboard for one customer (spec §8.1). Every number links to its devices. */
export function OperationsDashboard({ customer }: { customer: Customer }) {
  const query = useOperationsSummary(customer);
  if (query.isPending) return <LoadingState label="Loading the dashboard…" />;
  if (query.isError) return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  const data = query.data;
  if (data.kpis.devices === 0) {
    return <p className="rounded border border-slate-200 bg-white p-4 text-sm text-slate-600">No devices yet. They appear after the first successful sync.</p>;
  }
  return (
    <div className="space-y-4">
      <KeyFigures data={data} />
      <div className="grid gap-4 xl:grid-cols-2">
        <AlertsWidget customer={customer} />
        <UpdateStatusWidget data={data} />
      </div>
      <div className="grid gap-4 xl:grid-cols-2">
        <TopErrorsWidget data={data} />
        <SitesWidget data={data} />
      </div>
    </div>
  );
}
