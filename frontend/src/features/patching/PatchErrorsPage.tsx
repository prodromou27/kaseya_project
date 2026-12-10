import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";

import { CoverageNote } from "../../components/CoverageNote";
import { SelectCustomer } from "../../components/SelectCustomer";
import { QueryBoundary } from "../../components/States";
import { StatusIcon } from "../../components/frame";
import { Field, PageHeader } from "../../components/ui";
import { api } from "../../lib/api";
import { useCustomers } from "../../lib/customerContext";
import { useMe } from "../../lib/auth";
import { formatUtc } from "../../lib/format";
import type { Customer, Paginated, PatchErrorGroup, PatchErrorGroups } from "../../lib/types";
import { useDebouncedValue } from "../../lib/useDebouncedValue";
import { useUrlFilters } from "../../lib/useUrlFilters";
import { DeviceFilterBar, useDeviceFilters } from "../inventory/DeviceFilterBar";
import { KIND_LABEL, PatchFailures, type FailureRow } from "../policies/PatchFailures";
import { PatchingNav } from "./PatchingNav";

export const ERROR_FILTERS = { kind: "", days: "", kb: "", code: "", q: "", asset: "" };

/** By cause (groups) or every failure (the PFL-01 list, with its charts, saved views and export). */
function ViewSwitch() {
  const { filters, update } = useUrlFilters({ view: "" });
  return (
    <div role="group" aria-label="Show errors" className="mb-3 inline-flex rounded-md border border-slate-200 p-0.5 text-xs">
      {([["", "By cause"], ["list", "All failures"]] as const).map(([id, label]) => (
        <button key={id || "groups"} type="button" aria-pressed={filters.view === id} onClick={() => update({ view: id })}
          className={`rounded px-2.5 py-1 font-medium ${filters.view === id ? "bg-slate-100 text-slate-900" : "text-slate-500 hover:text-slate-800"}`}>{label}</button>
      ))}
    </div>
  );
}

function ErrorsArea({ customer }: { customer: Customer }) {
  const { filters } = useUrlFilters({ view: "" });
  return (
    <>
      <ViewSwitch />
      {filters.view === "list" ? <PatchFailures customer={customer} /> : <Errors customer={customer} />}
    </>
  );
}

const day = (iso: string | null) => (iso ? iso.slice(0, 10) : "—");
const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;
const DAY_OPTIONS = [1, 7, 14, 30];
/** Periods the server can answer: notifications are kept for `window` days, so longer choices would show the same. */
const dayOptions = (window = 14) => [...new Set([...DAY_OPTIONS.filter((n) => n < window), window])];

/** A small bar per day (one axis from 0); the table-like text is in its accessible name and tooltips. */
function Sparkline({ trend }: { trend: PatchErrorGroup["trend"] }) {
  const max = Math.max(1, ...trend.map((t) => t.failures));
  const w = Math.max(trend.length * 6, 30);
  const label = `Failures per day: ${trend.filter((t) => t.failures).map((t) => `${t.day} ${t.failures}`).join(", ") || "none"}`;
  return (
    <svg viewBox={`0 0 ${w} 24`} className="h-6 w-32" role="img" aria-label={label}>
      <line x1="0" x2={w} y1="23.5" y2="23.5" stroke="currentColor" strokeOpacity="0.2" className="text-slate-500" />
      {trend.map((t, i) => (
        <rect key={t.day} x={i * 6 + 1} width="4" y={24 - (t.failures / max) * 22} height={(t.failures / max) * 22} rx="1" fill="var(--color-action)">
          <title>{`${t.day}: ${t.failures}`}</title>
        </rect>
      ))}
    </svg>
  );
}

