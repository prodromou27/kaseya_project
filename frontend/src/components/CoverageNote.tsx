import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { api, describeError } from "../lib/api";
import { StatusIcon } from "./frame";
import type { CoverageKind, Customer, DataCoverage, KindCoverage } from "../lib/types";
import { ageText } from "../lib/age";

export const COVERAGE_LABELS: Record<CoverageKind, string> = {
  installed_updates: "Windows update details",
  applied_policies: "Patch policies",
  notifications: "Notifications",
  custom_fields: "Custom fields",
};

const RUNNING = new Set(["queued", "running"]);
const POLL_MS = 15_000;

/** A customer's data coverage; checked again every 15 s while a sync is queued or running (or `poll` is set). */
export function useDataCoverage(customerId: string, poll = false) {
  return useQuery({
    queryKey: ["data-coverage", customerId],
    queryFn: ({ signal }) => api.get<DataCoverage>(`/customers/${customerId}/data-coverage/`, undefined, signal),
    staleTime: 60_000,
    refetchInterval: (q) => (poll || RUNNING.has(q.state.data?.last_sync?.state ?? "") ? POLL_MS : false),
  });
}

/**
 * One "Sync now" for the header, the coverage note and Data coverage: after a start it says "Sync started" until the
 * coverage shows that sync finished (seen running, or ended after the click), then offers "Sync now" again.
 */
export function useSyncNow(customerId: string) {
  const qc = useQueryClient();
  const sync = useMutation({
    mutationFn: () => api.post<unknown>(`/customers/${customerId}/sync-runs/`),
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: ["data-coverage", customerId] });
      void qc.invalidateQueries({ queryKey: ["datasets", customerId] });
    },
  });
  const started = sync.isSuccess;
  const last = useDataCoverage(customerId, started).data?.last_sync;
  const running = RUNNING.has(last?.state ?? "");
  const [sawRunning, setSawRunning] = useState(false);
  if (started && running && !sawRunning) setSawRunning(true);
  const endedAfter = !!last?.ended_at && new Date(last.ended_at).getTime() >= sync.submittedAt;
  const finished = started && !running && (sawRunning || endedAfter);
  const { reset } = sync;
  useEffect(() => {
    if (finished) reset();
  }, [finished, reset]);
  if (!started && sawRunning) setSawRunning(false);
  const label = sync.isPending ? "Starting…" : started ? "Sync started" : "Sync now";
  return { sync, label, disabled: sync.isPending || started };
}

/** AGE-01: how long ago the oldest device's detail of this kind was read, e.g. " · oldest read 3 d ago". */
function oldest(c: KindCoverage): string {
  return c.oldest_read_at ? ` · oldest read ${ageText(c.oldest_read_at)}` : "";
}

/**
 * DSF-04: one line saying a page's totals only cover the devices whose detail was read. AGE-01: when every device was
 * read it is a quiet line saying how old the oldest read is, so the age of the numbers is always next to them.
 * Renders nothing when the kind is switched off or the coverage could not be loaded (the page's own numbers still show).
 */
export function CoverageNote({ customer, kind }: { customer: Customer; kind: CoverageKind }) {
  const coverage = useDataCoverage(customer.id);
  const canSync = customer.my_capabilities.includes("customer.sync");
  const { sync, label: syncLabel, disabled } = useSyncNow(customer.id);
  const c = coverage.data?.kinds[kind];
  if (!coverage.data || !c || !c.enabled) return null;
  const label = COVERAGE_LABELS[kind];
  if (c.complete) {
    return <p className="mb-3 text-xs text-slate-500">{label} read for all {coverage.data.devices} devices{oldest(c)}.</p>;
  }
  const read = c.read + c.carried_forward;
  return (
    <div role="status" aria-label={`${label} coverage`}
      className="mb-3 flex flex-wrap items-center gap-x-3 gap-y-1 rounded border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900">
      <StatusIcon status="warn" label="Incomplete" />
      <span>
        {label} read for <strong>{read}</strong> of <strong>{coverage.data.devices}</strong> devices
        {c.never_read ? <> · {c.never_read} not read yet</> : null}
        {c.failed ? <> · {c.failed} failed</> : null}
        {oldest(c)}. Totals below count only those devices until the next sync finishes.
      </span>
      {canSync ? (
        <button type="button" className="btn-secondary" disabled={disabled} onClick={() => sync.mutate()}>{syncLabel}</button>
      ) : null}
      {sync.isError ? <span role="alert" className="text-red-700">{describeError(sync.error)}</span> : null}
    </div>
  );
}
