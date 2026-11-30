import { useQuery } from "@tanstack/react-query";

import { api } from "../../lib/api";
import type { Customer } from "../../lib/types";
import { DeviceScopeSelect } from "../scopes/scopes";

type SiteFacet = { generation__integration_instance_id: string; site_external_id: string; site_name: string };
type GroupFacet = { generation__integration_instance_id: string; group_external_id: string; group_name: string; site_name: string };
export type Scope = { site: string; group_id: string; instance: string; device_scope?: string };
export const EMPTY_SCOPE: Scope = { site: "", group_id: "", instance: "", device_scope: "" };

/**
 * PRP-01: pick which devices - the whole customer, one site, or one group (filters site / group_id / instance); with
 * ``withDeviceScope`` also a saved device scope (SCP-01, e.g. _Ring0), which combines with the site / group.
 */
export function ScopePicker({ customer, value, onChange, withDeviceScope = false }: { customer: Customer; value: Scope; onChange: (next: Scope) => void; withDeviceScope?: boolean }) {
  const facets = useQuery({
    queryKey: ["assets", customer.id, "facets"],
    queryFn: ({ signal }) => api.get<{ sites?: SiteFacet[]; groups?: GroupFacet[] }>(`/customers/${customer.id}/assets/facets/`, undefined, signal),
  });
  const sites = facets.data?.sites ?? [];
  const siteName = sites.find((s) => s.site_external_id === value.site && s.generation__integration_instance_id === value.instance)?.site_name;
  const groups = (facets.data?.groups ?? []).filter((g) => !value.site || g.site_name === siteName);
  return (
    <>
      {withDeviceScope ? (
        <DeviceScopeSelect label="Device scope" customer={customer} value={value.device_scope ?? ""} onChange={(device_scope) => onChange({ ...value, device_scope })} />
      ) : null}
      <label className="list-label">Site
        <select className="input max-w-64" value={value.site ? `${value.instance}:${value.site}` : ""} disabled={facets.isPending}
          onChange={(e) => {
            const [instance = "", site = ""] = e.target.value ? e.target.value.split(":") : [];
            onChange({ ...value, site, instance, group_id: "" });
          }}>
          <option value="">All sites</option>
          {sites.map((s) => <option key={`${s.generation__integration_instance_id}:${s.site_external_id}`} value={`${s.generation__integration_instance_id}:${s.site_external_id}`}>{s.site_name || s.site_external_id}</option>)}
        </select>
      </label>
      <label className="list-label">Group
        <select className="input max-w-72" value={value.group_id ? `${value.instance}:${value.group_id}` : ""} disabled={facets.isPending}
          onChange={(e) => {
            const [instance = "", group_id = ""] = e.target.value ? e.target.value.split(":") : [];
            onChange({ ...value, group_id, instance: group_id ? instance : value.site ? value.instance : "" });
          }}>
          <option value="">{value.site ? "All groups of the site" : "All groups"}</option>
          {groups.map((g) => (
            <option key={`${g.generation__integration_instance_id}:${g.group_external_id}`} value={`${g.generation__integration_instance_id}:${g.group_external_id}`}>
              {g.group_name || g.group_external_id}{value.site ? "" : ` · ${g.site_name}`}
            </option>
          ))}
        </select>
      </label>
    </>
  );
}
