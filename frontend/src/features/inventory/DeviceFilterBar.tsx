import { useQuery } from "@tanstack/react-query";

import { api } from "../../lib/api";
import type { Customer } from "../../lib/types";
import { useUrlFilters } from "../../lib/useUrlFilters";
import { useScopeName } from "../scopes/scopes";
import { advancedParams, CF_KEYS, DeviceFilters, describeFilter, EMPTY_ADVANCED, FILTER_LABELS } from "./DeviceFilters";

/**
 * FLT-02: the same device filters on every device list (Device health, Windows updates, Software, Servers, Patch
 * failures), with the Devices page's parameter names, so a link or saved view carries the same devices everywhere.
 * The backend narrows each list with exactly the Devices page rules (``apps.inventory.population``).
 */
const BASE_KEYS = ["site", "instance", "group_id", "os", "offline", "offline_days"] as const;
export const DEVICE_FILTER_DEFAULTS: Record<string, string> = {
  ...Object.fromEntries(BASE_KEYS.map((k) => [k, ""])), offline_days: "7", ...EMPTY_ADVANCED,
};

type SourceFacet = { generation__integration_instance_id: string; generation__integration_instance__name: string };
type Facets = {
  os: string[];
  sites?: (SourceFacet & { site_external_id: string; site_name: string })[];
  groups?: (SourceFacet & { group_external_id: string; group_name: string; site_name: string })[];
};

const LABELS: Record<string, string> = { ...FILTER_LABELS, site: "Site", group_id: "Group", os: "OS", offline: "Last seen" };
const HIDDEN = new Set(["instance", "offline_days", "software_presence", ...CF_KEYS.filter((k) => !/^custom_field(_\d)?$/.test(k))]);

/** The device filters in the URL, the request parameters they make, and how to change or clear them. ``omit`` names
 * keys the page uses for something else (Device health's ``agent_version`` is a health state). */
export function useDeviceFilters(omit: readonly string[] = []) {
  const { filters, update } = useUrlFilters(DEVICE_FILTER_DEFAULTS);
  const params: Record<string, string> = {};
  for (const key of BASE_KEYS) if (filters[key]) params[key] = filters[key];
  if (!params.offline) delete params.offline_days;
  Object.assign(params, advancedParams(filters, omit));
  const active = Object.entries(filters).filter(([key, value]) => value && !HIDDEN.has(key) && !omit.includes(key));
  const clear = () => update(Object.fromEntries(Object.keys(DEVICE_FILTER_DEFAULTS).filter((k) => !omit.includes(k)).map((k) => [k, DEVICE_FILTER_DEFAULTS[k]])));
  return { values: filters, params, key: JSON.stringify(params), active, update, clear, omit };
}

export type DeviceFilterState = ReturnType<typeof useDeviceFilters>;

/** Site, group, OS and last seen in one row; every other device filter under "More device filters"; active filters
 * as removable chips. */
