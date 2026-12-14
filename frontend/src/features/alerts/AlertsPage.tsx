import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router";

import { EmptyState, QueryBoundary } from "../../components/States";
import { Tabs } from "../../components/Tabs";
import { Field, PageHeader } from "../../components/ui";
import { api, describeError } from "../../lib/api";
import { useCustomers } from "../../lib/customerContext";
import { formatUtc } from "../../lib/format";
import { useUrlFilters } from "../../lib/useUrlFilters";
import type { Paginated } from "../../lib/types";

type AlertRow = { id: string; customer: string; customer_code: string; kind: string; title: string; body: string; link: string; created_at: string; read_at: string | null };
type Watch = { id: string; customer: string; customer_code: string; kind: string; params: Record<string, string | number>; enabled: boolean; label: string };

const KINDS: { kind: string; label: string; param?: { key: string; label: string; type: "number" | "text"; placeholder: string } }[] = [
  { kind: "new_device", label: "New device appears" },
  { kind: "offline", label: "Device not seen for more than N days", param: { key: "days", label: "Days", type: "number", placeholder: "14" } },
  { kind: "disk_critical", label: "System disk becomes critical" },
  { kind: "forbidden_software", label: "Program appears on a device", param: { key: "name", label: "Program name contains", type: "text", placeholder: "e.g. TeamViewer" } },
  { kind: "compliance_below", label: "Compliance score falls below", param: { key: "percent", label: "Percent", type: "number", placeholder: "80" } },
  { kind: "workflow_failed", label: "An automation workflow fails on a device" },
  { kind: "reboot_pending", label: "Restart pending for more than N days (Patch state script)", param: { key: "days", label: "Days", type: "number", placeholder: "7" } },
  { kind: "update_failing_repeatedly", label: "The same update fails twice on a device (Patch state script)" },
];

export function useUnreadAlerts() {
  return useQuery({
    queryKey: ["alerts", "unread-count"],
    queryFn: ({ signal }) => api.get<{ unread: number }>("/alerts/unread-count/", undefined, signal),
    refetchInterval: 60_000,
  });
}

