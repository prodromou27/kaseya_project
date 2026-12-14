import { useMutation, useQuery } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { useEffect, useState, type ReactNode } from "react";
import { Link, useParams } from "react-router";

import { DataTable } from "../../components/DataTable";
import { QueryBoundary } from "../../components/States";
import { Tabs } from "../../components/Tabs";
import { Badge, Notice, PageHeader, statusTone, type Tone } from "../../components/ui";
import { StatusIcon, type Status } from "../../components/frame";
import { ThirdPartyPatchNotice } from "../../components/ThirdPartyPatchNotice";
import { pageName } from "../../app/nav";
import { lastPage } from "../../lib/lastPage";
import { useUrlFilters } from "../../lib/useUrlFilters";
import { useCustomers } from "../../lib/customerContext";
import { DeviceCustomFields } from "../customfields/DeviceCustomFields";
import { api } from "../../lib/api";
import { AdapterList } from "../groups/GroupNetworkPage";
import { ProposeGroupMove } from "../groups/GroupMovesPage";
import { formatUtc } from "../../lib/format";
import { CAP, type Paginated, PATCH_STATE_LABEL, type PatchStatus, STATE_LABEL, UPDATE_STATUS_LABEL, type AssetDetail, type SoftwareRow } from "../../lib/types";
import { PolicyDefinitionView } from "../policies/PolicyDefinitionView";
import type { FailureRow } from "../policies/PatchFailures";
import { DeviceScriptData } from "./DeviceScriptData";
import { day, Failure, Reboot, SCRIPT_STATE } from "../patching/patchStateCells";
import { ageText } from "../../lib/age";

/** VSA X does not document the memory unit, so the raw value stays primary; a large integer gets an
 * explicitly conditional reading ("if bytes") rather than a silent conversion. */
function memoryHint(raw: string): string {
  if (!/^\d+$/.test(raw) || Number(raw) < 1e8) return raw;
  const gib = Number(raw) / 1024 ** 3;
  return `${raw} (≈ ${gib >= 10 ? Math.round(gib) : gib.toFixed(1)} GiB if bytes)`;
}

export const softwareColumns: ColumnDef<SoftwareRow, unknown>[] = [
  { header: "Installed software", cell: ({ row }) => (
      <span>{row.original.name}<span className="block text-xs text-slate-500">{row.original.publisher}</span></span>) },
  { header: "Installed", accessorKey: "installed_version", cell: ({ getValue }) => <code className="text-xs">{String(getValue() || "—")}</code> },
  { header: "Reference", cell: ({ row }) => row.original.reference_version
      ? <code className="text-xs">{row.original.reference_version}</code> : <span className="text-slate-500">—</span> },
  { header: "Classification", cell: ({ row }) => (
      <span><Badge tone={statusTone[row.original.state]}>{STATE_LABEL[row.original.state]}</Badge>
        <span className="block text-[11px] text-slate-500">{row.original.reason_code}</span></span>) },
  { header: "Catalog product", cell: ({ row }) => row.original.product
      ? <span>{row.original.product}{row.original.catalog_source_url ? (
          <a className="ml-1 text-xs text-sky-800 underline" href={row.original.catalog_source_url} target="_blank" rel="noopener noreferrer">evidence</a>) : null}</span>
      : <span className="text-slate-500">not catalogued</span> },
];

const NOT_REPORTED = <span className="text-slate-500">Not reported</span>;
const CONNECTIVITY: Record<string, [Status, string]> = {
  seen_recently: ["ok", "Seen recently"], offline: ["warn", "Offline"], stale: ["fail", "Stale"], never_seen: ["fail", "Never seen"],
};
const DISK: Record<string, [Status, string]> = {
  ok: ["ok", "OK"], warning: ["warn", "Low"], critical: ["fail", "Critical"],
};

