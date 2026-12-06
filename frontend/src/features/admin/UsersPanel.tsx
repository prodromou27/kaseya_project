import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { useState, type FormEvent } from "react";

import { DataTable } from "../../components/DataTable";
import { QueryBoundary } from "../../components/States";
import { Badge, Notice } from "../../components/ui";
import { api, describeError } from "../../lib/api";
import { useMe } from "../../lib/auth";
import { formatUtc } from "../../lib/format";
import { FEATURES, type FeatureKey, type FeatureLevel, type Paginated, type PermissionSet, type PortalUser } from "../../lib/types";
import { levelOf, PermissionMatrix, type Levels } from "./PermissionMatrix";

export const usePermissionSets = () =>
  useQuery({ queryKey: ["permission-sets"], queryFn: ({ signal }) => api.get<PermissionSet[]>("/permission-sets/", undefined, signal) });

function Status({ active }: { active: boolean }) {
  return (
    <span className={`inline-flex items-center gap-1 text-sm ${active ? "text-emerald-800" : "text-slate-600"}`}>
      <span aria-hidden="true">{active ? "●" : "○"}</span>
      {active ? "Active" : "Disabled"}
    </span>
  );
}

/** Per-user permissions: a set plus per-feature changes; or no set (the role on each membership applies). */
function EditPermissions({ user, sets, onDone }: { user: PortalUser; sets: PermissionSet[]; onDone: () => void }) {
  const qc = useQueryClient();
  const [setId, setSetId] = useState(user.permission_set ?? "");
  const chosen = sets.find((s) => s.id === setId);
  const [levels, setLevels] = useState<Levels>(() => ({ ...(chosen?.levels ?? {}), ...user.permission_overrides }));
  const save = useMutation({
    mutationFn: () => {
      const overrides: Levels = {};
      if (chosen) {
        for (const f of FEATURES) if (levelOf(levels, f.key) !== levelOf(chosen.levels, f.key)) overrides[f.key] = levelOf(levels, f.key);
      }
      return api.patch<PortalUser>(`/users/${user.id}/`, { permission_set: chosen ? chosen.id : null, permission_overrides: overrides });
    },
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ["users"] }); void qc.invalidateQueries({ queryKey: ["permission-sets"] }); onDone(); },
  });
  const pickSet = (id: string) => {
    setSetId(id);
    setLevels({ ...(sets.find((s) => s.id === id)?.levels ?? {}) });  // a new set starts without per-user changes
  };
  const submit = (e: FormEvent) => { e.preventDefault(); save.mutate(); };
  return (
    <form aria-label={`Permissions for ${user.email}`} onSubmit={submit} className="space-y-3 rounded border border-slate-200 bg-white p-4">
      <div>
        <label htmlFor={`set-${user.id}`} className="block text-sm font-medium text-slate-800">Permission set</label>
        <select id={`set-${user.id}`} className="input mt-1 w-72" value={setId} onChange={(e) => pickSet(e.target.value)}>
          <option value="">Per-customer roles (no set)</option>
          {sets.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
        </select>
      </div>
      {chosen ? (
        <PermissionMatrix caption={`Feature levels for ${user.email}`} levels={levels} base={chosen.levels}
          onChange={(key: FeatureKey, level: FeatureLevel) => setLevels((l) => ({ ...l, [key]: level }))} />
      ) : (
        <p className="text-sm text-slate-700">Without a set, the role on each customer membership applies (set in the customer's Members tab).</p>
      )}
      <p className="text-sm text-slate-600">
        Applies to every customer the user is a member of: {user.customers.length ? user.customers.map((c) => c.code).join(", ") : "none yet"}.
      </p>
      <div className="flex items-center gap-3">
        <button type="submit" className="btn-primary" disabled={save.isPending}>Save</button>
        <button type="button" className="btn-secondary" onClick={onDone}>Cancel</button>
        {save.isError ? <span role="alert" className="text-sm text-red-700">{describeError(save.error)}</span> : null}
      </div>
    </form>
  );
}

function DeleteUser({ user, onDone }: { user: PortalUser; onDone: (mode: string) => void }) {
  const qc = useQueryClient();
  const [typed, setTyped] = useState("");
  const remove = useMutation({
    mutationFn: () => api.post<{ mode: string }>(`/users/${user.id}/delete/`, {}),
    onSuccess: (r) => { void qc.invalidateQueries({ queryKey: ["users"] }); onDone(r.mode); },
  });
  const submit = (e: FormEvent) => { e.preventDefault(); if (typed === user.email) remove.mutate(); };
  return (
    <form aria-label={`Delete ${user.email}`} onSubmit={submit} className="space-y-3 rounded border border-red-200 bg-red-50 p-4">
      <p className="text-sm text-slate-800">
        The account is removed. If the audit trail or other records refer to it, it is anonymised instead: name and email
        are replaced, sign-in and customer access are removed, and it disappears from this list. This cannot be undone.
      </p>
      <div>
        <label htmlFor={`del-${user.id}`} className="block text-sm font-medium text-slate-800">Type the email to confirm</label>
        <input id={`del-${user.id}`} className="input mt-1 w-72" value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" />
      </div>
      <div className="flex items-center gap-3">
        <button type="submit" className="btn-danger" disabled={typed !== user.email || remove.isPending}>Delete user</button>
        <button type="button" className="btn-secondary" onClick={() => onDone("")}>Cancel</button>
        {remove.isError ? <span role="alert" className="text-sm text-red-700">{describeError(remove.error)}</span> : null}
      </div>
    </form>
  );
}

/** USR-05: Settings → People & access → Users (super administrators). */
export function UsersPanel() {
  const me = useMe();
  const qc = useQueryClient();
  // Every page, so an install with more than 200 accounts still lists them all.
  const query = useQuery({
    queryKey: ["users"],
    queryFn: async ({ signal }) => {
      const all: PortalUser[] = [];
      for (let page = 1; ; page += 1) {
        const r = await api.get<Paginated<PortalUser>>("/users/", { page_size: 200, page }, signal);
        all.push(...r.results);
        if (!r.next) break;
      }
      return { count: all.length, next: null, previous: null, results: all } satisfies Paginated<PortalUser>;
    },
  });
  const sets = usePermissionSets();
  const [open, setOpen] = useState<{ id: string; kind: "edit" | "delete" } | null>(null);
  const [result, setResult] = useState("");
  const toggle = useMutation({
    mutationFn: (u: PortalUser) => api.patch<PortalUser>(`/users/${u.id}/`, { is_active: !u.is_active }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["users"] }),
  });
  const setName = (id: string | null) => (id ? sets.data?.find((s) => s.id === id)?.name ?? "Permission set" : null);
  const columns: ColumnDef<PortalUser, unknown>[] = [
    { header: "Name", cell: ({ row }) => row.original.display_name || "—" },
    { header: "Email", accessorKey: "email" },
    {
      header: "Permissions",
      cell: ({ row }) => row.original.global_role === "super_admin"
        ? <Badge tone="warn">Super administrator</Badge>
        : setName(row.original.permission_set)
          ? <span>{setName(row.original.permission_set)}{Object.keys(row.original.permission_overrides).length ? <span className="text-xs text-slate-600"> (adjusted)</span> : null}</span>
          : <span className="text-slate-700">Per-customer roles</span>,
    },
    { header: "Customers", cell: ({ row }) => row.original.customers.length ? row.original.customers.map((c) => c.code).join(", ") : <span className="text-slate-600">No customers</span> },
    { header: "Status", cell: ({ row }) => <Status active={row.original.is_active} /> },
    { header: "Sign-in", cell: ({ row }) => (row.original.auth_source === "oidc" ? "SSO" : "Local") },
    { header: "Last login", accessorKey: "last_login", cell: ({ getValue }) => formatUtc(getValue() as string | null) },
    {
      header: "Actions",
      cell: ({ row }) => {
        const u = row.original;
        if (u.id === me.id) return <span className="text-xs text-slate-500">You</span>;
        return (
          <div className="flex flex-wrap gap-2">
            {u.global_role !== "super_admin" ? (
              <button type="button" className="btn-secondary" aria-label={`Edit ${u.email}`} onClick={() => { setResult(""); setOpen({ id: u.id, kind: "edit" }); }}>Edit</button>
            ) : null}
            <button type="button" className={u.is_active ? "btn-secondary" : "btn-secondary"} aria-label={`${u.is_active ? "Disable" : "Enable"} ${u.email}`} onClick={() => toggle.mutate(u)}>
              {u.is_active ? "Disable" : "Enable"}
            </button>
            <button type="button" className="btn-danger" aria-label={`Delete ${u.email}`} onClick={() => { setResult(""); setOpen({ id: u.id, kind: "delete" }); }}>Delete</button>
          </div>
        );
      },
    },
  ];
  const selected = open ? query.data?.results.find((u) => u.id === open.id) : undefined;
  return (
    <div className="space-y-3">
      <Notice tone="info">
        Users are normally provisioned through Entra ID SSO. Customer access comes from each customer's Members tab; a
        permission set decides what a user can do on every customer they are a member of.
      </Notice>
      {toggle.isError ? <p role="alert" className="text-sm text-red-700">{describeError(toggle.error)}</p> : null}
      {result ? <p role="status" className="text-sm text-emerald-800">{result}</p> : null}
      {selected && open?.kind === "edit" && sets.data ? (
        <EditPermissions key={selected.id} user={selected} sets={sets.data} onDone={() => setOpen(null)} />
      ) : null}
      {selected && open?.kind === "delete" ? (
        <DeleteUser key={selected.id} user={selected} onDone={(mode) => {
          setOpen(null);
          if (mode) setResult(mode === "anonymised"
            ? `${selected.email} was anonymised: the audit trail refers to it, so the record is kept without personal details.`
            : `${selected.email} was removed.`);
        }} />
      ) : null}
      <QueryBoundary query={query}>
        {(data) => <DataTable caption="Portal users" columns={columns} rows={data.results} total={data.count} getRowId={(u) => u.id} />}
      </QueryBoundary>
    </div>
  );
}
