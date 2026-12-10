import { useMutation, useQuery } from "@tanstack/react-query";
import { Link } from "react-router";

import { DataTable } from "../../components/DataTable";
import { QueryBoundary } from "../../components/States";
import { Badge, Notice, type Tone } from "../../components/ui";
import { api } from "../../lib/api";
import { formatUtc } from "../../lib/format";
import { CAP, type Customer, type Paginated } from "../../lib/types";
import { useUrlFilters } from "../../lib/useUrlFilters";

/** PPS-01: derived per-policy patch status (VSA X exposes no policy deployment runs). */
export type Verdict = "at_risk" | "attention" | "not_enough_data" | "healthy" | "no_policy" | "unknown";
export type Issue = "missing_critical" | "missing_important" | "no_install_30d" | "offline_7d" | "failed_7d" | "off_baseline" | "not_collected";

export interface PolicyConfig {
  status: string;
  name: string;
  schedule: unknown;
  reboot_option: unknown;
  automatic_update: unknown;
  os_rules: number;
  software_rules: number;
  changed_since_previous: boolean | null;
}

export interface PolicyStatusRow {
  key: string;
  policy_id: string;
  name: string;
  devices: number;
  offline_7d: number;
  missing_critical: number;
  missing_important: number;
  up_to_date: number;
  data_collected: number;
  not_collected: number;
  last_install: string | null;
  no_install_30d: number;
  failures_7d: number;
  failed_devices_7d: number;
  failures_30d: number;
  off_baseline: number;
  configuration: PolicyConfig | null;
  verdict: Verdict;
  verdict_label: string;
  reasons: string[];
  /** When VSA X last answered for the row's least recently read device; null when none was read. */
  oldest_read_at: string | null;
}

export interface PolicyStatusBody {
  devices: number;
  policies: PolicyStatusRow[];
  verdict_counts: Record<Verdict, number>;
  verdict_labels: Record<Verdict, string>;
  thresholds: { offline_days: number; no_install_days: number; failure_days: number; failure_share: number };
  note: string;
}

export interface PolicyStatusDevice {
  asset_id: string;
  hostname: string;
  site_name: string;
  group_name: string;
  update_data: string;
  missing_critical: number | null;
  missing_important: number | null;
  up_to_date: boolean;
  last_install: string;
  no_install_30d: boolean;
  last_seen_online: string | null;
  offline_7d: boolean;
  failures_7d: number;
  failures_30d: number;
  off_baseline: boolean;
}

const TONE: Record<Verdict, Tone> = {
  at_risk: "bad", attention: "warn", not_enough_data: "neutral", healthy: "good", no_policy: "warn", unknown: "neutral",
};
const ISSUE_LABEL: Record<Issue, string> = {
  missing_critical: "missing Critical updates",
  missing_important: "missing Important updates",
  no_install_30d: "no update installed in 30 days",
  offline_7d: "offline over 7 days",
  failed_7d: "patch failures in 7 days",
  off_baseline: "off the approved baseline",
  not_collected: "update data not collected",
};

function text(value: unknown): string {
  if (value === null || value === undefined || value === "") return "";
  if (typeof value === "object") {
    const v = value as { Text?: string; FrequencyInterval?: { Text?: string }; Type?: { Text?: string } };
    return v.FrequencyInterval?.Text ?? v.Type?.Text ?? v.Text ?? "";
  }
  return String(value).replace(/_/g, " ").toLowerCase();
}

function Config({ c }: { c: PolicyConfig | null }) {
  if (!c) return <span className="text-xs text-slate-500">—</span>;
  if (c.status !== "collected") return <Badge tone="bad">configuration not collected</Badge>;
  const parts = [text(c.schedule) && `schedule ${text(c.schedule)}`, text(c.reboot_option) && `reboot: ${text(c.reboot_option)}`,
    `${c.os_rules} OS / ${c.software_rules} software rules`].filter(Boolean);
  return (
    <span className="text-xs">
      {parts.join(" · ")}
      {c.changed_since_previous ? <span className="block"><Badge tone="warn">changed since previous sync</Badge></span> : null}
    </span>
  );
}

