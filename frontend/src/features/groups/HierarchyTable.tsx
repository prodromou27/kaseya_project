import { useState, type ReactNode } from "react";
import { Link } from "react-router";

import { Badge } from "../../components/ui";
import type { HierarchyResponse, NodeCounts } from "../../lib/types";
import { InfoTip } from "../../components/InfoTip";

/**
 * Sites & groups -> Hierarchy: organisation -> site -> group as one tree table. Every level has the same aligned
 * health columns (SIT-01/02), sites and organisations fold, zero is shown as a dash, and each count opens the devices
 * behind it with the same filter the backend counted with.
 */
type Level = "org" | "site" | "group";
type Row = {
  key: string; level: Level; name: string; id: string; source?: string; counts: NodeCounts; parent?: string;
  devices?: Record<string, string>; group?: { to: string; inactive: boolean; onboarding: boolean };
};

type Column = { key: string; label: string; hint: string; cell: (r: Row, link: (extra: Record<string, string>, path?: string) => string | undefined) => ReactNode };

const pct = (part: number, whole: number) => Math.round((part / whole) * 1000) / 10;

function columns(staleDays: number): Column[] {
  const count = (key: keyof NodeCounts, label: string, extra: Record<string, string>, warn = true): Column["cell"] => (r, link) => (
    <Num value={Number(r.counts[key] ?? 0)} warn={warn} label={`${r.name} ${label}`} to={link(extra)} />
  );
  return [
    { key: "compliance", label: "Compliance", hint: "Devices with no OS update available, of the devices whose OS updates were read", cell: (r, link) => {
      const { patch_known: known, patch_compliant: ok } = r.counts;
      if (!known) return <span className="text-xs text-slate-500">Not reported</span>;
      const value = pct(ok, known);
      const text = <span className="tabular-nums">{value}%</span>;
      const to = link({ missing_updates: "any" });
      const label = `${r.name} compliance: ${value}%, ${ok} of ${known} devices with update data; open devices with missing updates`;
      return to ? <Link className="underline decoration-slate-300 underline-offset-2 hover:decoration-sky-700" to={to} aria-label={label}>{text}</Link> : <span aria-label={label}>{text}</span>;
    } },
    { key: "patch_failed", label: "Failed", hint: "Devices with a patch failure in their collected notifications", cell: count("patch_failed", "Failed", { patch_failure: "any" }) },
    { key: "low_disk", label: "Low disk", hint: "System disk free space below the approved warning level", cell: count("low_disk", "Low disk", { issue: "low_disk" }) },
    { key: "offline", label: "Offline", hint: `Not seen for more than ${staleDays} days, or never seen`, cell: count("offline", "Offline", { offline: "true", offline_days: String(staleDays) }) },
    { key: "agent_not_installed", label: "No agent", hint: "The VSA X agent is not installed", cell: count("agent_not_installed", "No agent", { issue: "no_agent" }) },
    { key: "wrong_placement", label: "Wrong placement", hint: "Devices whose custom fields point to another group (placement rule)", cell: (r, link) => r.counts.wrong_placement === null
      ? <span className="inline-flex items-center text-xs text-slate-500">Not set up<InfoTip label="Why wrong placement is not set up">No placement rule is saved (Group moves → By custom fields).</InfoTip></span>
      : <Num value={r.counts.wrong_placement} warn label={`${r.name} Wrong placement`} to={link({ placement: "wrong" }, "/placement")} /> },
  ];
}

function rowsOf(h: HierarchyResponse): Row[] {
  const out: Row[] = [];
  for (const o of h.organizations) {
    const orgKey = `o:${o.instance_id ?? ""}:${o.external_id}`;
    const instance: Record<string, string> = o.instance_id ? { instance: o.instance_id } : {};
    out.push({ key: orgKey, level: "org", name: o.name || "(unnamed organisation)", id: `Org ${o.external_id}`, source: o.source, counts: o.counts,
      devices: { organization: o.external_id, ...instance } });
    for (const s of o.sites) {
      const siteKey = `${orgKey}/s:${s.external_id}`;
      out.push({ key: siteKey, level: "site", parent: orgKey, name: s.name || "(unnamed site)", id: `Site ${s.external_id}`, counts: s.counts,
        devices: { site: s.external_id, ...instance } });
      for (const g of s.groups) {
        const inst = g.instance_id ?? o.instance_id;
        out.push({
          key: `${siteKey}/g:${g.external_id}`, level: "group", parent: siteKey, name: g.name || "(unnamed group)", id: `Group ${g.external_id}`, counts: g.counts,
          devices: { group_id: g.external_id, ...(inst ? { instance: inst } : {}) },
          group: { to: `/groups/${g.external_id}${inst ? `?instance=${inst}` : ""}`, inactive: g.is_active === false, onboarding: Boolean(g.is_onboarding) },
        });
      }
    }
  }
  return out;
}

function Num({ value, to, warn, label }: { value: number; to?: string; warn?: boolean; label: string }) {
  if (!value) return <span className="text-slate-400" aria-label={`${label}: none`}>—</span>;
  const text = <span className={`tabular-nums ${warn ? "font-medium text-amber-800" : "text-slate-800"}`}>{value}</span>;
  return to ? <Link className="underline decoration-slate-300 underline-offset-2 hover:decoration-sky-700" to={to} aria-label={`${label}: ${value}, open devices`}>{text}</Link> : text;
}

