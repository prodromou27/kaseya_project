import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useParams, useSearchParams } from "react-router";
import { useEffect, useState } from "react";

import { DataTable } from "../../components/DataTable";
import { QueryBoundary } from "../../components/States";
import { Badge, Notice, PageHeader } from "../../components/ui";
import { api } from "../../lib/api";
import { useCustomers } from "../../lib/customerContext";
import { formatUtc } from "../../lib/format";
import type { Adapter, Customer, GroupNetwork, PatchingOverview } from "../../lib/types";
import { NetworkReview } from "./ExpectedSubnets";
import { GroupSuggestions } from "./GroupSuggestions";
import { SelectCustomer } from "../../components/SelectCustomer";
import { ExportButton } from "../reports/ExportButton";

export function AdapterList({ adapters }: { adapters: Adapter[] }) {
  if (adapters.length === 0) return <span className="text-xs text-slate-500">no adapters reported</span>;
  return (
    <ul className="space-y-1 text-xs">
      {adapters.map((a, i) => (
        <li key={`${a.mac}-${a.name}-${i}`}>
          <span className="font-medium">{a.name || "(unnamed adapter)"}</span>{" "}
          {a.mac ? <code>{a.mac.match(/.{2}/g)?.join(":")}</code> : <span className="text-slate-500">no MAC</span>}
          {a.mac_locally_administered ? <span className="ml-1"><Badge tone="info">locally administered</Badge></span> : null}
          {a.dhcp_enabled !== null ? <span className="ml-1 text-slate-500">DHCP {a.dhcp_enabled ? "on" : "off"}</span> : null}
          <div className="ml-3">
            {a.addresses.map((ip) => (
              <div key={ip.raw}>
                <code>{ip.raw}</code>{" "}
                {ip.network_cidr ? <span className="text-slate-600">→ {ip.network_cidr}</span>
                  : <span className="text-slate-500">({ip.cidr_status.replace(/_/g, " ")})</span>}{" "}
                <span className="text-slate-500">{ip.kind}</span>
              </div>
            ))}
            {a.gateways.length ? <div className="text-slate-500">gateway {a.gateways.join(", ")}</div> : null}
            {a.dns_servers.length ? <div className="text-slate-500">DNS {a.dns_servers.join(", ")}</div> : null}
          </div>
        </li>
      ))}
    </ul>
  );
}

function GroupPurpose({ customer, groupId, instance }: { customer: Customer; groupId: string; instance: string }) {
  const qc = useQueryClient();
  const [optimistic, setOptimistic] = useState<boolean | null>(null);
  const url = `/customers/${customer.id}/groups/${groupId}/settings/?instance=${instance}`;
  const query = useQuery({ queryKey: ["group-purpose", customer.id, groupId, instance], queryFn: ({ signal }) => api.get<{ is_onboarding: boolean }>(url, undefined, signal) });
  useEffect(() => { if (query.data?.is_onboarding === optimistic) setOptimistic(null); }, [query.data?.is_onboarding, optimistic]);
  const save = useMutation({ onError: () => setOptimistic(null), mutationFn: (is_onboarding: boolean) => api.post<{ is_onboarding: boolean }>(url, { is_onboarding }), onSuccess: (saved) => { qc.setQueryData(["group-purpose", customer.id, groupId, instance], saved); void qc.invalidateQueries({ queryKey: ["group-purpose", customer.id] }); void qc.invalidateQueries({ queryKey: ["group-move-options", customer.id] }); void qc.invalidateQueries({ queryKey: ["hierarchy", customer.id] }); } });
  return <QueryBoundary query={query}>{(data) => <section className="investigation-card my-3 space-y-2" aria-label="Group purpose">
    <h2 className="text-sm font-semibold">Group purpose</h2>
    {data.is_onboarding ? <Badge tone="info">Onboarding group</Badge> : null}
    <p className="text-sm">{data.is_onboarding ? "Onboarding group: temporary installation destination. Administrators transfer agents manually when ready." : "Standard agent group. Approved subnets below take priority over observed subnet and naming hints."}</p>
    {customer.my_capabilities.includes("customer.sites.manage") ? <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={optimistic ?? data.is_onboarding} disabled={save.isPending || optimistic !== null} onChange={(event) => { setOptimistic(event.target.checked); save.mutate(event.target.checked); }} />Use as an onboarding group</label> : null}
    {save.isError ? <p role="alert" className="text-sm text-red-700">Could not save group purpose. Retry.</p> : null}
    {data.is_onboarding ? <GroupSuggestions key={`${groupId}:${instance}`} customer={customer} groupId={groupId} instance={instance} /> : null}
  </section>}</QueryBoundary>;
}

