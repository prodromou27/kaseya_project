import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { useRef, useState, type FormEvent, type ReactNode } from "react";

import { DataTable } from "../../components/DataTable";
import { EmptyState, QueryBoundary } from "../../components/States";
import { Tabs } from "../../components/Tabs";
import { Badge, Field, Notice, PageHeader, statusTone } from "../../components/ui";
import { api, describeError } from "../../lib/api";
import { useCustomers } from "../../lib/customerContext";
import { formatUtc } from "../../lib/format";
import {
  CAP,
  type Customer,
  type Paginated,
  type ReportDefinitionRow,
  type ReportRun,
  type ReportScheduleRow,
  type ReportTemplate,
} from "../../lib/types";
import { useUrlFilters } from "../../lib/useUrlFilters";
import { SelectCustomer } from "../../components/SelectCustomer";
import { AreaNav } from "../../components/AreaNav";
import { CustomReportBuilder } from "./CustomReportBuilder";
import { DeviceScopeSelect } from "../scopes/scopes";
import { cleanOptions, DEFAULT_OPTIONS, formatLabel, ReportCustomizer, type ReportOptions } from "./reportOptions";
import { ScopePicker } from "./ScopePicker";
import { LatestRun, RepeatReport, WEEKDAYS } from "./ReportFollowUp";


function useTemplates() {
  return useQuery({ queryKey: ["report-templates"], queryFn: () => api.get<ReportTemplate[]>("/report-templates/"), staleTime: 300_000 });
}

function allowedTemplates(templates: ReportTemplate[], customer: Customer) {
  return templates.filter((t) => !t.builder && t.required_capabilities.every((c) => customer.my_capabilities.includes(c)));
}

/** Human labels for the backend's allowlisted filter keys (unknown keys fall back to a tidied key). */
const FILTER_LABELS: Record<string, string> = {
  search: "Search", group: "Group", group_id: "Group ID", os: "Operating system", device_type: "Device type", site: "Site",
  organization: "Organisation", instance: "Integration", software_status: "Software status", offline: "Offline only",
  offline_days: "Offline for at least (days)", stale_days: "Stale for at least (days)", only_stale: "Stale only",
  ordering: "Sort by", asset_ids: "Device IDs (comma separated)", asset: "Device", available_status: "Availability",
  severity: "Severity", kb: "KB article", product: "Product", state: "State", status: "Status", patch_state: "Patch state",
  kind: "Kind", field: "Field", since: "From (date)", until: "To (date)", priority: "Priority", drift: "Drift",
  title: "Title", outcome: "Outcome", action_prefix: "Action", requested_by: "Requested by",
  owner_group: "Server owner group", attention_only: "Only servers needing attention",
  include_microsoft: "Include Microsoft and Windows components",
};
const filterLabel = (name: string) => FILTER_LABELS[name] ?? name.charAt(0).toUpperCase() + name.slice(1).replace(/_/g, " ");

/** Renders inputs for a template's code-defined, allowlisted filters. */
function OwnerGroupSelect({ id, customer, value, onChange }: { id: string; customer: Customer; value: string; onChange: (v: string) => void }) {
  const groups = useQuery({
    queryKey: ["server-owner-groups", customer.id],
    queryFn: ({ signal }) => api.get<{ id: string; name: string }[]>(`/customers/${customer.id}/server-owner-groups/`, undefined, signal),
  });
  return (
    <select id={id} className="input" value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">All owners</option>
      <option value="none">Servers without an owner</option>
      {(groups.data ?? []).map((g) => <option key={g.id} value={g.id}>{g.name}</option>)}
    </select>
  );
}