/** DEV-03: the device at a glance. Anything the source did not report says "Not reported" - never zero or healthy. */
function Summary({ detail }: { detail: AssetDetail }) {
  const a = detail.asset;
  if (!a) return <Notice tone="warn">This device is not in the current published dataset (it may have been removed at the source or its mapping revoked).</Notice>;
  const h = detail.health;
  const conn = h ? CONNECTIVITY[h.connectivity] : undefined;
  const disk = h ? DISK[h.disk] : undefined;
  const ring = detail.ring;
  const ipv4 = (detail.details?.network_status === "collected" ? detail.details.adapters : [])
    .flatMap((ad) => ad.addresses.filter((x) => x.version === 4).map((x) => x.address));
  // The source too, so a customer with two sources that reuse an ID opens only this device's site or group.
  const src = a.instance_id ? `&instance=${encodeURIComponent(a.instance_id)}` : "";
  const items: [string, ReactNode][] = [
    ["Status", conn ? <span className="inline-flex items-center gap-1.5"><StatusIcon status={conn[0]} />{conn[1]}
      {h?.days_since_seen != null ? <span className="text-xs text-slate-500">({h.days_since_seen} days since seen)</span> : null}</span> : NOT_REPORTED],
    ["Site", a.site_external_id ? <Link className="text-sky-800 hover:underline" to={`/assets?site=${encodeURIComponent(a.site_external_id)}${src}`}>{a.site_name || a.site_external_id}</Link> : NOT_REPORTED],
    ["Group", a.group_external_id ? <Link className="text-sky-800 hover:underline" to={`/assets?group_id=${encodeURIComponent(a.group_external_id)}${src}`}>{a.group_name || a.group_external_id}</Link> : NOT_REPORTED],
    ["Ring", !ring || ring.status !== "collected" ? NOT_REPORTED : ring.value || <span className="text-slate-500">No ring set ({ring.field} is empty)</span>],
    ["Patch policy", detail.policies?.patch_policy_name || NOT_REPORTED],
    ["Disk", h && h.worst_disk_free_pct !== null ? <span className="inline-flex items-center gap-1.5">
      {disk ? <StatusIcon status={disk[0]} label={disk[1]} /> : null}{h.worst_disk_free_pct}% free (system disk)</span> : NOT_REPORTED],
    ["Network", ipv4.length ? <span className="break-words">{ipv4.join(", ")}</span> : NOT_REPORTED],
    ["Last seen", a.last_seen_online ? formatUtc(a.last_seen_online) : NOT_REPORTED],
  ];
  return (
    <section aria-label="Summary" className="investigation-card space-y-3 text-sm">
      <dl className="grid grid-cols-[9rem_minmax(0,1fr)] gap-x-3 gap-y-2">
        {items.map(([k, v]) => <div key={k} className="contents"><dt className="text-xs text-slate-500">{k}</dt><dd>{v}</dd></div>)}
      </dl>
      <p className="text-xs text-slate-500">
        Open in VSA X: not available. Kaseya does not document a console address for a device, so the portal does not guess one.
      </p>
    </section>
  );
}

/** PST-02: restart pending, failing updates and the last install, from the Patch state script's latest run. */
function DevicePatchState({ detail }: { detail: AssetDetail }) {
  const customerId = detail.customer?.id;
  const query = useQuery({
    enabled: Boolean(customerId) && detail.in_current_dataset,
    queryKey: ["patch-status", customerId, "device", detail.id],
    queryFn: ({ signal }) => api.get<PatchStatus>(`/customers/${customerId}/patch-status/`, { asset: detail.id }, signal),
  });
  if (!detail.in_current_dataset) return null;
  return (
    <section aria-labelledby="device-patch-state" className="space-y-2">
      <h2 id="device-patch-state" className="text-sm font-semibold text-slate-800">Restart and failed installs</h2>
      <QueryBoundary query={query}>
        {(d) => {
          const r = d.results[0];
          if (!d.summary.configured || !r) {
            return <p className="text-sm text-slate-600">Not collected: needs the Patch state script. <Link className="text-sky-800 underline" to="/patching/status">How to set it up</Link></p>;
          }
          return (
            <dl className="grid max-w-3xl grid-cols-[14rem_1fr] gap-y-1.5 text-sm">
              <dt className="text-slate-500">Restart pending</dt><dd><Reboot r={r} /></dd>
              <dt className="text-slate-500">Failing updates</dt><dd><Failure r={r} /></dd>
              <dt className="text-slate-500">Failed attempts (30 days)</dt>
              <dd className="tabular-nums">{r.failed_attempts_30d ?? <span className="text-slate-400">Not collected</span>}</dd>
              <dt className="text-slate-500">Last install</dt>
              <dd>{r.last_install_at ? `${day(r.last_install_at)} (${r.last_install_source === "script" ? "Windows Update history" : "VSA X"})` : <span className="text-slate-400">Unknown</span>}</dd>
              <dt className="text-slate-500">Script ran</dt>
              <dd>{r.script === "collected" ? (r.script_ran_at ? `${ageText(r.script_ran_at)}${r.script_stale ? " (stale)" : ""}` : "—") : SCRIPT_STATE[r.script]}</dd>
            </dl>
          );
        }}
      </QueryBoundary>
    </section>
  );
}