/** SIT-02: the group's patch status and ring breakdown (Patching overview narrowed to this group's devices). */
function GroupPatchStatus({ customer, groupId, instance }: { customer: Customer; groupId: string; instance: string }) {
  const params = { group_id: groupId, ...(instance ? { instance } : {}) };
  const query = useQuery({
    queryKey: ["patching-overview", customer.id, "group", groupId, instance],
    queryFn: ({ signal }) => api.get<PatchingOverview>(`/customers/${customer.id}/patching-overview/`, params, signal),
  });
  return <section aria-label="Patch status" className="investigation-card my-3 space-y-2 text-sm">
    <h2 className="text-sm font-semibold">Patch status</h2>
    <QueryBoundary query={query}>{(o) => <>
      <p>
        <span className="text-lg font-semibold">{o.kpis.compliance_pct === null ? "Not reported" : `${o.kpis.compliance_pct}%`}</span>{" "}
        <span className="text-slate-600">compliant (target {o.kpis.target_pct}%) · {o.kpis.up_to_date} up to date · {o.kpis.pending} pending ·{" "}
          <Link className="text-sky-800 underline" to={`/assets?${new URLSearchParams({ ...params, patch_failure: "any" })}`}>{o.kpis.failed} failed</Link> · {o.kpis.not_reporting} not reporting</span>
      </p>
      {o.ring_field ? <DataTable caption={`By ring (${o.ring_field})`} rows={o.breakdown.ring} getRowId={(r) => r.key || "none"}
        emptyTitle="No ring values reported for this group's devices."
        columns={[
          { header: "Ring", cell: ({ row }) => row.original.label || "(no value)" },
          { header: "Devices", accessorKey: "devices" },
          { header: "Compliance", cell: ({ row }) => row.original.compliance_pct === null ? "Not reported" : `${row.original.compliance_pct}%` },
          { header: "Failed", accessorKey: "failed" },
        ]} /> : <p className="text-xs text-slate-500">No ring field is set (Settings → Portal), so rings are not shown.</p>}
    </>}</QueryBoundary>
  </section>;
}

