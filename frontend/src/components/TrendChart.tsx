import { useEffect, useId, useMemo, useRef, useState, type PointerEvent } from "react";

/**
 * Small multi-series line chart (one shared axis — every series must share a unit).
 * Palette: categorical slots 1–3 from the theme (`--color-chart-*`, light and dark steps validated; slot 3 is
 * below 3:1 contrast, so series are direct-labelled at line ends where there is room, there is always a legend, and a
 * table view is always available).
 *
 * The chart is drawn at its real pixel width (measured), not scaled from a fixed viewBox: text stays 11px on a phone
 * and on a wide screen, and the plot uses the whole card.
 */
export type TrendSeries = { key: string; label: string; values: (number | null)[] };

// Theme tokens, applied with `style` (CSS variables are not reliable in SVG presentation attributes).
const COLORS = ["var(--color-chart-1)", "var(--color-chart-2)", "var(--color-chart-3)"];
const H = 240;
const FONT = 11;
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** A rounded axis: 0 to a "nice" maximum in 4 equal steps just above the largest value (130 -> 0..160, not 0..200). */
export function niceScale(maxValue: number): { max: number; ticks: number[] } {
  if (maxValue <= 0) return { max: 4, ticks: [0, 1, 2, 3, 4] };
  const raw = maxValue / 4;
  const p = 10 ** Math.floor(Math.log10(raw));
  const step = ([1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10].map((m) => m * p).find((s) => s >= raw) ?? 10 * p);
  const nice = Number.isInteger(step) ? step : Math.ceil(step);
  return { max: nice * 4, ticks: [0, 1, 2, 3, 4].map((k) => k * nice) };
}

/** "2026-11-24" -> "24 Nov"; anything else is shown as given. */
export function shortDay(label: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(label);
  return m ? `${Number(m[3])} ${MONTHS[Number(m[2]) - 1] ?? m[2]}` : label;
}

/** Indexes of up to `count` evenly spaced x labels, always including the first and the last. */
export function tickIndexes(n: number, count: number): number[] {
  if (n <= 1) return [0];
  const k = Math.max(2, Math.min(count, n));
  return [...new Set(Array.from({ length: k }, (_, j) => Math.round((j * (n - 1)) / (k - 1))))];
}

function useWidth<T extends HTMLElement>(fallback: number) {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState(fallback);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const measure = () => { if (el.clientWidth > 0) setWidth(el.clientWidth); };
    measure();
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return [ref, width] as const;
}

