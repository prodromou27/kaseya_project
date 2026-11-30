import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { Notice } from "../../components/ui";
import { api, describeError } from "../../lib/api";
import { formatUtc } from "../../lib/format";

type Retention = {
  generation_retention_days: number; updated_at: string | null; updated_by: string | null;
  last_run_at: string | null; last_pruned_count: number; prunable_now: number;
};

/** RET-01: how long old dataset snapshots keep their per-device detail. */
export function RetentionPanel() {
  const qc = useQueryClient();
  const query = useQuery({ queryKey: ["retention"], queryFn: ({ signal }) => api.get<Retention>("/retention/", undefined, signal) });
  const [days, setDays] = useState("");
  useEffect(() => { if (query.data) setDays(String(query.data.generation_retention_days)); }, [query.data]);
  const save = useMutation({
    mutationFn: () => api.post<Retention>("/retention/", { generation_retention_days: Number(days) }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["retention"] }),
  });
  const prune = useMutation({
    mutationFn: () => api.post<Retention>("/retention/run/", {}),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["retention"] }),
  });
  const d = query.data;
  const n = Number(days);
  const valid = Number.isInteger(n) && n >= 0 && n <= 3650;
  return (
    <section aria-label="Data retention" className="list-workspace max-w-2xl space-y-4">
      <div>
        <h2 className="text-sm font-semibold text-slate-900">Data retention</h2>
        <p className="mt-1 text-sm text-slate-600">
          How long old inventory snapshots keep their full per-device detail. Snapshots older than this have their
          device observations removed to save space; the snapshot and its summary stay, and the <strong>current</strong>
          {" "}snapshot and any snapshot a report pinned are never removed. History and trends older than the window
          disappear. <strong>0 keeps everything.</strong> Pruning runs daily.
        </p>
      </div>
      {query.isError ? <Notice tone="bad">{describeError(query.error)}</Notice> : null}
      {d ? (
        <>
          <label className="flex flex-wrap items-end gap-2 text-sm">
            <span className="flex flex-col gap-1 text-xs font-medium text-slate-600">Keep snapshots for (days)
              <input className="input w-32" type="number" min={0} max={3650} value={days} onChange={(e) => setDays(e.target.value)} />
            </span>
            <button type="button" className="btn-primary" disabled={!valid || save.isPending || Number(days) === d.generation_retention_days} onClick={() => save.mutate()}>
              {save.isPending ? "Saving…" : "Save"}
            </button>
          </label>
          {!valid ? <p className="text-xs text-red-700">Enter a whole number of days from 0 to 3650.</p> : null}
          {save.isError ? <p role="alert" className="text-xs text-red-700">{describeError(save.error)}</p> : null}
          {save.isSuccess ? <p role="status" className="text-xs text-emerald-800">Saved.</p> : null}

          <dl className="grid grid-cols-[12rem_1fr] gap-y-1 text-sm">
            <dt className="text-slate-500">Snapshots prunable now</dt><dd>{d.prunable_now}</dd>
            <dt className="text-slate-500">Last prune</dt><dd>{d.last_run_at ? `${formatUtc(d.last_run_at)} · ${d.last_pruned_count} removed` : "never"}</dd>
            <dt className="text-slate-500">Last changed</dt><dd>{d.updated_at ? `${formatUtc(d.updated_at)}${d.updated_by ? ` by ${d.updated_by}` : ""}` : "—"}</dd>
          </dl>

          <div className="flex flex-wrap items-center gap-2 border-t border-slate-100 pt-3">
            <button type="button" className="btn-secondary" disabled={prune.isPending || d.generation_retention_days === 0} onClick={() => prune.mutate()}>
              {prune.isPending ? "Pruning…" : "Prune now"}
            </button>
            <span className="text-xs text-slate-500">Also runs automatically each day.</span>
            {prune.isError ? <span role="alert" className="text-xs text-red-700">{describeError(prune.error)}</span> : null}
            {prune.isSuccess ? <span role="status" className="text-xs text-emerald-800">Pruned {prune.data?.last_pruned_count ?? 0} snapshot(s).</span> : null}
          </div>
        </>
      ) : null}
    </section>
  );
}