function FilterInputs({ template, value, onChange, customer }: { template: ReportTemplate; value: Record<string, string>; onChange: (v: Record<string, string>) => void; customer: Customer }) {
  const scoped = "site" in template.filters || "group_id" in template.filters;
  const withDeviceScope = "device_scope" in template.filters;
  // Site / group / device scope are picked from lists (with their VSA instance) instead of typed IDs.
  const entries = Object.entries(template.filters).filter(([name]) => name !== "device_scope" && (!scoped || !["site", "group_id", "instance"].includes(name)));
  if (entries.length === 0 && !scoped && !withDeviceScope) return <p className="text-xs text-slate-500">This report has no filters.</p>;
  const active = entries.filter(([name]) => (value[name] ?? "") !== "").length;
  return (
    <details className="rounded-lg border border-slate-200 bg-slate-50/60 px-3 py-2">
      <summary className="cursor-pointer text-sm font-medium text-slate-700">
        Filters <span className="font-normal text-slate-500">({active ? `${active} set` : "optional, all devices by default"})</span>
      </summary>
    <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      {scoped ? (
        <ScopePicker customer={customer} withDeviceScope={withDeviceScope} value={{ site: value.site ?? "", group_id: value.group_id ?? "", instance: value.instance ?? "", device_scope: value.device_scope ?? "" }}
          onChange={(next) => onChange({ ...value, ...next })} />
      ) : withDeviceScope ? (
        <DeviceScopeSelect label="Device scope" customer={customer} value={value.device_scope ?? ""} onChange={(device_scope) => onChange({ ...value, device_scope })} />
      ) : null}
      {entries.map(([name, f]) => (
        <Field key={name} label={filterLabel(name)}>
          {(id) => name === "owner_group" ? (
            <OwnerGroupSelect id={id} customer={customer} value={value[name] ?? ""} onChange={(v) => onChange({ ...value, [name]: v })} />
          ) : f.choices ? (
            <select id={id} className="input" value={value[name] ?? ""} onChange={(e) => onChange({ ...value, [name]: e.target.value })}>
              <option value="">Any</option>
              {f.choices.map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
          ) : f.type === "BooleanField" ? (
            <select id={id} className="input" value={value[name] ?? ""} onChange={(e) => onChange({ ...value, [name]: e.target.value })}>
              <option value="">Default</option><option value="true">Yes</option><option value="false">No</option>
            </select>
          ) : (
            <input id={id} className="input w-full" maxLength={name === "asset_ids" ? 19000 : 100} value={value[name] ?? ""}
                   inputMode={f.type === "IntegerField" ? "numeric" : undefined}
                   onChange={(e) => onChange({ ...value, [name]: e.target.value })} />
          )}
        </Field>
      ))}
    </div>
    </details>
  );
}

function clean(filters: Record<string, string>): Record<string, string | boolean | number> {
  const out: Record<string, string | boolean | number> = {};
  for (const [k, v] of Object.entries(filters)) {
    if (v === "") continue;
    out[k] = v === "true" ? true : v === "false" ? false : /^\d+$/.test(v) && k.endsWith("_days") ? Number(v) : v;
  }
  return out;
}

/** Reports grouped by subject for the gallery; a report not listed here shows under "Other". */
const REPORT_GROUPS: { label: string; keys: string[] }[] = [
  { label: "Overview", keys: ["customer_scorecard", "custom", "customer_audit_log"] },
  { label: "Devices", keys: ["asset_inventory", "stale_devices", "agent_health", "disk_hardware", "security_observations",
    "inventory_changes", "device_notifications", "group_network", "server_owner_patching"] },
  { label: "Patching", keys: ["patch_status", "patch_policy_status", "patch_policy_coverage", "patch_failures", "os_updates", "os_update_coverage"] },
  { label: "Software", keys: ["installed_programs_summary", "installed_programs", "software_compliance", "software_distribution", "lifecycle"] },
];

/** "Asset inventory (RPT-01)", "Agent health (R09)" -> the name only: the internal code is not useful in the gallery. */
const reportName = (title: string) => title.replace(/\s*\((?:RPT-|R)\d+[\w-]*\)\s*$/, "");

/** Every report as a card with what it contains, grouped by subject; picking one fills the form below. */
function ReportGallery({ templates, value, onPick }: { templates: ReportTemplate[]; value: string; onPick: (key: string) => void }) {
  const known = new Set(REPORT_GROUPS.flatMap((g) => g.keys));
  const groups = [
    ...REPORT_GROUPS.map((g) => ({ label: g.label, items: g.keys.map((k) => templates.find((t) => t.key === k)).filter((t): t is ReportTemplate => Boolean(t)) })),
    { label: "Other", items: templates.filter((t) => !known.has(t.key)) },
  ].filter((g) => g.items.length);
  return (
    <section aria-label="Choose a report" className="space-y-3">
      {groups.map((g) => (
        <div key={g.label}>
          <h3 className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-slate-500">{g.label}</h3>
          <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-4">
            {g.items.map((t) => (
              <button key={t.key} type="button" aria-pressed={t.key === value} onClick={() => onPick(t.key)}
                title={t.description} className={`flex flex-col items-start justify-start rounded-lg border bg-white p-3 text-left shadow-card transition-colors hover:border-sky-400 focus-visible:ring-2 focus-visible:ring-sky-500 ${t.key === value ? "border-sky-500 ring-1 ring-sky-500" : "border-slate-200"}`}>
                <span className="block text-sm font-medium text-slate-900">{reportName(t.title)}</span>
                <span className="mt-0.5 line-clamp-3 text-xs text-slate-500">{t.description}</span>
                <span className="mt-auto block pt-1.5 text-[11px] text-slate-500">{t.formats.map(formatLabel).join(" · ")}</span>
              </button>
            ))}
          </div>
        </div>
      ))}
    </section>
  );
}

function NewReport({ customer, templates, onOpenBuilder }: { customer: Customer; templates: ReportTemplate[]; onOpenBuilder: (spec: Record<string, unknown>, key: string) => void }) {
  const queryClient = useQueryClient();
  const [key, setKey] = useState(templates.find((template) => template.key === "asset_inventory")?.key ?? templates[0]?.key ?? "");
  const [format, setFormat] = useState("csv");
  const [filters, setFilters] = useState<Record<string, string>>({});
  const [options, setOptions] = useState<ReportOptions>(DEFAULT_OPTIONS);
  const [runId, setRunId] = useState<string | null>(null);
  const formRef = useRef<HTMLFormElement>(null);
  const template = templates.find((t) => t.key === key);
  const request = useMutation({
    mutationFn: () => api.post<ReportRun>(`/customers/${customer.id}/reports/`, { report_type: key, format, filters: clean(filters), options: cleanOptions(options) }),
    onSuccess: (run) => { setRunId(run.id); void queryClient.invalidateQueries({ queryKey: ["reports", customer.id] }); },
  });
  if (!template) return <EmptyState title="No report templates are available to you for this customer." />;
  const submit = (e: FormEvent) => { e.preventDefault(); request.mutate(); };
  const pick = (next: string) => {
    setKey(next); setFilters({}); setOptions(DEFAULT_OPTIONS);
    const formats = templates.find((t) => t.key === next)?.formats ?? [];
    if (!formats.includes(format) && formats[0]) setFormat(formats[0]);
  };
  // RPT-FOCUS: a template card sits far above the form; bring the form into view and focus its Report field.
  const pickCard = (next: string) => {
    pick(next);
    const form = formRef.current;
    form?.scrollIntoView?.({ block: "start" });
    form?.querySelector("select")?.focus({ preventScroll: true });
  };
  return (
    <div className="space-y-4">
    <ReportGallery templates={templates} value={key} onPick={pickCard} />
    <form ref={formRef} onSubmit={submit} aria-label="New report" className="space-y-4 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Report">{(id) => (
          <select id={id} className="input w-72" value={key} onChange={(e) => pick(e.target.value)}>
            {templates.map((t) => <option key={t.key} value={t.key}>{t.title}</option>)}
          </select>)}</Field>
        <Field label="Format">{(id) => (
          <select id={id} className="input" value={format} onChange={(e) => setFormat(e.target.value)}>
            {template.formats.map((f) => <option key={f} value={f}>{formatLabel(f)}</option>)}
          </select>)}</Field>
      </div>
      <p className="text-xs text-slate-600">{template.description} {template.limitations ? <em>Limitations: {template.limitations}</em> : null}</p>
      <FilterInputs template={template} value={filters} onChange={setFilters} customer={customer} />
      <ReportCustomizer format={format} columns={template.columns} sections={template.sections ?? []} value={options} onChange={setOptions} />
      <div className="flex flex-wrap items-center gap-2">
        <button type="submit" className="btn-primary" disabled={request.isPending}>Generate</button>
        {template.builder_preset ? (
          <button type="button" className="btn-secondary" onClick={() => onOpenBuilder(template.builder_preset ?? {}, template.key)}>Open in the report builder</button>
        ) : null}
        {request.isError ? <span role="alert" className="text-sm text-red-700">{describeError(request.error)}</span> : null}
        {runId ? <LatestRun key={runId} runId={runId} /> : null}
      </div>
    </form>
    <RepeatReport key={key} customer={customer} body={{ report_type: key, format, filters: clean(filters), options: cleanOptions(options) }} defaultName={`${template.title} (${customer.code})`} />
    </div>
  );
}

function RunHistory({ customer }: { customer: Customer }) {
  const { page, setPage } = useUrlFilters({});
  const queryClient = useQueryClient();
  const key = ["reports", customer.id];
  const query = useQuery({
    queryKey: [...key, page],
    queryFn: ({ signal }) => api.get<Paginated<ReportRun>>(`/customers/${customer.id}/reports/`, { page }, signal),
    refetchInterval: (q) => (q.state.data?.results.some((r) => r.state === "queued" || r.state === "running") ? 2000 : false),
  });
  const regenerate = useMutation({
    mutationFn: (id: string) => api.post<ReportRun>(`/reports/${id}/regenerate/`),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: key }),
  });
  const columns: ColumnDef<ReportRun, unknown>[] = [
    { header: "Requested", cell: ({ row }) => formatUtc(row.original.created_at) },
    { header: "Report", cell: ({ row }) => <span>{row.original.title ?? row.original.report_type}{row.original.regenerated_from ? <span className="ml-1"><Badge tone="info">regenerated</Badge></span> : null}</span> },
    { header: "Format", cell: ({ row }) => formatLabel(row.original.format) },
    { header: "By", accessorKey: "requested_by" },
    { header: "State", cell: ({ row }) => <span><Badge tone={statusTone[row.original.state]}>{row.original.state}</Badge>{row.original.error_code ? <span className="ml-1 text-xs text-red-700">{row.original.error_code}</span> : null}</span> },
    { header: "Rows", cell: ({ row }) => row.original.row_count ?? "—" },
    { header: "Data basis", cell: ({ row }) => <Badge tone="neutral">{row.original.data_basis}</Badge> },
    { header: "File", cell: ({ row }) => (
      <span className="flex gap-2">
        {row.original.download_available
          ? <a className="text-sky-800 underline" href={`/api/v1/reports/${row.original.id}/download/`}>Download</a>
          : <span className="text-xs text-slate-500">{row.original.state === "completed" ? "Expired" : "—"}</span>}
        {row.original.state === "completed" && row.original.report_type !== "customer_audit_log" ? (
          <button type="button" className="text-xs text-sky-800 underline" onClick={() => regenerate.mutate(row.original.id)}
                  title="Re-create from the same pinned data snapshot">Regenerate</button>
        ) : null}
      </span>) },
  ];
  return (
    <>
      {regenerate.isError ? <p role="alert" className="text-sm text-red-700">{describeError(regenerate.error)}</p> : null}
      <QueryBoundary query={query}>
        {(data) => <DataTable caption={`${customer.code} reports`} columns={columns} rows={data.results} total={data.count} page={page} onPageChange={setPage} getRowId={(r) => r.id} emptyTitle="No reports generated yet." />}
      </QueryBoundary>
    </>
  );
}