export function TrendChart({
  title,
  unit,
  xLabels,
  series,
}: {
  title: string;
  unit: string;
  xLabels: string[];
  series: TrendSeries[];
}) {
  const id = useId();
  const [hover, setHover] = useState<number | null>(null);
  const [showTable, setShowTable] = useState(false);
  const [box, W] = useWidth<HTMLDivElement>(720);
  const { max, ticks } = useMemo(
    () => niceScale(Math.max(0, ...series.flatMap((s) => s.values.filter((v): v is number => v !== null)))),
    [series],
  );
  const n = xLabels.length;
  // Direct labels at the line ends only when the chart is wide enough; the legend always names the lines.
  const longest = Math.max(...series.map((s) => s.label.length + 6));
  const endLabels = W >= 560;
  const M = { top: 10, right: endLabels ? Math.min(190, 12 + longest * 6.2) : 12, bottom: 26, left: 40 };
  const innerW = Math.max(40, W - M.left - M.right);
  const innerH = H - M.top - M.bottom;
  const x = (i: number) => M.left + (n <= 1 ? innerW / 2 : (i * innerW) / (n - 1));
  const y = (v: number) => M.top + innerH - (v / max) * innerH;
  // End-of-line labels: push them apart when two lines end at (nearly) the same height.
  const labelY: Record<number, number> = {};
  {
    const ends = series
      .map((s, si) => {
        const idx = s.values.map((v, i) => (v === null ? -1 : i)).filter((i) => i >= 0).at(-1);
        return idx === undefined ? null : { si, py: y(s.values[idx] as number) };
      })
      .filter((e): e is { si: number; py: number } => e !== null)
      .sort((a, b) => a.py - b.py);
    ends.forEach((e, k) => {
      const prev = ends[k - 1];
      if (prev && e.py - prev.py < FONT + 3) e.py = prev.py + FONT + 3;
      labelY[e.si] = e.py;
    });
  }
  const xTicks = tickIndexes(n, Math.max(2, Math.floor(innerW / 90)));

  const onMove = (e: PointerEvent<SVGRectElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const px = ((e.clientX - rect.left) / rect.width) * innerW;
    setHover(n <= 1 ? 0 : Math.max(0, Math.min(n - 1, Math.round((px / innerW) * (n - 1)))));
  };
  const tipLeft = hover === null ? 0 : x(hover) > W / 2 ? undefined : x(hover) + 10;
  const tipRight = hover === null || tipLeft !== undefined ? undefined : W - x(hover) + 10;

  if (n === 0) return null;
  return (
    <figure className="m-0" aria-labelledby={`${id}-t`}>
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <figcaption id={`${id}-t`} className="text-sm font-semibold text-slate-700">
          {title} <span className="font-normal text-slate-500">({unit})</span>
        </figcaption>
        <div className="flex items-center gap-3 text-xs text-slate-600">
          <ul className="flex flex-wrap gap-x-3 gap-y-1" aria-label="Legend">
            {series.map((s, i) => (
              <li key={s.key} className="flex items-center gap-1">
                <span aria-hidden="true" className={`inline-block h-0.5 w-4 legend-swatch-${i}`} />
                {s.label}
              </li>
            ))}
          </ul>
          <button type="button" className="underline" aria-pressed={showTable} onClick={() => setShowTable((v) => !v)}>
            {showTable ? "Show chart" : "Show table"}
          </button>
        </div>
      </div>
      {showTable ? (
        <div className="overflow-x-auto">
          <table className="min-w-full text-xs">
            <caption className="sr-only">{title}</caption>
            <thead>
              <tr>
                <th scope="col" className="px-2 py-1 text-left">Day (UTC)</th>
                {series.map((s) => <th key={s.key} scope="col" className="px-2 py-1 text-right">{s.label}</th>)}
              </tr>
            </thead>
            <tbody>
              {xLabels.map((label, i) => (
                <tr key={`${label}-${i}`} className="border-t border-slate-100">
                  <th scope="row" className="px-2 py-1 text-left font-normal">{label}</th>
                  {series.map((s) => <td key={s.key} className="px-2 py-1 text-right tabular-nums">{s.values[i] ?? "n/a"}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : n === 1 ? (
        <div className="rounded-lg bg-slate-50 px-3 py-3 text-sm ring-1 ring-inset ring-slate-200">
          <ul className="flex flex-wrap gap-x-6 gap-y-1" aria-label={`Values on ${xLabels[0]}`}>
            {series.map((s, si) => (
              <li key={s.key} className="flex items-center gap-1.5 text-slate-700">
                <span aria-hidden="true" className={`inline-block h-2 w-2 rounded-full legend-dot-${si}`} />
                {s.label}: <span className="font-semibold tabular-nums text-slate-900">{s.values[0] ?? "n/a"}</span>
              </li>
            ))}
          </ul>
          <p className="mt-1.5 text-xs text-slate-500">Only {xLabels[0]} so far. The lines appear from the second day of data.</p>
        </div>
      ) : (
        <div ref={box} className="relative w-full">
          <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} className="block max-w-full" role="img" aria-label={`${title}. Use “Show table” for the values.`}>
            {ticks.map((t) => (
              <g key={t}>
                <line x1={M.left} x2={M.left + innerW} y1={y(t)} y2={y(t)} className={t === 0 ? "stroke-slate-300" : "stroke-slate-100"} strokeWidth={1} />
                <text x={M.left - 6} y={y(t) + 4} textAnchor="end" fontSize={FONT} className="fill-slate-500">{t}</text>
              </g>
            ))}
            {xTicks.map((i, k) => (
              <text key={i} x={x(i)} y={H - 7} fontSize={FONT} className="fill-slate-500"
                    textAnchor={k === 0 ? "start" : k === xTicks.length - 1 ? "end" : "middle"}>
                {shortDay(xLabels[i] ?? "")}
              </text>
            ))}
            {series.map((s, si) => {
              type Pt = { px: number; py: number; v: number; i: number };
              const segments: Pt[][] = [];
              let current: Pt[] = [];
              s.values.forEach((v, i) => {
                if (v === null) {
                  if (current.length) segments.push(current);
                  current = [];
                } else {
                  current.push({ px: x(i), py: y(v), v, i });
                }
              });
              if (current.length) segments.push(current);
              const last = segments.at(-1)?.at(-1);
              return (
                <g key={s.key}>
                  {segments.map((seg, k) => {
                    const first = seg[0];
                    if (seg.length === 1 && first) {
                      return <circle key={k} cx={first.px} cy={first.py} r={3} style={{ fill: COLORS[si] }} />;
                    }
                    return (
                      <polyline key={k} points={seg.map((p) => `${p.px},${p.py}`).join(" ")} fill="none" style={{ stroke: COLORS[si] }}
                                strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
                    );
                  })}
                  {last ? <circle cx={last.px} cy={last.py} r={3} style={{ fill: COLORS[si] }} /> : null}
                  {last && endLabels ? (
                    <text x={last.px + 8} y={(labelY[si] ?? last.py) + 4} fontSize={FONT} className="fill-slate-700">
                      {`${s.label}: ${last.v}`}
                    </text>
                  ) : null}
                </g>
              );
            })}
            {hover !== null ? (
              <g>
                <line x1={x(hover)} x2={x(hover)} y1={M.top} y2={M.top + innerH} className="stroke-slate-400" strokeWidth={1} strokeDasharray="3 3" />
                {series.map((s, si) => {
                  const v = s.values[hover];
                  return v === null || v === undefined ? null : (
                    <circle key={s.key} cx={x(hover)} cy={y(v)} r={4.5} className="stroke-white" style={{ fill: COLORS[si] }} strokeWidth={2} />
                  );
                })}
              </g>
            ) : null}
            <rect x={M.left} y={M.top} width={innerW} height={innerH} fill="transparent"
                  onPointerMove={onMove} onPointerLeave={() => setHover(null)} />
          </svg>
          {hover !== null ? (
            <div role="status" style={{ left: tipLeft, right: tipRight }}
                 className="pointer-events-none absolute top-1 min-w-36 rounded-md border border-slate-200 bg-white px-2.5 py-1.5 text-xs shadow-lg">
              <div className="mb-0.5 font-medium text-slate-800">{shortDay(xLabels[hover] ?? "")}</div>
              {series.map((s, si) => (
                <div key={s.key} className="flex items-center gap-1.5 text-slate-700">
                  <span aria-hidden="true" className={`inline-block h-2 w-2 rounded-full legend-dot-${si}`} />
                  <span className="flex-1">{s.label}</span>
                  <span className="font-semibold tabular-nums text-slate-900">{s.values[hover] ?? "n/a"}</span>
                </div>
              ))}
            </div>
          ) : null}
        </div>
      )}
    </figure>
  );
}
