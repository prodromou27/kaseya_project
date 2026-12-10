import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { DataTable } from "../../components/DataTable";
import { QueryBoundary } from "../../components/States";
import { Badge, Field, Notice } from "../../components/ui";
import { api, describeError } from "../../lib/api";
import { formatUtc } from "../../lib/format";
import type { Paginated, SourceMapping } from "../../lib/types";

type SyncScheduleRow = {
  id: string;
  mapping: string;
  customer: { id: string; code: string };
  integration: string;
  external_org_id: string;
  interval_hours: number;
  times: string[];
  time_zone: string;
  enabled: boolean;
  next_run_at: string;
  last_run_at: string | null;
};

const DEFAULT_TIMES = ["06:00", "13:00", "19:00"];
const MAX_TIMES = 6;

/** When a schedule runs, in words. */
function describeWhen(row: Pick<SyncScheduleRow, "times" | "time_zone" | "interval_hours">): string {
  return row.times.length ? `Daily at ${row.times.join(", ")} (${row.time_zone})` : `Every ${row.interval_hours} h`;
}

/** Daily times as removable chips plus a time picker to add one (DSF-02). */
function TimesEditor({ times, onChange }: { times: string[]; onChange: (t: string[]) => void }) {
  const [next, setNext] = useState("");
  const add = () => {
    if (!/^\d{2}:\d{2}$/.test(next) || times.includes(next) || times.length >= MAX_TIMES) return;
    onChange([...times, next].sort());
    setNext("");
  };
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      {times.map((t) => (
        <span key={t} className="inline-flex items-center gap-1 rounded border border-slate-300 bg-slate-50 px-1.5 py-0.5 text-sm tabular-nums">
          {t}
          <button type="button" className="text-slate-500 hover:text-red-700" aria-label={`Remove ${t}`}
            onClick={() => onChange(times.filter((x) => x !== t))}>×</button>
        </span>
      ))}
      {times.length < MAX_TIMES ? (
        <>
          <input type="time" aria-label="Add a time" className="input w-28" value={next} onChange={(e) => setNext(e.target.value)} />
          <button type="button" className="btn-secondary" onClick={add} disabled={!next}>Add</button>
        </>
      ) : null}
    </div>
  );
}

/** Daily times or interval, and on/off, for one schedule, edited in place. */
function ScheduleActions({ row, onSaved }: { row: SyncScheduleRow; onSaved: () => void }) {
  const [editing, setEditing] = useState(false);
  const [mode, setMode] = useState<"times" | "interval">(row.times.length ? "times" : "interval");
  const [times, setTimes] = useState<string[]>(row.times.length ? row.times : DEFAULT_TIMES);
  const [hours, setHours] = useState(String(row.interval_hours));
  const [enabled, setEnabled] = useState(row.enabled);
  const save = useMutation({
    mutationFn: () => api.patch(`/sync-schedules/${row.id}/`,
      mode === "times" ? { times, enabled } : { times: [], interval_hours: Number(hours), enabled }),
    onSuccess: () => { setEditing(false); onSaved(); },
  });
  const runNow = useMutation({ mutationFn: () => api.post(`/sync-schedules/${row.id}/run-now/`, {}), onSuccess: onSaved });
  const valid = mode === "times"
    ? times.length >= 1
    : /^\d+$/.test(hours) && Number(hours) >= 1 && Number(hours) <= 168;
  const reset = () => {
    setMode(row.times.length ? "times" : "interval");
    setTimes(row.times.length ? row.times : DEFAULT_TIMES);
    setHours(String(row.interval_hours));
    setEnabled(row.enabled);
  };
  if (editing) {
    return (
      <form className="flex flex-wrap items-center gap-2" aria-label={`Edit schedule for ${row.customer.code}`}
        onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
        <fieldset className="flex flex-wrap items-center gap-3">
          <legend className="sr-only">When</legend>
          <label className="inline-flex items-center gap-1 text-sm">
            <input type="radio" name={`mode-${row.id}`} checked={mode === "times"} onChange={() => setMode("times")} />At set times
          </label>
          <label className="inline-flex items-center gap-1 text-sm">
            <input type="radio" name={`mode-${row.id}`} checked={mode === "interval"} onChange={() => setMode("interval")} />Every few hours
          </label>
        </fieldset>
        {mode === "times" ? (
          <>
            <TimesEditor times={times} onChange={setTimes} />
            <span className="text-xs text-slate-500">{row.time_zone}</span>
          </>
        ) : (
          <label className="inline-flex items-center gap-1 text-sm">Every
            <input className="input w-20" type="number" min={1} max={168} required value={hours} aria-invalid={!valid}
              onChange={(e) => setHours(e.target.value)} />h
          </label>
        )}
        <label className="inline-flex items-center gap-1 text-sm">
          <input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} />Enabled
        </label>
        <button type="submit" className="btn-primary" disabled={save.isPending || !valid}>{save.isPending ? "Saving…" : "Save"}</button>
        <button type="button" className="btn-secondary" onClick={() => { setEditing(false); reset(); save.reset(); }}>Cancel</button>
        {save.isError ? <p role="alert" className="w-full text-sm text-red-700">{describeError(save.error)}</p> : null}
      </form>
    );
  }
  return (
    <div className="flex flex-wrap items-center gap-2">
      <button type="button" className="btn-secondary" onClick={() => { reset(); setEditing(true); }}>Edit</button>
      <button type="button" className="btn-secondary" disabled={!row.enabled || runNow.isPending}
        onClick={() => runNow.mutate()}>{runNow.isPending ? "Starting…" : "Run now"}</button>
      {row.enabled ? null : <span className="text-xs text-slate-500">Enable the schedule first.</span>}
      {runNow.isSuccess ? <span role="status" className="text-xs text-emerald-800">Starts within a minute.</span> : null}
      {runNow.isError ? <p role="alert" className="w-full text-sm text-red-700">{describeError(runNow.error)}</p> : null}
    </div>
  );
}

