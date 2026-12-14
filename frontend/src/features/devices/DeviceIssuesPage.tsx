import { useQuery } from "@tanstack/react-query";

import { CommandBar, KpiTile, StatusIcon } from "../../components/frame";
import { QueryBoundary } from "../../components/States";
import { SelectCustomer } from "../../components/SelectCustomer";
import { PageHeader } from "../../components/ui";
import { api } from "../../lib/api";
import { useCustomers } from "../../lib/customerContext";
import type { Customer, DeviceIssues } from "../../lib/types";
import { useUrlFilters } from "../../lib/useUrlFilters";
import { DevicesNav } from "./DevicesNav";

const DAYS = [1, 7, 14, 30, 90];

function Issues({ customer }: { customer: Customer }) {
  const { filters, update } = useUrlFilters({ offline_days: "7" });
  const days = DAYS.includes(Number(filters.offline_days)) ? Number(filters.offline_days) : 7;
  const query = useQuery({
    queryKey: ["device-issues", customer.id, days],
    queryFn: ({ signal }) => api.get<DeviceIssues>(`/customers/${customer.id}/assets/issues/`, { offline_days: days }, signal),
  });
  return (
    <div className="space-y-3">
      <CommandBar>
        <label className="flex items-center gap-2 text-sm">Offline after
          <select className="input py-1" value={days} onChange={(e) => update({ offline_days: e.target.value })}>
            {DAYS.map((d) => <option key={d} value={d}>{d} days</option>)}
          </select>
        </label>
      </CommandBar>
      <QueryBoundary query={query}>
        {(data) => (
          <>
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {data.issues.map((i) => {
                // Devices that did not report what the issue needs (disks) are unknown, so 0 is not "Nothing to do".
                const unknown = i.not_reported ? `${i.not_reported} ${i.not_reported === 1 ? "device" : "devices"} did not report disks` : "";
                return (
                  <KpiTile key={i.key} label={i.label} value={i.count} to={`/assets?issue=${i.key}&offline_days=${data.offline_days}`}
                    status={i.count ? "warn" : unknown ? "unknown" : "ok"}
                    statusLabel={i.count ? `${i.count} devices need attention` : unknown || "No devices"}
                    hint={i.count ? (unknown ? `View devices · ${unknown}` : "View devices") : unknown || "Nothing to do"} />
                );
              })}
              {data.pending_reboot === null ? (
                <div className="rounded-[var(--radius-card)] border border-dashed border-slate-300 bg-white p-3">
                  <span className="flex items-center justify-between text-xs font-medium text-slate-500">
                    <span>Pending reboot</span><StatusIcon status="unknown" label="Not collected" />
                  </span>
                  <span className="mt-1 block text-sm text-slate-700">Not collected</span>
                </div>
              ) : (
                <KpiTile label="Pending reboot" value={data.pending_reboot} to="/patching/status?show=reboot"
                  status={data.pending_reboot ? "warn" : "ok"} statusLabel={data.pending_reboot ? `${data.pending_reboot} devices need a restart` : "No devices"}
                  hint={data.pending_reboot ? "View devices" : "Nothing to do"} />
              )}
            </div>
            <p className="text-xs text-slate-500">{data.note}</p>
          </>
        )}
      </QueryBoundary>
    </div>
  );
}

/** DEV-02: Devices → Issues (spec §8.3): each issue is a preset of the device list. */
export function DeviceIssuesPage() {
  const { selected } = useCustomers();
  return (
    <>
      <PageHeader title="Device issues" subtitle="Devices that need attention. Each count opens the device list with that filter." />
      <DevicesNav />
      {!selected ? <SelectCustomer /> : <Issues key={selected.id} customer={selected} />}
    </>
  );
}