function Devices({ customer, row, issue, onIssue }: { customer: Customer; row: PolicyStatusRow; issue: string; onIssue: (i: string) => void }) {
  const { page, setPage } = useUrlFilters({}); // choosing a policy or issue resets it
  const query = useQuery({
    queryKey: ["patch-policies", customer.id, "status-devices", row.key, issue, page],
    queryFn: ({ signal }) => api.get<Paginated<PolicyStatusDevice>>(`/customers/${customer.id}/patch-policies/status-devices/`, { policy: row.key, issue, page }, signal),
  });
  return (
    <section aria-labelledby="pps-devices-h" className="mt-4">
      <h2 id="pps-devices-h" className="mb-2 text-sm font-semibold">
        Devices on {row.name}{issue ? `: ${ISSUE_LABEL[issue as Issue] ?? issue}` : ""}
        {issue ? <button type="button" className="btn-secondary ml-2" onClick={() => onIssue("")}>Show all devices</button> : null}
      </h2>
      <QueryBoundary query={query}>
        {(data) => (
          <DataTable caption={`Devices on ${row.name}`} rows={data.results} total={data.count} page={page} onPageChange={setPage} getRowId={(r) => r.asset_id}
            emptyTitle="No devices match."
            columns={[
              { header: "Device", cell: ({ row: r }) => <Link className="text-sky-800 hover:underline" to={`/assets/${r.original.asset_id}`}>{r.original.hostname}</Link> },
              { header: "Site / group", cell: ({ row: r }) => `${r.original.site_name || "—"} / ${r.original.group_name || "no group"}` },
              { header: "Missing Critical / Important", cell: ({ row: r }) => r.original.missing_critical === null
                ? <span className="text-xs text-slate-500">not collected</span>
                : <span>{r.original.missing_critical ? <Badge tone="bad">{r.original.missing_critical} Critical</Badge> : null} {r.original.missing_important ? <Badge tone="warn">{r.original.missing_important} Important</Badge> : null}{!r.original.missing_critical && !r.original.missing_important ? (r.original.up_to_date ? "up to date" : "none") : null}</span> },
              { header: "Last update installed", cell: ({ row: r }) => <span className="text-xs">{r.original.last_install || "—"}{r.original.no_install_30d ? <span className="block"><Badge tone="warn">over 30 days</Badge></span> : null}</span> },
              { header: "Last seen", cell: ({ row: r }) => <span className="text-xs">{r.original.last_seen_online ? formatUtc(r.original.last_seen_online) : "—"}{r.original.offline_7d ? <span className="block"><Badge tone="warn">offline over 7 days</Badge></span> : null}</span> },
              { header: "Failures 7 / 30 days", cell: ({ row: r }) => `${r.original.failures_7d} / ${r.original.failures_30d}` },
              { header: "Baseline", cell: ({ row: r }) => (r.original.off_baseline ? <Badge tone="warn">off baseline</Badge> : "—") },
            ]} />
        )}
      </QueryBoundary>
    </section>
  );
}

const DAY_MS = 86_400_000;

/** NOT-EMPTY: how old the row's policy reads are, and (with the sync permission) a re-read when they are over a day
 * old or missing - GV1 showed "No Patch Management entry" for a week after policies were applied to its scopes. */
function ReadAge({ customer, row }: { customer: Customer; row: PolicyStatusRow }) {
  const reRead = useMutation({
    mutationFn: () => api.post<{ devices: number }>(`/customers/${customer.id}/patch-policies/re-read/`, { policy: row.key }),
  });
  const age = row.oldest_read_at ? Date.now() - new Date(row.oldest_read_at).getTime() : null;
  const days = age === null ? null : Math.floor(age / DAY_MS);
  const label = days === null ? "Policies not read yet" : days === 0 ? "Policies read today" : `Policies read ${days} day${days === 1 ? "" : "s"} ago`;
  const stale = age === null || age > DAY_MS;
  const canSync = customer.my_capabilities.includes(CAP.sync);
  return (
    <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
      <span title={row.oldest_read_at ? `Oldest read: ${formatUtc(row.oldest_read_at)}` : undefined}>{label}</span>
      {reRead.isSuccess ? <span role="status" className="text-emerald-800">{reRead.data.devices} devices are read again on the sync that just started.</span>
        : stale && canSync ? (
          <button type="button" className="font-medium text-sky-800 hover:underline disabled:opacity-60" disabled={reRead.isPending}
            aria-label={`Re-read now: ${row.name}`} onClick={() => reRead.mutate()}>{reRead.isPending ? "Requesting…" : "Re-read now"}</button>
        ) : null}
      {reRead.isError ? <span role="alert" className="text-red-700">{reRead.error instanceof Error ? reRead.error.message : "Could not start the re-read."}</span> : null}
    </div>
  );
}

