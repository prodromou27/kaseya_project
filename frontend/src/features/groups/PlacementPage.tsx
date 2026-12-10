import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useSearchParams } from "react-router";

import { DataTable } from "../../components/DataTable";
import { StatusIcon, type Status } from "../../components/frame";
import { SelectCustomer } from "../../components/SelectCustomer";
import { QueryBoundary } from "../../components/States";
import { PageHeader } from "../../components/ui";
import { api } from "../../lib/api";
import { useCustomers } from "../../lib/customerContext";
import { useUrlFilters } from "../../lib/useUrlFilters";
import { CAP, type Customer, type Paginated } from "../../lib/types";
import { GroupMovesNav } from "./GroupMovesNav";
import { ProposeGroupMove } from "./GroupMovesPage";

type GroupRef = { external_id: string; name: string };
type Evidence = { kind: "subnet" | "custom_field" | "name"; group: GroupRef | null; detail: string; ambiguous: boolean };
export type PlacementRow = {
  asset_id: string; hostname: string; current: GroupRef | null; site_name: string;
  evidence: Evidence[]; status: "move" | "in_place" | "conflict" | "none"; suggested: GroupRef | null; reason: string;
  ring: { field: string; current: string; suggested: string; reason: string } | null;
};
type Compare = Paginated<PlacementRow> & { rule: { site_field: string; group_field: string } | null; note: string };

const KIND_LABEL: Record<Evidence["kind"], string> = { subnet: "Subnet", custom_field: "Custom fields", name: "Name" };
const STATUS: Record<PlacementRow["status"], Status> = { move: "warn", in_place: "ok", conflict: "warn", none: "unknown" };

function verdict(r: PlacementRow): string {
  if (r.status === "move") return `Move to ${r.suggested?.name ?? "?"}`;
  if (r.status === "in_place") return "In place";
  if (r.status === "conflict") return "Conflicting evidence";
  return "No suggestion";
}

/** PLC-TIDY: the reason under the verdict without repeating the verdict ("No suggestion: no evidence …" → "No evidence …"). */
function reasonText(r: PlacementRow): string {
  const rest = r.reason.replace(/^No suggestion:\s*/, "");
  return rest.charAt(0).toUpperCase() + rest.slice(1);
}

function EvidenceCell({ e }: { e: Evidence | undefined }) {
  if (!e) return <span className="text-xs text-slate-500">Not evaluated</span>;
  return (
    <span className="block max-w-64 text-xs">
      {e.group ? <span className="font-medium text-slate-900">{e.group.name}</span> : <span className="text-slate-500">{e.ambiguous ? "Several groups" : "—"}</span>}
      <span className="block text-slate-600">{e.detail}</span>
    </span>
  );
}

function View({ customer }: { customer: Customer }) {
  const [params] = useSearchParams();
  const { page, setPage } = useUrlFilters({}); // in the URL, so Back from a device returns to the same page
  const [moving, setMoving] = useState<PlacementRow | null>(null);
  const filters = Object.fromEntries([...params.entries()].filter(([k]) => k !== "page"));
  const canMove = customer.my_capabilities.includes("customer.group_move.propose") || customer.my_capabilities.includes("customer.group_move.approve");
  // The Rings page offers device assignments only with this permission.
  const canAssignRing = customer.my_capabilities.includes(CAP.cfAssign);
  const query = useQuery({
    queryKey: ["placement-compare", customer.id, filters, page],
    queryFn: ({ signal }) => api.get<Compare>(`/customers/${customer.id}/group-placement/compare/`, { ...filters, page }, signal),
  });
  return (
    <QueryBoundary query={query}>
      {(d) => (
        <div className="space-y-3">
          <p className="text-xs text-slate-500">{d.note} {d.rule ? `Custom fields: site ${d.rule.site_field}${d.rule.group_field ? `, group ${d.rule.group_field}` : ""}.` : "No placement rule is saved, so custom fields give no evidence."}</p>
          {Object.keys(filters).length ? <p className="text-sm">{filters.placement === "wrong" ? "Showing only the devices whose custom fields point to another group (the Wrong placement count). " : "Showing the devices matching the filters from the link. "}<Link className="text-sky-800 underline" to="/placement">Show all devices</Link></p> : null}
          <DataTable caption="Placement evidence" rows={d.results} total={d.count} page={page} onPageChange={setPage} getRowId={(r) => r.asset_id}
            emptyTitle="No current devices match."
            columns={[
              { header: "Device", cell: ({ row }) => <span><Link className="font-medium text-sky-800 hover:underline" to={`/assets/${row.original.asset_id}`}>{row.original.hostname}</Link>
                <span className="block text-xs text-slate-500">{row.original.current?.name ?? "No group"}{row.original.site_name ? ` · ${row.original.site_name}` : ""}</span></span> },
              // PLC-TIDY: without a placement rule every custom-field cell would say so; the note above says it once.
              ...(d.rule ? ["subnet", "custom_field", "name"] as const : ["subnet", "name"] as const).map((kind) => ({
                id: kind, header: KIND_LABEL[kind], cell: ({ row }: { row: { original: PlacementRow } }) => <EvidenceCell e={row.original.evidence.find((e) => e.kind === kind)} />,
              })),
              { header: "Suggestion", cell: ({ row }) => <span className="block max-w-64">
                <span className="inline-flex items-center gap-1.5 font-medium"><StatusIcon status={STATUS[row.original.status]} decorative />{verdict(row.original)}</span>
                <span className="block text-xs text-slate-600">{reasonText(row.original)}</span>
                {row.original.ring ? <span className="block text-xs text-slate-600">{row.original.ring.field}: {row.original.ring.current || "no value"}{row.original.ring.suggested && row.original.ring.suggested !== row.original.ring.current ? ` → ${row.original.ring.suggested} (${row.original.ring.reason})` : ""}</span> : null}
              </span> },
              { header: "", id: "act", cell: ({ row }) => <span className="flex flex-col items-start gap-1">
                {canMove && row.original.status !== "in_place" ? <button type="button" className="btn-secondary py-0.5 text-xs" aria-label={`Propose move for ${row.original.hostname}`} onClick={() => setMoving(row.original)}>Propose move</button> : null}
                {canAssignRing ? <Link className="text-xs text-sky-800 underline" aria-label={`Assign ring for ${row.original.hostname}`} to={`/rings?${new URLSearchParams({ tab: "assignments", search: row.original.hostname })}`}>Assign ring</Link> : null}
              </span> },
            ]} />
          {moving ? <div className="space-y-2">
            <p className="text-sm">Moving <strong>{moving.hostname}</strong>{moving.suggested && moving.status === "move" ? <> (suggested: {moving.suggested.name})</> : null}. <button type="button" className="text-sky-800 underline" onClick={() => setMoving(null)}>Close</button></p>
            <ProposeGroupMove key={moving.asset_id} customer={customer} assetId={moving.asset_id} />
          </div> : null}
        </div>
      )}
    </QueryBoundary>
  );
}

/** PLC-01: where each device is, and what the subnet, custom fields and name say about where it belongs. */
export function PlacementPage() {
  const { selected } = useCustomers();
  return <>
    <PageHeader title="Placement" subtitle="Compare each device's group with the subnet, custom field and name evidence. Conflicting evidence is never decided for you." />
    <GroupMovesNav />
    {!selected ? <SelectCustomer /> : <View key={selected.id} customer={selected} />}
  </>;
}
