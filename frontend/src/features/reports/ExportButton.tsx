import { useMutation, useQuery } from "@tanstack/react-query";
import { useId, useState } from "react";

import { api, describeError } from "../../lib/api";
import type { Customer, ReportRun } from "../../lib/types";
import { formatLabel } from "./reportOptions";

/** Requests an async, customer-scoped report and offers the (re-authorised) download once it is ready. */
export function ExportButton({
  customer,
  reportType,
  label,
  filters,
  formats = ["csv", "xlsx", "pdf", "docx"],
  options,
}: {
  customer: Customer;
  reportType: string;
  label: string;
  filters: Record<string, string>;
  formats?: string[];
  options?: Record<string, unknown>;
}) {
  const id = useId();
  const [format, setFormat] = useState(formats[0] ?? "csv");
  const [exported, setExported] = useState<{ id: string; scope: string } | null>(null);
  const cleanFilters = Object.fromEntries(Object.entries(filters).filter(([, v]) => v !== ""));
  const scope = JSON.stringify([customer.id, reportType, format, Object.entries(cleanFilters).sort(([a], [b]) => a.localeCompare(b)), options]);
  const runId = exported?.scope === scope ? exported.id : null;
  const request = useMutation({
    mutationFn: async () => {
      const requestedScope = scope;
      const run = await api.post<ReportRun>(`/customers/${customer.id}/reports/`, { report_type: reportType, format, filters: cleanFilters, ...(options ? { options } : {}) });
      return { run, scope: requestedScope };
    },
    onSuccess: ({ run, scope }) => setExported({ id: run.id, scope }),
  });
  const run = useQuery({
    queryKey: ["report-run", runId],
    queryFn: () => api.get<ReportRun>(`/reports/${runId}/`),
    enabled: runId !== null,
    refetchInterval: (q) => (q.state.data && ["queued", "running"].includes(q.state.data.state) ? 1500 : false),
  });

  return (
    <span className="flex flex-wrap items-center gap-2 text-sm">
      {/* Format and action read as one control: [Excel v | Export inventory]. */}
      <span className="inline-flex items-stretch">
      {formats.length > 1 ? (
        <>
          <label htmlFor={id} className="sr-only">{`${label} format`}</label>
          <select id={id} className="input rounded-r-none py-1" value={format} onChange={(e) => setFormat(e.target.value)}>
            {formats.map((f) => <option key={f} value={f}>{formatLabel(f)}</option>)}
          </select>
        </>
      ) : null}
      <button type="button" className={`btn-secondary whitespace-nowrap ${formats.length > 1 ? "-ml-px rounded-l-none" : ""}`} disabled={request.isPending} onClick={() => request.mutate()}>
        {label}
      </button>
      </span>
      <span aria-live="polite">
        {request.isError ? <span className="text-red-700">{describeError(request.error)}</span> : null}
        {run.data?.state === "completed" && run.data.download_available ? (
          <a className="text-sky-800 underline" href={`/api/v1/reports/${run.data.id}/download/`}>
            Download {formatLabel(run.data.format)} ({run.data.row_count} rows)
          </a>
        ) : null}
        {run.data && ["queued", "running"].includes(run.data.state) ? <span className="text-slate-500">Generating…</span> : null}
        {run.data?.state === "failed" ? <span className="text-red-700">Failed: {run.data.error_code}</span> : null}
      </span>
    </span>
  );
}
