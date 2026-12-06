import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router";

import { ApiError, api, describeError } from "../../lib/api";
import type { Customer, CustomerDeletion } from "../../lib/types";

const POLL_MS = 1000;
const ACTIVE = ["queued", "running"];

/** The customer's latest delete job (null when none was ever started). Polls only while the job is under way and
 * stops on an error, so leaving the page and coming back shows the same progress. */
function useDeletion(customer: Customer) {
  return useQuery({
    queryKey: ["customer-deletion", customer.id],
    queryFn: async ({ signal }) => {
      try {
        return await api.get<CustomerDeletion>(`/customers/${customer.id}/deletion/`, undefined, signal);
      } catch (e) {
        if (e instanceof ApiError && e.status === 404) return null;
        throw e;
      }
    },
    enabled: customer.status === "archived",
    retry: false,
    refetchInterval: (q) => (q.state.status !== "error" && q.state.data && ACTIVE.includes(q.state.data.state) ? POLL_MS : false),
  });
}

function Progress({ customer, job, error }: { customer: Customer; job: CustomerDeletion; error: unknown }) {
  const qc = useQueryClient();
  const finished = job.state === "done";
  useEffect(() => { if (finished) void qc.invalidateQueries({ queryKey: ["customers"] }); }, [finished, qc]);
  if (finished) {
    return (
      <div role="status" className="space-y-2 text-sm text-emerald-800">
        <p>{customer.code} was deleted. Its data is gone; the audit trail is kept.</p>
        <Link to="/customers" className="underline">Back to customers</Link>
      </div>
    );
  }
  const done = job.done_models;
  const total = job.total_models || 1;
  return (
    <div className="space-y-1 text-sm">
      <progress aria-label={`Deleting ${customer.code}`} max={total} value={done} className="w-72" />
      <p className="text-slate-700">{job.state === "running" ? `Removing data: ${done} of ${job.total_models} data types${job.step ? ` (${job.step})` : ""}.` : "Waiting to start…"}</p>
      {error ? <p role="alert" className="text-red-700">{describeError(error)}</p> : null}
    </div>
  );
}

/** USR-06: permanent delete of an archived customer (super administrators). */
export function DeleteCustomerPanel({ customer }: { customer: Customer }) {
  const [open, setOpen] = useState(false);
  const [typed, setTyped] = useState("");
  const qc = useQueryClient();
  const deletion = useDeletion(customer);
  const job = deletion.data ?? null;
  const start = useMutation({
    mutationFn: () => api.post<CustomerDeletion>(`/customers/${customer.id}/delete/`, { confirm_code: typed }),
    onSuccess: (started) => { qc.setQueryData(["customer-deletion", customer.id], started); setOpen(false); setTyped(""); },
  });
  const submit = (e: FormEvent) => { e.preventDefault(); if (typed === customer.code) start.mutate(); };
  return (
    <section aria-labelledby="delete-customer" className="mt-8 max-w-xl space-y-3 rounded border border-red-200 p-4">
      <h2 id="delete-customer" className="text-base font-semibold text-red-800">Delete permanently</h2>
      {customer.status !== "archived" ? (
        <p className="text-sm text-slate-700">Archive the customer first (Status: archived, then Save changes). Only archived customers can be deleted.</p>
      ) : deletion.isPending ? (
        <p className="text-sm text-slate-600">Checking for a delete in progress…</p>
      ) : job && job.state !== "failed" ? (
        <Progress customer={customer} job={job} error={deletion.error} />
      ) : deletion.isError ? (
        <p role="alert" className="text-sm text-red-700">{describeError(deletion.error)}</p>
      ) : job && !open ? (
        <div className="space-y-2">
          <p role="alert" className="text-sm text-red-700">
            The delete stopped ({job.error}) after {job.done_models} of {job.total_models} data types. Data already
            removed stays removed; the customer stays archived. Try again, or check the server logs.
          </p>
          <button type="button" className="btn-danger" onClick={() => { start.reset(); setOpen(true); }}>Try again</button>
        </div>
      ) : !open ? (
        <>
          <p className="text-sm text-slate-700">Removes all of this customer's data for good. The audit trail is kept.</p>
          <button type="button" className="btn-danger" onClick={() => setOpen(true)}>Delete permanently</button>
        </>
      ) : (
        <form aria-label={`Delete ${customer.code} permanently`} onSubmit={submit} className="space-y-3">
          <p className="text-sm text-slate-800">
            This removes devices and their history, patch and policy data, reports and downloads, schedules, settings,
            source mappings and members of {customer.name}. It runs in the background and cannot be undone.
          </p>
          <div>
            <label htmlFor="confirm-code" className="block text-sm font-medium text-slate-800">Type the customer code ({customer.code}) to confirm</label>
            <input id="confirm-code" className="input mt-1 w-48" value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" />
          </div>
          <div className="flex items-center gap-3">
            <button type="submit" className="btn-danger" disabled={typed !== customer.code || start.isPending}>Delete customer</button>
            <button type="button" className="btn-secondary" onClick={() => { setOpen(false); setTyped(""); }}>Cancel</button>
            {start.isError ? <span role="alert" className="text-sm text-red-700">{describeError(start.error)}</span> : null}
          </div>
        </form>
      )}
    </section>
  );
}