/** NTF-03: header bell. The unread count, and a panel with the latest status updates and a link to all of them. */
export function AlertBell() {
  const qc = useQueryClient();
  const unread = useUnreadAlerts().data?.unread ?? 0;
  const [open, setOpen] = useState(false);
  const wrap = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLElement>(null);
  const { select } = useCustomers();
  const latest = useQuery({
    queryKey: ["alerts", "latest"],
    queryFn: ({ signal }) => api.get<Paginated<AlertRow>>("/alerts/", { page_size: "8" }, signal),
    enabled: open,
  });
  const refresh = () => void qc.invalidateQueries({ queryKey: ["alerts"] });
  const read = useMutation({ mutationFn: (id: string) => api.post(`/alerts/${id}/read/`), onSuccess: refresh });
  // The "Mark all as read" button disappears once nothing is unread: give focus back to the bell, not to the page.
  const readAll = useMutation({ mutationFn: () => api.post("/alerts/read-all/"), onSuccess: () => { refresh(); button.current?.focus(); } });
  useEffect(() => {
    if (!open) return;
    panel.current?.focus();
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") { setOpen(false); button.current?.focus(); } };
    const onClick = (e: MouseEvent) => { if (wrap.current && !wrap.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onClick);
    return () => { document.removeEventListener("keydown", onKey); document.removeEventListener("mousedown", onClick); };
  }, [open]);
  return (
    <div ref={wrap} className="relative"
      onBlur={(e) => { if (open && e.relatedTarget && !wrap.current?.contains(e.relatedTarget as Node)) setOpen(false); }}>
      <button ref={button} type="button" aria-expanded={open} aria-controls={open ? "status-updates-panel" : undefined} onClick={() => setOpen(!open)}
        aria-label={unread ? `Status updates, ${unread} unread` : "Status updates"}
        className="relative inline-flex h-9 w-9 items-center justify-center rounded-md border border-slate-300 bg-white text-slate-700 hover:bg-slate-50">
        <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round" className="h-5 w-5">
          <path d="M6 8a6 6 0 1 1 12 0c0 7 3 9 3 9H3s3-2 3-9" /><path d="M10.3 21a1.94 1.94 0 0 0 3.4 0" />
        </svg>
        {unread ? <span aria-hidden="true" className="absolute -right-1.5 -top-1.5 min-w-5 rounded-full bg-red-600 px-1 text-center text-[11px] font-semibold leading-5 text-white">{unread > 99 ? "99+" : unread}</span> : null}
      </button>
      {open ? (
        <section ref={panel} id="status-updates-panel" aria-label="Status updates" tabIndex={-1}
          className="absolute right-0 z-40 mt-2 w-[22rem] max-w-[calc(100vw-2rem)] rounded-xl border border-slate-200 bg-white p-3 text-slate-900 shadow-lg">
          <div className="mb-2 flex items-center justify-between gap-2">
            <h2 className="text-sm font-semibold">Status updates</h2>
            {unread ? <button type="button" className="text-xs text-sky-800 underline" disabled={readAll.isPending} onClick={() => readAll.mutate()}>Mark all as read</button> : null}
          </div>
          <QueryBoundary query={latest} isEmpty={(d) => d.results.length === 0}
            empty={<p className="py-2 text-sm text-slate-600">No updates yet. Choose what you follow under <em>What I follow</em>.</p>}>
            {(d) => (
              <ul className="max-h-80 divide-y divide-slate-100 overflow-y-auto text-sm">
                {d.results.map((a) => (
                  <li key={a.id} className="py-2">
                    <Link to={a.link || "/alerts"} className={`block hover:underline ${a.read_at ? "text-slate-700" : "font-semibold text-slate-900"}`}
                      onClick={() => { select(a.customer); if (!a.read_at) read.mutate(a.id); setOpen(false); }}>
                      {a.read_at ? null : <span className="sr-only">Unread: </span>}{a.title}
                    </Link>
                    <span className="text-xs text-slate-500">{formatUtc(a.created_at)}</span>
                  </li>
                ))}
              </ul>
            )}
          </QueryBoundary>
          <div className="mt-2 flex justify-between border-t border-slate-100 pt-2 text-xs">
            <Link to="/alerts" className="font-medium text-sky-800 hover:underline" onClick={() => setOpen(false)}>See all updates</Link>
            <Link to="/alerts?tab=follow" className="text-sky-800 hover:underline" onClick={() => setOpen(false)}>What I follow</Link>
          </div>
        </section>
      ) : null}
    </div>
  );
}

function CheckRow({ id, label, hint, checked, disabled, onChange }: {
  id: string; label: string; hint: string; checked: boolean; disabled: boolean; onChange: () => void;
}) {
  return (
    <div className="flex items-start gap-2 text-sm">
      <input id={id} type="checkbox" className="mt-1" checked={checked} disabled={disabled} onChange={onChange} aria-describedby={`${id}-hint`} />
      <div>
        <label htmlFor={id} className="font-medium text-slate-900">{label}</label>
        <p id={`${id}-hint`} className="text-xs text-slate-500">{hint}</p>
      </div>
    </div>
  );
}

type Prefs = { follows: string[]; email_digest: boolean; email_available: boolean; kinds: { key: string; label: string; description: string }[] };

/** NTF-03: what the user follows (for every customer they can see) and the daily email digest. */
function FollowSettings() {
  const qc = useQueryClient();
  const query = useQuery({ queryKey: ["notification-preferences"], queryFn: ({ signal }) => api.get<Prefs>("/notification-preferences/", undefined, signal) });
  const save = useMutation({
    mutationFn: (body: Partial<Pick<Prefs, "follows" | "email_digest">>) => api.patch<Prefs>("/notification-preferences/", body),
    onSuccess: (p) => qc.setQueryData(["notification-preferences"], p),
  });
  return (
    <QueryBoundary query={query}>
      {(p) => (
        <div className="max-w-2xl space-y-4">
          <fieldset className="space-y-2 rounded-xl border border-slate-200 bg-white p-4">
            <legend className="px-1 text-sm font-semibold text-slate-900">Show in the bell</legend>
            <p className="text-xs text-slate-500">For every customer you can see. Approvals only reach people who may approve.</p>
            {p.kinds.map((k) => {
              const on = p.follows.includes(k.key);
              return (
                <CheckRow key={k.key} id={`follow-${k.key}`} label={k.label} hint={k.description} checked={on} disabled={save.isPending}
                  onChange={() => save.mutate({ follows: on ? p.follows.filter((x) => x !== k.key) : [...p.follows, k.key] })} />
              );
            })}
          </fieldset>
          <div className="rounded-xl border border-slate-200 bg-white p-4">
            <CheckRow id="follow-digest" label="Send me a daily email digest" hint="Once a day, the updates you have not read yet: titles and links only."
              checked={p.email_digest} disabled={!p.email_available || save.isPending} onChange={() => save.mutate({ email_digest: !p.email_digest })} />
            {!p.email_available ? <p className="mt-2 text-xs text-amber-800">Email is not set up for this portal. A super administrator can set it up under Settings → Portal → Email (SMTP).</p> : null}
          </div>
          {save.isError ? <p role="alert" className="text-sm text-red-700">{describeError(save.error)}</p> : null}
        </div>
      )}
    </QueryBoundary>
  );
}

function AlertList() {
  const qc = useQueryClient();
  const [unreadOnly, setUnreadOnly] = useState(false);
  const query = useQuery({
    queryKey: ["alerts", "list", unreadOnly],
    queryFn: ({ signal }) => api.get<Paginated<AlertRow>>("/alerts/", { unread: unreadOnly ? "true" : "" }, signal),
  });
  const refresh = () => void qc.invalidateQueries({ queryKey: ["alerts"] });
  const read = useMutation({ mutationFn: (id: string) => api.post(`/alerts/${id}/read/`), onSuccess: refresh });
  const readAll = useMutation({ mutationFn: () => api.post("/alerts/read-all/"), onSuccess: refresh });
  const { select } = useCustomers();
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={unreadOnly} onChange={(e) => setUnreadOnly(e.target.checked)} />Unread only</label>
        <button type="button" className="btn-secondary" disabled={readAll.isPending} onClick={() => readAll.mutate()}>Mark all as read</button>
      </div>
      <QueryBoundary query={query} isEmpty={(d) => d.results.length === 0}
        empty={<EmptyState title={unreadOnly ? "No unread updates." : "No updates yet."}>Choose what you follow under <strong>What I follow</strong>, or add watches under <strong>My watches</strong>.</EmptyState>}>
        {(d) => (
          <ul aria-label="Updates" className="space-y-2">
            {d.results.map((a) => (
              <li key={a.id} className={`flex flex-wrap items-start justify-between gap-3 rounded-xl border p-3 ${a.read_at ? "border-slate-200 bg-white" : "border-sky-200 bg-sky-50/60"}`}>
                <div className="min-w-0">
                  <p className="text-sm font-medium text-slate-900">{a.read_at ? null : <span className="sr-only">Unread: </span>}{a.title}</p>
                  {a.body ? <p className="mt-0.5 text-sm text-slate-700">{a.body}</p> : null}
                  <p className="mt-1 text-xs text-slate-500">{formatUtc(a.created_at)}</p>
                </div>
                <div className="flex shrink-0 gap-2">
                  {a.link ? <Link className="btn-secondary" to={a.link} onClick={() => { select(a.customer); if (!a.read_at) read.mutate(a.id); }}>Open</Link> : null}
                  {a.read_at ? null : <button type="button" className="btn-secondary" onClick={() => read.mutate(a.id)}>Mark read</button>}
                </div>
              </li>
            ))}
          </ul>
        )}
      </QueryBoundary>
    </div>
  );
}