function ScheduleForm({ customer, definition }: { customer: Customer; definition: ReportDefinitionRow }) {
  const queryClient = useQueryClient();
  const [frequency, setFrequency] = useState("weekly");
  const [time, setTime] = useState("07:00");
  const [weekday, setWeekday] = useState("0");
  const [dom, setDom] = useState("1");
  const [tz, setTz] = useState(Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC");
  const [recipients, setRecipients] = useState("");
  const create = useMutation({
    mutationFn: () => api.post(`/customers/${customer.id}/report-schedules/`, {
      definition: definition.id, frequency, time_of_day: time, timezone: tz,
      weekday: frequency === "weekly" ? Number(weekday) : null, day_of_month: frequency === "monthly" ? Number(dom) : null,
      recipients: recipients.split(",").map((r) => r.trim()).filter(Boolean),
    }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["report-schedules", customer.id] }),
  });
  return (
    <form aria-label={`Schedule ${definition.name}`} className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); create.mutate(); }}>
      <Field label="Frequency">{(id) => <select id={id} className="input" value={frequency} onChange={(e) => setFrequency(e.target.value)}>
        <option value="daily">Daily</option><option value="weekly">Weekly</option><option value="monthly">Monthly</option></select>}</Field>
      {frequency === "weekly" ? <Field label="Day">{(id) => <select id={id} className="input" value={weekday} onChange={(e) => setWeekday(e.target.value)}>
        {WEEKDAYS.map((d, i) => <option key={d} value={i}>{d}</option>)}</select>}</Field> : null}
      {frequency === "monthly" ? <Field label="Day of month">{(id) => <input id={id} className="input w-16" type="number" min={1} max={28} value={dom} onChange={(e) => setDom(e.target.value)} />}</Field> : null}
      <Field label="Time">{(id) => <input id={id} className="input" type="time" value={time} onChange={(e) => setTime(e.target.value)} />}</Field>
      <Field label="Timezone (IANA)">{(id) => <input id={id} className="input w-40" value={tz} onChange={(e) => setTz(e.target.value)} />}</Field>
      <Field label="Recipients (emails, in-portal)">{(id) => <input id={id} className="input w-64" value={recipients} onChange={(e) => setRecipients(e.target.value)} />}</Field>
      <button type="submit" className="btn-secondary" disabled={create.isPending}>Add schedule</button>
      {create.isError ? <span role="alert" className="w-full text-sm text-red-700">{describeError(create.error)}</span> : null}
    </form>
  );
}