export function SyncSchedulesPanel() {
  const queryClient = useQueryClient();
  const schedules = useQuery({ queryKey: ["sync-schedules"], queryFn: () => api.get<Paginated<SyncScheduleRow>>("/sync-schedules/") });
  const approved = useQuery({
    queryKey: ["mapping-review", "approved"],
    queryFn: () => api.get<Paginated<SourceMapping>>("/mappings/", { status: "approved" }),
  });
  const [mapping, setMapping] = useState("");
  const refresh = () => void queryClient.invalidateQueries({ queryKey: ["sync-schedules"] });
  const create = useMutation({ mutationFn: () => api.post("/sync-schedules/", { mapping, times: DEFAULT_TIMES }), onSuccess: refresh });
  const scheduled = new Set((schedules.data?.results ?? []).map((s) => s.mapping));
  const submit = (e: FormEvent) => {
    e.preventDefault();
    create.mutate();
  };
  return (
    <div className="space-y-3">
      <Notice tone="info">
        Scheduled syncs are read-only collections run by the worker (Celery Beat). Only approved mappings can be
        scheduled; a mapping revoked later is skipped and audited. New schedules run daily at 06:00, 13:00 and 19:00
        (portal time). <strong>Edit</strong> sets up to six daily times, or every 1–168 hours, or turns a schedule off.{" "}
        <strong>Run now</strong> starts a sync within a minute.
      </Notice>
      <form onSubmit={submit} aria-label="Add sync schedule" className="flex flex-wrap items-end gap-3 rounded border border-slate-200 bg-white p-3">
        <Field label="Approved mapping">
          {(id) => (
            <select id={id} className="input w-80" required value={mapping} onChange={(e) => setMapping(e.target.value)}>
              <option value="">Select…</option>
              {(approved.data?.results ?? []).filter((m) => !scheduled.has(m.id)).map((m) => (
                <option key={m.id} value={m.id}>
                  {m.customer.code} · {m.integration.name} · org {m.external_org_id}
                </option>
              ))}
            </select>
          )}
        </Field>
        <button type="submit" className="btn-primary" disabled={create.isPending}>Add</button>
        {create.isError ? <p role="alert" className="w-full text-sm text-red-700">{describeError(create.error)}</p> : null}
      </form>
      <QueryBoundary query={schedules}>
        {(d) => (
          <DataTable caption="Sync schedules" rows={d.results} getRowId={(r) => r.id} emptyTitle="No sync schedules."
            columns={[
              { header: "Customer", cell: ({ row }) => row.original.customer.code },
              { header: "Source", cell: ({ row }) => `${row.original.integration} · org ${row.original.external_org_id}` },
              { header: "When", cell: ({ row }) => describeWhen(row.original) },
              { header: "Next run", cell: ({ row }) => formatUtc(row.original.next_run_at) },
              { header: "Last run", cell: ({ row }) => formatUtc(row.original.last_run_at) },
              { header: "Status", cell: ({ row }) => <Badge tone={row.original.enabled ? "good" : "neutral"}>{row.original.enabled ? "enabled" : "disabled"}</Badge> },
              { header: "", id: "act", cell: ({ row }) => <ScheduleActions key={`${row.original.id}-${row.original.interval_hours}-${row.original.times.join(",")}-${row.original.enabled}`} row={row.original} onSaved={refresh} /> },
            ]} />
        )}
      </QueryBoundary>
    </div>
  );
}
