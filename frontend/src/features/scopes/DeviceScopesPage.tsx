import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { Link } from "react-router";

import { useConfirm } from "../../components/ConfirmDialog";
import { SelectCustomer } from "../../components/SelectCustomer";
import { EmptyState, QueryBoundary } from "../../components/States";
import { Badge, Field, Notice, PageHeader, type Tone } from "../../components/ui";
import { api, describeError } from "../../lib/api";
import { useCustomers } from "../../lib/customerContext";
import { CAP, type Customer } from "../../lib/types";
import { formatUtc } from "../../lib/format";
import { useDebouncedValue } from "../../lib/useDebouncedValue";
import { useUrlFilters } from "../../lib/useUrlFilters";
import { CustomFieldCondition, NO_CONDITION } from "../customfields/CustomFieldCondition";
import { EMPTY_CRITERIA, SYSTEM_TYPES, useDeviceScopes, type DeviceScope, type ScopeCriteria, type ScopePatchStatus, type VsaRule } from "./scopes";
import { DevicesNav } from "../devices/DevicesNav";

type SiteFacet = { generation__integration_instance_id: string; site_external_id: string; site_name: string };
type GroupFacet = { generation__integration_instance_id: string; group_external_id: string; group_name: string; site_name: string };
type Facets = { tag?: string[]; sites?: SiteFacet[]; groups?: GroupFacet[] };

const STATUS_TONE: Record<string, Tone> = { Failed: "bad", Pending: "warn", "Up to date": "good", "Not reported": "neutral" };
const STATUS_HINT: Record<string, string> = {
  Failed: "patch failure alert",
  Pending: "approved updates waiting",
  "Up to date": "nothing pending",
  "Not reported": "no update data",
};

function useFacets(customer: Customer) {
  return useQuery({
    queryKey: ["assets", customer.id, "facets"],
    queryFn: ({ signal }) => api.get<Facets>(`/customers/${customer.id}/assets/facets/`, undefined, signal),
  });
}

/** VSA X rules as VSA X reports them (other customers' IDs and custom-field values are not shown). */
function describeVsaRules(rules: VsaRule[]): string[] {
  const groups = new Map<string, string[]>();
  for (const r of rules) {
    const value = r.type.toLowerCase().includes("custom") ? "(rule)" : r.label || r.identifier || "another customer's";
    groups.set(r.type, [...(groups.get(r.type) ?? []), value]);
  }
  return [...groups].map(([type, values]) => `${type}: ${values.join(", ")}`);
}

/** One line per filled-in section, in VSA X's words. */
function describeCriteria(c: ScopeCriteria, facets: Facets): string[] {
  const site = (id: string) => facets.sites?.find((s) => s.site_external_id === id)?.site_name || id;
  const group = (id: string) => facets.groups?.find((g) => g.group_external_id === id)?.group_name || id;
  const out: string[] = [];
  if (c.tags.length) out.push(`Tags (${c.tags_match_all ? "all" : "any"}): ${c.tags.join(", ")}`);
  if (c.system_types.length) out.push(`System type: ${c.system_types.map((t) => SYSTEM_TYPES.find(([v]) => v === t)?.[1] ?? t).join(", ")}`);
  if (c.description_contains.length) out.push(`Name or description contains: ${c.description_contains.join(", ")}`);
  if (c.custom_fields.length) {
    out.push(`Custom fields (${c.custom_fields_match_all ? "all" : "any"}): ${c.custom_fields.map((r) => `${r.field} ${r.state.replace(/_/g, " ")}${r.value ? ` ${r.value}` : ""}`).join("; ")}`);
  }
  const context = [...c.sites.map((s) => `site ${site(s)}`), ...c.groups.map((g) => `group ${group(g)}`)];
  if (context.length) out.push(`Context: ${context.join(", ")}`);
  return out;
}

function Stat({ label, value, tone, hint }: { label: string; value: ReactNode; tone?: Tone; hint?: string }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white px-3 py-2.5 shadow-card">
      <div className="flex items-center gap-1.5 text-xs font-medium text-slate-600">
        {tone ? <span aria-hidden className={`inline-block h-2 w-2 rounded-full ${{ bad: "bg-red-500", warn: "bg-amber-500", good: "bg-emerald-500", neutral: "bg-slate-400", info: "bg-sky-500" }[tone]}`} /> : null}
        {label}
      </div>
      <div className="text-2xl font-semibold tabular-nums tracking-tight text-slate-900">{value}</div>
      {hint ? <div className="truncate text-xs text-slate-500" title={hint}>{hint}</div> : null}
    </div>
  );
}