export function HierarchyTable({ h, staleDays }: { h: HierarchyResponse; staleDays: number }) {
  const rows = rowsOf(h);
  const parents = rows.filter((r) => r.level !== "group").map((r) => r.key);
  const [closed, setClosed] = useState<Set<string>>(new Set());
  const [problemsOnly, setProblemsOnly] = useState(false);
  const isHidden = (r: Row): boolean => {
    let p = r.parent;
    while (p) {
      if (closed.has(p)) return true;
      p = rows.find((x) => x.key === p)?.parent;
    }
    return false;
  };
  const hasProblem = (c: NodeCounts) => c.offline + c.agent_not_installed + c.low_disk + c.patch_failed + (c.wrong_placement ?? 0) > 0;
  const cols = columns(staleDays);
  const shown = rows.filter((r) => !isHidden(r) && (!problemsOnly || r.level !== "group" || hasProblem(r.counts)));
  const toggle = (key: string) => setClosed((prev) => { const next = new Set(prev); if (next.has(key)) next.delete(key); else next.add(key); return next; });
  const devicesLink = (r: Row, extra: Record<string, string> = {}, path = "/assets") => r.devices ? `${path}?${new URLSearchParams({ ...r.devices, ...extra })}` : undefined;
  const indent: Record<Level, string> = { org: "pl-2", site: "pl-7", group: "pl-12" };

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <button type="button" className="btn-secondary" onClick={() => setClosed(new Set())}>Expand all</button>
        <button type="button" className="btn-secondary" onClick={() => setClosed(new Set(parents.filter((k) => k.includes("/s:"))))}>Collapse to sites</button>
        <label className="ml-2 flex items-center gap-2"><input type="checkbox" checked={problemsOnly} onChange={(e) => setProblemsOnly(e.target.checked)} />Only groups that need attention</label>
      </div>
      <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-card">
        <table className="data-table w-full text-sm" aria-label="Organisations, sites and groups">
          <thead className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-600">
            <tr>
              <th scope="col" className="px-3 py-2">Organisation / site / group</th>
              <th scope="col" className="px-3 py-2 text-right">Devices</th>
              {cols.map((c) => <th key={c.key} scope="col" className="whitespace-nowrap px-3 py-2 text-right">{c.label}{c.hint ? <InfoTip label={`About ${c.label}`}>{c.hint}</InfoTip> : null}</th>)}
            </tr>
          </thead>
          <tbody>
            {shown.map((r) => {
              const open = !closed.has(r.key);
              const bg = r.level === "org" ? "bg-slate-100/70" : r.level === "site" ? "bg-slate-50/60" : "";
              return (
                <tr key={r.key} className={`border-t border-slate-100 ${bg}`}>
                  <th scope="row" className={`py-2 pr-3 text-left font-normal ${indent[r.level]}`}>
                    <span className="flex items-start gap-1.5">
                      {r.level !== "group" ? (
                        <button type="button" className="mt-0.5 w-4 shrink-0 text-slate-500 hover:text-slate-900" aria-expanded={open} aria-label={`${open ? "Collapse" : "Expand"} ${r.name}`} onClick={() => toggle(r.key)}>
                          {open ? "▾" : "▸"}
                        </button>
                      ) : <span className="w-4 shrink-0" aria-hidden="true" />}
                      <span className="min-w-0">
                        {r.group ? <Link className="font-medium text-sky-800 hover:underline" to={r.group.to}>{r.name}</Link>
                          : <span className={r.level === "org" ? "font-semibold text-slate-900" : "font-medium text-slate-900"}>{r.name}</span>}
                        {r.group?.onboarding ? <> <Badge tone="info">Onboarding</Badge></> : null}
                        {r.group?.inactive ? <> <Badge tone="neutral">inactive</Badge></> : null}
                        <span className="block text-xs text-slate-500">{r.id}{r.source ? ` · ${r.source}` : ""}</span>
                      </span>
                    </span>
                  </th>
                  <td className="px-3 py-2 text-right"><Num value={r.counts.devices} to={devicesLink(r)} label={`${r.name} devices`} /></td>
                  {cols.map((c) => <td key={c.key} className="px-3 py-2 text-right">{c.cell(r, (extra, path) => devicesLink(r, extra, path))}</td>)}
                </tr>
              );
            })}
          </tbody>
          {h.unassigned.devices ? (
            <tfoot>
              <tr className="border-t border-slate-200 text-slate-600">
                <th scope="row" className="py-2 pl-12 pr-3 text-left font-normal">Outside the listed groups</th>
                <td className="px-3 py-2 text-right"><Num value={h.unassigned.devices} label="Outside the listed groups" /></td>
                {cols.map((c) => <td key={c.key} className="px-3 py-2 text-right">{c.cell({ key: "unassigned", level: "group", name: "Outside", id: "", counts: h.unassigned }, () => undefined)}</td>)}
              </tr>
            </tfoot>
          ) : null}
        </table>
      </div>
      <p className="text-xs text-slate-500">Click a number to open those devices. <em>Offline</em> means last seen more than {staleDays} days ago (the setting above) or never seen. <em>Compliance</em> covers only devices whose OS updates were read; <em>Not reported</em> means none were. <em>Wrong placement</em> needs a placement rule.</p>
    </div>
  );
}