/** DEV-03: this device's OS updates and its patch errors (current snapshot). */
function DevicePatching({ detail }: { detail: AssetDetail }) {
  const customerId = detail.customer?.id;
  const errors = useQuery({
    enabled: Boolean(customerId) && detail.in_current_dataset,
    queryKey: ["patch-failures", customerId, "device", detail.id],
    queryFn: ({ signal }) => api.get<Paginated<FailureRow>>(`/customers/${customerId}/patch-failures/`, { asset: detail.id, page_size: 100 }, signal),
  });
  return (
    <div className="space-y-4">
      <OsUpdates detail={detail} />
      <DevicePatchState detail={detail} />
      <section aria-label="Patch errors" className="space-y-2">
        <h2 className="text-sm font-semibold text-slate-800">Patch errors</h2>
        {!detail.in_current_dataset ? <Notice tone="warn">Not in the current dataset.</Notice> : <QueryBoundary query={errors}>
          {(d) => <DataTable caption="Patch errors" rows={d.results} total={d.count} getRowId={(r) => r.id}
            emptyTitle={["collected", "carried_forward"].includes(detail.notifications?.status ?? "")
              ? "No patch errors reported for this device in the notifications collected."
              : "Not reported: notifications were not collected for this device, so its patch errors are unknown."}
            columns={[
              { header: "When", cell: ({ row }) => row.original.occurred_at ? formatUtc(row.original.occurred_at) : row.original.occurred_raw || "not reported" },
              { header: "Kind", cell: ({ row }) => row.original.kind === "os" ? "OS update" : "Third-party" },
              { header: "Message", cell: ({ row }) => <span className="break-words">{row.original.message}</span> },
            ]} />}
        </QueryBoundary>}
      </section>
    </div>
  );
}

function DeviceChanges({ detail }: { detail: AssetDetail }) {
  const host = detail.asset?.hostname || "";
  return (
    <div className="space-y-2 text-sm">
      <p className="text-slate-600">Changes are differences between two complete VSA X snapshots (hostname, group, site, OS, agent, IP addresses, software).</p>
      {host ? <Link className="font-medium text-sky-800 hover:underline" to={`/changes?q=${encodeURIComponent(host)}`}>See changes for {host}</Link>
        : <Notice tone="warn">Not in the current dataset.</Notice>}
    </div>
  );
}

