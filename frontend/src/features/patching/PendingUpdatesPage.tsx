import { useQuery } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { Link } from "react-router";

import { CoverageNote } from "../../components/CoverageNote";
import { DataTable } from "../../components/DataTable";
import { SelectCustomer } from "../../components/SelectCustomer";
import { QueryBoundary } from "../../components/States";
import { Field, Notice, PageHeader } from "../../components/ui";
import { api } from "../../lib/api";
import { useCustomers } from "../../lib/customerContext";
import type { Customer, Paginated, PendingDevice } from "../../lib/types";
import { useUrlFilters } from "../../lib/useUrlFilters";
import { DeviceFilterBar, useDeviceFilters } from "../inventory/DeviceFilterBar";
import { PatchingNav } from "./PatchingNav";

const SEVERITIES = ["Critical", "Important", "Moderate", "Low", "Unspecified"];

const COLUMNS: ColumnDef<PendingDevice>[] = [
  { header: "Device", cell: ({ row }) => <Link to={`/assets/${row.original.asset_id}`} className="font-medium text-sky-800 hover:underline">{row.original.hostname}</Link> },
  { header: "Site", cell: ({ row }) => row.original.site_name || "—" },
  { header: "Group", cell: ({ row }) => row.original.group_name || row.original.group_external_id || "—" },
  { header: "Available", cell: ({ row }) => <span className="tabular-nums">{row.original.available}</span> },
  { header: "Critical", cell: ({ row }) => <span className="tabular-nums">{row.original.critical}</span> },
  { header: "Important", cell: ({ row }) => <span className="tabular-nums">{row.original.important}</span> },
  { header: "Oldest", cell: ({ row }) => row.original.oldest_release
    ? <span title={`released ${row.original.oldest_release}`} className="tabular-nums">{row.original.age_days === null ? row.original.oldest_release : `${row.original.age_days} days`}</span> : "—" },
  { header: "KBs", cell: ({ row }) => <span className="text-xs">{row.original.kbs.join(", ") || "—"}</span> },
];

function Pending({ customer }: { customer: Customer }) {
  const { filters, update, page, setPage } = useUrlFilters({ severity: "" });
  const devices = useDeviceFilters();
  const params = { ...devices.params, ...(filters.severity ? { severity: filters.severity } : {}) };
  const query = useQuery({
    queryKey: ["pending-updates", customer.id, params, page],
    queryFn: ({ signal }) => api.get<Paginated<PendingDevice>>(`/customers/${customer.id}/os-updates/pending/`, { ...params, page }, signal),
    placeholderData: (prev) => prev,
  });
  return (
    <div className="space-y-4">
      <CoverageNote customer={customer} kind="installed_updates" />
      <DeviceFilterBar customer={customer} state={devices} />
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Severity">
          {(id, describedBy) => (
            <select id={id} aria-describedby={describedBy} className="input w-44" value={filters.severity} onChange={(e) => update({ severity: e.target.value })}>
              <option value="">Any severity</option>
              {SEVERITIES.map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
          )}
        </Field>
      </div>
      <Notice tone="info">Updates VSA X reports as available, per device; most critical and oldest first. Age counts from the update's release date. Pending restarts and failing installs are on <Link to="/patching/status" className="underline">Patching → Status</Link>.</Notice>
      <QueryBoundary query={query}>
        {(data) => (
          <DataTable caption="Devices with pending updates" columns={COLUMNS} rows={data.results} total={data.count} page={page} onPageChange={setPage}
            getRowId={(r) => r.asset_id} emptyTitle="No device has pending updates." />
        )}
      </QueryBoundary>
    </div>
  );
}

/** PAT-05: Patching → Pending (spec §8.2): updates waiting per device. */
export function PendingUpdatesPage() {
  const { selected } = useCustomers();
  return (
    <>
      <PageHeader title="Pending updates" subtitle="Available OS updates per device, with age, severity and KB." />
      <PatchingNav />
      {!selected ? <SelectCustomer /> : <Pending key={selected.id} customer={selected} />}
    </>
  );
}
