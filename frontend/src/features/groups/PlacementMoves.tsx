import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { Link } from "react-router";

import { ApproveChoices } from "../../components/ApproveChoices";
import { QueryBoundary } from "../../components/States";
import { Badge, type Tone } from "../../components/ui";
import { api, apiDownloadPost, describeError } from "../../lib/api";
import type { Customer } from "../../lib/types";
import { moveNow, moveOutcome, type Proposal } from "./GroupMovesPage";

/**
 * GMP-01: propose group moves from device custom fields. The customer saves which approved custom field holds the
 * site (e.g. Ministry) and which holds the agent group (e.g. Department); every device whose values point to another
 * group is listed. Without a group value, or when the value matches no group of the site, the administrator picks one
 * of the site's groups in the row. Values whose text differs from the VSA X name are mapped once (Mappings).
 */
type Choice = { id: string; name: string };
type Row = {
  asset_id: string; device: string; hostname: string; instance: string; site_value: string; group_value: string;
  current_site: string; current_group: string; site: { id: string; name: string } | null;
  target: { id: string; name: string; external_id: string } | null; choices: Choice[]; status: string; note: string;
  has_pending_suggestion: boolean;
};
type Unmatched = { value: string; instance: string; devices: number; status: string; site_id?: string; site_name?: string };
type Plan = {
  rule: { site_field: string; group_field: string }; sites: { id: string; name: string; instance: string }[]; rows: Row[];
  counts: Record<string, number>; to_move: number; unmatched_sites: Unmatched[]; unmatched_groups: Unmatched[];
  execution_available: boolean; execution_unavailable_reason: string; move_now_allowed: boolean;
};
type Rule = { site_field: string; group_field: string; updated_at: string | null; updated_by: string; approved_fields: string[] };
type Alias = { id: string; kind: "site" | "group"; value: string; instance: string; site: string; target: string; target_name: string };
type Result = { device: string; ok: boolean; text: string; stop?: boolean };

const PICK = ["pick_group", "group_not_found", "group_ambiguous"];
const STATUS: Record<string, [string, Tone]> = {
  move: ["move", "good"], pick_group: ["choose group", "warn"], group_not_found: ["group not found", "warn"],
  group_ambiguous: ["several groups", "warn"], already_there: ["in place", "neutral"], in_site: ["right site", "neutral"],
  site_not_found: ["site not found", "warn"], site_ambiguous: ["several sites", "warn"], no_site_value: ["no site value", "neutral"],
  not_read: ["not read", "neutral"], stale: ["out of date", "warn"], no_group: ["no group", "neutral"], other_organization: ["other organisation", "neutral"],
};
const VIEWS: [string, string, (r: Row) => boolean][] = [
  ["todo", "To do", (r) => r.status === "move" || PICK.includes(r.status)],
  ["move", "Will be moved", (r) => r.status === "move"],
  ["pick", "Choose a group", (r) => PICK.includes(r.status)],
  ["unmatched", "Site not matched", (r) => r.status === "site_not_found" || r.status === "site_ambiguous"],
  ["ok", "Already in place", (r) => r.status === "already_there" || r.status === "in_site"],
  ["other", "Nothing proposed", (r) => ["no_site_value", "not_read", "stale", "no_group", "other_organization"].includes(r.status)],
  ["all", "All", () => true],
];

