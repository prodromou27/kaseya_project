import { useState } from "react";

export type ReportGroup = { value: string; count: number };
export type ChartKind = "table" | "bar" | "line" | "donut";

/** Dataviz reference categorical order (light / dark selected per theme via CSS variables in the SVG). */
// Theme tokens (`--color-chart-*` in index.css), so the dark theme uses its own validated steps.
const SERIES = [1, 2, 3, 4, 5, 6, 7, 8].map((n) => `var(--color-chart-${n})`);
const DONUT_SLICES = 8; // the 9th category never gets a generated hue: it folds into "(others)"

export const OTHERS = "(others)"; // the backend uses the same name for groups past its limit

export function donutGroups(groups: ReportGroup[]): ReportGroup[] {
  if (groups.length <= DONUT_SLICES) return groups;
  const real = groups.filter((g) => g.value !== OTHERS);
  const rest = groups.filter((g) => g.value === OTHERS).reduce((n, g) => n + g.count, 0);
  const head = real.slice(0, DONUT_SLICES - 1);
  return [...head, { value: OTHERS, count: rest + real.slice(DONUT_SLICES - 1).reduce((n, g) => n + g.count, 0) }];
}

function Bars({ groups, name }: { groups: ReportGroup[]; name: string }) {
  const max = Math.max(1, ...groups.map((g) => g.count));
  const shown = groups.slice(0, 20);
  const row = 22;
  return (
    <svg role="img" aria-label={`${name}: ${shown.map((g) => `${g.value}: ${g.count}`).join(", ")}`} viewBox={`0 0 400 ${shown.length * row}`}
      className="w-full" style={{ maxHeight: shown.length * row * 1.5 }}>
      {shown.map((g, i) => {
        const w = Math.max(2, (g.count / max) * 220);
        return (
          <g key={g.value} transform={`translate(0 ${i * row})`}>
            <title>{`${g.value}: ${g.count}`}</title>
            <text x="130" y="15" textAnchor="end" className="fill-slate-700 text-[11px]">{g.value.length > 22 ? `${g.value.slice(0, 21)}…` : g.value}</text>
            <rect x="136" y="4" width={w} height="14" rx="2" style={{ fill: SERIES[0] }} />
            <text x={140 + w} y="15" className="fill-slate-700 text-[11px] tabular-nums">{g.count}</text>
          </g>
        );
      })}
    </svg>
  );
}

function Line({ groups, name }: { groups: ReportGroup[]; name: string }) {
  const points = groups.filter((g) => g.value !== "(empty)");
  const max = Math.max(1, ...points.map((g) => g.count));
  const x = (i: number) => 40 + (points.length <= 1 ? 160 : (i / (points.length - 1)) * 340);
  const y = (n: number) => 150 - (n / max) * 130;
  return (
    <svg role="img" aria-label={`${name}: ${points.map((g) => `${g.value}: ${g.count}`).join(", ")}`} viewBox="0 0 400 170" className="w-full max-h-64">
      <line x1="40" x2="380" y1="150" y2="150" stroke="currentColor" className="text-slate-300" />
      <text x="34" y="154" textAnchor="end" className="fill-slate-500 text-[10px]">0</text>
      <text x="34" y="24" textAnchor="end" className="fill-slate-500 text-[10px] tabular-nums">{max}</text>
      <polyline fill="none" style={{ stroke: SERIES[0] }} strokeWidth="2" points={points.map((g, i) => `${x(i)},${y(g.count)}`).join(" ")} />
      {points.map((g, i) => (
        <circle key={g.value} cx={x(i)} cy={y(g.count)} r="4" style={{ fill: SERIES[0] }}><title>{`${g.value}: ${g.count}`}</title></circle>
      ))}
      {points.length ? <>
        <text x="40" y="166" className="fill-slate-500 text-[10px]">{points[0]?.value}</text>
        <text x="380" y="166" textAnchor="end" className="fill-slate-500 text-[10px]">{points[points.length - 1]?.value}</text>
      </> : null}
    </svg>
  );
}

function Donut({ groups, name }: { groups: ReportGroup[]; name: string }) {
  const slices = donutGroups(groups);
  const total = slices.reduce((n, g) => n + g.count, 0) || 1;
  const r = 40;
  const c = 2 * Math.PI * r;
  let offset = 0;
  return (
    <div className="flex flex-wrap items-center gap-4">
      <svg role="img" aria-label={`${name}: ${slices.map((g) => `${g.value}: ${g.count}`).join(", ")}`} viewBox="0 0 100 100" className="h-40 w-40 -rotate-90">
        {slices.map((g, i) => {
          const len = (g.count / total) * c;
          const el = (
            <circle key={g.value} cx="50" cy="50" r={r} fill="none" style={{ stroke: SERIES[i % SERIES.length] }} strokeWidth="14"
              strokeDasharray={`${Math.max(0, len - 0.6)} ${c - Math.max(0, len - 0.6)}`} strokeDashoffset={-offset}>
              <title>{`${g.value}: ${g.count}`}</title>
            </circle>
          );
          offset += len;
          return el;
        })}
      </svg>
      <ul aria-label="Legend" className="space-y-1 text-xs">
        {slices.map((g, i) => (
          <li key={g.value} className="flex items-center gap-2">
            <span aria-hidden="true" className="inline-block h-2.5 w-2.5 rounded-sm" style={{ background: SERIES[i % SERIES.length] }} />
            <span className="text-slate-700">{g.value}</span><span className="tabular-nums text-slate-900">{g.count}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** RPB-04: a grouped report as a chart (one axis, tooltips, legend for the donut) with a table view of the counts. */
export function ReportChart({ groups, chart, label, truncated = false }: { groups: ReportGroup[]; chart: ChartKind; label: string; truncated?: boolean }) {
  const name = `Rows by ${label}`;
  const [asTable, setAsTable] = useState(chart === "table");
  return (
    <figure aria-label={name} className="space-y-2">
      <div className="flex items-center justify-between gap-2">
        <figcaption className="text-sm font-semibold text-slate-900">{name}</figcaption>
        {chart !== "table" ? (
          <button type="button" className="text-xs text-sky-800 underline" aria-pressed={asTable} onClick={() => setAsTable(!asTable)}>
            {asTable ? "Show as chart" : "Show as table"}
          </button>
        ) : null}
      </div>
      {asTable || chart === "table" ? (
        <table className="min-w-[16rem] text-left text-sm" aria-label={name}>
          <thead className="text-xs text-slate-600"><tr><th scope="col" className="py-1 pr-6">{label}</th><th scope="col" className="py-1 text-right">Rows</th></tr></thead>
          <tbody className="divide-y divide-slate-100">
            {groups.map((g) => <tr key={g.value}><td className="py-1 pr-6">{g.value}</td><td className="py-1 text-right tabular-nums">{g.count}</td></tr>)}
          </tbody>
        </table>
      ) : chart === "bar" ? <Bars groups={groups} name={name} />
        : chart === "line" ? <Line groups={groups} name={name} />
        : <Donut groups={groups} name={name} />}
      {truncated ? <p className="text-xs text-slate-500">{chart === "line" ? "Only the latest 50 days are shown." : "Only the 50 largest groups are listed; the rest are counted as (others)."}</p> : null}
      {chart === "bar" && groups.length > 20 && !asTable ? <p className="text-xs text-slate-500">The chart shows the 20 largest groups; the table lists all.</p> : null}
    </figure>
  );
}