export function DeviceFilterBar({ customer, state, note }: { customer: Customer; state: DeviceFilterState; note?: string }) {
  const { values, update, active, clear } = state;
  const facets = useQuery({
    queryKey: ["assets", customer.id, "facets"],
    queryFn: ({ signal }) => api.get<Facets>(`/customers/${customer.id}/assets/facets/`, undefined, signal),
  });
  const scopeName = useScopeName(customer, values.device_scope ?? "");
  const same = (row: SourceFacet) => !values.instance || row.generation__integration_instance_id === values.instance;
  const site = facets.data?.sites?.find((s) => s.site_external_id === values.site && same(s));
  const group = facets.data?.groups?.find((g) => g.group_external_id === values.group_id && same(g));
  const advancedCount = active.filter(([k]) => !["site", "group_id", "os", "offline"].includes(k)).length;
  const describe = (key: string, value: string) => {
    if (key === "site") return site?.site_name || value;
    if (key === "group_id") return group?.group_name || value;
    if (key === "device_scope") return scopeName || "deleted scope";
    if (key === "offline") return value === "true" ? `Over ${values.offline_days} days / never` : `Within ${values.offline_days} days`;
    if (/^custom_field(_\d)?$/.test(key)) return `${value} ${(values[key.replace("custom_field", "custom_field_state")] || "missing").replace(/_/g, " ")} ${values[key.replace("custom_field", "custom_field_value")] ?? ""}`.trim();
    if (key === "software") return `${value} ${values.software_presence === "not_installed" ? "not installed" : "installed"}`;
    return describeFilter(key, value);
  };
  const remove = (key: string) => {
    const sfx = key.match(/^custom_field(_\d)?$/);
    if (sfx) { const s = sfx[1] ?? ""; return update({ [`custom_field${s}`]: "", [`custom_field_state${s}`]: "", [`custom_field_value${s}`]: "" }); }
    if (key === "software") return update({ software: "", software_presence: "" });
    if (key === "site" || key === "group_id") return update({ [key]: "", instance: "" });
    return update({ [key]: "" });
  };
  return (
    <section aria-label="Device filters" className="space-y-2 rounded-xl border border-slate-200 bg-white p-3 shadow-card">
      <div className="flex flex-wrap items-end gap-3">
        <label className="list-label">Site
          <select className="input max-w-56" value={values.site ? `${values.instance}:${values.site}` : ""} onChange={(e) => {
            const [instance, siteId] = e.target.value.split(":");
            update({ site: siteId ?? "", instance: siteId ? instance ?? "" : "", group_id: "" });
          }}>
            <option value="">All sites</option>
            {(facets.data?.sites ?? []).map((s) => (
              <option key={`${s.generation__integration_instance_id}:${s.site_external_id}`} value={`${s.generation__integration_instance_id}:${s.site_external_id}`}>{s.site_name || s.site_external_id}</option>
            ))}
          </select>
        </label>
        <label className="list-label">Group
          <select className="input max-w-64" value={values.group_id ? `${values.instance}:${values.group_id}` : ""} onChange={(e) => {
            const [instance, gid] = e.target.value.split(":");
            update({ group_id: gid ?? "", instance: gid ? instance ?? "" : values.site ? values.instance : "" });
          }}>
            <option value="">All groups</option>
            {(facets.data?.groups ?? []).filter((g) => !values.site || g.site_name === site?.site_name).map((g) => (
              <option key={`${g.generation__integration_instance_id}:${g.group_external_id}`} value={`${g.generation__integration_instance_id}:${g.group_external_id}`}>
                {g.group_name || g.group_external_id}{g.site_name && !values.site ? ` · ${g.site_name}` : ""}
              </option>
            ))}
          </select>
        </label>
        <label className="list-label">OS
          <select className="input max-w-64" value={values.os} onChange={(e) => update({ os: e.target.value })}>
            <option value="">All operating systems</option>
            {(facets.data?.os ?? []).map((os) => <option key={os} value={os}>{os}</option>)}
          </select>
        </label>
        <label className="list-label">Last seen
          <select className="input" value={values.offline} onChange={(e) => update({ offline: e.target.value })}>
            <option value="">Any time</option>
            <option value="false">Within {values.offline_days} days</option>
            <option value="true">Over {values.offline_days} days / never</option>
          </select>
        </label>
        <details className="list-disclosure self-center">
          <summary>More device filters{advancedCount ? ` (${advancedCount})` : ""}</summary>
          <div className="mt-3 rounded-lg bg-slate-50 p-3">
            <DeviceFilters customer={customer} values={values} onChange={(next) => update(next)} omit={state.omit} />
          </div>
        </details>
      </div>
      {note ? <p className="text-xs text-slate-500">{note}</p> : null}
      {active.length ? (
        <div className="flex flex-wrap items-center gap-2" aria-label="Active device filters">
          {active.map(([key, value]) => (
            <button key={key} type="button" className="filter-chip" aria-label={`Remove ${LABELS[key] ?? key} filter`} onClick={() => remove(key)}>
              <span className="text-slate-500">{LABELS[key] ?? key}:</span> {describe(key, value)} <span aria-hidden="true">&times;</span>
            </button>
          ))}
          <button type="button" className="text-xs font-medium text-sky-800 underline" onClick={clear}>Clear device filters</button>
        </div>
      ) : null}
    </section>
  );
}