function Overview({ detail }: { detail: AssetDetail }) {
  const a = detail.asset;
  if (!a) return <Notice tone="warn">This device is not in the current published dataset (it may have been removed at the source or its mapping revoked).</Notice>;
  const groups: { title: string; fields: [string, string][] }[] = [
    { title: "Identity & location", fields: [
      ["Device ID (source)", detail.external_id], ["Serial number", a.serial_number || "not reported"],
      ["Organization ID", a.organization_external_id || "not reported"],
      ["Site", a.site_name || a.site_external_id || "not reported"],
      ["Group", a.group_name || a.group_external_id || "not reported"],
      ["Domain", a.domain || "not reported"],
    ] },
    { title: "Operating system & agent", fields: [
      ["OS", [a.os_name, a.os_version].filter(Boolean).join(" ") || "not reported"],
      ["Manufacturer / model", [a.manufacturer, a.model].filter(Boolean).join(" ") || "not reported"],
      ["Agent installed", detail.details?.is_agent_installed == null ? "not reported" : detail.details.is_agent_installed ? "yes" : "no"],
      ["Agent version", a.client_version || "not reported"], ["Last seen online", formatUtc(a.last_seen_online)],
      ["Description", a.description || "not reported"],
    ] },
  ];
  const h = detail.health;
  return (
    <div className="space-y-4">
      <div className="investigation-grid">
        {groups.map((group) => <section key={group.title} className="investigation-card" aria-label={group.title}>
          <h2 className="mb-3 text-sm font-semibold text-slate-800">{group.title}</h2>
          <dl className="grid grid-cols-[9rem_minmax(0,1fr)] gap-x-3 gap-y-2 text-sm">
            {group.fields.map(([key, value]) => <div key={key} className="contents">
              <dt className="text-xs text-slate-500">{key}</dt><dd className="break-words">{value || "not reported"}</dd>
            </div>)}
          </dl>
        </section>)}
      </div>
      {h ? (
        <section aria-label="Device health" className="investigation-card text-sm">
          <h3 className="mb-1 font-semibold">Health (snapshot {formatUtc(h.snapshot_at)}, {h.thresholds.source} thresholds)</h3>
          <p className="mb-2 text-xs text-slate-500">Derived from the inventory snapshot, not live monitoring. Unknown states are not healthy or unhealthy.</p>
          <ul className="mb-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-5">
            {([
              ["Connectivity", h.connectivity, h.days_since_seen !== null ? `${h.days_since_seen} days since seen` : ""],
              ["Agent version", h.agent_version, h.thresholds.minimum_agent_version ? `minimum ${h.thresholds.minimum_agent_version}` : ""],
              ["System disk", h.disk, h.worst_disk_free_pct !== null ? `${h.worst_disk_free_pct}% free` : ""],
              ["Antivirus", h.antivirus, ""],
              ["Firewall", h.firewall, ""],
            ] as [string, string, string][]).map(([k, state, note]) => (
              <li key={k} className="rounded-md border border-slate-200 px-3 py-2">
                <span className="block text-xs text-slate-500">{k}</span>
                <span className="mt-1 flex flex-wrap items-center gap-1.5"><Badge tone={healthTone(state)}>{state.replace(/_/g, " ")}</Badge>{note ? <span className="text-xs text-slate-600">{note}</span> : null}</span>
              </li>
            ))}
          </ul>
          <dl className="grid grid-cols-[12rem_1fr] gap-y-1">
            {([
              ["CPU", [h.hardware.cpu, h.hardware.cores && `${h.hardware.cores} cores`, h.hardware.logical_processors && `${h.hardware.logical_processors} logical`].filter(Boolean).join(" · ") || "not reported"],
              ["Memory (raw, units undocumented)", h.hardware.memory_total_raw ? memoryHint(String(h.hardware.memory_total_raw)) : "not reported"],
            ] as [string, string][]).map(([k, v]) => (
              <div key={k} className="contents"><dt className="text-slate-500">{k}</dt><dd>{v}</dd></div>
            ))}
          </dl>
        </section>
      ) : null}
    </div>
  );
}

/** Health states (backend ``health.DIMENSIONS``) as a tone; unknown / not collected stay neutral, never "healthy". */
const HEALTH_GOOD = new Set(["seen_recently", "installed", "current", "ok", "enabled_up_to_date", "enabled"]);
const HEALTH_WARN = new Set(["offline", "old", "warning", "enabled_outdated", "enabled_update_unknown"]);
const HEALTH_BAD = new Set(["stale", "never_seen", "not_installed", "critical", "disabled"]);
function healthTone(state: string): Tone {
  return HEALTH_GOOD.has(state) ? "good" : HEALTH_WARN.has(state) ? "warn" : HEALTH_BAD.has(state) ? "bad" : "neutral";
}

function Network({ detail }: { detail: AssetDetail }) {
  const d = detail.details;
  if (!d) return <Notice tone="warn">Not in the current dataset.</Notice>;
  if (d.network_status === "not_collected") {
    return <Notice tone="warn">The source returned no network sections for this device (not collected, not “no network”).</Notice>;
  }
  return (
    <div className="space-y-2 text-sm">
      <p className="text-xs text-slate-500">
        Reported adapters from VSA X. Subnets are derived only from a reported IPv4 address with its reported mask.
        {d.public_ip ? ` Public IP reported: ${d.public_ip}.` : ""}
      </p>
      <AdapterList adapters={d.adapters} />
    </div>
  );
}

