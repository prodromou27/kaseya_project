import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router";

import { DataTable } from "../../components/DataTable";
import { EmptyState, QueryBoundary } from "../../components/States";
import { Tabs, type TabDef } from "../../components/Tabs";
import { Badge, Field, Notice, PageHeader, statusTone } from "../../components/ui";
import { api, describeError } from "../../lib/api";
import { useMe } from "../../lib/auth";
import { formatUtc } from "../../lib/format";
import { PROVIDER_LABEL, type ConnectionTestResult, type Integration, type Paginated, type PortalUser, type Provider, type SourceMapping } from "../../lib/types";
import { AuditTable } from "../customers/AuditTable";
import { BrandingPanel } from "./BrandingPanel";
import { CatalogPanel } from "./CatalogPanel";
import { QuarantinePanel } from "./QuarantinePanel";
import { SyncSchedulesPanel } from "./SyncSchedulesPanel";
import { ConnectorHostsPanel } from "./ConnectorHostsPanel";
import { DataCoveragePanel } from "./DataCoveragePanel";
import { CredentialForm, credentialLabel, useProviders } from "./CredentialForm";
import { EditIntegrationForm } from "./EditIntegrationForm";
import { LifecycleCatalogPanel } from "./LifecycleCatalogPanel";
import { SystemStatusPanel } from "./SystemStatusPanel";
import { RetentionPanel } from "./RetentionPanel";
import { ScriptCollectorsPanel } from "./ScriptCollectorsPanel";
import { PatchCausesPanel } from "./PatchCausesPanel";
import { PortalSettingsPanel } from "./PortalSettingsPanel";
import { SmtpPanel } from "./SmtpPanel";
import { mappingColumns } from "../customers/MappingsPanel";

function UsersPanel() {
  const me = useMe();
  const queryClient = useQueryClient();
  const query = useQuery({ queryKey: ["users"], queryFn: ({ signal }) => api.get<Paginated<PortalUser>>("/users/", { page_size: 200 }, signal) });
  const update = useMutation({
    mutationFn: ({ id, body }: { id: string; body: Partial<PortalUser> }) => api.patch<PortalUser>(`/users/${id}/`, body),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["users"] }),
  });
  const columns: ColumnDef<PortalUser, unknown>[] = [
    { header: "Email", accessorKey: "email" },
    { header: "Name", accessorKey: "display_name", cell: ({ getValue }) => String(getValue() || "—") },
    { header: "Sign-in", cell: ({ row }) => (row.original.auth_source === "oidc" ? "SSO" : "Local") },
    { header: "Global role", accessorKey: "global_role", cell: ({ getValue }) => (getValue() ? <Badge tone="warn">{String(getValue())}</Badge> : "—") },
    { header: "Status", cell: ({ row }) => <Badge tone={row.original.is_active ? "good" : "neutral"}>{row.original.is_active ? "active" : "disabled"}</Badge> },
    { header: "Last login", accessorKey: "last_login", cell: ({ getValue }) => formatUtc(getValue() as string | null) },
    {
      header: "Actions",
      cell: ({ row }) =>
        row.original.id === me.id ? (
          <span className="text-xs text-slate-500">You</span>
        ) : (
          <button
            type="button"
            className={row.original.is_active ? "btn-danger" : "btn-secondary"}
            onClick={() => update.mutate({ id: row.original.id, body: { is_active: !row.original.is_active } })}
          >
            {row.original.is_active ? "Disable" : "Enable"}
          </button>
        ),
    },
  ];
  return (
    <div className="space-y-3">
      <Notice tone="info">
        Users are normally provisioned through Entra ID SSO with no grants; grant customer access from each customer's
        Members tab. Users are disabled, never deleted, to preserve audit history.
      </Notice>
      {update.isError ? <p role="alert" className="text-sm text-red-700">{describeError(update.error)}</p> : null}
      <QueryBoundary query={query}>
        {(data) => <DataTable caption="Portal users" columns={columns} rows={data.results} total={data.count} getRowId={(u) => u.id} />}
      </QueryBoundary>
    </div>
  );
}

