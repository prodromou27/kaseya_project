import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";

import { useConfirm } from "../../components/ConfirmDialog";
import { CommandBar } from "../../components/frame";
import { SelectCustomer } from "../../components/SelectCustomer";
import { QueryBoundary } from "../../components/States";
import { Badge, Field, Notice, PageHeader } from "../../components/ui";
import { api, describeError } from "../../lib/api";
import { useCustomers } from "../../lib/customerContext";
import {
  CAP, type Customer, type CustomDashboard, type DashboardFilters, type DashboardWidget, type DashboardWidgetSize, type Paginated,
  type ReportDefinitionRow,
} from "../../lib/types";
import { CATALOGUE, DashboardWidgetView, newWidget, SIZE_LABEL, SPAN, TYPE_LABEL, widgetTitle } from "./customWidgets";

type Facets = { group?: string[]; os?: string[]; sites?: { site_external_id: string; site_name: string }[] };
const TIME_RANGES: [string, string][] = [["", "Any time"], ["7", "Last 7 days"], ["30", "Last 30 days"], ["90", "Last 90 days"]];

/** Site, group and time range for the report widgets; the Operations widgets are always customer-wide. */
function FiltersBar({ customer, value, onChange }: { customer: Customer; value: DashboardFilters; onChange: (f: DashboardFilters) => void }) {
  const facets = useQuery({
    queryKey: ["assets", customer.id, "facets"],
    queryFn: ({ signal }) => api.get<Facets>(`/customers/${customer.id}/assets/facets/`, undefined, signal),
    staleTime: 300_000,
  });
  const fc = facets.data ?? {};
  const devices = value.device_filters ?? {};
  const setDevice = (key: "site" | "group", v: string) => {
    const next = Object.fromEntries(Object.entries({ ...devices, [key]: v }).filter(([, x]) => x));
    onChange({ ...value, device_filters: next });
  };
  return (
    <fieldset aria-label="Dashboard filters" className="mb-4 flex flex-wrap items-end gap-3 rounded-xl border border-slate-200 bg-white p-3 shadow-sm">
      <Field label="Site">{(id) => (
        <select id={id} className="input w-48" value={devices.site ?? ""} onChange={(e) => setDevice("site", e.target.value)}>
          <option value="">Any site</option>
          {(fc.sites ?? []).map((x) => <option key={x.site_external_id} value={x.site_external_id}>{x.site_name || x.site_external_id}</option>)}
        </select>)}</Field>
      <Field label="Group">{(id) => (
        <select id={id} className="input w-48" value={devices.group ?? ""} onChange={(e) => setDevice("group", e.target.value)}>
          <option value="">Any group</option>
          {(fc.group ?? []).map((g) => <option key={g} value={g}>{g}</option>)}
        </select>)}</Field>
      <Field label="Time range">{(id) => (
        <select id={id} className="input w-44" value={value.days ? String(value.days) : ""}
          onChange={(e) => {
            const next = { ...value };
            if (e.target.value) next.days = Number(e.target.value);
            else delete next.days;
            onChange(next);
          }}>
          {TIME_RANGES.map(([v, t]) => <option key={v} value={v}>{t}</option>)}
        </select>)}</Field>
      <p className="pb-2 text-xs text-slate-500">Applies to report widgets. Key figures, alerts and the other Operations widgets show the whole customer.</p>
    </fieldset>
  );
}

/** Drops empty device filters so an unchanged dashboard is saved exactly as it was loaded. */
function cleanFilters(f: DashboardFilters): DashboardFilters {
  const out: DashboardFilters = {};
  const devices = Object.fromEntries(Object.entries(f.device_filters ?? {}).filter(([, v]) => v));
  if (Object.keys(devices).length) out.device_filters = devices;
  if (f.days) out.days = f.days;
  return out;
}