function Definitions({ customer }: { customer: Customer }) {
  const queryClient = useQueryClient();
  const defs = useQuery({ queryKey: ["report-definitions", customer.id], queryFn: () => api.get<Paginated<ReportDefinitionRow>>(`/customers/${customer.id}/report-definitions/`) });
  const schedules = useQuery({ queryKey: ["report-schedules", customer.id], queryFn: () => api.get<Paginated<ReportScheduleRow>>(`/customers/${customer.id}/report-schedules/`) });
  const remove = useMutation({
    mutationFn: (id: string) => api.del(`/customers/${customer.id}/report-schedules/${id}/`),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["report-schedules", customer.id] }),
  });
  return (
    <div className="space-y-4">
      <Notice tone="info">
        Scheduled reports are generated by the portal and delivered <strong>in-portal only</strong> (no e-mail until
        approved, DEC-09). Owner and recipients are re-authorised at every run; anyone who has lost access is dropped.
      </Notice>
      <QueryBoundary query={defs} isEmpty={(d) => d.results.length === 0}
        empty={<EmptyState title="No saved report definitions.">Use “Send this report regularly” on the New report tab.</EmptyState>}>
        {(d) => (
          <ul className="space-y-3">
            {d.results.filter((def) => def.is_mine !== false).map((def) => (
              <li key={def.id} className="rounded border border-slate-200 bg-white p-3">
                <div className="mb-2 text-sm"><strong>{def.name}</strong> · {def.report_type} · {formatLabel(def.format)}
                  {Object.keys(def.filters).length ? <code className="ml-2 text-xs">{JSON.stringify(def.filters)}</code> : null}</div>
                <ul className="mb-2 space-y-1 text-xs">
                  {(schedules.data?.results ?? []).filter((s) => s.definition === def.id).map((s) => (
                    <li key={s.id} className="flex flex-wrap items-center gap-2">
                      <Badge tone={s.enabled ? "good" : "neutral"}>{s.enabled ? "enabled" : "disabled"}</Badge>
                      {s.frequency} at {s.time_of_day.slice(0, 5)} {s.timezone}
                      {s.weekday !== null ? ` on ${WEEKDAYS[s.weekday]}` : ""}{s.day_of_month ? ` on day ${s.day_of_month}` : ""}
                      · next {formatUtc(s.next_run_at)} · recipients: {s.recipient_emails.join(", ") || "owner only"}
                      {s.enabled ? <button type="button" className="text-red-700 underline" onClick={() => remove.mutate(s.id)}>Remove</button> : null}
                    </li>
                  ))}
                </ul>
                <ScheduleForm customer={customer} definition={def} />
              </li>
            ))}
          </ul>
        )}
      </QueryBoundary>
    </div>
  );
}