function IntegrationsPanel() {
  const queryClient = useQueryClient();
  const query = useQuery({ queryKey: ["integrations"], queryFn: ({ signal }) => api.get<Paginated<Integration>>("/integrations/", undefined, signal) });
  const [name, setName] = useState("");
  const [provider, setProvider] = useState<Provider>("vsa_x");
  const [baseUrl, setBaseUrl] = useState("");
  const [isFixture, setIsFixture] = useState(false);
  const [budget, setBudget] = useState("3000");
  const [policyBudget, setPolicyBudget] = useState("3000");
  const [notifBudget, setNotifBudget] = useState("3000");
  const [cfBudget, setCfBudget] = useState("3000");
  const [discoverId, setDiscoverId] = useState<string | null>(null);
  const [testResult, setTestResult] = useState<{ name: string; result: ConnectionTestResult } | null>(null);
  const [tokenFor, setTokenFor] = useState<Integration | null>(null);
  const providers = useProviders();
  const available = (providers.data ?? []).filter((p) => p.implemented);
  const providerSpec = providers.data?.find((p) => p.key === provider);
  const [editing, setEditing] = useState<Integration | null>(null);
  const storage = useQuery({ queryKey: ["credential-storage"], queryFn: ({ signal }) => api.get<{ available: boolean }>("/integrations/credential-storage/", undefined, signal) });
  const removeToken = useMutation({
    mutationFn: (id: string) => api.del<Integration>(`/integrations/${id}/credential/`),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["integrations"] }),
  });
  const testConn = useMutation({
    mutationFn: (row: Integration) => api.post<ConnectionTestResult>(`/integrations/${row.id}/test-connection/`).then((result) => ({ name: row.name, result })),
    onSuccess: (r) => {
      setTestResult(r);
      void queryClient.invalidateQueries({ queryKey: ["integrations"] });
    },
  });
  const toggle = useMutation({
    mutationFn: ({ id, enabled }: { id: string; enabled: boolean }) => api.patch<Integration>(`/integrations/${id}/`, { enabled }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["integrations"] }),
  });
  const create = useMutation({
    mutationFn: () =>
      api.post<Integration>("/integrations/", { name, provider, base_url: baseUrl, is_fixture: isFixture, installed_updates_budget: Number(budget), applied_policies_budget: Number(policyBudget), notifications_budget: Number(notifBudget), custom_fields_budget: Number(cfBudget) }),
    onSuccess: () => {
      setName("");
      setBaseUrl("");
      void queryClient.invalidateQueries({ queryKey: ["integrations"] });
    },
  });
  const columns: ColumnDef<Integration, unknown>[] = [
    { header: "Name", cell: ({ row }) => <span>{row.original.name} {row.original.is_fixture ? <Badge tone="info">fixture</Badge> : <Badge tone="warn">live</Badge>}</span> },
    { header: "Provider", cell: ({ row }) => PROVIDER_LABEL[row.original.provider] },
    { header: "Base URL", accessorKey: "base_url", cell: ({ getValue }) => <code className="text-xs">{String(getValue())}</code> },
    { header: "Credential", cell: ({ row }) => (
        <span className="text-xs">
          {credentialLabel(row.original)}
          {row.original.credential_source === "portal" && row.original.credential_set_at
            ? <span className="block text-slate-500">{row.original.credential_set_by ?? "deleted user"}, {formatUtc(row.original.credential_set_at)}</span>
            : null}
        </span>
      ) },
    { header: "VSA X version", cell: ({ row }) => {
        const i = row.original;
        if (!i.vsa_version) return <span className="text-xs text-slate-500">not available</span>;
        const recent = i.vsa_version_changed_at && Date.now() - new Date(i.vsa_version_changed_at).getTime() < 14 * 86400000;
        return (
          <span className="text-xs">
            {i.vsa_version}{i.vsa_server_type ? ` (${i.vsa_server_type})` : ""}
            {i.vsa_version_checked_at ? <span className="block text-slate-500">checked {formatUtc(i.vsa_version_checked_at)}</span> : null}
            {recent ? <span className="block"><Badge tone="warn">updated from {i.vsa_previous_version}</Badge> re-check fields</span> : null}
          </span>
        );
      } },
    { header: "TLS verify", cell: ({ row }) => (row.original.verify_tls ? "On (enforced)" : "OFF") },
    { header: "Enabled", cell: ({ row }) => (row.original.enabled ? "Yes" : "No") },
    { header: "Status", accessorKey: "status", cell: ({ getValue }) => <Badge tone={statusTone[String(getValue())]}>{String(getValue())}</Badge> },
    { header: "Last connection test", cell: ({ row }) => row.original.last_test_at
        ? <span className="text-xs"><Badge tone={row.original.last_test_outcome === "ok" ? "good" : "bad"}>{row.original.last_test_outcome}</Badge> {formatUtc(row.original.last_test_at)}</span>
        : <span className="text-xs text-slate-500">never</span> },
    {
      header: "Actions",
      cell: ({ row }) => (
        <span className="flex gap-1">
          <button type="button" className="btn-secondary" onClick={() => toggle.mutate({ id: row.original.id, enabled: !row.original.enabled })}>
            {row.original.enabled ? "Disable" : "Enable"}
          </button>
          <button type="button" className="btn-secondary" onClick={() => setEditing(row.original)}>Edit</button>
          <button type="button" className="btn-secondary" onClick={() => setDiscoverId(row.original.id)}>Discover orgs</button>
          {row.original.provider === "vsa_x" ? (
            <button type="button" className="btn-secondary" disabled={testConn.isPending} onClick={() => testConn.mutate(row.original)}>Test connection</button>
          ) : null}
          {row.original.provider === "vsa_x" && !row.original.is_fixture ? (
            <button type="button" className="btn-secondary" disabled={storage.data?.available === false} onClick={() => setTokenFor(row.original)}>
              {row.original.credential_source === "portal" ? "Replace credentials" : "Set credentials"}
            </button>
          ) : null}
          {row.original.credential_source === "portal" ? (
            <button type="button" className="btn-secondary" disabled={removeToken.isPending}
                    onClick={() => { if (window.confirm(`Remove the credentials for ${row.original.name}? Syncs will stop until new ones are set.`)) removeToken.mutate(row.original.id); }}>
              Remove credentials
            </button>
          ) : null}
        </span>
      ),
    },
  ];
  const submit = (e: FormEvent) => {
    e.preventDefault();
    create.mutate();
  };
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-sky-200 bg-sky-50 p-4">
        <div>
          <p className="font-medium text-slate-900">Connect a VSA X server</p>
          <p className="text-sm text-slate-600">Enter the address and an API token, then pick the organisations to bring in.</p>
        </div>
        <Link to="/setup" className="btn-primary">Connect VSA</Link>
      </div>
      {toggle.isError ? <p role="alert" className="text-sm text-red-700">{describeError(toggle.error)}</p> : null}
      {testConn.isError ? <p role="alert" className="text-sm text-red-700">{describeError(testConn.error)}</p> : null}
      {removeToken.isError ? <p role="alert" className="text-sm text-red-700">{describeError(removeToken.error)}</p> : null}
      {storage.data?.available === false ? (
        <Notice tone="warn">This server has no credential encryption key, so API tokens cannot be entered here. Re-run the installer (it creates the key).</Notice>
      ) : null}
      {tokenFor ? <CredentialForm key={tokenFor.id} integration={tokenFor} onClose={() => setTokenFor(null)} /> : null}
      {editing ? <EditIntegrationForm key={editing.id} integration={editing} onClose={() => setEditing(null)} /> : null}
      {testResult ? <ConnectionTestPanel name={testResult.name} result={testResult.result} onClose={() => setTestResult(null)} /> : null}
      {discoverId ? <DiscoveryResult id={discoverId} onClose={() => setDiscoverId(null)} /> : null}
      <section aria-labelledby="integrations-h" className="space-y-2">
        <h2 id="integrations-h" className="text-sm font-semibold text-slate-900">Your integrations</h2>
        <QueryBoundary query={query}>
          {(data) => <DataTable caption="Integration instances" columns={columns} rows={data.results} total={data.count} getRowId={(i) => i.id} emptyTitle="No integrations yet. Use Connect VSA above." />}
        </QueryBoundary>
      </section>
      <details className="group rounded-xl border border-slate-200 bg-white">
        <summary className="cursor-pointer px-4 py-3 text-sm font-semibold text-slate-800 hover:text-sky-800">
          Manual setup <span className="font-normal text-slate-500">· allowed hosts, add an integration, supported providers</span>
        </summary>
        <div className="space-y-3 border-t border-slate-100 p-4">
          <Notice title="How manual setup works">
            All integrations are configured here. Connectors are read-only and TLS verification cannot be disabled.
            Credentials (API keys, tokens, secrets) are stored encrypted and never shown again. Setup: 1) allow the API
            hostname, 2) add the integration, 3) <em>Set credentials</em>, 4) <em>Test connection</em>, 5){" "}
            <em>Discover orgs</em> and map them to customers, 6) <em>Enable</em>.
          </Notice>
          <section aria-label="Available integrations" className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
            {(providers.data ?? []).map((p) => (
              <div key={p.key} className="rounded border border-slate-200 bg-white p-3 text-sm">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold">{p.label}</span>
                  <Badge tone={p.implemented ? "good" : "neutral"}>{p.implemented ? "Available" : "Planned"}</Badge>
                </div>
                <p className="mt-1 text-xs text-slate-500">{p.phase}</p>
                <p className="mt-1 text-xs text-slate-600">Needs: {["Base URL", ...p.fields.map((f) => f.label)].join(", ")}</p>
                {p.notes ? <p className="mt-1 text-xs text-slate-500">{p.notes}</p> : null}
              </div>
            ))}
          </section>
          <ConnectorHostsPanel />
          <form onSubmit={submit} aria-label="Add integration" className="space-y-3 rounded border border-slate-200 bg-white p-3">
            <h3 className="font-semibold">Add an integration</h3>
            <div className="flex flex-wrap items-end gap-3">
              <Field label="Name">{(id) => <input id={id} className="input w-48" required value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. VSA production" />}</Field>
              <Field label="Provider">
                {(id) => (
                  <select id={id} className="input" value={provider} onChange={(e) => setProvider(e.target.value as Provider)}>
                    {(available.length ? available.map((p) => p.key as Provider) : (["vsa_x"] as Provider[])).map((p) => (
                      <option key={p} value={p}>
                        {PROVIDER_LABEL[p] ?? p}
                      </option>
                    ))}
                  </select>
                )}
              </Field>
              <Field label="Base URL" hint={isFixture ? "Fixture URLs must end in .invalid" : providerSpec?.base_url_help ?? "https only, allowed host"}>
                {(id, hint) => <input id={id} aria-describedby={hint} className="input w-72" required value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} placeholder="https://" />}
              </Field>
              <label className="flex items-center gap-2 pb-1.5 text-sm">
                <input type="checkbox" checked={isFixture} onChange={(e) => setIsFixture(e.target.checked)} />
                Fixture (demo) instance
              </label>
              <button type="submit" className="btn-primary" disabled={create.isPending}>
                Add
              </button>
            </div>
            <details className="text-sm">
              <summary className="cursor-pointer text-slate-700">Advanced: per-device API calls per hour</summary>
              <p className="mt-1 text-xs text-slate-500">
                How many per-device detail calls all syncs together may make in an hour, per data type. VSA X documents a limit of
                3,600 requests per hour per endpoint, so 3,000 reads every due device of a typical estate in one sync. 0 switches that data type off.
              </p>
              <div className="mt-2 flex flex-wrap items-end gap-3">
              <Field label="Windows update details per hour" hint="Per-device InstalledUpdates calls (0 = off)">
                {(id, hint) => (
                  <input id={id} aria-describedby={hint} className="input w-24" type="number" min={0} max={3000} value={budget}
                         onChange={(e) => setBudget(e.target.value)} />
                )}
              </Field>
              <Field label="Applied policies per hour" hint="Per-device policy calls (0 = off)">
                {(id, hint) => (
                  <input id={id} aria-describedby={hint} className="input w-24" type="number" min={0} max={3000} value={policyBudget}
                         onChange={(e) => setPolicyBudget(e.target.value)} />
                )}
              </Field>
              <Field label="Notifications per hour" hint="Per-device notification calls (0 = off)">
                {(id, hint) => (
                  <input id={id} aria-describedby={hint} className="input w-24" type="number" min={0} max={3000} value={notifBudget}
                         onChange={(e) => setNotifBudget(e.target.value)} />
                )}
              </Field>
              <Field label="Custom fields per hour" hint="Only for customers with approved field names">
                {(id, hint) => (
                  <input id={id} aria-describedby={hint} className="input w-24" type="number" min={0} max={3000} value={cfBudget}
                         onChange={(e) => setCfBudget(e.target.value)} />
                )}
              </Field>
              </div>
            </details>
            {create.isError ? <p role="alert" className="w-full text-sm text-red-700">{describeError(create.error)}</p> : null}
          </form>
        </div>
      </details>
    </div>
  );
}