export function PolicyStatus({ customer }: { customer: Customer }) {
  const { filters, update } = useUrlFilters({ tab: "status", policy: "", issue: "" });
  const query = useQuery({
    queryKey: ["patch-policies", customer.id, "status"],
    queryFn: ({ signal }) => api.get<PolicyStatusBody>(`/customers/${customer.id}/patch-policies/status/`, undefined, signal),
  });
  const open = (key: string, issue = "") => update({ policy: key, issue }, true);
  const count = (r: PolicyStatusRow, value: number, issue: Issue, label: string) => value
    ? <button type="button" className="text-sky-800 hover:underline" aria-label={`${value} ${label} on ${r.name}`} onClick={() => open(r.key, issue)}>{value}</button>
    : <span className="text-slate-400">0</span>;
  return (
    <QueryBoundary query={query}>
      {(s) => {
        const selected = s.policies.find((p) => p.key === filters.policy);
        return (
          <div>
            <Notice tone="info">
              {s.note} At risk: a device missing a Critical update, failures on {s.thresholds.failure_share}% or more of the
              policy&apos;s devices in {s.thresholds.failure_days} days, or the configuration not collected. Attention: any
              failure, missing Important updates, no install in {s.thresholds.no_install_days} days, offline over {s.thresholds.offline_days} days,
              configuration changed or devices off the baseline.
            </Notice>
            <div className="my-3 grid grid-cols-2 gap-2 sm:grid-cols-4">
              {(["at_risk", "attention", "healthy", "not_enough_data"] as Verdict[]).map((v) => (
                <div key={v} className={`rounded-lg border bg-white px-3 py-2 shadow-card ${s.verdict_counts[v] && v === "at_risk" ? "border-red-200" : s.verdict_counts[v] && v === "attention" ? "border-amber-200" : "border-slate-200"}`}>
                  <div className="flex items-center gap-1.5 text-xs text-slate-500"><Badge tone={TONE[v]}>{s.verdict_labels[v]}</Badge></div>
                  <div className="mt-1 text-lg font-semibold tabular-nums">{s.verdict_counts[v]} {s.verdict_counts[v] === 1 ? "policy" : "policies"}</div>
                </div>
              ))}
            </div>
            <DataTable caption="Patch policy status" rows={s.policies} getRowId={(r) => r.key} emptyTitle="No devices in the current snapshot."
              columns={[
                // Policy, verdict, configuration and the reasons share one wide cell, so the reasons read as sentences
                // instead of a narrow column that makes every row hundreds of pixels tall.
                { header: "Policy and why", cell: ({ row }) => (
                  <div className="min-w-[18rem] max-w-md space-y-1 whitespace-normal">
                    <div className="flex flex-wrap items-center gap-2">
                      <button type="button" className="text-left font-medium text-sky-800 hover:underline" onClick={() => open(row.original.key)}>{row.original.name}</button>
                      <Badge tone={TONE[row.original.verdict]}>{row.original.verdict_label}</Badge>
                    </div>
                    {row.original.configuration ? <div className="text-slate-600"><Config c={row.original.configuration} /></div> : null}
                    <ReadAge customer={customer} row={row.original} />
                    {row.original.reasons.length ? (
                      <ul aria-label={`Why: ${row.original.name}`} className="list-disc space-y-0.5 pl-4 text-xs text-slate-700">
                        {row.original.reasons.map((r) => <li key={r}>{r}</li>)}
                      </ul>
                    ) : null}
                  </div>) },
                { header: "Devices", cell: ({ row }) => row.original.devices },
                { header: "Missing Critical", cell: ({ row }) => count(row.original, row.original.missing_critical, "missing_critical", "devices missing Critical updates") },
                { header: "Missing Important", cell: ({ row }) => count(row.original, row.original.missing_important, "missing_important", "devices missing Important updates") },
                { header: "Up to date", cell: ({ row }) => row.original.up_to_date },
                { header: "No update data", cell: ({ row }) => count(row.original, row.original.not_collected, "not_collected", "devices without update data") },
                { header: "Last install", cell: ({ row }) => <span className="whitespace-nowrap text-xs">{row.original.last_install ?? "—"}</span> },
                { header: "No install 30 d", cell: ({ row }) => count(row.original, row.original.no_install_30d, "no_install_30d", "devices with no install in 30 days") },
                { header: "Offline 7 d", cell: ({ row }) => count(row.original, row.original.offline_7d, "offline_7d", "devices offline over 7 days") },
                { header: "Failures 7 d", cell: ({ row }) => count(row.original, row.original.failures_7d, "failed_7d", "patch failures in 7 days") },
                { header: "Off baseline", cell: ({ row }) => count(row.original, row.original.off_baseline, "off_baseline", "devices off baseline") },
              ]} />
            {selected ? <Devices key={selected.key} customer={customer} row={selected} issue={filters.issue} onIssue={(i) => update({ issue: i }, true)} /> : null}
            <p className="mt-3 text-xs text-slate-500">
              The same view as a CSV, Excel or PDF file (can be scheduled): <Link className="text-sky-800 underline" to="/reports">Reports</Link> → Patch policy status.
            </p>
          </div>
        );
      }}
    </QueryBoundary>
  );
}