function tri(v: boolean | null, yes: string, no: string) {
  return v === null ? <Badge tone="neutral">not reported</Badge> : <Badge tone={v ? "good" : "warn"}>{v ? yes : no}</Badge>;
}

function HardwareSecurity({ detail }: { detail: AssetDetail }) {
  const d = detail.details;
  if (!d) return <Notice tone="warn">Not in the current dataset.</Notice>;
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <section aria-labelledby="disk-h">
        <h3 id="disk-h" className="mb-1 text-sm font-semibold">Disks</h3>
        {d.disks_status === "not_collected" ? <Notice tone="warn">Disk section not collected.</Notice> : (
          <DataTable caption="Disks" rows={d.disks} getRowId={(r) => r.name} emptyTitle="Source reported no disks."
            columns={[
              { header: "Volume", accessorKey: "name" },
              { header: "System", cell: ({ row }) => (row.original.is_system === null ? "—" : row.original.is_system ? "yes" : "no") },
              { header: "Free", cell: ({ row }) => row.original.free_percentage === null ? "not reported"
                  : <span>{Number(row.original.free_percentage)}% {Number(row.original.free_percentage) < 10 ? <Badge tone="warn">low</Badge> : null}</span> },
              { header: "Total (as reported)", cell: ({ row }) => row.original.total_value_raw || "—" },
            ]} />
        )}
        <p className="mt-1 text-[11px] text-slate-500">{d.units_note} Inventory snapshot, not live telemetry.</p>
      </section>
      <section aria-labelledby="sec-h">
        <h3 id="sec-h" className="mb-1 text-sm font-semibold">Reported security observations</h3>
        {d.security_status === "not_collected" ? <Notice tone="warn">Security section not collected.</Notice> : (
          <DataTable caption="Security observations" rows={d.security} getRowId={(r) => `${r.type}-${r.name}`} emptyTitle="Source reported no security items."
            columns={[
              { header: "Type", accessorKey: "type" },
              { header: "Name", accessorKey: "name" },
              { header: "Enabled", cell: ({ row }) => tri(row.original.enabled, "enabled", "disabled") },
              { header: "Up to date", cell: ({ row }) => tri(row.original.up_to_date, "up to date", "not up to date") },
            ]} />
        )}
        <p className="mt-1 text-[11px] text-slate-500">Observations reported by the agent; not a security assessment. “Not reported” is neither secure nor insecure.</p>
      </section>
    </div>
  );
}

function Policies({ detail }: { detail: AssetDetail }) {
  const p = detail.policies;
  if (!p) return <Notice tone="warn">No policy record for this device in the current dataset.</Notice>;
  const tone = p.patch_state === "assigned" ? "good" : p.patch_state === "explicit_none" ? "warn" : "neutral";
  return (
    <div className="space-y-3">
      <Notice tone="info">{p.note}</Notice>
      <dl className="grid max-w-3xl grid-cols-[14rem_1fr] gap-y-1 text-sm">
        <dt className="text-slate-500">Patch Management</dt>
        <dd><Badge tone={tone}>{PATCH_STATE_LABEL[p.patch_state]}</Badge>{p.patch_policy_name ? ` · ${p.patch_policy_name}` : ""}{p.patch_policy_id ? ` (ID ${p.patch_policy_id})` : ""}</dd>
        <dt className="text-slate-500">Collection</dt>
        <dd>{p.collection_status.replace(/_/g, " ")}{p.collected_at ? ` · response from ${formatUtc(p.collected_at)}` : ""}</dd>
      </dl>
      <DataTable caption="Applied policies" rows={p.applied} getRowId={(r) => `${r.type}-${r.id}`} emptyTitle="No applied policies reported."
        columns={[
          { header: "Type", accessorKey: "type" },
          { header: "Policy", cell: ({ row }) => row.original.id ? `${row.original.name} (ID ${row.original.id})` : <span>{row.original.name} <Badge tone="warn">explicit</Badge></span> },
          { header: "Profiles", cell: ({ row }) => row.original.profiles.map((x) => `${x.name} (${x.category})`).join(", ") || "—" },
        ]} />
      {p.definition ? <PolicyDefinitionView definition={p.definition} /> : null}
    </div>
  );
}

