import { useQuery } from "@tanstack/react-query";

import { Widget } from "../../components/frame";
import { ErrorState, LoadingState } from "../../components/States";
import { api, ApiError } from "../../lib/api";
import type { Customer, DashboardFilters, DashboardWidget, DashboardWidgetSize, DashboardWidgetType, IssueCategory, ReportDefinitionRow } from "../../lib/types";
import { ReportChart, type ChartKind, type ReportGroup } from "../reports/ReportChart";
import { AlertsWidget } from "./AlertsWidget";
import { KPI_LABELS, KpiFigure, SitesWidget, TopErrorsWidget, useOperationsSummary, type KpiMetric } from "./OperationsDashboard";
import { UpdateStatusWidget } from "./UpdateStatusWidget";

/** DSH-02: the widgets a custom dashboard can hold (the backend allowlists the same types and settings). */
export const TYPE_LABEL: Record<DashboardWidgetType, string> = {
  kpi: "Key figure", alerts: "Alerts", report: "Saved report", update_status: "Update status", top_errors: "Top patch errors",
  sites: "Sites needing attention",
};
export const SIZE_LABEL: Record<DashboardWidgetSize, string> = { s: "Small (a third)", m: "Medium (half)", l: "Large (full width)" };
/** Column spans in the 12-column grid: small 4, medium 6, large 12 (one column on narrow screens). */
export const SPAN: Record<DashboardWidgetSize, string> = {
  s: "col-span-12 sm:col-span-6 xl:col-span-4", m: "col-span-12 xl:col-span-6", l: "col-span-12",
};

export type CatalogueEntry = { label: string; type: DashboardWidgetType; size: DashboardWidgetSize; config: Record<string, string> };

export const CATALOGUE: CatalogueEntry[] = [
  ...(Object.entries(KPI_LABELS) as [KpiMetric, string][]).map(([metric, label]) => ({ label, type: "kpi" as const, size: "s" as const, config: { metric } })),
  { label: "Alerts", type: "alerts", size: "m", config: { category: "all" } },
  { label: "Update status", type: "update_status", size: "m", config: {} },
  { label: "Top patch errors", type: "top_errors", size: "m", config: {} },
  { label: "Sites needing attention", type: "sites", size: "m", config: {} },
];

/** The Operations dashboard as widgets: the starting point of a new dashboard. */
export function starterWidgets(): DashboardWidget[] {
  return CATALOGUE.map((c) => newWidget(c));
}

export function newWidget(c: CatalogueEntry): DashboardWidget {
  const id = `w${Date.now().toString(36)}${Math.random().toString(36).slice(2, 8)}`;
  return { id, type: c.type, size: c.size, title: "", config: { ...c.config } };
}

export function widgetTitle(w: DashboardWidget, defs: ReportDefinitionRow[] = []): string {
  if (w.title) return w.title;
  if (w.type === "kpi") return KPI_LABELS[w.config.metric as KpiMetric] ?? "Key figure";
  if (w.type === "report") return defs.find((d) => d.id === w.config.definition)?.name ?? "Saved report";
  return TYPE_LABEL[w.type];
}

/** Query-string form of the dashboard filters, as the Devices page names them. */
export function filterParams(filters: DashboardFilters): Record<string, string> {
  const out: Record<string, string> = {};
  for (const [k, v] of Object.entries(filters.device_filters ?? {})) if (v) out[k] = v;
  if (filters.days) out.days = String(filters.days);
  return out;
}

type ReportData = {
  name: string; columns: { key: string; label: string }[]; count: number; rows: (string | number)[][]; note: string;
  groups?: ReportGroup[] | null; groups_truncated?: boolean; chart?: ChartKind; group_label?: string;
  filters_applied: { devices: boolean; days: boolean };
};

const ROWS_SHOWN = 10;

function ReportWidget({ customer, definition, filters, title }: { customer: Customer; definition: string; filters: DashboardFilters; title?: string }) {
  const params = filterParams(filters);
  const query = useQuery({
    queryKey: ["dashboard-report", customer.id, definition, params],
    queryFn: ({ signal }) => api.get<ReportData>(`/customers/${customer.id}/report-definitions/${definition}/data/`, params, signal),
    staleTime: 60_000,
  });
  const data = query.data;
  const gone = query.error instanceof ApiError && query.error.status === 404;
  const wanted = { devices: Boolean(filters.device_filters && Object.values(filters.device_filters).some(Boolean)), days: Boolean(filters.days) };
  const skipped = data ? [wanted.devices && !data.filters_applied.devices ? "device filters" : "", wanted.days && !data.filters_applied.days ? "time range" : ""].filter(Boolean) : [];
  return (
    <Widget title={title || (data?.name ?? "Saved report")} detailsTo="/reports?tab=saved">
      {query.isPending ? <LoadingState label="Loading the report…" /> : null}
      {query.isError && gone ? <p className="text-sm text-slate-600">This saved report is no longer available. Remove the widget.</p> : null}
      {query.isError && !gone ? <ErrorState error={query.error} onRetry={() => void query.refetch()} /> : null}
      {data ? (
        <div className="space-y-2">
          {data.groups ? (
            <ReportChart groups={data.groups} chart={data.chart ?? "table"} label={data.group_label ?? "group"} truncated={data.groups_truncated} />
          ) : (
            <div className="overflow-x-auto">
              <table className="min-w-full text-left text-sm">
                <caption className="sr-only">{data.name}</caption>
                <thead className="text-xs text-slate-600"><tr>{data.columns.map((c) => <th key={c.key} scope="col" className="py-1 pr-4 font-semibold">{c.label}</th>)}</tr></thead>
                <tbody className="divide-y divide-slate-100">
                  {data.rows.slice(0, ROWS_SHOWN).map((r, i) => <tr key={i}>{r.map((v, j) => <td key={j} className="py-1 pr-4 align-top">{String(v)}</td>)}</tr>)}
                </tbody>
              </table>
            </div>
          )}
          <p className="text-xs text-slate-500">
            {data.count} row(s){!data.groups && data.count > ROWS_SHOWN ? ` · showing the first ${ROWS_SHOWN}` : ""}
            {skipped.length ? ` · dashboard ${skipped.join(" and ")} not applied: this data set has no ${skipped.length === 2 ? "devices or dates" : skipped[0] === "time range" ? "dates" : "devices"}` : ""}
          </p>
        </div>
      ) : null}
    </Widget>
  );
}

/** Widgets that read the Operations summary (customer-wide; the dashboard filters do not narrow them). */
function SummaryWidget({ customer, widget }: { customer: Customer; widget: DashboardWidget }) {
  const query = useOperationsSummary(customer);
  if (query.isPending) return <LoadingState label="Loading…" />;
  if (query.isError) return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  if (widget.type === "kpi") return <KpiFigure metric={(widget.config.metric ?? "devices") as KpiMetric} data={query.data} />;
  if (widget.type === "update_status") return <UpdateStatusWidget data={query.data} title={widget.title} />;
  if (widget.type === "top_errors") return <TopErrorsWidget data={query.data} title={widget.title} />;
  return <SitesWidget data={query.data} title={widget.title} />;
}

export function DashboardWidgetView({ customer, widget, filters }: { customer: Customer; widget: DashboardWidget; filters: DashboardFilters }) {
  if (widget.type === "report") return <ReportWidget customer={customer} definition={widget.config.definition ?? ""} filters={filters} title={widget.title} />;
  if (widget.type === "alerts") return <AlertsWidget customer={customer} category={(widget.config.category ?? "all") as "all" | IssueCategory} title={widget.title} />;
  return <SummaryWidget customer={customer} widget={widget} />;
}