function Catalogue({ defs, shared, onAdd }: { defs: ReportDefinitionRow[]; shared: boolean; onAdd: (w: DashboardWidget) => void }) {
  const reports = defs.filter((d) => d.report_type === "custom");
  return (
    <section aria-label="Widget catalogue" className="mb-4 rounded-xl border border-sky-200 bg-sky-50/40 p-3">
      <h2 className="mb-2 text-sm font-semibold text-slate-900">Add a widget</h2>
      <ul className="flex flex-wrap gap-2">
        {CATALOGUE.map((c) => (
          <li key={c.label}>
            <button type="button" className="btn-secondary" aria-label={`Add ${c.label}`} onClick={() => onAdd(newWidget(c))}>
              {c.label}{c.type === "kpi" ? <span className="ml-1 text-xs text-slate-500">(key figure)</span> : null}
            </button>
          </li>
        ))}
      </ul>
      <h3 className="mb-1 mt-3 text-xs font-semibold uppercase tracking-wide text-slate-500">Saved reports</h3>
      {reports.length ? (
        <ul className="flex flex-wrap gap-2">
          {reports.map((d) => {
            const blocked = shared && !d.shared;
            return (
              <li key={d.id}>
                <button type="button" className="btn-secondary" aria-label={`Add ${d.name}`} disabled={blocked}
                  title={blocked ? "A shared dashboard can only show shared reports. Share the report first." : undefined}
                  onClick={() => onAdd(newWidget({ label: d.name, type: "report", size: "m", config: { definition: d.id } }))}>
                  {d.name}{blocked ? <span className="ml-1 text-xs text-slate-500">(private)</span> : null}
                </button>
              </li>
            );
          })}
        </ul>
      ) : <p className="text-sm text-slate-500">No saved custom reports. Build one under <Link to="/reports?tab=builder&mode=custom" className="text-sky-800 underline">Reports</Link> and save it.</p>}
    </section>
  );
}

function EditCard({ widget, title, first, last, onChange, onMove, onRemove }: {
  widget: DashboardWidget; title: string; first: boolean; last: boolean;
  onChange: (w: DashboardWidget) => void; onMove: (delta: -1 | 1) => void; onRemove: () => void;
}) {
  return (
    <section aria-label={title} className="flex h-full flex-col gap-2 rounded-xl border border-dashed border-slate-300 bg-white p-3">
      <div>
        <h2 className="text-sm font-semibold text-slate-900">{title}</h2>
        <p className="text-xs text-slate-500">{TYPE_LABEL[widget.type]}</p>
      </div>
      <div className="flex flex-wrap items-end gap-2">
        {widget.type === "kpi" ? null : <Field label={`Title of ${title}`} hint="Leave empty for the default title.">{(id, h) => (
          <input id={id} aria-describedby={h} className="input w-56" maxLength={80} value={widget.title}
            onChange={(e) => onChange({ ...widget, title: e.target.value })} />)}</Field>}
        <Field label={`Size of ${title}`}>{(id) => (
          <select id={id} className="input w-44" value={widget.size} onChange={(e) => onChange({ ...widget, size: e.target.value as DashboardWidgetSize })}>
            {(Object.keys(SIZE_LABEL) as DashboardWidgetSize[]).map((s) => <option key={s} value={s}>{SIZE_LABEL[s]}</option>)}
          </select>)}</Field>
        <button type="button" className="btn-secondary" aria-label={`Move ${title} up`} disabled={first} onClick={() => onMove(-1)}>Up</button>
        <button type="button" className="btn-secondary" aria-label={`Move ${title} down`} disabled={last} onClick={() => onMove(1)}>Down</button>
        <button type="button" className="btn-secondary" aria-label={`Remove ${title}`} onClick={onRemove}>Remove</button>
      </div>
    </section>
  );
}

type Draft = { name: string; visibility: "private" | "shared"; widgets: DashboardWidget[] };