function DeviceNotifications({ detail }: { detail: AssetDetail }) {
  const n = detail.notifications;
  const cf = detail.custom_fields;
  if (!n) return <Notice tone="warn">No notification record for this device in the current dataset.</Notice>;
  return (
    <div className="space-y-3">
      <p className="text-sm">
        <Badge tone={n.status === "collected" || n.status === "carried_forward" ? "good" : n.status === "failed" ? "bad" : "neutral"}>{n.status === "carried_forward" ? "from an earlier sync" : n.status.replace(/_/g, " ")}</Badge>
        {n.collected_at ? ` · fetched ${formatUtc(n.collected_at)}` : ""}
        {n.status === "collected" || n.status === "carried_forward" ? ` · ${n.reported ?? 0} returned, ${n.dropped ?? 0} older than ${n.window_days} days not stored` : ""}
      </p>
      {n.status !== "collected" && n.status !== "carried_forward" ? <p className="text-xs text-slate-500">Not collected in this sync (outside the per-sync budget or failed). This does not mean the device has no notifications.</p> : null}
      <DataTable caption="Notifications for this device" rows={n.items} getRowId={(r) => `${r.occurred_raw}-${r.message}`} emptyTitle="No notifications in the window."
        columns={[
          { header: "When", cell: ({ row }) => row.original.occurred_at ? formatUtc(row.original.occurred_at) : (row.original.occurred_raw || "unknown") },
          { header: "Priority", accessorKey: "priority" },
          { header: "Message (redacted)", cell: ({ row }) => <span className="text-xs">{row.original.message}</span> },
        ]} />
      {cf ? (
        <section aria-label="Approved custom fields">
          <h3 className="mb-1 text-sm font-semibold">Approved custom fields</h3>
          {cf.status === "collected" || cf.status === "carried_forward" ? (
            <dl className="grid max-w-xl grid-cols-[12rem_1fr] gap-y-1 text-sm">
              {cf.items.map((i) => <div key={i.name} className="contents"><dt className="text-slate-500">{i.name}</dt><dd>{i.value || "—"}</dd></div>)}
              {cf.items.length === 0 ? <dd className="col-span-2 text-xs text-slate-500">None of the approved fields are set on this device.</dd> : null}
            </dl>
          ) : <p className="text-xs text-slate-500">Not collected ({cf.status.replace(/_/g, " ")}). Custom fields are read only for names approved on the customer page.</p>}
        </section>
      ) : null}
    </div>
  );
}

function Reconciliation({ detail }: { detail: AssetDetail }) {
  const rows = detail.reconciliation ?? [];
  return (
    <div className="space-y-2">
      <p className="text-xs text-slate-500">Onboarding checks in which this device was matched, offered as a candidate, or listed as unexpected (newest first).</p>
      <DataTable caption="Onboarding results for this device" rows={rows} getRowId={(r) => `${r.run_id}-${r.kind}-${r.row_number ?? ""}`}
        emptyTitle="This device has not appeared in any onboarding check."
        columns={[
          { header: "Check", cell: ({ row }) => <Link className="text-sky-800 hover:underline" to={`/onboarding/${row.original.run_id}`}>{formatUtc(row.original.run_created_at)} · {row.original.upload_name}</Link> },
          { header: "Role", cell: ({ row }) => row.original.kind === "unexpected" ? "unexpected in VSA" : `${row.original.role.replace(/_/g, " ")} (row ${row.original.row_number})` },
          { header: "Result", cell: ({ row }) => <span>{row.original.classification || "—"}{row.original.reviewed_classification ? ` → reviewed ${row.original.reviewed_classification}` : ""}</span> },
          { header: "Flags", cell: ({ row }) => row.original.flags.join(", ") || "—" },
        ]} />
    </div>
  );
}