type Discovery = {
  data_basis: string;
  invalid_records: number;
  organizations: { external_org_id: string; name: string; type: string;
                   mapping: null | { id: string; status: string; customer: { id: string; code: string } } }[];
};

function DiscoveryResult({ id, onClose }: { id: string; onClose: () => void }) {
  const query = useQuery({ queryKey: ["discovery", id], queryFn: () => api.get<Discovery>(`/integrations/${id}/organizations/`) });
  return (
    <section aria-label="Discovered source organisations" className="rounded border border-sky-200 bg-sky-50 p-3">
      <div className="mb-2 flex justify-between">
        <h3 className="text-sm font-semibold">Source organisations (read-only discovery)</h3>
        <button type="button" className="btn-secondary" onClick={onClose}>Close</button>
      </div>
      <QueryBoundary query={query}>
        {(d) => (
          <>
            <p className="mb-2 text-xs">Data basis: {d.data_basis}{d.invalid_records ? ` · ${d.invalid_records} invalid records skipped` : ""}.
              Unmapped organisations are never collected. Propose a mapping from the customer's Source mappings tab.</p>
            <DataTable caption="Source organisations" rows={d.organizations} getRowId={(o) => o.external_org_id} columns={[
              { header: "Org ID", cell: ({ row }) => <code className="text-xs">{row.original.external_org_id}</code> },
              { header: "Name", accessorKey: "name" },
              { header: "Type", accessorKey: "type" },
              { header: "Mapping", cell: ({ row }) => row.original.mapping
                  ? <span>{row.original.mapping.customer.code} <Badge tone={statusTone[row.original.mapping.status]}>{row.original.mapping.status}</Badge></span>
                  : <Badge tone="warn">unmapped</Badge> },
            ]} />
          </>
        )}
      </QueryBoundary>
    </section>
  );
}

