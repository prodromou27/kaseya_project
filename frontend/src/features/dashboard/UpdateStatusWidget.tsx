import { useState } from "react";
import { Link } from "react-router";

import { StatusIcon, Widget, type Status } from "../../components/frame";
import type { OperationsSummary } from "../../lib/types";

type Slice = { label: string; value: number; status: Status; color: string; to?: string };

/** Status colours carry meaning only (spec §6); each slice also has an icon and a label in the table. */
const COLOR = { ok: "var(--color-emerald-600)", fail: "var(--color-red-600)", warn: "var(--color-amber-500)", unknown: "var(--color-slate-400)" } as const;

function slices(data: OperationsSummary["update_status"], view: "os" | "third_party"): Slice[] {
  if (view === "os") {
    const s = data.os;
    return [
      { label: "Up to date", value: s.compliant, status: "ok", color: COLOR.ok },
      { label: "Missing critical", value: s.missing_critical, status: "fail", color: COLOR.fail, to: "/windows-updates?state=available&severity=Critical" },
      { label: "Missing other updates", value: s.missing_other, status: "warn", color: COLOR.warn, to: "/windows-updates?state=available" },
      { label: "Not reporting", value: s.not_reporting, status: "unknown", color: COLOR.unknown },
    ];
  }
  const t = data.third_party;
  return [
    { label: "Current", value: t.current, status: "ok", color: COLOR.ok, to: "/software" },
    { label: "Outdated", value: t.outdated, status: "warn", color: COLOR.warn, to: "/software?state=outdated" },
    { label: "Unknown", value: t.unknown, status: "unknown", color: COLOR.unknown, to: "/software" },
  ];
}

/** A ring split into segments with a 2px surface gap; hover shows the label and count. */
function Donut({ parts, label }: { parts: Slice[]; label: string }) {
  const total = parts.reduce((n, p) => n + p.value, 0);
  const r = 40;
  const circumference = 2 * Math.PI * r;
  let offset = 0;
  return (
    <svg viewBox="0 0 100 100" className="h-32 w-32 shrink-0" role="img" aria-label={`${label}: ${parts.map((p) => `${p.label} ${p.value}`).join(", ")}`}>
      <circle cx="50" cy="50" r={r} fill="none" stroke="var(--color-slate-100)" strokeWidth="14" />
      {total ? parts.filter((p) => p.value).map((p) => {
        const len = (p.value / total) * circumference;
        const seg = (
          <circle key={p.label} cx="50" cy="50" r={r} fill="none" stroke={p.color} strokeWidth="14"
            strokeDasharray={`${Math.max(0, len - 1)} ${circumference}`} strokeDashoffset={-offset} transform="rotate(-90 50 50)">
            <title>{`${p.label}: ${p.value}`}</title>
          </circle>
        );
        offset += len;
        return seg;
      }) : null}
      <text x="50" y="54" textAnchor="middle" className="fill-current text-slate-900" fontSize="14" fontWeight="600">{total}</text>
    </svg>
  );
}

/** One axis (0-100%), the compliance line and a dashed target line; each point has a tooltip. */
function TrendChart({ points, target }: { points: OperationsSummary["compliance_trend"]; target: number }) {
  const w = 300;
  const h = 110;
  const pad = { l: 30, r: 6, t: 6, b: 16 };
  const x = (i: number) => pad.l + (points.length > 1 ? (i / (points.length - 1)) * (w - pad.l - pad.r) : (w - pad.l - pad.r) / 2);
  const y = (pct: number) => pad.t + (1 - pct / 100) * (h - pad.t - pad.b);
  const known = points.map((p, i) => ({ ...p, i })).filter((p): p is { day: string; pct: number; i: number } => p.pct !== null);
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="h-28 w-full text-slate-500" role="img" aria-label={`Patch compliance over ${points.length} days against a ${target}% target`}>
      {[0, 50, 100].map((v) => (
        <g key={v}>
          <line x1={pad.l} x2={w - pad.r} y1={y(v)} y2={y(v)} stroke="currentColor" strokeOpacity="0.2" />
          <text x={pad.l - 4} y={y(v) + 3} textAnchor="end" fontSize="8" fill="currentColor">{v}%</text>
        </g>
      ))}
      <line x1={pad.l} x2={w - pad.r} y1={y(target)} y2={y(target)} stroke="currentColor" strokeDasharray="4 3"><title>{`Target ${target}%`}</title></line>
      <polyline fill="none" stroke="var(--color-action)" strokeWidth="2" points={known.map((p) => `${x(p.i)},${y(p.pct)}`).join(" ")} />
      {known.map((p) => (
        <circle key={p.day} cx={x(p.i)} cy={y(p.pct)} r="4" fill="var(--color-action)" stroke="var(--color-surface, white)" strokeWidth="2">
          <title>{`${p.day}: ${p.pct}%`}</title>
        </circle>
      ))}
    </svg>
  );
}