/** The failures behind one group, with the same filters as the groups (device filters, type, KB, code, period). */
function GroupFailures({ customer, group, filters }: { customer: Customer; group: PatchErrorGroup; filters: Record<string, string> }) {
  const [page, setPage] = useState(1);
  const params = { ...filters, fingerprint: group.fingerprint };
  const query = useQuery({
    queryKey: ["patch-failures", customer.id, "group", params, page],
    queryFn: ({ signal }) => api.get<Paginated<FailureRow>>(`/customers/${customer.id}/patch-failures/`, { ...params, page }, signal),
    placeholderData: (prev) => prev,
  });
  return (
    <QueryBoundary query={query}>
      {(data) => (
        <div className="mt-3 overflow-x-auto">
          <table className="w-full text-sm" aria-label="Failures of this error">
            <thead className="text-left text-xs text-slate-500"><tr><th scope="col" className="py-1">Device</th><th scope="col" className="py-1">When</th><th scope="col" className="py-1">Message</th></tr></thead>
            <tbody className="divide-y divide-slate-100">
              {data.results.map((f) => (
                <tr key={f.id}>
                  <td className="py-1 pr-3"><Link to={`/patching/errors?asset=${encodeURIComponent(f.asset)}${filters.days && filters.days !== "14" ? `&days=${filters.days}` : ""}`} className="text-sky-800 hover:underline">{f.hostname}</Link></td>
                  <td className="whitespace-nowrap py-1 pr-3 tabular-nums">{f.occurred_at ? formatUtc(f.occurred_at) : f.occurred_raw || "—"}</td>
                  <td className="py-1 break-words text-slate-700">{f.message}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {data.count > data.results.length || page > 1 ? (
            <div className="mt-1 flex items-center gap-3 text-xs text-slate-500">
              <span>Page {page} · {data.count} failures</span>
              <button type="button" className="text-sky-800 hover:underline disabled:text-slate-400" disabled={page === 1} onClick={() => setPage((p) => p - 1)}>Previous</button>
              <button type="button" className="text-sky-800 hover:underline disabled:text-slate-400" disabled={!data.next} onClick={() => setPage((p) => p + 1)}>Next</button>
            </div>
          ) : null}
        </div>
      )}
    </QueryBoundary>
  );
}

function GroupCard({ customer, group, filters, superAdmin }: { customer: Customer; group: PatchErrorGroup; filters: Record<string, string>; superAdmin: boolean }) {
  const [open, setOpen] = useState(false);
  const title = group.code ? `${group.code}${group.cause ? ` · ${group.cause.meaning}` : ""}` : group.sample_message;
  const titleId = `err-${group.fingerprint.replace(/[^a-z0-9]/gi, "-")}`;
  const list = <T,>(items: T[], text: (x: T) => string) => items.slice(0, 5).map(text).join(", ") + (items.length > 5 ? ` and ${items.length - 5} more` : "");
  return (
    <article aria-labelledby={titleId} className="rounded-[var(--radius-card)] border border-slate-200 bg-white p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <h2 id={titleId} className="break-words text-sm font-semibold text-slate-900">
            <StatusIcon status="fail" label="Patch error" /> <span className="ml-1">{title}</span>
          </h2>
          <p className="mt-0.5 text-xs text-slate-500">{KIND_LABEL[group.kind]} · {plural(group.devices, "device")} · {plural(group.failures, "failure")} · first {day(group.first_seen)} · last {day(group.last_seen)}</p>
        </div>
        <Sparkline trend={group.trend} />
      </div>
      <dl className="mt-3 grid gap-x-6 gap-y-2 text-sm md:grid-cols-2">
        {group.cause ? (
          <>
            <div><dt className="text-xs font-medium text-slate-500">Likely cause</dt><dd className="text-slate-800">{group.cause.likely_cause || "—"}</dd></div>
            <div><dt className="text-xs font-medium text-slate-500">Fix</dt><dd className="text-slate-800">{group.cause.fix || "—"}</dd></div>
          </>
        ) : (
          <div className="md:col-span-2 text-slate-600">
            {group.code ? <>No cause recorded for this code.{superAdmin ? <> <Link className="font-medium text-sky-800 underline" to={`/admin?tab=patch-causes&code=${group.code}`}>Add a cause</Link></> : null}</>
              : <>No error code in the message; grouped by the message text. <span className="text-xs text-slate-500">Example: {group.sample_message}</span></>}
          </div>
        )}
        <div><dt className="text-xs font-medium text-slate-500">Sites</dt><dd>{list(group.sites, (s) => `${s.site_name || s.site_external_id || "(no site)"} (${s.devices})`) || "—"}</dd></div>
        <div><dt className="text-xs font-medium text-slate-500">Groups</dt><dd>{list(group.groups, (g) => `${g.group_name || g.group_external_id || "(no group)"} (${g.devices})`) || "—"}</dd></div>
        <div><dt className="text-xs font-medium text-slate-500">KBs named</dt><dd>{group.kbs.join(", ") || "—"}</dd></div>
      </dl>
      <div className="mt-3 flex flex-wrap items-center gap-4 text-xs">
        <button type="button" className="font-medium text-sky-800 hover:underline" aria-expanded={open} onClick={() => setOpen((o) => !o)}>{open ? "Hide failures" : "Show failures"}</button>
        {group.cause?.reference_url ? <a className="font-medium text-sky-800 hover:underline" href={group.cause.reference_url} target="_blank" rel="noreferrer noopener">Microsoft reference (opens a new tab)</a> : null}
      </div>
      {open ? <GroupFailures customer={customer} group={group} filters={filters} /> : null}
    </article>
  );
}

/** NOT-EMPTY: "nothing found" must say whether VSA X sent anything to look in (GV1: 33 notifications, none patch). */
function NoErrors({ coverage, days, filtered }: { coverage: PatchErrorGroups["coverage"]; days: number; filtered: boolean }) {
  const box = "rounded border border-slate-200 bg-white p-4 text-sm text-slate-600";
  if (!coverage.notifications_enabled) {
    return (
      <div role="status" aria-label="Patch errors cannot be shown" className={box}>
        <p className="font-medium text-slate-800">Patch errors cannot be shown.</p>
        <p>They come from VSA X device notifications, which are not read for this customer. An administrator can switch them on in Administration → Integrations (Notifications per hour).</p>
      </div>
    );
  }
  if (!coverage.notifications_collected) {
    return (
      <div role="status" aria-label="No notifications read yet" className={box}>
        <p className="font-medium text-slate-800">No notifications read yet.</p>
        <p>Device notifications are read on the next sync; patch errors appear after that.</p>
      </div>
    );
  }
  if (filtered) return <p className={`flex items-center gap-2 ${box}`}><StatusIcon status="ok" label="No errors" />No patch errors match.</p>;
  return (
    <div role="status" aria-label="No patch failures reported" className={box}>
      <p className="flex items-center gap-2 font-medium text-slate-800"><StatusIcon status="ok" label="No errors" />No patch failures reported.</p>
      <p className="mt-1">
        VSA X sent {plural(coverage.notifications, "notification")} for {plural(coverage.notifications_collected, "device")} in the last {plural(days, "day")}, none about a failed patch.
        Patch failures appear here only when VSA X raises a notification for them: if VSA X shows failed patches, check the notification settings of the patch policies.
      </p>
    </div>
  );
}

function Errors({ customer }: { customer: Customer }) {
  const me = useMe();
  const { filters, update } = useUrlFilters(ERROR_FILTERS);
  const devices = useDeviceFilters();
  const kb = useDebouncedValue(filters.kb);
  const code = useDebouncedValue(filters.code);
  const q = useDebouncedValue(filters.q);
  const sent = { kind: filters.kind, days: filters.days, asset: filters.asset, kb: /^kb\d{6,8}$/i.test(kb) ? kb : "", code: /^(0x)?[0-9a-f]{8}$/i.test(code) ? code : "", q };
  const params = { ...devices.params, ...Object.fromEntries(Object.entries(sent).filter(([, v]) => v)) };
  const query = useQuery({
    queryKey: ["patch-error-groups", customer.id, params],
    queryFn: ({ signal }) => api.get<PatchErrorGroups>(`/customers/${customer.id}/patch-failures/groups/`, params, signal),
    placeholderData: (prev) => prev,
  });
  return (
    <div className="space-y-4">
      <CoverageNote customer={customer} kind="notifications" />
      <DeviceFilterBar customer={customer} state={devices} />
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Type">
          {(id, d) => (
            <select id={id} aria-describedby={d} className="input w-40" value={filters.kind} onChange={(e) => update({ kind: e.target.value })}>
              <option value="">OS and third-party</option><option value="os">OS</option><option value="third_party">Third-party</option>
            </select>
          )}
        </Field>
        <Field label="Period">
          {(id, d) => (
            <select id={id} aria-describedby={d} className="input w-36" value={filters.days || "14"} onChange={(e) => update({ days: e.target.value === "14" ? "" : e.target.value })}>
              {dayOptions(query.data?.window_days).map((n) => <option key={n} value={String(n)}>{n === 1 ? "Last day" : `Last ${n} days`}</option>)}
            </select>
          )}
        </Field>
        <Field label="KB">{(id, d) => <input id={id} aria-describedby={d} className="input w-36" placeholder="KB5034441" value={filters.kb} onChange={(e) => update({ kb: e.target.value.trim() }, true)} />}</Field>
        <Field label="Error code">{(id, d) => <input id={id} aria-describedby={d} className="input w-36" placeholder="0x80070643" value={filters.code} onChange={(e) => update({ code: e.target.value.trim() }, true)} />}</Field>
        <Field label="Message contains">{(id, d) => <input id={id} aria-describedby={d} className="input w-48" value={filters.q} onChange={(e) => update({ q: e.target.value }, true)} />}</Field>
        {filters.asset ? <button type="button" className="btn-secondary" onClick={() => update({ asset: "" })}>Show all devices (one device selected)</button> : null}
      </div>
      <QueryBoundary query={query}>
        {(data) => (
          <>
            <p className="text-xs text-slate-500">
              Last {plural(data.days, "day")}. Notifications read for {data.coverage.notifications_collected} of {data.coverage.devices} devices; devices not read are not counted. Grouped by the Windows error code in the message, otherwise by the message with names, dates and numbers removed.
            </p>
            {data.groups.length ? (
              <div className="space-y-3">
                {data.groups.map((g) => <GroupCard key={g.fingerprint} customer={customer} group={g} filters={{ ...params, days: String(data.days) }} superAdmin={me.is_super_admin} />)}
              </div>
            ) : <NoErrors coverage={data.coverage} days={data.days} filtered={Object.keys(params).length > 0} />}
          </>
        )}
      </QueryBoundary>
    </div>
  );
}

/** PAT-06: Patching → Errors (spec §8.2): patch failures grouped by cause. */
export function PatchErrorsPage() {
  const { selected } = useCustomers();
  return (
    <>
      <PageHeader title="Patch errors" subtitle="Patch failures grouped by cause, with the likely cause and fix." />
      <PatchingNav />
      {!selected ? <SelectCustomer /> : <ErrorsArea key={selected.id} customer={selected} />}
    </>
  );
}
