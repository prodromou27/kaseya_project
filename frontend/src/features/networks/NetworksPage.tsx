import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";

import { DataTable } from "../../components/DataTable";
import { SelectCustomer } from "../../components/SelectCustomer";
import { QueryBoundary } from "../../components/States";
import { Tabs } from "../../components/Tabs";
import { Badge, Field, PageHeader, statusTone } from "../../components/ui";
import { api, describeError } from "../../lib/api";
import { useCustomers } from "../../lib/customerContext";
import { formatUtc } from "../../lib/format";
import { CAP, type Customer, type ExpectedSubnet } from "../../lib/types";
import { useUrlFilters } from "../../lib/useUrlFilters";
import { SubnetInventory } from "../groups/SubnetInventory";

const STATES: ExpectedSubnet["state"][] = ["proposed", "approved", "rejected", "retired"];

/** NET-01: every expected subnet of the customer, to approve, reject or retire (``customer.networks.manage``). */
function ExpectedSubnetsReview({ customer }: { customer: Customer }) {
  const qc = useQueryClient();
  const base = `/customers/${customer.id}/expected-subnets/`;
  const canManage = customer.my_capabilities.includes(CAP.networksManage);
  const [state, setState] = useState<ExpectedSubnet["state"] | "">("");
  const list = useQuery({ queryKey: ["expected-subnets", customer.id], queryFn: ({ signal }) => api.get<ExpectedSubnet[]>(base, undefined, signal) });
  const act = useMutation({
    mutationFn: ({ id, verb }: { id: string; verb: string }) => api.post<ExpectedSubnet>(`${base}${id}/${verb}/`),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["expected-subnets", customer.id] });
      void qc.invalidateQueries({ queryKey: ["subnets", customer.id] });
      void qc.invalidateQueries({ queryKey: ["group-destination-suggestions", customer.id] });
    },
  });
  const scopeLink = (r: ExpectedSubnet) => r.scope_type === "group"
    ? <Link className="text-sky-800 hover:underline" to={`/groups/${r.scope_external_id}${r.integration_instance ? `?instance=${r.integration_instance}` : ""}`}>group {r.scope_external_id}</Link>
    : <Link className="text-sky-800 hover:underline" to={`/assets?site=${encodeURIComponent(r.scope_external_id)}${r.integration_instance ? `&instance=${r.integration_instance}` : ""}`}>site {r.scope_external_id}</Link>;
  return (
    <div className="space-y-3">
      <Field label="State">{(id) => (
        <select id={id} className="input w-48" value={state} onChange={(e) => setState(e.target.value as ExpectedSubnet["state"] | "")}>
          <option value="">All states</option>
          {STATES.map((s) => <option key={s} value={s}>{s}</option>)}
        </select>)}</Field>
      <QueryBoundary query={list}>
        {(rows) => (
          <DataTable caption="Expected subnets" rows={rows.filter((r) => !state || r.state === state)} getRowId={(r) => r.id}
            emptyTitle="No expected subnets. Propose one from a group's page or from the Subnets tab."
            columns={[
              { header: "Scope", cell: ({ row }) => scopeLink(row.original) },
              { header: "Subnet", cell: ({ row }) => <code>{row.original.cidr}</code> },
              { header: "Reason", accessorKey: "reason" },
              { header: "State", cell: ({ row }) => <Badge tone={statusTone[row.original.state] ?? "neutral"}>{row.original.state}</Badge> },
              { header: "Proposed / reviewed", cell: ({ row }) => <span className="text-xs">{row.original.proposed_by} · {formatUtc(row.original.created_at)}{row.original.reviewed_by ? <><br />{row.original.reviewed_by} · {formatUtc(row.original.reviewed_at)}</> : null}</span> },
              { header: "", id: "act", cell: ({ row }) => canManage ? (
                <span className="flex gap-1">
                  {row.original.state === "proposed" ? <>
                    <button type="button" className="btn-secondary py-0.5 text-xs" disabled={act.isPending} onClick={() => act.mutate({ id: row.original.id, verb: "approve" })}>Approve</button>
                    <button type="button" className="btn-secondary py-0.5 text-xs" disabled={act.isPending} onClick={() => act.mutate({ id: row.original.id, verb: "reject" })}>Reject</button>
                  </> : null}
                  {row.original.state === "approved" ? <button type="button" className="btn-secondary py-0.5 text-xs" disabled={act.isPending} onClick={() => act.mutate({ id: row.original.id, verb: "retire" })}>Retire</button> : null}
                </span>) : null },
            ]} />
        )}
      </QueryBoundary>
      {act.isError ? <p role="alert" className="text-sm text-red-700">{describeError(act.error)}</p> : null}
      <p className="text-xs text-slate-500">Expected subnets are reviewed customer expectations. They drive onboarding destination suggestions and the "outside approved scope" review signal; an address outside them is a review observation, not proof of misconfiguration.</p>
    </div>
  );
}

export function NetworksPage() {
  const { selected } = useCustomers();
  const { filters: { tab }, update } = useUrlFilters({ tab: "subnets" });
  return (
    <>
      <PageHeader title="Networks" subtitle="Subnets derived from the addresses and masks devices report, and the subnets the customer expects." />
      {!selected ? <SelectCustomer /> : (
        <Tabs label="Network sections" active={tab} onChange={(value) => update({ tab: value })} tabs={[
          { id: "subnets", label: "Subnets", content: <SubnetInventory key={`${selected.id}:all`} customer={selected} /> },
          { id: "unexpected", label: "Unexpected subnets", content: <SubnetInventory key={`${selected.id}:unexpected`} customer={selected} lockStatus="unassigned" /> },
          { id: "expected", label: "Expected subnets", content: <ExpectedSubnetsReview key={selected.id} customer={selected} /> },
        ]} />
      )}
    </>
  );
}
