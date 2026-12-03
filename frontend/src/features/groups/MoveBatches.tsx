import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";

import { DataTable } from "../../components/DataTable";
import { QueryBoundary } from "../../components/States";
import { api, describeError } from "../../lib/api";
import type { Customer, Paginated } from "../../lib/types";
import { formatUtc } from "../../lib/format";

type Mode = "move" | "suggest" | "execute" | "approve" | "reject" | "verify";
type ItemInput = { asset: string; target_group: string } | { proposal: string };
type Item = { id: string; hostname: string; state: string; message: string };
type Batch = { id: string; state: string; mode: Mode; created_at: string; requested_by: string; cancel_requested: boolean; error_code: string; counts: Record<string, number> };
const active = (state: string) => ["queued", "running"].includes(state);

export function useMoveBatch(customer: Customer) {
  const qc = useQueryClient();
  const [id, setId] = useState("");
  const base = `/customers/${customer.id}/group-move-batches/`;
  const create = useMutation({
    mutationFn: (body: { mode: Mode; items: ItemInput[]; reason: string; origin: string }) => api.post<Batch>(base, body),
    onSuccess: (batch) => { setId(batch.id); qc.setQueryData(["move-batch", customer.id, batch.id], batch); void qc.invalidateQueries({ queryKey: ["move-batches", customer.id] }); },
  });
  const job = useQuery({ queryKey: ["move-batch", customer.id, id], enabled: Boolean(id),
    queryFn: () => api.get<Batch>(`${base}${id}/`), refetchInterval: (q) => q.state.data && active(q.state.data.state) ? 1500 : false });
  const items = useQuery({ queryKey: ["move-batch-results", customer.id, id, job.data?.counts], enabled: Boolean(id),
    queryFn: () => api.get<Paginated<Item>>(`${base}${id}/items/`) });
  const cancel = useMutation({ mutationFn: () => api.post<Batch>(`${base}${id}/cancel/`, {}),
    onSuccess: (batch) => qc.setQueryData(["move-batch", customer.id, id], batch) });
  const settled = useRef("");
  useEffect(() => {
    if (job.data && !active(job.data.state) && settled.current !== job.data.id) {
      settled.current = job.data.id;
      for (const prefix of ["group-moves", "group-placement", "group-destination-plan", "move-batches"]) void qc.invalidateQueries({ queryKey: [prefix, customer.id] });
    }
  }, [job.data, qc, customer.id]);
  return {
    start: (mode: Mode, rows: ItemInput[], reason = "", origin = "manual") => create.mutateAsync({ mode, items: rows, reason, origin }),
    busy: create.isPending || Boolean(job.data && active(job.data.state)),
    results: (items.data?.results ?? []).filter((item) => !["pending", "running"].includes(item.state)).map((item) => ({ device: item.hostname, ok: item.state === "succeeded", text: item.message })),
    progress: <div aria-live="polite" className="space-y-2 text-sm">
      {create.isError || job.isError || cancel.isError ? <p role="alert" className="text-red-700">{describeError(create.error || job.error || cancel.error)}</p> : null}
      {job.data ? <>
        <p>Server job: {job.data.state}{job.data.cancel_requested && active(job.data.state) ? " · stopping after the current device" : ""}. You can leave this page safely.</p>
        <Link className="text-sky-800 underline" to="/group-moves">View persistent jobs and all device results</Link>
        {active(job.data.state) ? <button type="button" className="btn-secondary ml-2" disabled={cancel.isPending || job.data.cancel_requested} onClick={() => cancel.mutate()}>Stop after the current device</button> : null}
      </> : null}
    </div>,
  };
}

function JobItems({ customer, batch }: { customer: Customer; batch: Batch }) {
  const [page, setPage] = useState(1);
  const qc = useQueryClient();
  const base = `/customers/${customer.id}/group-move-batches/${batch.id}/`;
  const query = useQuery({ queryKey: ["batch-items", customer.id, batch.id, page, batch.counts],
    queryFn: () => api.get<Paginated<Item>>(`${base}items/`, { page }) });
  const cancel = useMutation({ mutationFn: () => api.post(`${base}cancel/`, {}), onSuccess: () => void qc.invalidateQueries({ queryKey: ["move-batches", customer.id] }) });
  return <section aria-label="Persistent move job details" className="space-y-2">
    {active(batch.state) ? <button type="button" className="btn-secondary" disabled={cancel.isPending || batch.cancel_requested} onClick={() => cancel.mutate()}>Stop after the current device</button> : null}
    {cancel.isError ? <p role="alert">{describeError(cancel.error)}</p> : null}
    <QueryBoundary query={query}>{(data) => <DataTable caption="Persistent move job devices" rows={data.results} total={data.count} page={page} onPageChange={setPage} getRowId={(row) => row.id} columns={[
      { header: "Device", accessorKey: "hostname" }, { header: "State", accessorKey: "state" }, { header: "Result", accessorKey: "message" },
    ]} />}</QueryBoundary>
  </section>;
}

export function MoveBatchJobs({ customer }: { customer: Customer }) {
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState("");
  const query = useQuery({ queryKey: ["move-batches", customer.id, page],
    queryFn: () => api.get<Paginated<Batch>>(`/customers/${customer.id}/group-move-batches/`, { page }),
    refetchInterval: (q) => q.state.data?.results.some((b) => active(b.state)) ? 1500 : false });
  const batch = query.data?.results.find((b) => b.id === selected);
  return <details className="list-workspace mb-4" open={Boolean(query.data?.results.some((b) => active(b.state))) || undefined}>
    <summary className="cursor-pointer font-semibold">Persistent move jobs</summary>
    <p className="my-2 text-xs text-slate-500">Progress and cancellation remain available after navigation or reload. Unknown outcomes require verification; they are never resent automatically.</p>
    <QueryBoundary query={query}>{(data) => <DataTable caption="Persistent move jobs" rows={data.results} total={data.count} page={page} onPageChange={setPage} getRowId={(row) => row.id} emptyTitle="No move jobs yet." columns={[
      { header: "Created", cell: ({ row }) => formatUtc(row.original.created_at) }, { header: "Operation", accessorKey: "mode" },
      { header: "State", cell: ({ row }) => `${row.original.state}${row.original.error_code ? ` · ${row.original.error_code}` : ""}` },
      { header: "Devices", cell: ({ row }) => Object.entries(row.original.counts).map(([state, count]) => `${count} ${state}`).join(" · ") },
      { header: "Results", cell: ({ row }) => <button type="button" className="btn-secondary" onClick={() => setSelected(row.original.id)}>View job results</button> },
    ]} />}</QueryBoundary>
    {batch ? <JobItems key={batch.id} customer={customer} batch={batch} /> : null}
  </details>;
}
