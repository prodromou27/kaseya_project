import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, describeError } from "../lib/api";
import { StatusIcon } from "./frame";
import type { CoverageKind, Customer, DataCoverage } from "../lib/types";

export const COVERAGE_LABELS: Record<CoverageKind, string> = {
  installed_updates: "Windows update details",
  applied_policies: "Patch policies",
  notifications: "Notifications",
  custom_fields: "Custom fields",
};

export function useDataCoverage(customerId: string) {
  return useQuery({
    queryKey: ["data-coverage", customerId],
    queryFn: ({ signal }) => api.get<DataCoverage>(`/customers/${customerId}/data-coverage/`, undefined, signal),
    staleTime: 60_000,
  });
}

/**
 * DSF-04: one line saying a page's totals only cover the devices whose detail was read. Renders nothing when the
 * kind is complete, switched off, or the coverage could not be loaded (the page's own numbers still show).
 */
export function CoverageNote({ customer, kind }: { customer: Customer; kind: CoverageKind }) {
  const qc = useQueryClient();
  const coverage = useDataCoverage(customer.id);
  const canSync = customer.my_capabilities.includes("customer.sync");
  const sync = useMutation({
    mutationFn: () => api.post<unknown>(`/customers/${customer.id}/sync-runs/`),
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: ["data-coverage", customer.id] });
      void qc.invalidateQueries({ queryKey: ["datasets", customer.id] });
    },
  });
  const c = coverage.data?.kinds[kind];
  if (!coverage.data || !c || !c.enabled || c.complete) return null;
  const label = COVERAGE_LABELS[kind];
  const read = c.read + c.carried_forward;
  return (
    <div role="status" aria-label={`${label} coverage`}
      className="mb-3 flex flex-wrap items-center gap-x-3 gap-y-1 rounded border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900">
      <StatusIcon status="warn" label="Incomplete" />
      <span>
        {label} read for <strong>{read}</strong> of <strong>{coverage.data.devices}</strong> devices
        {c.never_read ? <> · {c.never_read} not read yet</> : null}
        {c.failed ? <> · {c.failed} failed</> : null}
        . Totals below count only those devices until the next sync finishes.
      </span>
      {canSync ? (
        <button type="button" className="btn-secondary" disabled={sync.isPending || sync.isSuccess} onClick={() => sync.mutate()}>
          {sync.isPending ? "Starting…" : sync.isSuccess ? "Sync started" : "Sync now"}
        </button>
      ) : null}
      {sync.isError ? <span role="alert" className="text-red-700">{describeError(sync.error)}</span> : null}
    </div>
  );
}