function OsUpdates({ detail }: { detail: AssetDetail }) {
  const o = detail.os_updates;
  if (!o) return <Notice tone="warn">No OS update record for this device in the current dataset.</Notice>;
  const s = o.status;
  return (
    <div className="space-y-3">
      <dl className="grid max-w-3xl grid-cols-[14rem_1fr] gap-y-1 text-sm">
        <dt className="text-slate-500">Available updates section</dt>
        <dd>
          <Badge tone={statusTone[s.available_status]}>{UPDATE_STATUS_LABEL[s.available_status]}</Badge>
          {s.available_count !== null ? ` · ${s.available_count} available` : ""}
        </dd>
        <dt className="text-slate-500">Source severity counts</dt>
        <dd>{s.update_counts ? Object.entries(s.update_counts).map(([k, v]) => `${k}: ${v}`).join(" · ") : "not reported"}</dd>
        <dt className="text-slate-500">Installed updates</dt>
        <dd>
          <Badge tone={statusTone[s.installed_status]}>{UPDATE_STATUS_LABEL[s.installed_status]}</Badge>
          {s.installed_count !== null ? ` · ${s.installed_count} installed` : ""}
          {s.installed_collected_at ? ` · collected ${formatUtc(s.installed_collected_at)}` : ""}
        </dd>
      </dl>
      <p className="text-xs text-slate-500">
        The VSA X API documents no update-scan time; InstalledAt values are shown as reported (no timezone).
      </p>
      <DataTable caption="OS updates for this device" rows={o.updates} getRowId={(r) => r.id} emptyTitle="No update records."
        columns={[
          { header: "State", cell: ({ row }) => <Badge tone={row.original.state === "available" ? "warn" : "good"}>{row.original.state}</Badge> },
          { header: "KB", cell: ({ row }) => (row.original.kb_article ? `KB${row.original.kb_article}` : "—") },
          { header: "Title", accessorKey: "title" },
          { header: "Severity", accessorKey: "severity" },
          { header: "Installed at (as reported)", cell: ({ row }) => row.original.installed_at_raw || "—" },
        ]} />
    </div>
  );
}

/** PERF-01: details are fetched only when needed; this asks the next sync to fetch this device's details now. */
function RefreshDetails({ assetId }: { assetId: string }) {
  const refresh = useMutation({ mutationFn: () => api.post<{ detail: string }>(`/assets/${assetId}/refresh-details/`) });
  if (refresh.isSuccess) return <span role="status" className="text-emerald-800">Refresh requested: updates, policies, notifications and custom fields are fetched on the sync that just started.</span>;
  return <span className="ml-auto inline-flex items-center gap-2">
    {refresh.isError ? <span role="alert" className="text-red-700">{refresh.error instanceof Error ? refresh.error.message : "Could not request a refresh."}</span> : null}
    <button type="button" className="btn-secondary" disabled={refresh.isPending} onClick={() => refresh.mutate()}
            title="Details are normally fetched once a day (patches, notifications) or once a week (policies, custom fields).">
      {refresh.isPending ? "Requesting…" : "Refresh details now"}
    </button>
  </span>;
}

/** Where "Back" goes: an explicit investigation origin, the device list with its filters, or the page shown before. */
function backLink(origin: string, inventorySearch: string, came: string): { to: string; label: string } {
  if (origin) return { to: origin, label: origin.startsWith("/software") ? "Back to software" : "Back to Windows updates" };
  if (inventorySearch || !came) return { to: `/assets${inventorySearch}`, label: "Back to devices" };
  if (came === "/assets" || came.startsWith("/assets?")) return { to: came, label: "Back to devices" };
  const name = pageName(came);
  return name ? { to: came, label: `Back to ${name}` } : { to: "/assets", label: "Back to devices" };
}