function View({ customer, groupId }: { customer: Customer; groupId: string }) {
  const [params] = useSearchParams();
  const instance = params.get("instance") ?? "";
  const query = useQuery({
    queryKey: ["group-network", customer.id, groupId, instance],
    queryFn: ({ signal }) => api.get<GroupNetwork>(`/customers/${customer.id}/groups/${groupId}/network/`, { instance }, signal),
  });
  return (
    <QueryBoundary query={query}>
      {(n) => (
        <>
          <PageHeader title={n.group?.name || `Group ${groupId}`}
            subtitle={<span>group {groupId} · site {n.group?.site_external_id ?? "?"} · org {n.group?.organization_external_id ?? "?"}{" "}
              · as of {n.as_of.map(formatUtc).join(", ")} · data basis {n.data_basis.join(", ")}</span>}
            actions={<Link className="btn-secondary" to={`/assets?group_id=${groupId}${n.instance_id ? `&instance=${n.instance_id}` : ""}`}>Open devices</Link>} />
          <Notice tone="info">{n.note}</Notice>
          <GroupPatchStatus customer={customer} groupId={groupId} instance={n.instance_id ?? instance} />
          {n.instance_id && n.group_listed ? <GroupPurpose key={`${groupId}:${n.instance_id}`} customer={customer} groupId={groupId} instance={n.instance_id} /> : null}
          {customer.my_capabilities.includes("customer.export") ? <div className="my-3">
            <ExportButton customer={customer} reportType="group_network" label="Export group network" filters={{ group_id: groupId, instance: n.instance_id ?? instance }} />
          </div> : null}
          <div className="my-3 grid grid-cols-2 gap-2 text-sm md:grid-cols-4">
            {[
              ["Devices in group", n.counts.devices],
              ["With reported addresses", n.counts.with_reported_addresses],
              ["Network section not collected", n.counts.network_not_collected],
              ["Devices with several active adapters", n.counts.multi_adapter],
            ].map(([label, value]) => (
              <div key={String(label)} className="rounded border border-slate-200 bg-white px-3 py-2">
                <div className="text-xs text-slate-500">{label}</div>
                <div className="text-lg font-semibold">{value}</div>
              </div>
            ))}
          </div>
          <div className="grid gap-4 lg:grid-cols-2">
            <DataTable caption="Derived subnets" rows={n.subnets} getRowId={(r) => r.cidr}
              emptyTitle="No subnet could be derived (no IPv4 address reported with a valid mask)."
              columns={[
                { header: "Subnet (derived)", accessorKey: "cidr" },
                { header: "Devices", accessorKey: "devices" },
                { header: "Addresses", accessorKey: "addresses" },
              ]} />
            <section aria-labelledby="flags-h" className="rounded border border-slate-200 bg-white p-3 text-sm">
              <h2 id="flags-h" className="mb-1 font-semibold">Review flags</h2>
              <p className="mb-2 text-xs text-slate-500">{n.flags_note}</p>
              {n.duplicate_ips.length === 0 && n.mac_reuse.length === 0 ? <p className="text-slate-500">No duplicate addresses or reused MACs among this group's devices.</p> : null}
              <ul className="space-y-1">
                {n.duplicate_ips.map((d) => (
                  <li key={d.address}><Badge tone="warn">duplicate IP</Badge> <code>{d.address}</code> on{" "}
                    {d.devices.map((x, i) => <span key={x.asset_id}>{i ? ", " : ""}<Link className="text-sky-800 underline" to={`/assets/${x.asset_id}`}>{x.hostname}</Link>{x.group_external_id !== groupId ? ` (group ${x.group_external_id || "?"})` : ""}</span>)}
                  </li>
                ))}
                {n.mac_reuse.map((m) => <li key={m.mac}><Badge tone="warn">MAC reused</Badge> <code>{m.mac}</code> on {m.device_count} devices</li>)}
              </ul>
              {Object.keys(n.addresses_without_derived_subnet).length ? (
                <p className="mt-2 text-xs text-slate-500">Addresses without a derived subnet: {Object.entries(n.addresses_without_derived_subnet).map(([k, v]) => `${k.replace(/_/g, " ")} ${v}`).join(" · ")}</p>
              ) : null}
              <p className="mt-2 text-xs text-slate-600">Gateways: {n.gateways.map((g) => `${g.value} (${g.adapters})`).join(", ") || "none reported"}</p>
              <p className="text-xs text-slate-600">DNS: {n.dns_servers.map((g) => `${g.value} (${g.adapters})`).join(", ") || "none reported"}</p>
              <p className="text-xs text-slate-600">Public IPs: {n.public_ips.map((g) => `${g.value} (${g.devices})`).join(", ") || "none reported"}</p>
            </section>
          </div>
          <div className="mt-4"><NetworkReview customer={customer} groupId={groupId} net={n} /></div>
          <h2 className="mb-2 mt-4 text-sm font-semibold">Devices and reported adapters</h2>
          <DataTable caption="Group devices" rows={n.devices} getRowId={(d) => d.asset_id} emptyTitle="No devices in this group."
            columns={[
              { header: "Device", cell: ({ row }) => <Link className="text-sky-800 hover:underline" to={`/assets/${row.original.asset_id}`}>{row.original.hostname}</Link> },
              { header: "Last seen", cell: ({ row }) => formatUtc(row.original.last_seen_online) },
              { header: "Adapters", cell: ({ row }) => row.original.network_status === "not_collected"
                  ? <Badge tone="warn">network not collected</Badge> : <AdapterList adapters={row.original.adapters} /> },
            ]} />
        </>
      )}
    </QueryBoundary>
  );
}

export function GroupNetworkPage() {
  const { groupId = "" } = useParams();
  const { selected } = useCustomers();
  return (
    <>
      <p className="mb-1 text-sm"><Link to="/groups" className="text-sky-800 hover:underline">← Sites & groups</Link></p>
      {!selected ? <SelectCustomer /> : <View customer={selected} groupId={groupId} />}
    </>
  );
}
