import { useQuery } from "@tanstack/react-query";

import { SelectCustomer } from "../../components/SelectCustomer";
import { QueryBoundary } from "../../components/States";
import { PageHeader } from "../../components/ui";
import { api } from "../../lib/api";
import { useCustomers } from "../../lib/customerContext";
import type { Customer, PatchErrorGroups } from "../../lib/types";
import { useUrlFilters } from "../../lib/useUrlFilters";
import { DeviceFilterBar, useDeviceFilters } from "../inventory/DeviceFilterBar";
import { PatchFailures } from "../policies/PatchFailures";
import { PatchingNav } from "./PatchingNav";

export const ERROR_FILTERS = { kind: "", days: "", kb: "", code: "", q: "", asset: "" };

/** By cause (groups) or every failure (the PFL-01 list, with its charts, saved views and export). */
function ViewSwitch() {
  const { filters, update } = useUrlFilters({ view: "" });
  return (
    <div role="group" aria-label="Show errors" className="mb-3 inline-flex rounded-md border border-slate-200 p-0.5 text-xs">
      {([["", "By cause"], ["list", "All failures"]] as const).map(([id, label]) => (
        <button key={id || "groups"} type="button" aria-pressed={filters.view === id} onClick={() => update({ view: id })}
          className={`rounded px-2.5 py-1 font-medium ${filters.view === id ? "bg-slate-100 text-slate-900" : "text-slate-500 hover:text-slate-800"}`}>{label}</button>
      ))}
    </div>
  );
}

function ErrorsArea({ customer }: { customer: Customer }) {
  const { filters } = useUrlFilters({ view: "" });
  return (
    <>
      <ViewSwitch />
      {filters.view === "list" ? <PatchFailures customer={customer} /> : <Errors customer={customer} />}
    </>
  );
}

function Errors({ customer }: { customer: Customer }) {
  const { filters } = useUrlFilters(ERROR_FILTERS);
  const devices = useDeviceFilters();
  const params = { ...devices.params, ...Object.fromEntries(Object.entries(filters).filter(([, v]) => v)) };
  const query = useQuery({
    queryKey: ["patch-error-groups", customer.id, params],
    queryFn: ({ signal }) => api.get<PatchErrorGroups>(`/customers/${customer.id}/patch-failures/groups/`, params, signal),
    placeholderData: (prev) => prev,
  });
  return (
    <div className="space-y-4">
      <DeviceFilterBar customer={customer} state={devices} />
      <QueryBoundary query={query}>{(data) => <p className="text-sm text-slate-600">{data.groups.length} error groups.</p>}</QueryBoundary>
    </div>
  );
}

/** PAT-06: Patching → Errors (spec §8.2): patch failures grouped by cause. */
export function PatchErrorsPage() {
  const { selected } = useCustomers();
  return (
    <>
      <PageHeader title="Patch errors" subtitle="Patch failures grouped by cause, with the likely cause and fix." />
      <PatchingNav />
      {!selected ? <SelectCustomer /> : <ErrorsArea key={selected.id} customer={selected} />}
    </>
  );
}
