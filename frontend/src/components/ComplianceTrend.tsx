import { useState } from "react";

import { shortDay } from "./TrendChart";

export type CompliancePoint = { day: string; pct: number | null };

type Known = { day: string; pct: number; i: number };

/** Consecutive known points (by day index) grouped together. */
function runs(known: Known[]): Known[][] {
  const out: Known[][] = [];
  for (const p of known) {
    const last = out.at(-1);
    if (last && last.at(-1)?.i === p.i - 1) last.push(p);
    else out.push([p]);
  }
  return out;
}

/** One axis (0-100%), the compliance line and a dashed target line; each point has a tooltip. */
function Chart({ points, target }: { points: CompliancePoint[]; target: number }) {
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
      {/* One line per run of consecutive days with data: a day without data breaks the line, never bridged. */}
      {runs(known).filter((run) => run.length > 1).map((run) => (
        <polyline key={run[0]?.day} fill="none" stroke="var(--color-action)" strokeWidth="2" points={run.map((p) => `${x(p.i)},${y(p.pct)}`).join(" ")} />
      ))}
      {points.length ? (
        <>
          <text x={x(0)} y={h - 3} fontSize="8" fill="currentColor" textAnchor={points.length > 1 ? "start" : "middle"}>{shortDay(points[0]?.day ?? "")}</text>
          {points.length > 1 ? <text x={x(points.length - 1)} y={h - 3} fontSize="8" fill="currentColor" textAnchor="end">{shortDay(points.at(-1)?.day ?? "")}</text> : null}
        </>
      ) : null}
      {known.map((p) => (
        <circle key={p.day} cx={x(p.i)} cy={y(p.pct)} r="4" fill="var(--color-action)" stroke="var(--color-surface, white)" strokeWidth="2">
          <title>{`${p.day}: ${p.pct}%`}</title>
        </circle>
      ))}
    </svg>
  );
}

/** OPS-03 / PAT-05: the 30-day patch compliance trend with a dashed target line and a table view. */
export function ComplianceTrend({ points, target }: { points: CompliancePoint[]; target: number }) {
  const [table, setTable] = useState(false);
  return (
    <>
      <div className="mb-1 flex items-center justify-between gap-2">
        <h3 className="text-xs font-semibold text-slate-700">Patch compliance, last 30 days <span className="font-normal text-slate-500">· dashed line: target {target}%</span></h3>
        <button type="button" className="text-xs font-medium text-sky-800 hover:underline" onClick={() => setTable((t) => !t)}>
          {table ? "Show trend as chart" : "Show trend as table"}
        </button>
      </div>
      {!points.length ? <p className="text-xs text-slate-500">History appears from the second day of data.</p>
        : table ? (
          <table className="w-full text-sm" aria-label="Patch compliance, last 30 days">
            <thead className="text-left text-xs text-slate-500"><tr><th scope="col" className="py-1">Day</th><th scope="col" className="py-1 text-right">Compliance</th></tr></thead>
            <tbody>
              {points.map((p) => (
                <tr key={p.day}><td className="py-0.5">{p.day}</td><td className="py-0.5 text-right tabular-nums">{p.pct === null ? "—" : `${p.pct}%`}</td></tr>
              ))}
            </tbody>
          </table>
        ) : <Chart points={points} target={target} />}
    </>
  );
}