function Board({ customer, dashboard }: { customer: Customer; dashboard: CustomDashboard }) {
  const confirm = useConfirm();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const caps = customer.my_capabilities;
  const [filters, setFilters] = useState<DashboardFilters>(dashboard.filters ?? {});
  const [draft, setDraft] = useState<Draft | null>(null);
  const [adding, setAdding] = useState(false);
  const defs = useQuery({
    queryKey: ["report-definitions", customer.id],
    queryFn: ({ signal }) => api.get<Paginated<ReportDefinitionRow>>(`/customers/${customer.id}/report-definitions/`, { page_size: "200" }, signal),
    enabled: dashboard.can_edit && caps.includes(CAP.export),
    staleTime: 60_000,
  });
  const defList = defs.data?.results ?? [];
  const url = `/customers/${customer.id}/dashboards/${dashboard.id}/`;
  const refresh = (d: CustomDashboard) => {
    qc.setQueryData(["dashboard", customer.id, dashboard.id], d);
    void qc.invalidateQueries({ queryKey: ["dashboards", customer.id] });
  };
  const save = useMutation({
    mutationFn: (d: Draft) => api.patch<CustomDashboard>(url, { ...d, name: d.name.trim(), filters: cleanFilters(filters) }),
    onSuccess: (d) => { refresh(d); setDraft(null); setAdding(false); },
  });
  const pin = useMutation({
    mutationFn: (value: boolean) => api.post<CustomDashboard>(`${url}${value ? "pin" : "unpin"}/`),
    onSuccess: refresh,
  });
  const remove = useMutation({
    mutationFn: () => api.del<unknown>(url),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ["dashboards", customer.id] }); navigate("/dashboards"); },
  });

  const widgets = draft?.widgets ?? dashboard.widgets;
  const setWidgets = (next: DashboardWidget[]) => draft && setDraft({ ...draft, widgets: next });
  const move = (i: number, delta: -1 | 1) => {
    const next = [...widgets];
    const [w] = next.splice(i, 1);
    if (w) next.splice(i + delta, 0, w);
    setWidgets(next);
  };
  const canPin = caps.includes(CAP.dashboardsPin) && dashboard.visibility === "shared";

  return (
    <>
      <PageHeader title={dashboard.name}
        subtitle={<span className="flex flex-wrap items-center gap-2">
          <Link to="/dashboards" className="text-sky-800 hover:underline">All dashboards</Link>
          <span aria-hidden="true">·</span>
          {dashboard.visibility === "shared" ? <Badge tone="info">Shared with the team</Badge> : <Badge>Private</Badge>}
          {dashboard.pinned ? <Badge tone="good">Pinned</Badge> : null}
          {dashboard.is_mine ? null : <span className="text-slate-600">by {dashboard.owner_name}</span>}
        </span>}
        actions={draft ? undefined : (
          <CommandBar>
            {dashboard.can_edit ? <button type="button" className="btn-primary" onClick={() => setDraft({ name: dashboard.name, visibility: dashboard.visibility, widgets: dashboard.widgets })}>Edit dashboard</button> : null}
            {canPin && !dashboard.pinned ? <button type="button" className="btn-secondary" disabled={pin.isPending} onClick={() => pin.mutate(true)}>Pin for everyone</button> : null}
            {caps.includes(CAP.dashboardsPin) && dashboard.pinned ? <button type="button" className="btn-secondary" disabled={pin.isPending} onClick={() => pin.mutate(false)}>Unpin</button> : null}
            {dashboard.can_delete && !dashboard.can_edit ? <button type="button" className="btn-secondary text-red-700" disabled={remove.isPending}
              onClick={async () => { if (await confirm({ title: `Delete the dashboard "${dashboard.name}"?`, message: "Its owner has left. Everyone it is shared with loses it.", confirmLabel: "Delete dashboard", danger: true })) remove.mutate(); }}>Delete dashboard</button> : null}
          </CommandBar>
        )} />
      {pin.isError ? <Notice tone="bad">{describeError(pin.error)}</Notice> : null}
      {!draft && remove.isError ? <Notice tone="bad">{describeError(remove.error)}</Notice> : null}

      {draft ? (
        <section aria-label="Edit dashboard" className="mb-4 flex flex-wrap items-end gap-3 rounded-xl border border-slate-200 bg-white p-3 shadow-sm">
          <Field label="Dashboard name">{(id) => <input id={id} className="input w-64" maxLength={120} value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} />}</Field>
          <Field label="Who can see it" hint={draft.visibility === "private" && dashboard.pinned ? "Making it private also unpins it." : undefined}>{(id, h) => (
            <select id={id} aria-describedby={h} className="input w-52" value={draft.visibility} onChange={(e) => setDraft({ ...draft, visibility: e.target.value as Draft["visibility"] })}>
              <option value="private">Only me</option>
              <option value="shared">Everyone on the team</option>
            </select>)}</Field>
          <button type="button" className="btn-secondary" aria-expanded={adding} onClick={() => setAdding(!adding)}>Add a widget</button>
          <button type="button" className="btn-primary" disabled={save.isPending || !draft.name.trim()} onClick={() => save.mutate(draft)}>Save dashboard</button>
          <button type="button" className="btn-secondary" onClick={() => { setDraft(null); setAdding(false); save.reset(); }}>Cancel</button>
          {dashboard.can_delete ? (
            <button type="button" className="btn-secondary ml-auto text-red-700" disabled={remove.isPending}
              onClick={async () => { if (await confirm({ title: `Delete the dashboard "${dashboard.name}"?`, message: "Everyone it is shared with loses it.", confirmLabel: "Delete dashboard", danger: true })) remove.mutate(); }}>Delete dashboard</button>
          ) : null}
          {save.isError ? <div className="w-full"><Notice tone="bad">{describeError(save.error)}</Notice></div> : null}
          {remove.isError ? <div className="w-full"><Notice tone="bad">{describeError(remove.error)}</Notice></div> : null}
        </section>
      ) : null}
      {draft && adding ? <Catalogue defs={defList} shared={draft.visibility === "shared"} onAdd={(w) => setWidgets([...widgets, w])} /> : null}

      <FiltersBar customer={customer} value={filters} onChange={setFilters} />

      {widgets.length ? (
        <div className="grid grid-cols-12 gap-4">
          {widgets.map((w, i) => (
            <div key={w.id} className={SPAN[w.size]}>
              {draft ? (
                <EditCard widget={w} title={widgetTitle(w, defList)} first={i === 0} last={i === widgets.length - 1}
                  onChange={(n) => setWidgets(widgets.map((x) => (x.id === w.id ? n : x)))}
                  onMove={(d) => move(i, d)} onRemove={() => setWidgets(widgets.filter((x) => x.id !== w.id))} />
              ) : <DashboardWidgetView customer={customer} widget={w} filters={filters} />}
            </div>
          ))}
        </div>
      ) : (
        <p className="rounded-xl border border-slate-200 bg-white p-4 text-sm text-slate-600">
          This dashboard has no widgets yet.{dashboard.can_edit && !draft ? " Choose Edit dashboard to add some." : ""}
        </p>
      )}
    </>
  );
}

/** DSH-02: one custom dashboard: widgets in a 12-column grid, dashboard filters, and editing for its owner. */
export function CustomDashboardPage() {
  const { dashboardId = "" } = useParams();
  const { selected } = useCustomers();
  if (!selected) return <><PageHeader title="Dashboard" /><SelectCustomer>Choose the customer this dashboard belongs to.</SelectCustomer></>;
  return <Loaded key={`${selected.id}:${dashboardId}`} customer={selected} id={dashboardId} />;
}

function Loaded({ customer, id }: { customer: Customer; id: string }) {
  const query = useQuery({
    queryKey: ["dashboard", customer.id, id],
    queryFn: ({ signal }) => api.get<CustomDashboard>(`/customers/${customer.id}/dashboards/${id}/`, undefined, signal),
  });
  return <QueryBoundary query={query}>{(d) => <Board customer={customer} dashboard={d} />}</QueryBoundary>;
}