function Setup({ customer, canEdit, open }: { customer: Customer; canEdit: boolean; open: boolean }) {
  const qc = useQueryClient();
  const rule = useQuery({
    queryKey: ["group-placement", customer.id, "rule"],
    queryFn: ({ signal }) => api.get<Rule>(`/customers/${customer.id}/group-placement/rule/`, undefined, signal),
  });
  const [draft, setDraft] = useState<{ site_field: string; group_field: string } | null>(null);
  const save = useMutation({
    mutationFn: (body: { site_field: string; group_field: string }) => api.post<Rule>(`/customers/${customer.id}/group-placement/rule/`, body),
    onSuccess: () => { setDraft(null); void qc.invalidateQueries({ queryKey: ["group-placement", customer.id] }); },
  });
  const r = rule.data;
  const value = draft ?? { site_field: r?.site_field ?? "", group_field: r?.group_field ?? "" };
  return (
    <details className="list-workspace" open={open || undefined}>
      <summary className="cursor-pointer text-sm font-semibold text-slate-900">
        Setup: {r?.site_field ? <>site from <em>{r.site_field}</em>{r.group_field ? <>, group from <em>{r.group_field}</em></> : ", no group field"}</> : "not set"}
      </summary>
      <div className="mt-3 space-y-2 text-sm">
        <p className="text-slate-600">
          Choose the device custom fields that name the VSA X <strong>site</strong> and the <strong>agent group</strong>. Only approved custom
          fields are read (Customer → Custom fields). Names are compared as text, ignoring upper/lower case, accents, punctuation and extra spaces.
        </p>
        {r && !r.approved_fields.length ? <p className="text-amber-800">No custom field is approved for this customer yet.</p> : null}
        {canEdit ? (
          <div className="flex flex-wrap items-end gap-3">
            <label className="list-label">Site field
              <select className="input" value={value.site_field} onChange={(e) => setDraft({ ...value, site_field: e.target.value })}>
                <option value="">Choose…</option>
                {(r?.approved_fields ?? []).map((n) => <option key={n} value={n}>{n}</option>)}
              </select>
            </label>
            <label className="list-label">Group field
              <select className="input" value={value.group_field} onChange={(e) => setDraft({ ...value, group_field: e.target.value })}>
                <option value="">None (choose the group per device)</option>
                {(r?.approved_fields ?? []).filter((n) => n !== value.site_field).map((n) => <option key={n} value={n}>{n}</option>)}
              </select>
            </label>
            <button type="button" className="btn-primary" disabled={!value.site_field || save.isPending || !draft} onClick={() => save.mutate(value)}>Save</button>
          </div>
        ) : <p className="text-xs text-slate-500">An administrator chooses the fields.</p>}
        {r?.updated_at ? <p className="text-xs text-slate-500">Saved {new Date(r.updated_at).toLocaleString()}{r.updated_by ? ` by ${r.updated_by}` : ""}.</p> : null}
        {save.isError ? <p role="alert" className="text-sm text-red-700">{describeError(save.error)}</p> : null}
        {rule.isError ? <p role="alert" className="text-sm text-red-700">{describeError(rule.error)}</p> : null}
      </div>
    </details>
  );
}