function Inbox() {
  const query = useQuery({ queryKey: ["report-inbox"], queryFn: () => api.get<ReportRun[]>("/reports/inbox/") });
  return (
    <QueryBoundary query={query}>
      {(runs) => <DataTable caption="Scheduled reports delivered to me" rows={runs} getRowId={(r) => r.id}
        emptyTitle="No scheduled reports have been delivered to you."
        columns={[
          { header: "Generated", cell: ({ row }) => formatUtc(row.original.completed_at ?? row.original.created_at) },
          { header: "Customer", accessorKey: "customer_code" },
          { header: "Report", cell: ({ row }) => row.original.title ?? row.original.report_type },
          { header: "Format", cell: ({ row }) => formatLabel(row.original.format) },
          { header: "File", cell: ({ row }) => row.original.download_available
              ? <a className="text-sky-800 underline" href={`/api/v1/reports/${row.original.id}/download/`}>Download</a>
              : <span className="text-xs text-slate-500">{row.original.state}</span> },
        ]} />}
    </QueryBoundary>
  );
}

function SavedReports({ customer, onOpen }: { customer: Customer; onOpen: (spec: Record<string, unknown>, key: string) => void }) {
  const qc = useQueryClient();
  const defs = useQuery({ queryKey: ["report-definitions", customer.id], queryFn: () => api.get<Paginated<ReportDefinitionRow>>(`/customers/${customer.id}/report-definitions/`) });
  const done = () => void qc.invalidateQueries({ queryKey: ["report-definitions", customer.id] });
  const share = useMutation({ mutationFn: (d: ReportDefinitionRow) => api.patch(`/customers/${customer.id}/report-definitions/${d.id}/`, { shared: !d.shared }), onSuccess: done });
  const remove = useMutation({ mutationFn: (d: ReportDefinitionRow) => api.del(`/customers/${customer.id}/report-definitions/${d.id}/`), onSuccess: done });
  const columns: ColumnDef<ReportDefinitionRow, unknown>[] = [
    { header: "Name", accessorKey: "name" },
    { header: "Report", cell: ({ row }) => row.original.report_type === "custom" ? `Custom: ${String(row.original.filters.source ?? "")}` : row.original.report_type },
    { header: "Visibility", cell: ({ row }) => <Badge tone={row.original.shared ? "info" : "neutral"}>{row.original.shared ? "Shared" : "Private"}</Badge> },
    { header: "Owner", cell: ({ row }) => row.original.is_mine ? "You" : row.original.owner },
    { header: "Actions", cell: ({ row }) => {
      const d = row.original;
      return (
        <span className="flex flex-wrap gap-2 text-xs">
          {d.report_type === "custom" ? <button type="button" className="text-sky-800 underline" onClick={() => onOpen(d.filters, d.id)}>Open in builder</button> : null}
          {d.is_mine && d.report_type === "custom" ? <button type="button" className="text-sky-800 underline" onClick={() => share.mutate(d)}>{d.shared ? "Stop sharing" : "Share with the team"}</button> : null}
          {d.can_delete ? <button type="button" className="text-red-700 underline" aria-label={`Delete ${d.name}`} onClick={() => remove.mutate(d)}>Delete</button> : null}
        </span>
      );
    } },
  ];
  return (
    <div className="space-y-3">
      <p className="text-sm text-slate-600">Your reports and the reports your team shared. Only the owner can change or delete a report; a report whose owner has left can be deleted by a Reports approver. Saved custom reports can be added to a dashboard.</p>
      {[share, remove].map((m, i) => m.isError ? <p key={i} role="alert" className="text-sm text-red-700">{describeError(m.error)}</p> : null)}
      <QueryBoundary query={defs}>
        {(d) => <DataTable caption="Saved reports" columns={columns} rows={d.results} getRowId={(r) => r.id}
          emptyTitle="No saved reports yet. Build one and press Save report." />}
      </QueryBoundary>
    </div>
  );
}