export function UpdateStatusWidget({ data }: { data: OperationsSummary }) {
  const [view, setView] = useState<"os" | "third_party">("os");
  const [trendTable, setTrendTable] = useState(false);
  const parts = slices(data.update_status, view);
  const name = view === "os" ? "OS update status" : "Third-party update status";
  const target = data.kpis.patch_target_pct;
  return (
    <Widget title="Update status" detailsTo={view === "os" ? "/windows-updates" : "/software"}>
      <div role="group" aria-label="Update type" className="mb-3 inline-flex rounded-md border border-slate-200 p-0.5 text-xs">
        {([["os", "OS"], ["third_party", "Third-party"]] as const).map(([id, label]) => (
          <button key={id} type="button" aria-pressed={view === id} onClick={() => setView(id)}
            className={`rounded px-2.5 py-1 font-medium ${view === id ? "bg-slate-100 text-slate-900" : "text-slate-500 hover:text-slate-800"}`}>{label}</button>
        ))}
      </div>
      <div className="flex flex-wrap items-center gap-4">
        <Donut parts={parts} label={name} />
        <table className="min-w-48 flex-1 text-sm" aria-label={name}>
          <thead className="sr-only"><tr><th scope="col">Status</th><th scope="col">Count</th></tr></thead>
          <tbody>
            {parts.map((p) => (
              <tr key={p.label}>
                <th scope="row" className="py-1 text-left font-normal">
                  <span className="inline-flex items-center gap-2">
                    <span aria-hidden="true" className="h-2.5 w-2.5 rounded-sm" style={{ background: p.color }} />
                    <StatusIcon status={p.status} label={p.label} decorative />
                    {p.to ? <Link to={p.to} className="text-slate-700 hover:underline">{p.label}</Link> : <span className="text-slate-700">{p.label}</span>}
                  </span>
                </th>
                <td className="py-1 text-right font-semibold tabular-nums text-slate-900">{p.value}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="mt-4 border-t border-slate-100 pt-3">
        <div className="mb-1 flex items-center justify-between gap-2">
          <h3 className="text-xs font-semibold text-slate-700">Patch compliance, last 30 days <span className="font-normal text-slate-500">· dashed line: target {target}%</span></h3>
          <button type="button" className="text-xs font-medium text-sky-800 hover:underline" onClick={() => setTrendTable((t) => !t)}>
            {trendTable ? "Show trend as chart" : "Show trend as table"}
          </button>
        </div>
        {!data.compliance_trend.length ? <p className="text-xs text-slate-500">History appears from the second day of data.</p>
          : trendTable ? (
            <table className="w-full text-sm" aria-label="Patch compliance, last 30 days">
              <thead className="text-left text-xs text-slate-500"><tr><th scope="col" className="py-1">Day</th><th scope="col" className="py-1 text-right">Compliance</th></tr></thead>
              <tbody>
                {data.compliance_trend.map((p) => (
                  <tr key={p.day}><td className="py-0.5">{p.day}</td><td className="py-0.5 text-right tabular-nums">{p.pct === null ? "—" : `${p.pct}%`}</td></tr>
                ))}
              </tbody>
            </table>
          ) : <TrendChart points={data.compliance_trend} target={target} />}
      </div>
    </Widget>
  );
}