function Mappings({ customer, plan, canEdit }: { customer: Customer; plan: Plan; canEdit: boolean }) {
  const qc = useQueryClient();
  const aliases = useQuery({
    queryKey: ["group-placement", customer.id, "aliases"],
    queryFn: ({ signal }) => api.get<{ aliases: Alias[] }>(`/customers/${customer.id}/group-placement/aliases/`, undefined, signal),
  });
  const [picked, setPicked] = useState<Record<string, string>>({});
  const refresh = () => void qc.invalidateQueries({ queryKey: ["group-placement", customer.id] });
  const add = useMutation({
    mutationFn: (body: Record<string, string>) => api.post<Alias>(`/customers/${customer.id}/group-placement/aliases/`, body),
    onSuccess: refresh,
  });
  const remove = useMutation({
    mutationFn: (id: string) => api.del(`/customers/${customer.id}/group-placement-aliases/${id}/`),
    onSuccess: refresh,
  });
  const saved = aliases.data?.aliases ?? [];
  return (
    <details className="list-workspace" open={plan.unmatched_sites.length > 0 || undefined}>
      <summary className="cursor-pointer text-sm font-semibold text-slate-900">
        Mappings ({saved.length} saved{plan.unmatched_sites.length ? `, ${plan.unmatched_sites.length} site value${plan.unmatched_sites.length === 1 ? "" : "s"} not matched` : ""})
      </summary>
      <div className="mt-3 space-y-3 text-sm">
        <p className="text-slate-600">
          When a value is written differently from the VSA X name (for example an abbreviation), map it once and it is used for every device.
          A group value is mapped from its row: choose the group, then press <em>Remember</em>.
        </p>
        {plan.unmatched_sites.length ? (
          <table className="data-table w-full text-sm" aria-label="Site values not matched">
            <thead><tr><th className="px-2 py-1 text-left">{plan.rule.site_field} value</th><th className="px-2 py-1 text-left">Devices</th><th className="px-2 py-1 text-left">Site in VSA X</th></tr></thead>
            <tbody>
              {plan.unmatched_sites.map((u) => {
                const k = `${u.instance}:${u.value}`;
                return (
                  <tr key={k} className="border-t border-slate-100">
                    <td className="px-2 py-1">{u.value} {u.status === "site_ambiguous" ? <Badge tone="warn">several sites</Badge> : null}</td>
                    <td className="px-2 py-1 tabular-nums">{u.devices}</td>
                    <td className="px-2 py-1">
                      {canEdit ? (
                        <span className="flex flex-wrap gap-2">
                          <select className="input max-w-64" aria-label={`Site for ${u.value}`} value={picked[k] ?? ""} onChange={(e) => setPicked({ ...picked, [k]: e.target.value })}>
                            <option value="">Choose a site…</option>
                            {plan.sites.filter((s) => s.instance === u.instance).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
                          </select>
                          <button type="button" className="btn-secondary" disabled={!picked[k] || add.isPending}
                            onClick={() => add.mutate({ kind: "site", value: u.value, instance: u.instance, target: picked[k] ?? "" })}>Save mapping</button>
                        </span>
                      ) : <span className="text-xs text-slate-500">An administrator maps it.</span>}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        ) : null}
        {saved.length ? (
          <ul className="space-y-1" aria-label="Saved mappings">
            {saved.map((a) => (
              <li key={a.id} className="flex flex-wrap items-center gap-2">
                <Badge tone="neutral">{a.kind}</Badge> <span>{a.value}</span> <span aria-hidden="true">→</span> <strong>{a.target_name || a.target}</strong>
                {a.kind === "group" ? <span className="text-xs text-slate-500">(site {plan.sites.find((s) => s.id === a.site)?.name ?? a.site})</span> : null}
                {canEdit ? <button type="button" className="text-xs text-red-700 underline" disabled={remove.isPending} onClick={() => remove.mutate(a.id)}>Delete</button> : null}
              </li>
            ))}
          </ul>
        ) : <p className="text-xs text-slate-500">No mappings saved.</p>}
        {add.isError ? <p role="alert" className="text-sm text-red-700">{describeError(add.error)}</p> : null}
        {remove.isError ? <p role="alert" className="text-sm text-red-700">{describeError(remove.error)}</p> : null}
      </div>
    </details>
  );
}

export function PlacementMoves({ customer }: { customer: Customer }) {
  const qc = useQueryClient();
  const canEdit = customer.my_capabilities.includes("customer.group_move.approve");
  const canSuggest = customer.my_capabilities.includes("customer.group_move.propose");
  const rule = useQuery({
    queryKey: ["group-placement", customer.id, "rule"],
    queryFn: ({ signal }) => api.get<Rule>(`/customers/${customer.id}/group-placement/rule/`, undefined, signal),
  });
  const ready = Boolean(rule.data?.site_field);
  const plan = useQuery({
    queryKey: ["group-placement", customer.id, "plan"],
    queryFn: ({ signal }) => api.get<Plan>(`/customers/${customer.id}/group-placement/plan/`, undefined, signal),
    enabled: ready,
  });
  const [view, setView] = useState("todo");
  const [find, setFind] = useState("");
  const [choice, setChoice] = useState<Record<string, string>>({}); // asset -> chosen group (pick rows)
  const [unticked, setUnticked] = useState<Record<string, boolean>>({});
  const [round, setRound] = useState(0);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [results, setResults] = useState<Result[]>([]);
  const [scriptBusy, setScriptBusy] = useState(false);
  const [scriptError, setScriptError] = useState("");
  const stopRef = useRef(false);
  const remember = useMutation({
    mutationFn: (body: Record<string, string>) => api.post<Alias>(`/customers/${customer.id}/group-placement/aliases/`, body),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["group-placement", customer.id] }),
  });

  const data = plan.data;
  const targetOf = (r: Row) => (r.status === "move" ? r.target?.id ?? "" : PICK.includes(r.status) ? choice[r.asset_id] ?? "" : "");
  const movable = (data?.rows ?? []).filter((r) => targetOf(r) && !unticked[r.asset_id]);
  const filter = VIEWS.find(([id]) => id === view)?.[2] ?? (() => true);
  const needle = find.trim().toLowerCase();
  const shown = (data?.rows ?? []).filter(filter).filter((r) => !needle
    || [r.hostname, r.site_value, r.group_value, r.current_group, r.current_site, r.target?.name ?? ""].some((v) => v.toLowerCase().includes(needle)));
  const changed = () => setRound((n) => n + 1);

  const run = async (step: (r: Row) => Promise<Result>) => {
    setBusy(true);
    stopRef.current = false;
    const done: Result[] = [];
    setResults([]);
    for (const row of movable) {
      if (stopRef.current) { done.push({ device: "", ok: false, text: `Stopped: ${movable.length - done.length} device(s) were not sent.` }); break; }
      let result: Result;
      try { result = await step(row); } catch (error) { result = { device: row.hostname, ok: false, text: describeError(error) }; }
      done.push(result);
      setResults([...done]);
      if (result.stop) { done.push({ device: "", ok: false, text: `Stopped after this answer: the remaining ${movable.length - done.length} device(s) were not sent. Fix the cause first.` }); break; }
    }
    setResults([...done]);
    setBusy(false);
    changed();
    void qc.invalidateQueries({ queryKey: ["group-moves", customer.id] });
    void qc.invalidateQueries({ queryKey: ["group-placement", customer.id, "plan"] });
  };
  const moveAll = () => run(async (row) => ({ device: row.hostname, ...moveOutcome(await moveNow(customer.id, row.asset_id, targetOf(row), reason.trim())) }));
  const suggestAll = () => run(async (row) => {
    await api.post<Proposal>(`/customers/${customer.id}/group-moves/`, { asset: row.asset_id, target_group: targetOf(row), reason: reason.trim() });
    return { device: row.hostname, ok: true, text: "Suggested; waiting for an administrator" };
  });
  const downloadScript = async () => {
    setScriptBusy(true);
    setScriptError("");
    try {
      await apiDownloadPost(`/customers/${customer.id}/group-placement/script/`, { json: { moves: movable.map((r) => ({ asset: r.asset_id, target_group: targetOf(r) })) } });
    } catch (error) {
      setScriptError(describeError(error));
    } finally {
      setScriptBusy(false);
    }
  };
  const groups = new Set(movable.map(targetOf)).size;

  return (
    <div className="space-y-4">
      <p className="text-sm text-slate-600">
        Proposes a group for every device from its custom fields: the site field picks the VSA X site, the group field picks the agent group
        within that site. Devices without a group value get the site only, and you choose one of its groups. Nothing is moved until you approve.
      </p>
      <Setup customer={customer} canEdit={canEdit} open={rule.isSuccess && !ready} />
      {!ready ? null : (
        <QueryBoundary query={plan}>
          {(p) => (
            <div className="space-y-4">
              <Mappings customer={customer} plan={p} canEdit={canEdit} />
              <section aria-label="Proposed moves" className="list-workspace space-y-3">
                <div className="flex flex-wrap items-center gap-2 text-sm">
                  <Badge tone={p.to_move ? "good" : "neutral"}>{p.to_move} will be moved</Badge>
                  {PICK.some((s) => p.counts[s]) ? <Badge tone="warn">{PICK.reduce((n, s) => n + (p.counts[s] ?? 0), 0)} need a group chosen</Badge> : null}
                  {(p.counts.site_not_found ?? 0) + (p.counts.site_ambiguous ?? 0) ? <Badge tone="warn">{(p.counts.site_not_found ?? 0) + (p.counts.site_ambiguous ?? 0)} site not matched</Badge> : null}
                  <Badge tone="neutral">{(p.counts.already_there ?? 0) + (p.counts.in_site ?? 0)} already in place</Badge>
                  <button type="button" className="text-xs text-sky-800 underline" onClick={() => void plan.refetch()}>Check again</button>
                </div>
                {p.counts.stale ? <p role="alert" className="rounded bg-amber-50 px-3 py-2 text-sm text-amber-900 ring-1 ring-inset ring-amber-200">The inventory is out of date for {p.counts.stale} device(s). Run <strong>Sync now</strong> (Devices), then check again.</p> : null}
                <div className="flex flex-wrap items-end gap-2">
                  <div className="segmented flex-wrap" role="group" aria-label="Show">
                    {VIEWS.map(([id, label, f]) => <button key={id} type="button" aria-pressed={view === id} onClick={() => setView(id)}>{label} ({p.rows.filter(f).length})</button>)}
                  </div>
                  <label className="list-label">Find
                    <input className="input w-56" type="search" maxLength={100} value={find} placeholder="device, value, group" onChange={(e) => setFind(e.target.value)} />
                  </label>
                  <span className="text-xs text-slate-500" aria-live="polite">{shown.length} of {p.rows.length} shown</span>
                </div>
                <div className="max-h-[32rem] overflow-auto rounded border border-slate-200">
                  <table className="data-table w-full text-sm" aria-label="Devices and proposed groups">
                    <thead className="sticky top-0 bg-slate-50 text-left text-xs text-slate-600">
                      <tr>
                        <th className="px-2 py-1.5"><span className="sr-only">Move</span></th><th className="px-2 py-1.5">Device</th>
                        <th className="px-2 py-1.5">{p.rule.site_field}</th><th className="px-2 py-1.5">{p.rule.group_field || "Group field"}</th>
                        <th className="px-2 py-1.5">Now in</th><th className="px-2 py-1.5">Proposed group</th><th className="px-2 py-1.5">Result</th>
                      </tr>
                    </thead>
                    <tbody>
                      {shown.length === 0 ? <tr><td colSpan={7} className="px-2 py-3 text-center text-sm text-slate-500">No device matches.</td></tr> : null}
                      {shown.slice(0, 500).map((r) => {
                        const pick = PICK.includes(r.status);
                        const [label, tone] = STATUS[r.status] ?? [r.status, "neutral" as Tone];
                        return (
                          <tr key={r.asset_id} className="border-t border-slate-100 align-top">
                            <td className="px-2 py-1">
                              {targetOf(r) ? <input type="checkbox" aria-label={`Move ${r.hostname}`} checked={!unticked[r.asset_id]} disabled={busy}
                                onChange={(e) => { setUnticked({ ...unticked, [r.asset_id]: !e.target.checked }); changed(); }} /> : null}
                            </td>
                            <td className="px-2 py-1"><Link className="text-sky-800 underline" to={`/assets/${r.asset_id}`}>{r.hostname}</Link></td>
                            <td className="px-2 py-1">{r.site_value || <span className="text-slate-400">—</span>}{r.site && r.site.name !== r.site_value ? <span className="block text-xs text-slate-500">site {r.site.name}</span> : null}</td>
                            <td className="px-2 py-1">{r.group_value || <span className="text-slate-400">—</span>}</td>
                            <td className="px-2 py-1 text-xs">{r.current_group || "—"}{r.current_site ? <span className="block text-slate-500">{r.current_site}</span> : null}</td>
                            <td className="px-2 py-1">
                              {pick ? (
                                <span className="flex flex-wrap items-center gap-1">
                                  <select className="input max-w-56" aria-label={`Group for ${r.hostname}`} value={choice[r.asset_id] ?? ""} disabled={busy}
                                    onChange={(e) => { setChoice({ ...choice, [r.asset_id]: e.target.value }); changed(); }}>
                                    <option value="">Choose a group of {r.site?.name}…</option>
                                    {r.choices.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                                  </select>
                                  {canEdit && r.group_value && choice[r.asset_id] ? (
                                    <button type="button" className="text-xs text-sky-800 underline" disabled={remember.isPending}
                                      title={`Always use this group for "${r.group_value}" in ${r.site?.name}`}
                                      onClick={() => remember.mutate({ kind: "group", value: r.group_value, instance: r.instance, site: r.site?.id ?? "", target: choice[r.asset_id] ?? "" })}>Remember</button>
                                  ) : null}
                                </span>
                              ) : r.target ? <strong className="font-medium">{r.target.name}</strong> : <span className="text-slate-400">—</span>}
                            </td>
                            <td className="px-2 py-1 text-xs"><Badge tone={tone}>{label}</Badge> {r.note}{r.has_pending_suggestion ? " (an open suggestion exists)" : ""}</td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
                {shown.length > 500 ? <p className="text-xs text-slate-500">First 500 shown; use Find or the filters to narrow the list.</p> : null}
                {remember.isError ? <p role="alert" className="text-sm text-red-700">{describeError(remember.error)}</p> : null}

                {movable.length ? (
                  p.move_now_allowed ? (
                    <div className="space-y-2 rounded-md bg-slate-50 p-3 text-sm ring-1 ring-inset ring-slate-200" role="group" aria-label="Move the devices">
                      <label className="list-label max-w-xl">Note for the audit log (optional)
                        <input className="input" maxLength={1000} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. Placement from Ministry / Department" />
                      </label>
                      <ApproveChoices key={round} label="Approve the moves"
                        summary={<>Move <strong>{movable.length}</strong> device{movable.length === 1 ? "" : "s"} to <strong>{groups}</strong> group{groups === 1 ? "" : "s"} in VSA X (each device&apos;s new group policies apply). Press <em>Approve</em>, then choose <em>Apply</em>, <em>Download python script</em> or <em>Discard</em>.</>}
                        onApply={() => void moveAll()}
                        script={{ onClick: () => void downloadScript(), busy: scriptBusy }}
                        onDiscard={() => { setChoice({}); setUnticked(Object.fromEntries(movable.map((r) => [r.asset_id, true]))); setResults([]); changed(); }}
                        busy={busy}
                        applyNote={<p className="text-xs text-slate-500">The script moves the same ticked devices, each to its group, with the documented VSA X API. It asks for the API token when it runs; the token is never written into the file.</p>} />
                      {busy ? <button type="button" className="btn-secondary" onClick={() => { stopRef.current = true; }}>Stop after the current device</button> : null}
                      {scriptError ? <p role="alert" className="text-xs text-red-700">{scriptError}</p> : null}
                    </div>
                  ) : canSuggest ? (
                    <div className="space-y-2 rounded-md bg-slate-50 p-3 text-sm ring-1 ring-inset ring-slate-200" role="group" aria-label="Suggest the moves">
                      <p className="text-xs text-slate-600">{p.execution_available ? "An administrator approves and moves them under Group moves." : `Moving in VSA X is not available: ${p.execution_unavailable_reason || "not switched on."} The suggestions are recorded for an administrator.`}</p>
                      <label className="list-label max-w-xl">Reason (at least 10 characters)
                        <input className="input" maxLength={1000} value={reason} onChange={(e) => setReason(e.target.value)} />
                      </label>
                      <button type="button" className="btn-primary" disabled={reason.trim().length < 10 || busy} onClick={() => void suggestAll()}>Suggest {movable.length} move{movable.length === 1 ? "" : "s"}</button>
                    </div>
                  ) : null
                ) : <p className="text-sm text-slate-600">Nothing ticked to move.</p>}
                {results.length ? (
                  <ul aria-label="Move results" aria-live="polite" className="space-y-0.5 text-xs">
                    {busy ? <li>Working… {results.length} of {movable.length} done</li> : null}
                    {results.map((o, i) => <li key={i}>{o.device ? <><Badge tone={o.ok ? "good" : "bad"}>{o.ok ? "Done" : "Problem"}</Badge> {o.device}: </> : null}{o.text}</li>)}
                  </ul>
                ) : null}
              </section>
            </div>
          )}
        </QueryBoundary>
      )}
    </div>
  );
}