const LEGACY_TAB: Record<string, string> = { new: "builder", custom: "builder", history: "downloads", inbox: "downloads", scheduled: "schedules" };
const REPORT_TABS = new Set(["builder", "saved", "schedules", "downloads"]);
/** The page a tab value opens; an unknown value opens the Report builder. */
const reportTab = (raw: string) => { const t = LEGACY_TAB[raw] ?? raw; return REPORT_TABS.has(t) ? t : "builder"; };
const pageIs = (tab: string) => (pathname: string, params: URLSearchParams) =>
  pathname === "/reports" && reportTab(params.get("tab") ?? "") === tab;

/** RPB-04: Reports area pages (spec §5): Report builder · Saved reports · Schedules · Downloads. */
export function ReportsNav() {
  return <AreaNav label="Report pages" pages={[
    { to: "/reports", label: "Report builder", match: pageIs("builder") },
    { to: "/reports?tab=saved", label: "Saved reports", match: pageIs("saved") },
    { to: "/reports?tab=schedules", label: "Schedules", match: pageIs("schedules") },
    { to: "/reports?tab=downloads", label: "Downloads", match: pageIs("downloads") },
  ]} />;
}

export function ReportsPage() {
  const { selected } = useCustomers();
  const templates = useTemplates();
  const { filters: { tab: raw, mode: rawMode }, update } = useUrlFilters({ tab: "builder", mode: "" });
  const tab = reportTab(raw);
  const mode = rawMode || (raw === "custom" ? "custom" : "templates");
  const [initial, setInitial] = useState<{ spec: Record<string, unknown>; key: string } | null>(null);
  // Each "Open in builder" starts from the chosen report; edits after that survive leaving the builder.
  const openBuilder = (spec: Record<string, unknown>, key: string) => { setInitial({ spec, key: `${key}:${Date.now()}` }); update({ tab: "builder", mode: "custom" }); };
  const canExport = selected?.my_capabilities.includes(CAP.export) ?? false;
  const gate = (content: (c: Customer) => ReactNode) => !selected ? <SelectCustomer>Reports are generated for exactly one customer.</SelectCustomer>
    : !canExport ? <EmptyState title="You do not have export permission for this customer." /> : content(selected);
  return (
    <>
      <PageHeader title="Reports" subtitle={selected ? `${selected.code} — ${selected.name}` : undefined} />
      <ReportsNav />
      {tab === "saved" ? gate((c) => <SavedReports key={c.id} customer={c} onOpen={openBuilder} />)
        : tab === "schedules" ? gate((c) => <Definitions key={c.id} customer={c} />)
        : tab === "downloads" ? (
          <div className="space-y-6">
            {selected && canExport ? <section aria-label="Generated reports"><RunHistory key={selected.id} customer={selected} /></section> : null}
            <section aria-label="Delivered to me" className="space-y-2"><h2 className="text-sm font-semibold text-slate-900">Delivered to me</h2><Inbox /></section>
          </div>
        ) : gate((c) => (
          <Tabs label="Report builder" active={mode} onChange={(m) => update({ tab: "builder", mode: m })} tabs={[
            { id: "templates", label: "Templates", content: <QueryBoundary query={templates}>{(t) => <NewReport key={c.id} customer={c} templates={allowedTemplates(t, c)} onOpenBuilder={openBuilder} />}</QueryBoundary> },
            { id: "custom", label: "Build your own", content: <CustomReportBuilder customer={c} initial={initial?.spec} initialKey={initial?.key} /> },
          ]} />
        ))}
    </>
  );
}
