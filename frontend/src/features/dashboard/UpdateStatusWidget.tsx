import { useState } from "react";
import { Link } from "react-router";

import { ComplianceTrend } from "../../components/ComplianceTrend";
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
  const shown = parts.filter((p) => p.value);
  const gap = shown.length > 1 ? 1 : 0; // a single slice is a closed ring
  return (
    <svg viewBox="0 0 100 100" className="h-32 w-32 shrink-0" role="img" aria-label={`${label}: ${parts.map((p) => `${p.label} ${p.value}`).join(", ")}`}>
      {/* The grey track only for an empty ring: under segments it would show in the gaps instead of the card. */}
      {total ? null : <circle cx="50" cy="50" r={r} fill="none" stroke="var(--color-slate-100)" strokeWidth="14" />}
      {total ? shown.map((p) => {
        const len = (p.value / total) * circumference;
        const seg = (
          <circle key={p.label} cx="50" cy="50" r={r} fill="none" stroke={p.color} strokeWidth="14"
            strokeDasharray={`${Math.max(0, len - gap)} ${circumference}`} strokeDashoffset={-offset} transform="rotate(-90 50 50)">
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

export function UpdateStatusWidget({ data, title }: { data: OperationsSummary; title?: string }) {
  const [view, setView] = useState<"os" | "third_party">("os");
  const parts = slices(data.update_status, view);
  const name = view === "os" ? "OS update status" : "Third-party update status";
  const target = data.kpis.patch_target_pct;
  return (
    <Widget title={title || "Update status"} detailsTo={view === "os" ? "/windows-updates" : "/software"}>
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
        <ComplianceTrend points={data.compliance_trend} target={target} />
      </div>
    </Widget>
  );
}