export function AssetDetailPage() {
  const { assetId = "" } = useParams();
  const { filters: { tab, inventory, return_to }, update } = useUrlFilters({ tab: "summary", inventory: "", return_to: "" });
  const { select, selected } = useCustomers();
  const origin = return_to.length <= 4096 && /^\/(software|windows-updates)(\?|$)/.test(return_to) ? return_to : "";
  const inventorySearch = inventory.startsWith("?") && inventory.length <= 4096 ? inventory : "";
  // Opened from any other page (Patch errors, Changes, a dashboard...): link back to that page with its filters.
  const [came] = useState(lastPage);
  const back = backLink(origin, inventorySearch, came);
  const query = useQuery({
    queryKey: ["asset", assetId],
    queryFn: ({ signal }) => api.get<AssetDetail>(`/assets/${assetId}/`, undefined, signal),
  });
  const detailCustomerId = query.data?.customer?.id;
  useEffect(() => {
    if (detailCustomerId && detailCustomerId !== selected?.id) select(detailCustomerId);
  }, [detailCustomerId, selected?.id, select]);
  return (
    <QueryBoundary query={query}>
      {(detail) => (
        <>
          <p className="mb-2 text-xs"><Link to={back.to} className="font-medium text-sky-800 hover:underline">{back.label}</Link></p>
          <PageHeader title={detail.asset?.hostname || detail.external_id}
                      subtitle={detail.active ? "Active in current inventory" : "Inactive (absent from latest complete inventory)"} />
          {detail.asset ? <div className="mb-4 flex flex-wrap gap-x-5 gap-y-2 rounded-lg border border-slate-200 bg-white px-4 py-3 text-xs text-slate-600">
            {detail.customer ? <span><span className="text-slate-500">Customer</span> {detail.customer.code}</span> : null}
            <span><span className="text-slate-500">Site / group</span> {detail.asset.site_name || detail.asset.site_external_id || "not reported"} / {detail.asset.group_name || "not reported"}</span>
            <span><span className="text-slate-500">Source</span> {detail.asset.source} / <Badge tone="info">{detail.asset.data_basis}</Badge></span>
            <span><span className="text-slate-500">Published</span> {formatUtc(detail.asset.as_of)}</span>
            {selected && detail.customer?.id === selected.id && detail.in_current_dataset && selected.my_capabilities.includes(CAP.sync)
              ? <RefreshDetails assetId={detail.id} /> : null}
          </div> : null}
          <Tabs label="Device sections" active={tab === "os-updates" ? "patching" : tab} onChange={(value) => update({ tab: value })} tabs={[
            { id: "summary", label: "Summary", content: <Summary detail={detail} /> },
            { id: "overview", label: "Details", content: <Overview detail={detail} /> },
            { id: "patching", label: "Patching", content: <DevicePatching detail={detail} /> },
            { id: "software", label: `Installed software (${detail.software.length})`, content: (
              detail.asset?.software_status === "not_collected"
                ? <Notice tone="warn">The source did not return an InstalledSoftware section for this device. This is “not collected”, not “no software”.</Notice>
                : <><ThirdPartyPatchNotice status={detail.third_party_patch_status} /><DataTable caption="Installed software" columns={softwareColumns} rows={detail.software} getRowId={(r) => r.id}
                             emptyTitle="The source reported no installed software for this device." /></>
            ) },
            { id: "policies", label: "Policies", content: <Policies detail={detail} /> },
            { id: "network", label: "Network", content: <Network detail={detail} /> },
            { id: "operations", label: "Operations", content: selected && detail.in_current_dataset ? <ProposeGroupMove key={detail.id} customer={selected} assetId={detail.id} /> : <Notice tone="warn">Select the device's customer and a current published device before proposing a change.</Notice> },
            { id: "onboarding", label: "Onboarding", content: <Reconciliation detail={detail} /> },
            { id: "notifications", label: "Notifications", content: <DeviceNotifications detail={detail} /> },
            { id: "hardware", label: "Hardware & security", content: <HardwareSecurity detail={detail} /> },
            ...(detail.customer ? [{ id: "scripts", label: "Script data", content: <DeviceScriptData customerId={detail.customer.id} assetId={detail.id} /> }] : []),
            ...(selected && detail.customer?.id === selected.id && detail.in_current_dataset
              ? [{ id: "custom-fields", label: "Custom fields", content: <DeviceCustomFields customer={selected} assetId={detail.id} /> }] : []),
            { id: "changes", label: "Changes", content: <DeviceChanges detail={detail} /> },
            { id: "history", label: "Observation history", content: (
              <DataTable caption="Observation history" getRowId={(h) => h.generation_id} rows={detail.history} columns={[
                { header: "Dataset published", cell: ({ row }) => formatUtc(row.original.published_at) },
                { header: "Hostname", accessorKey: "hostname" },
                { header: "Last seen", cell: ({ row }) => formatUtc(row.original.last_seen_online) },
                { header: "Software items", cell: ({ row }) => row.original.software_count ?? "not collected" },
                { header: "", id: "cur", cell: ({ row }) => (row.original.current ? <Badge tone="good">current</Badge> : null) },
              ]} />
            ) },
          ]} />
        </>
      )}
    </QueryBoundary>
  );
}
