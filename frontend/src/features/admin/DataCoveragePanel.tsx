import { useMutation, useQueryClient } from "@tanstack/react-query";

import { COVERAGE_LABELS, useDataCoverage } from "../../components/CoverageNote";
import { SelectCustomer } from "../../components/SelectCustomer";
import { QueryBoundary } from "../../components/States";
import { StatusIcon } from "../../components/frame";
import { Notice } from "../../components/ui";
import { api, describeError } from "../../lib/api";
import { useCustomers } from "../../lib/customerContext";
import { formatUtc } from "../../lib/format";
import type { CoverageKind, Customer } from "../../lib/types";

const KINDS: CoverageKind[] = ["installed_updates", "applied_policies", "notifications", "custom_fields"];

/** DSF-04: the numbers check. Per detail kind, how many of the customer's devices were actually read. */
function Coverage({ customer }: { customer: Customer }) {
  const qc = useQueryClient();
  const query = useDataCoverage(customer.id);
  const sync = useMutation({
    mutationFn: () => api.post<unknown>(`/customers/${customer.id}/sync-runs/`),
    onSettled: () => void qc.invalidateQueries({ queryKey: ["data-coverage", customer.id] }),
  });
  return (
    <QueryBoundary query={query}>
      {(d) => (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-x-6 gap-y-1 text-sm text-slate-700">
            <span>Devices: <strong className="tabular-nums">{d.devices}</strong></span>
            <span>Last sync: {d.last_sync ? `${d.last_sync.state} · ${formatUtc(d.last_sync.ended_at ?? d.last_sync.started_at)}` : "never"}</span>
            <span>Next scheduled sync: {d.next_sync_at ? formatUtc(d.next_sync_at) : "none"}</span>
            <button type="button" className="btn-secondary" disabled={sync.isPending || sync.isSuccess} onClick={() => sync.mutate()}>
              {sync.isPending ? "Starting…" : sync.isSuccess ? "Sync started" : "Sync now"}
            </button>
            {sync.isError ? <span role="alert" className="text-red-700">{describeError(sync.error)}</span> : null}
          </div>
          <div className="overflow-x-auto rounded border border-slate-200 bg-white">
            <table className="min-w-full text-sm">
              <caption className="sr-only">Data coverage for {customer.code}</caption>
              <thead className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500">
                <tr>
                  <th scope="col" className="px-3 py-2">Data</th>
                  <th scope="col" className="px-3 py-2">Reading</th>
                  <th scope="col" className="px-3 py-2 text-right">Read</th>
                  <th scope="col" className="px-3 py-2 text-right">Carried forward</th>
                  <th scope="col" className="px-3 py-2 text-right">Failed</th>
                  <th scope="col" className="px-3 py-2 text-right">Never read</th>
                  <th scope="col" className="px-3 py-2">Oldest read</th>
                  <th scope="col" className="px-3 py-2">Result</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {KINDS.map((k) => {
                  const c = d.kinds[k];
                  return (
                    <tr key={k}>
                      <th scope="row" className="px-3 py-2 text-left font-medium">{COVERAGE_LABELS[k]}</th>
                      <td className="px-3 py-2">{c.enabled ? "On" : "Off"}</td>
                      <td className="px-3 py-2 text-right tabular-nums">{c.read}</td>
                      <td className="px-3 py-2 text-right tabular-nums">{c.carried_forward}</td>
                      <td className="px-3 py-2 text-right tabular-nums">{c.failed}</td>
                      <td className="px-3 py-2 text-right tabular-nums">{c.never_read}</td>
                      <td className="px-3 py-2">{c.oldest_read_at ? formatUtc(c.oldest_read_at) : "—"}</td>
                      <td className="px-3 py-2">
                        <span className="inline-flex items-center gap-1.5">
                          {!c.enabled ? <><StatusIcon status="unknown" label="Not read" decorative />Not read</>
                            : c.complete ? <><StatusIcon status="ok" label="Complete" decorative />Complete</>
                              : <><StatusIcon status="warn" label="Incomplete" decorative />Incomplete</>}
                        </span>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <p className="text-xs text-slate-500">
            Read = the source answered for the device in the current data. Carried forward = kept from an earlier sync
            because the device was not due. Totals on the Patch policies, Windows updates, Notifications and Group moves
            pages count only read and carried-forward devices. Reading is switched on per integration (Integrations → per hour limits);
            custom fields are read only for approved field names.
          </p>
        </div>
      )}
    </QueryBoundary>
  );
}

export function DataCoveragePanel() {
  const { selected } = useCustomers();
  return (
    <div className="space-y-3">
      <Notice tone="info">The numbers check: for the selected customer, how many devices each kind of per-device data was read for.</Notice>
      {selected ? <Coverage key={selected.id} customer={selected} /> : <SelectCustomer />}
    </div>
  );
}