function Watches() {
  const qc = useQueryClient();
  const { customers, selected } = useCustomers();
  const [customer, setCustomer] = useState(selected?.id ?? customers[0]?.id ?? "");
  const [kind, setKind] = useState("new_device");
  const [value, setValue] = useState("");
  const query = useQuery({ queryKey: ["alert-subscriptions"], queryFn: ({ signal }) => api.get<Watch[]>("/alert-subscriptions/", undefined, signal) });
  const refresh = () => void qc.invalidateQueries({ queryKey: ["alert-subscriptions"] });
  const spec = KINDS.find((k) => k.kind === kind);
  const add = useMutation({
    mutationFn: () => api.post("/alert-subscriptions/", {
      customer, kind, params: spec?.param ? { [spec.param.key]: spec.param.type === "number" ? Number(value) : value } : {},
    }),
    onSuccess: () => { setValue(""); refresh(); },
  });
  const toggle = useMutation({ mutationFn: (w: Watch) => api.patch(`/alert-subscriptions/${w.id}/`, { enabled: !w.enabled }), onSuccess: refresh });
  const remove = useMutation({ mutationFn: (id: string) => api.del(`/alert-subscriptions/${id}/`), onSuccess: refresh });
  const submit = (e: FormEvent) => { e.preventDefault(); add.mutate(); };
  return (
    <div className="space-y-4">
      <form onSubmit={submit} aria-label="Add watch" className="flex flex-wrap items-end gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
        <Field label="Customer">{(id) => (
          <select id={id} className="input" value={customer} onChange={(e) => setCustomer(e.target.value)} required>
            {customers.map((c) => <option key={c.id} value={c.id}>{c.code} — {c.name}</option>)}
          </select>)}</Field>
        <Field label="Alert me when">{(id) => (
          <select id={id} className="input w-72" value={kind} onChange={(e) => { setKind(e.target.value); setValue(""); }}>
            {KINDS.map((k) => <option key={k.kind} value={k.kind}>{k.label}</option>)}
          </select>)}</Field>
        {spec?.param ? <Field label={spec.param.label}>{(id) => <input id={id} className="input w-40" type={spec.param?.type} required value={value} placeholder={spec.param?.placeholder} onChange={(e) => setValue(e.target.value)} />}</Field> : null}
        <button type="submit" className="btn-primary" disabled={add.isPending || !customer}>Add watch</button>
        {add.isError ? <p role="alert" className="w-full text-sm text-red-700">{describeError(add.error)}</p> : null}
      </form>
      <QueryBoundary query={query} isEmpty={(w) => w.length === 0} empty={<EmptyState title="You are not watching anything yet." />}>
        {(rows) => (
          <ul aria-label="My watches" className="space-y-2">
            {rows.map((w) => (
              <li key={w.id} className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-3 text-sm">
                <span><span className="font-medium text-slate-900">{w.customer_code}</span> · {w.label}{w.enabled ? null : <span className="ml-2 text-xs text-slate-500">(paused)</span>}</span>
                <span className="flex gap-2">
                  <button type="button" className="btn-secondary" onClick={() => toggle.mutate(w)}>{w.enabled ? "Pause" : "Resume"}</button>
                  <button type="button" className="btn-danger" onClick={() => remove.mutate(w.id)}>Remove</button>
                </span>
              </li>
            ))}
          </ul>
        )}
      </QueryBoundary>
      <p className="text-xs text-slate-500">Watches are checked after every successful sync. You are alerted only about what is new since the previous check, so adding a watch never floods you with existing items. Alerts appear in the portal; email delivery is not enabled.</p>
    </div>
  );
}

export function AlertsPage() {
  const { filters, update } = useUrlFilters({ tab: "alerts" });
  return (
    <>
      <PageHeader title="Status updates" subtitle="Syncs, jobs, approvals and alerts you follow, and changes your watches found, across your customers." />
      <Tabs label="Status update sections" active={filters.tab} onChange={(tab) => update({ tab })} tabs={[
        { id: "alerts", label: "Updates", content: <AlertList /> },
        { id: "follow", label: "What I follow", content: <FollowSettings /> },
        { id: "watches", label: "My watches", content: <Watches /> },
      ]} />
    </>
  );
}