function MappingReviewPanel() {
  const queryClient = useQueryClient();
  const [status, setStatus] = useState("proposed");
  const query = useQuery({
    queryKey: ["mapping-review", status],
    queryFn: ({ signal }) => api.get<Paginated<SourceMapping>>("/mappings/", { status }, signal),
  });
  const act = useMutation({
    mutationFn: ({ id, action }: { id: string; action: "approve" | "reject" | "revoke" }) => api.post<SourceMapping>(`/mappings/${id}/${action}/`, {}),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["mapping-review"] }),
  });
  const columns: ColumnDef<SourceMapping, unknown>[] = [
    { header: "Customer", cell: ({ row }) => `${row.original.customer.code} — ${row.original.customer.name}` },
    ...mappingColumns,
    {
      header: "Review",
      cell: ({ row }) => {
        const m = row.original;
        if (m.mapping_status === "proposed")
          return (
            <span className="flex gap-1">
              <button type="button" className="btn-secondary" onClick={() => window.confirm(`Approve ${m.external_org_id} → ${m.customer.code}? Verify the organisation ID in the vendor console first.`) && act.mutate({ id: m.id, action: "approve" })}>
                Approve
              </button>
              <button type="button" className="btn-danger" onClick={() => act.mutate({ id: m.id, action: "reject" })}>
                Reject
              </button>
            </span>
          );
        if (m.mapping_status === "approved")
          return (
            <button type="button" className="btn-danger" onClick={() => window.confirm("Revoke this mapping? Collected data will stop routing to the customer.") && act.mutate({ id: m.id, action: "revoke" })}>
              Revoke
            </button>
          );
        return <span className="text-xs text-slate-500">—</span>;
      },
    },
  ];
  return (
    <div className="space-y-3">
      <label className="flex items-center gap-2 text-sm">
        Status
        <select className="input" value={status} onChange={(e) => setStatus(e.target.value)}>
          {["proposed", "approved", "rejected", "revoked"].map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </select>
      </label>
      {act.isError ? <p role="alert" className="text-sm text-red-700">{describeError(act.error)}</p> : null}
      <QueryBoundary query={query}>
        {(data) => <DataTable caption="Source mapping review queue" columns={columns} rows={data.results} total={data.count} getRowId={(m) => m.id} emptyTitle={`No ${status} mappings.`} />}
      </QueryBoundary>
    </div>
  );
}