function PatchStatus({ customer, scope }: { customer: Customer; scope: DeviceScope }) {
  const status = useQuery({
    queryKey: ["device-scopes", customer.id, scope.id, "patch-status", scope.updated_at],
    queryFn: ({ signal }) => api.get<ScopePatchStatus>(`/customers/${customer.id}/device-scopes/${scope.id}/patch-status/`, undefined, signal),
  });
  const q = `device_scope=${scope.id}`;
  return (
    <QueryBoundary query={status}>
      {(s) => (
        <section aria-label={`Patch status of ${scope.name}`} className="space-y-3">
          <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-5">
            <Stat label="Devices" value={s.devices} hint={s.compliance_pct === null ? "no update data yet" : `${s.compliance_pct}% up to date`} />
            {(["Failed", "Pending", "Up to date", "Not reported"] as const).map((k) => (
              <Stat key={k} label={k} value={s.by_status[k]} tone={STATUS_TONE[k]} hint={STATUS_HINT[k]} />
            ))}
          </div>
          {s.devices ? (
            <div className="flex h-2.5 w-full gap-0.5 overflow-hidden rounded-full" role="img"
              aria-label={(["Failed", "Pending", "Up to date", "Not reported"] as const).map((k) => `${k} ${s.by_status[k]}`).join(", ")}>
              {(["Failed", "Pending", "Up to date", "Not reported"] as const).filter((k) => s.by_status[k]).map((k) => (
                <span key={k} className={{ Failed: "bg-red-500", Pending: "bg-amber-400", "Up to date": "bg-emerald-500", "Not reported": "bg-slate-300" }[k]}
                  style={{ width: `${(100 * s.by_status[k]) / s.devices}%` }} title={`${k}: ${s.by_status[k]}`} />
              ))}
            </div>
          ) : null}
          <p className="text-sm text-slate-700">
            <strong className="tabular-nums">{s.updates_pending}</strong> approved OS updates pending (<strong className="tabular-nums">{s.pending_critical}</strong> critical) ·{" "}
            <strong className="tabular-nums">{s.patch_failures}</strong> patch failures · <strong className="tabular-nums">{s.third_party_outdated}</strong> outdated third-party programs
            {s.updates_optional ? <> · <strong className="tabular-nums">{s.updates_optional}</strong> optional OS updates</> : null}
          </p>
          <p className="text-xs text-slate-500">
            Pending = OS updates the device&apos;s patch policy approves (Critical and Important when unknown) are waiting.
            Optional updates and outdated third-party programs are shown but do not make a device Pending.
          </p>
          <div className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
            <Link className="text-sky-800 underline" to={`/assets?${q}`}>Open the devices</Link>
            <Link className="text-sky-800 underline" to={`/assets?${q}&missing_updates=any`}>Devices with missing updates</Link>
            <Link className="text-sky-800 underline" to={`/patching/errors?view=list&${q}`}>Patch failures</Link>
            <Link className="text-sky-800 underline" to={`/patch-policies?tab=report&${q}`}>Full patch report</Link>
          </div>
          {s.attention.length ? (
            <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-card">
              <table className="w-full text-sm">
                <caption className="px-3 pt-2 text-left text-xs font-semibold uppercase tracking-wide text-slate-500">Needs attention <span className="font-normal normal-case">(failed first, then most critical pending; up to 15)</span></caption>
                <thead className="text-left text-xs text-slate-500">
                  <tr><th className="px-3 py-1.5">Device</th><th className="px-3 py-1.5">Status</th><th className="px-3 py-1.5 text-right">Pending</th>
                    <th className="px-3 py-1.5 text-right">Critical</th><th className="px-3 py-1.5 text-right">Failures</th><th className="px-3 py-1.5">Patch policy</th></tr>
                </thead>
                <tbody>
                  {s.attention.map((a) => (
                    <tr key={a.hostname} className="border-t border-slate-100">
                      <td className="px-3 py-1.5 font-medium">{a.hostname}</td>
                      <td className="px-3 py-1.5"><Badge tone={STATUS_TONE[a.status]}>{a.status}</Badge></td>
                      <td className="px-3 py-1.5 text-right tabular-nums">{a.pending}</td>
                      <td className="px-3 py-1.5 text-right tabular-nums">{a.critical}</td>
                      <td className="px-3 py-1.5 text-right tabular-nums">{a.failures}</td>
                      <td className="px-3 py-1.5 text-xs">{a.patch_policy || "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : s.devices ? <p className="text-sm text-emerald-800">No device in this scope has a failed or pending patch.</p> : null}
        </section>
      )}
    </QueryBoundary>
  );
}

function Checks({ legend, options, value, onChange }: { legend: string; options: [string, string][]; value: string[]; onChange: (v: string[]) => void }) {
  return (
    <fieldset>
      <legend className="sr-only">{legend}</legend>
      <div className="flex max-h-40 flex-wrap gap-x-4 gap-y-1 overflow-y-auto">
        {options.map(([v, label]) => (
          <label key={v} className="inline-flex items-center gap-1.5 text-sm">
            <input type="checkbox" checked={value.includes(v)} onChange={(e) => onChange(e.target.checked ? [...value, v] : value.filter((x) => x !== v))} />
            {label}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

function Section({ title, hint, children, matchAll }: { title: string; hint?: string; children: ReactNode; matchAll?: { value: boolean; onChange: (v: boolean) => void } }) {
  return (
    <div className="rounded-lg border border-slate-200 p-3">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-semibold text-slate-800">{title}{hint ? <span className="ml-2 font-normal text-slate-500">{hint}</span> : null}</h3>
        {matchAll ? (
          <label className="inline-flex items-center gap-1.5 text-xs text-slate-700">
            <input type="checkbox" checked={matchAll.value} onChange={(e) => matchAll.onChange(e.target.checked)} /> Match all
          </label>
        ) : null}
      </div>
      {children}
    </div>
  );
}

function Editor({ customer, scope, onDone }: { customer: Customer; scope: DeviceScope | null; onDone: (saved?: DeviceScope) => void }) {
  const qc = useQueryClient();
  const facets = useFacets(customer);
  const [name, setName] = useState(scope?.name ?? "");
  const [description, setDescription] = useState(scope?.description ?? "");
  const [c, setC] = useState<ScopeCriteria>({ ...EMPTY_CRITERIA, ...scope?.criteria });
  const [words, setWords] = useState((scope?.criteria.description_contains ?? []).join(", "));
  const set = (next: Partial<ScopeCriteria>) => setC((prev) => ({ ...prev, ...next }));
  const criteria: ScopeCriteria = {
    ...c,
    description_contains: words.split(",").map((w) => w.trim()).filter(Boolean),
    custom_fields: c.custom_fields.filter((r) => r.field && (r.value.trim() || !["equals", "not_equals", "missing_or_equals"].includes(r.state))),
  };
  const empty = !["tags", "system_types", "description_contains", "custom_fields", "sites", "groups"].some((k) => (criteria[k as keyof ScopeCriteria] as unknown[]).length);
  const settled = useDebouncedValue(JSON.stringify(criteria), 400);
  const preview = useQuery({
    queryKey: ["device-scopes", customer.id, "preview", settled],
    queryFn: () => api.post<{ device_count: number; sample: string[] }>(`/customers/${customer.id}/device-scopes/preview/`, JSON.parse(settled)),
    enabled: !empty,
    retry: false,
  });
  const save = useMutation({
    mutationFn: () => {
      const body = { name, description, criteria };
      return scope ? api.patch<DeviceScope>(`/customers/${customer.id}/device-scopes/${scope.id}/`, body) : api.post<DeviceScope>(`/customers/${customer.id}/device-scopes/`, body);
    },
    onSuccess: (saved) => {
      void qc.invalidateQueries({ queryKey: ["device-scopes", customer.id] });
      onDone(saved);
    },
  });
  const f = facets.data ?? {};
  const tagOptions = Array.from(new Set([...(f.tag ?? []), ...c.tags])).sort((a, b) => a.localeCompare(b)).map((t): [string, string] => [t, t]);
  const siteOptions = (f.sites ?? []).map((s): [string, string] => [s.site_external_id, s.site_name || s.site_external_id]);
  const groupOptions = (f.groups ?? []).map((g): [string, string] => [g.group_external_id, `${g.group_name || g.group_external_id} · ${g.site_name}`]);
  const rules = c.custom_fields.length ? c.custom_fields : [{ ...{ field: "", state: "missing", value: "" } }];
  return (
    <form aria-label={scope ? `Edit ${scope.name}` : "New portal scope"} className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-card"
      onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
      <h2 className="text-sm font-semibold text-slate-900">{scope ? `Edit ${scope.name}` : "New portal scope"}</h2>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Name">{(id) => <input id={id} className="input w-full" maxLength={120} required value={name} placeholder="_Ring0" onChange={(e) => setName(e.target.value)} />}</Field>
        <Field label="Description (optional)">{(id) => <input id={id} className="input w-full" maxLength={500} value={description} onChange={(e) => setDescription(e.target.value)} />}</Field>
      </div>
      <Section title="Tags" hint={c.tags_match_all ? "device has every tag" : "device has any of the tags"} matchAll={{ value: c.tags_match_all, onChange: (v) => set({ tags_match_all: v }) }}>
        {tagOptions.length ? <Checks legend="Tags" options={tagOptions} value={c.tags} onChange={(tags) => set({ tags })} /> : <p className="text-xs text-slate-500">No VSA tags were collected.</p>}
      </Section>
      <Section title="System type">
        <Checks legend="System type" options={SYSTEM_TYPES} value={c.system_types} onChange={(system_types) => set({ system_types })} />
      </Section>
      <Section title="Name or description contains" hint="any of the words">
        <Field label="Words, separated by commas">{(id) => <input id={id} className="input w-full" maxLength={1000} value={words} placeholder="e.g. -PILOT, ring0" onChange={(e) => setWords(e.target.value)} />}</Field>
      </Section>
      <Section title="Custom field rules" hint={c.custom_fields_match_all ? "every rule" : "any rule"} matchAll={{ value: c.custom_fields_match_all, onChange: (v) => set({ custom_fields_match_all: v }) }}>
        <div className="space-y-2">
          {rules.map((r, i) => (
            <div key={i} className="flex flex-wrap items-end gap-2" role="group" aria-label={`Custom field rule ${i + 1}`}>
              <CustomFieldCondition customer={customer}
                value={r.field ? { custom_field: r.field, custom_field_state: r.state, custom_field_value: r.value } : NO_CONDITION}
                onChange={(next) => {
                  const updated = [...rules];
                  updated[i] = { field: next.custom_field, state: next.custom_field_state || "missing", value: next.custom_field_value };
                  set({ custom_fields: updated.filter((x) => x.field) });
                }} />
            </div>
          ))}
          {c.custom_fields.length && c.custom_fields.length < 10 && c.custom_fields.every((r) => r.field) ? (
            <button type="button" className="text-xs font-medium text-sky-800 underline" onClick={() => set({ custom_fields: [...c.custom_fields, { field: "", state: "missing", value: "" }] })}>Add a rule</button>
          ) : null}
        </div>
      </Section>
      <Section title="Context" hint="device is in one of the sites or groups">
        <div className="grid gap-3 lg:grid-cols-2">
          <div><p className="mb-1 text-xs font-medium text-slate-600">Sites</p>
            {siteOptions.length ? <Checks legend="Sites" options={siteOptions} value={c.sites} onChange={(sites) => set({ sites })} /> : <p className="text-xs text-slate-500">No sites collected.</p>}</div>
          <div><p className="mb-1 text-xs font-medium text-slate-600">Agent groups</p>
            {groupOptions.length ? <Checks legend="Agent groups" options={groupOptions} value={c.groups} onChange={(groups) => set({ groups })} /> : <p className="text-xs text-slate-500">No groups collected.</p>}</div>
        </div>
      </Section>
      <div role="status" aria-live="polite" className="rounded-lg bg-slate-50 px-3 py-2 text-sm text-slate-700">
        {empty ? "Add at least one condition." : preview.isError ? describeError(preview.error) : preview.data ? (
          <>Matches <strong className="tabular-nums">{preview.data.device_count}</strong> device(s) now
            {preview.data.sample.length ? <span className="text-slate-500">: {preview.data.sample.join(", ")}{preview.data.device_count > preview.data.sample.length ? ", …" : ""}</span> : null}</>
        ) : "Counting devices…"}
      </div>
      {save.isError ? <Notice tone="bad" title="Not saved">{describeError(save.error)}</Notice> : null}
      <div className="flex gap-2">
        <button type="submit" className="btn-primary" disabled={save.isPending || empty || !name.trim()}>{save.isPending ? "Saving…" : scope ? "Save changes" : "Create scope"}</button>
        <button type="button" className="btn-secondary" onClick={() => onDone()}>Cancel</button>
      </div>
    </form>
  );
}

function Workspace({ customer }: { customer: Customer }) {
  const confirm = useConfirm();
  const qc = useQueryClient();
  const scopes = useDeviceScopes(customer);
  const facets = useFacets(customer);
  const { filters, update } = useUrlFilters({ scope: "", edit: "" });
  const canEdit = customer.my_capabilities.includes(CAP.sync);
  const list = scopes.data ?? [];
  const selected = list.find((s) => s.id === filters.scope) ?? (filters.edit ? null : list[0] ?? null);
  const editing = filters.edit === "new" ? null : list.find((s) => s.id === filters.edit && s.source === "portal");
  const remove = useMutation({
    mutationFn: (s: DeviceScope) => api.del(`/customers/${customer.id}/device-scopes/${s.id}/`),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ["device-scopes", customer.id] }); update({ scope: "", edit: "" }); },
  });
  return (
    <div className="space-y-4">
      <Notice tone="info">
        Your VSA X device scopes (e.g. _Ring0) are read from VSA X on every sync, with exactly the devices VSA X puts in
        them - change them in VSA X. A scope appears here when it contains at least one of this customer&apos;s devices.
        For a set that does not exist in VSA X, create a portal scope with the same kind of rules (Tags, System type,
        Name or description contains, Custom field rules, Context).
      </Notice>
      <QueryBoundary query={scopes}>
        {() => (
          <div className="grid gap-4 lg:grid-cols-[16rem_1fr]">
            <nav aria-label="Device scopes" className="space-y-2">
              {canEdit ? <button type="button" className="btn-primary w-full" onClick={() => update({ edit: "new" })}>New portal scope</button> : null}
              {list.length === 0 ? <p className="text-sm text-slate-500">No device scopes yet.</p> : (
                <ul className="space-y-1">
                  {list.map((s) => (
                    <li key={s.id}>
                      <button type="button" aria-current={selected?.id === s.id && !filters.edit ? "true" : undefined}
                        className={`flex w-full items-center justify-between rounded-lg border px-3 py-2 text-left text-sm ${selected?.id === s.id && !filters.edit ? "border-sky-300 bg-sky-50" : "border-slate-200 bg-white hover:border-sky-200"}`}
                        onClick={() => update({ scope: s.id, edit: "" })}>
                        <span className="flex min-w-0 items-center gap-1.5">
                          <span className="truncate font-medium text-slate-900">{s.name}</span>
                          <span className="nowrap shrink-0"><Badge tone={s.source === "vsa" ? "info" : "neutral"}>{s.source === "vsa" ? "VSA X" : "Portal"}</Badge></span>
                        </span>
                        <span className="ml-2 shrink-0 text-xs tabular-nums text-slate-500">{s.device_count} devices</span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </nav>
            <div className="min-w-0">
              {filters.edit && canEdit && (filters.edit === "new" || editing) ? (
                <Editor key={filters.edit} customer={customer} scope={editing ?? null} onDone={(saved) => update({ edit: "", scope: saved?.id ?? filters.scope })} />
              ) : selected ? (
                <div className="space-y-4">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <h2 className="text-base font-semibold text-slate-900">{selected.name}</h2>
                      {selected.description ? <p className="text-sm text-slate-600">{selected.description}</p> : null}
                      {selected.source === "vsa" ? (
                        <p className="mt-1 text-xs text-slate-500">
                          From VSA X{selected.synced_at ? `, members updated ${formatUtc(selected.synced_at)}` : ""} - read-only here.
                        </p>
                      ) : null}
                      <ul className="mt-1 space-y-0.5 text-xs text-slate-600">
                        {(selected.source === "vsa" ? describeVsaRules(selected.vsa_criteria) : describeCriteria({ ...EMPTY_CRITERIA, ...selected.criteria }, facets.data ?? {}))
                          .map((line) => <li key={line}>{line}</li>)}
                      </ul>
                    </div>
                    {canEdit && selected.source === "portal" ? (
                      <div className="flex gap-2">
                        <button type="button" className="btn-secondary" onClick={() => update({ edit: selected.id })}>Edit</button>
                        <button type="button" className="btn-danger" disabled={remove.isPending}
                          onClick={async () => { if (await confirm({ title: `Delete the device scope ${selected.name}?`, message: "Saved views and scheduled reports that use it will select no devices.", confirmLabel: "Delete scope", danger: true })) remove.mutate(selected); }}>Delete</button>
                      </div>
                    ) : null}
                  </div>
                  {remove.isError ? <Notice tone="bad" title="Not deleted">{describeError(remove.error)}</Notice> : null}
                  <PatchStatus customer={customer} scope={selected} />
                </div>
              ) : (
                <EmptyState title="No device scopes yet">
                  VSA X scopes such as <strong>_Ring0</strong> appear after the next sync of this customer. Then check their patch
                  status here, and pick them on Devices, Patch failures, the Patch report and Reports.
                </EmptyState>
              )}
            </div>
          </div>
        )}
      </QueryBoundary>
    </div>
  );
}

export function DeviceScopesPage() {
  const { selected } = useCustomers();
  return (
    <>
      <PageHeader title="Device scopes" subtitle="Your VSA X device scopes (e.g. _Ring0) and portal-defined device sets - with the patch status of each." />
      <DevicesNav />
      {!selected ? <SelectCustomer /> : <Workspace key={selected.id} customer={selected} />}
    </>
  );
}
