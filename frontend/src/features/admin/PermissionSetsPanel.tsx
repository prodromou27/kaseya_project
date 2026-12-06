import { useMutation, useQueryClient } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { useState, type FormEvent } from "react";

import { DataTable } from "../../components/DataTable";
import { QueryBoundary } from "../../components/States";
import { Badge, Notice } from "../../components/ui";
import { api, describeError } from "../../lib/api";
import type { FeatureKey, FeatureLevel, PermissionSet } from "../../lib/types";
import { PermissionMatrix, type Levels } from "./PermissionMatrix";
import { usePermissionSets } from "./UsersPanel";

/** Only non-View levels are sent; View is the floor. */
const compact = (levels: Levels): Levels => Object.fromEntries(Object.entries(levels).filter(([, v]) => v && v !== "view"));

function SetForm({ initial, onDone }: { initial?: PermissionSet; onDone: () => void }) {
  const qc = useQueryClient();
  const [name, setName] = useState(initial?.name ?? "");
  const [description, setDescription] = useState(initial?.description ?? "");
  const [levels, setLevels] = useState<Levels>({ ...(initial?.levels ?? {}) });
  const save = useMutation({
    mutationFn: () => {
      const body = { name: name.trim(), description: description.trim(), levels: compact(levels) };
      return initial ? api.patch<PermissionSet>(`/permission-sets/${initial.id}/`, body) : api.post<PermissionSet>("/permission-sets/", body);
    },
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ["permission-sets"] }); void qc.invalidateQueries({ queryKey: ["users"] }); onDone(); },
  });
  const label = initial ? `Edit ${initial.name}` : "New permission set";
  const submit = (e: FormEvent) => { e.preventDefault(); if (name.trim()) save.mutate(); };
  return (
    <form aria-label={label} onSubmit={submit} className="space-y-3 rounded border border-slate-200 bg-white p-4">
      <div className="flex flex-wrap gap-4">
        <div>
          <label htmlFor="set-name" className="block text-sm font-medium text-slate-800">Name</label>
          <input id="set-name" className="input mt-1 w-64" maxLength={80} value={name} onChange={(e) => setName(e.target.value)} required />
        </div>
        <div className="grow">
          <label htmlFor="set-desc" className="block text-sm font-medium text-slate-800">Description</label>
          <input id="set-desc" className="input mt-1 w-full" maxLength={300} value={description} onChange={(e) => setDescription(e.target.value)} />
        </div>
      </div>
      <PermissionMatrix caption={`Feature levels: ${initial?.name ?? "new set"}`} levels={levels}
        onChange={(key: FeatureKey, level: FeatureLevel) => setLevels((l) => ({ ...l, [key]: level }))} />
      {initial && initial.users > 0 ? <p className="text-sm text-amber-800">Changes apply at once to the {initial.users} user{initial.users === 1 ? "" : "s"} with this set.</p> : null}
      <div className="flex items-center gap-3">
        <button type="submit" className="btn-primary" disabled={save.isPending || !name.trim()}>{initial ? "Save" : "Create"}</button>
        <button type="button" className="btn-secondary" onClick={onDone}>Cancel</button>
        {save.isError ? <span role="alert" className="text-sm text-red-700">{describeError(save.error)}</span> : null}
      </div>
    </form>
  );
}

/** USR-05: Settings → People & access → Permission sets (super administrators). */
export function PermissionSetsPanel() {
  const qc = useQueryClient();
  const query = usePermissionSets();
  const [editing, setEditing] = useState<string | "new" | null>(null);
  const remove = useMutation({
    mutationFn: (s: PermissionSet) => api.del<unknown>(`/permission-sets/${s.id}/`),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["permission-sets"] }),
  });
  const columns: ColumnDef<PermissionSet, unknown>[] = [
    { header: "Name", accessorKey: "name" },
    { header: "Description", cell: ({ row }) => row.original.description || "—" },
    { header: "Users", cell: ({ row }) => (row.original.inactive_users ? `${row.original.users} (+${row.original.inactive_users} inactive)` : row.original.users) },
    { header: "Type", cell: ({ row }) => (row.original.builtin ? <Badge tone="info">Built-in</Badge> : "Custom") },
    {
      header: "Actions",
      cell: ({ row }) => (
        <div className="flex gap-2">
          <button type="button" className="btn-secondary" aria-label={`Edit ${row.original.name}`} onClick={() => { remove.reset(); setEditing(row.original.id); }}>Edit</button>
          {!row.original.builtin ? (
            <button type="button" className="btn-danger" aria-label={`Delete ${row.original.name}`} disabled={remove.isPending} onClick={() => remove.mutate(row.original)}>Delete</button>
          ) : null}
        </div>
      ),
    },
  ];
  return (
    <div className="space-y-3">
      <Notice tone="info">
        A set gives View, Act or Approve per feature. Everyone can view every area of the customers they are a member
        of; Act and Approve add the changes listed in each row. Built-in sets can be edited but not deleted.
      </Notice>
      <button type="button" className="btn-primary" onClick={() => { remove.reset(); setEditing("new"); }}>New permission set</button>
      {remove.isError ? <p role="alert" className="text-sm text-red-700">{describeError(remove.error)}</p> : null}
      {editing === "new" ? <SetForm key="new" onDone={() => setEditing(null)} /> : null}
      <QueryBoundary query={query}>
        {(data) => (
          <>
            {editing && editing !== "new" && data.find((s) => s.id === editing) ? (
              <SetForm key={editing} initial={data.find((s) => s.id === editing)} onDone={() => setEditing(null)} />
            ) : null}
            <DataTable caption="Permission sets" columns={columns} rows={data} total={data.length} getRowId={(s) => s.id} />
          </>
        )}
      </QueryBoundary>
    </div>
  );
}