export function AdminPage() {
  const me = useMe();
  // The open tab lives in the URL (?tab=integrations) so links, bookmarks and reloads land on the right section.
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") ?? "integrations";
  const setTab = (id: string) => setParams((p) => { p.set("tab", id); return p; }, { replace: true });
  if (!me.is_super_admin) {
    return (
      <>
        <PageHeader title="Settings" />
        <EmptyState title="Settings require the super administrator role." />
      </>
    );
  }
  // Grouped into a few areas so the settings are not one long row of tabs. The open panel still lives in ?tab=<id>,
  // and each panel keeps its own tab, so deep links and existing flows are unchanged.
  const groups: { id: string; label: string; hint: string; tabs: TabDef[] }[] = [
    { id: "connections", label: "Connections & sync", hint: "VSA X servers, what they may read, and how often they sync.", tabs: [
      { id: "integrations", label: "Integrations", content: <IntegrationsPanel /> },
      { id: "mappings", label: "Approvals", content: <MappingReviewPanel /> },
      { id: "sync-schedules", label: "Sync schedules", content: <SyncSchedulesPanel /> },
      { id: "data-coverage", label: "Data coverage", content: <DataCoveragePanel /> },
      { id: "quarantine", label: "Sync quarantine", content: <QuarantinePanel /> },
      { id: "scripts", label: "Script collectors", content: <ScriptCollectorsPanel /> },
    ] },
    { id: "catalogs", label: "Catalogs", hint: "Reference data for software versions, hardware lifecycle and patch error causes.", tabs: [
      { id: "catalog", label: "Software catalog", content: <CatalogPanel /> },
      { id: "lifecycle", label: "Lifecycle catalog", content: <LifecycleCatalogPanel /> },
      { id: "patch-causes", label: "Patch error causes", content: <PatchCausesPanel /> },
    ] },
    { id: "people", label: "People & access", hint: "Portal users and their roles.", tabs: [
      { id: "users", label: "Users", content: <UsersPanel /> },
    ] },
    { id: "monitoring", label: "Monitoring & data", hint: "System health, data retention and the audit trail.", tabs: [
      { id: "status", label: "System status", content: <SystemStatusPanel /> },
      { id: "retention", label: "Data retention", content: <RetentionPanel /> },
      { id: "audit", label: "Audit log", content: <AuditTable path="/audit-events/" caption="System audit events" /> },
    ] },
    { id: "portal", label: "Portal", hint: "Portal-wide settings such as outgoing email and dashboard targets.", tabs: [
      { id: "email", label: "Email (SMTP)", content: <SmtpPanel /> },
      { id: "dashboard-settings", label: "Dashboard & alerts", content: <PortalSettingsPanel /> },
    ] },
    { id: "reports", label: "Reports", hint: "How PDF and Word reports look.", tabs: [
      { id: "branding", label: "Report branding", content: <BrandingPanel /> },
    ] },
  ];
  const activeGroup = groups.find((g) => g.tabs.some((t) => t.id === tab)) ?? groups[0];
  if (!activeGroup) return null;
  return (
    <>
      <PageHeader title="Settings" subtitle="All changes are audited." />
      <div role="group" aria-label="Settings area" className="mb-3 flex flex-wrap gap-2">
        {groups.map((g) => (
          <button key={g.id} type="button" className="list-preset" aria-pressed={g.id === activeGroup.id}
            onClick={() => { const first = g.tabs[0]; if (first) setTab(first.id); }}>{g.label}</button>
        ))}
      </div>
      <p className="mb-3 text-xs text-slate-500">{activeGroup.hint}</p>
      <Tabs key={activeGroup.id} label={`${activeGroup.label} settings`} active={tab} onChange={setTab} tabs={activeGroup.tabs} />
    </>
  );
}

