import { useQuery } from "@tanstack/react-query";

import { api } from "../../lib/api";
import type { Customer } from "../../lib/types";

/** SCP-01: a device scope, re-created from VSA X (e.g. ``_Ring0``); the API evaluates it on the current inventory. */
export type ScopeRule = { field: string; state: string; value: string };
export type ScopeCriteria = {
  tags: string[]; tags_match_all: boolean; system_types: string[]; description_contains: string[];
  custom_fields: ScopeRule[]; custom_fields_match_all: boolean; sites: string[]; groups: string[];
};
export type VsaRule = { type: string; identifier: string; label: string };
export type DeviceScope = {
  id: string; name: string; description: string; criteria: ScopeCriteria;
  source: "vsa" | "portal"; vsa_criteria: VsaRule[]; synced_at: string | null;
  created_by: string | null; updated_by: string | null; updated_at: string; device_count: number;
};
export type ScopePatchStatus = {
  scope: string; devices: number;
  by_status: Record<"Failed" | "Pending" | "Up to date" | "Not reported", number>;
  compliance_pct: number | null; updates_pending: number; updates_optional?: number; pending_critical: number; patch_failures: number; third_party_outdated: number;
  attention: { hostname: string; status: string; pending: number; critical: number; failures: number; patch_policy: string }[];
};

export const EMPTY_CRITERIA: ScopeCriteria = {
  tags: [], tags_match_all: false, system_types: [], description_contains: [],
  custom_fields: [], custom_fields_match_all: true, sites: [], groups: [],
};

export const SYSTEM_TYPES: [string, string][] = [
  ["windows", "Windows (all)"], ["windows_workstation", "Windows workstation"], ["windows_server", "Windows server"],
  ["linux", "Linux"], ["mac", "Mac"],
];

export function useDeviceScopes(customer: Customer) {
  return useQuery({
    queryKey: ["device-scopes", customer.id],
    queryFn: ({ signal }) => api.get<DeviceScope[]>(`/customers/${customer.id}/device-scopes/`, undefined, signal),
  });
}

/** "Device scope: [_Ring0]" - used by Devices, Patch failures, the Patch report and Reports. */
export function DeviceScopeSelect({ customer, value, onChange, id, label, className = "input max-w-64" }: {
  customer: Customer; value: string; onChange: (id: string) => void; id?: string; label?: string; className?: string;
}) {
  const scopes = useDeviceScopes(customer);
  const list = scopes.data ?? [];
  const select = (
    <select id={id} className={className} value={value} disabled={scopes.isPending} onChange={(e) => onChange(e.target.value)}>
      <option value="">{list.length || scopes.isPending ? "Any device scope" : "No device scopes yet"}</option>
      {list.map((s) => <option key={s.id} value={s.id}>{s.name}{s.source === "portal" ? " (portal)" : ""} ({s.device_count})</option>)}
      {value && !scopes.isPending && !list.some((s) => s.id === value) ? <option value={value}>Deleted scope</option> : null}
    </select>
  );
  return label ? <label className="list-label">{label}{select}</label> : select;
}

/** The scope's name for chips and headings ("" while loading or unknown). */
export function useScopeName(customer: Customer, id: string): string {
  const scopes = useDeviceScopes(customer);
  return id ? scopes.data?.find((s) => s.id === id)?.name ?? "" : "";
}