function ConnectionTestPanel({ name, result, onClose }: { name: string; result: ConnectionTestResult; onClose: () => void }) {
  const rules = (result.endpoint_limits ?? []).flatMap((e) => e.rules.map((r, i) => ({ id: `${e.endpoint}-${i}`, endpoint: e.endpoint, ...r })));
  return (
    <section aria-label={`Connection test: ${name}`} className="space-y-2 rounded border border-slate-200 bg-white p-3">
      <div className="flex items-center justify-between">
        <h3 className="font-semibold">Connection test: {name}</h3>
        <button type="button" className="btn-secondary py-0.5 text-xs" onClick={onClose}>Close</button>
      </div>
      <Notice tone={result.outcome === "ok" ? "good" : "bad"}>
        {result.message} ({result.outcome}{result.http_status ? `, HTTP ${result.http_status}` : ""}, {result.latency_ms} ms, {result.data_basis})
      </Notice>
      {result.data_basis === "fixture" ? <p className="text-xs text-slate-500">Fixture instance: these limits are the documented example, not a live server.</p> : null}
      {result.failed_request_limits?.length ? (
        <p className="text-xs">Failed-request limits per IP: {result.failed_request_limits.map((r) => `${r.remaining ?? "?"}/${r.limit} per ${r.period_seconds}s`).join(" · ")}</p>
      ) : null}
      {rules.length ? (
        <DataTable caption="Endpoint rate limits" rows={rules} getRowId={(r) => r.id}
          columns={[
            { header: "Endpoint", accessorKey: "endpoint" },
            { header: "Remaining / limit", cell: ({ row }) => `${row.original.remaining ?? "?"} / ${row.original.limit}` },
            { header: "Window", cell: ({ row }) => `${row.original.period_seconds}s` },
            { header: "Reset in", cell: ({ row }) => (row.original.reset_seconds === null ? "—" : `${row.original.reset_seconds}s`) },
            { header: "Retry in", cell: ({ row }) => (row.original.retry_seconds === null ? "—" : <Badge tone="warn">{row.original.retry_seconds}s</Badge>) },
          ]} />
      ) : null}
    </section>
  );
}
