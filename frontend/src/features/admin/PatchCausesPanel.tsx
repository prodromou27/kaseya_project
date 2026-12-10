import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router";

import { useConfirm } from "../../components/ConfirmDialog";
import { QueryBoundary } from "../../components/States";
import { Field } from "../../components/ui";
import { api, describeError } from "../../lib/api";
import type { PatchErrorCause } from "../../lib/types";

type Draft = { code: string; meaning: string; likely_cause: string; fix: string; reference_url: string };
const EMPTY: Draft = { code: "", meaning: "", likely_cause: "", fix: "", reference_url: "" };
const KEY = ["patch-error-causes"];

/** The editable fields of a cause; `withCode` adds the code (new causes only - the code is the key). */
function CauseForm({ label, initial, withCode, submit, onDone }: {
  label: string; initial: Draft; withCode: boolean; submit: string; onDone?: () => void;
}) {
  const qc = useQueryClient();
  const [d, setD] = useState(initial);
  const meaningRef = useRef<HTMLInputElement>(null);
  useEffect(() => { if (!withCode) meaningRef.current?.focus(); }, [withCode]);
  const save = useMutation({
    mutationFn: () => withCode
      ? api.post<PatchErrorCause>("/patch-error-causes/", d)
      : api.patch<PatchErrorCause>(`/patch-error-causes/${initial.code}/`, { meaning: d.meaning, likely_cause: d.likely_cause, fix: d.fix, reference_url: d.reference_url }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: KEY });
      void qc.invalidateQueries({ queryKey: ["patch-error-groups"] });
      if (withCode) setD(EMPTY);
      onDone?.();
    },
  });
  const set = (k: keyof Draft) => (e: { target: { value: string } }) => { save.reset(); setD((x) => ({ ...x, [k]: e.target.value })); };
  const onSubmit = (e: FormEvent) => { e.preventDefault(); if (d.meaning.trim() && (!withCode || d.code.trim())) save.mutate(); };
  return (
    <form aria-label={label} onSubmit={onSubmit} className="space-y-2 rounded border border-slate-200 bg-white p-4">
      <h3 className="text-sm font-semibold">{label}</h3>
      {withCode ? <Field label="Error code" hint="0x8 followed by 7 hexadecimal digits, for example 0x80070643 (failure codes only).">{(id, h) => <input id={id} aria-describedby={h} className="input w-40" value={d.code} onChange={set("code")} />}</Field> : null}
      {/* Editing starts in the first editable field (the code is fixed). */}
      <Field label="Meaning" hint="The documented meaning of the code.">{(id, h) => <input id={id} aria-describedby={h} className="input w-full" maxLength={255} value={d.meaning} onChange={set("meaning")} ref={meaningRef} />}</Field>
      <Field label="Likely cause">{(id, h) => <textarea id={id} aria-describedby={h} className="input w-full" rows={2} maxLength={1000} value={d.likely_cause} onChange={set("likely_cause")} />}</Field>
      <Field label="Fix">{(id, h) => <textarea id={id} aria-describedby={h} className="input w-full" rows={2} maxLength={1000} value={d.fix} onChange={set("fix")} />}</Field>
      <Field label="Reference link" hint="Optional. A page that documents the code.">{(id, h) => <input id={id} aria-describedby={h} className="input w-full" type="url" maxLength={500} value={d.reference_url} onChange={set("reference_url")} />}</Field>
      <div className="flex items-center gap-3">
        <button type="submit" className="btn-primary" disabled={save.isPending}>{submit}</button>
        {onDone ? <button type="button" className="btn-secondary" onClick={onDone}>Cancel</button> : null}
        {save.isError ? <span role="alert" className="text-sm text-red-700">{describeError(save.error)}</span> : null}
        {save.isSuccess && withCode ? <span role="status" className="text-sm text-emerald-800">Added.</span> : null}
      </div>
    </form>
  );
}

function DeleteButton({ code }: { code: string }) {
  const confirm = useConfirm();
  const qc = useQueryClient();
  const del = useMutation({
    mutationFn: () => api.del<unknown>(`/patch-error-causes/${code}/`),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: KEY }); void qc.invalidateQueries({ queryKey: ["patch-error-groups"] }); },
  });
  return (
    <>
      <button type="button" className="text-xs font-medium text-red-700 hover:underline" aria-label={`Delete ${code}`} disabled={del.isPending}
        onClick={async () => { if (await confirm({ title: `Delete the cause for ${code}?`, message: "Patch errors with this code will show no cause until one is added again.", confirmLabel: "Delete cause", danger: true })) del.mutate(); }}>Delete</button>
      {del.isError ? <span role="alert" className="ml-2 text-xs text-red-700">Could not delete. {describeError(del.error)}</span> : null}
    </>
  );
}

/** Brings back built-in causes that were deleted; edited and added causes are kept as they are. */
function RestoreBuiltIn() {
  const qc = useQueryClient();
  const restore = useMutation({
    mutationFn: () => api.post<{ restored: number }>("/patch-error-causes/restore-built-in/"),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: KEY }); void qc.invalidateQueries({ queryKey: ["patch-error-groups"] }); },
  });
  return (
    <div className="flex flex-wrap items-center gap-3">
      <button type="button" className="btn-secondary" disabled={restore.isPending} onClick={() => restore.mutate()}>Restore deleted built-in causes</button>
      {restore.isSuccess ? (
        <span role="status" className="text-sm text-emerald-800">
          {restore.data.restored ? `${restore.data.restored} built-in ${restore.data.restored === 1 ? "cause" : "causes"} restored.` : "No built-in cause was missing."}
        </span>
      ) : null}
      {restore.isError ? <span role="alert" className="text-sm text-red-700">{describeError(restore.error)}</span> : null}
    </div>
  );
}

/** PAT-06: Settings → Catalogs → Patch error causes (super administrators). */
export function PatchCausesPanel() {
  const [params] = useSearchParams();
  const [editing, setEditing] = useState<string | null>(null);
  // After an edit closes, focus goes back to that row's Edit button.
  const [returnTo, setReturnTo] = useState<string | null>(null);
  const editButtons = useRef<Record<string, HTMLButtonElement | null>>({});
  useEffect(() => {
    if (returnTo && editing === null) { editButtons.current[returnTo]?.focus(); setReturnTo(null); }
  }, [returnTo, editing]);
  const query = useQuery({ queryKey: KEY, queryFn: ({ signal }) => api.get<PatchErrorCause[]>("/patch-error-causes/", undefined, signal) });
  const prefill = /^0x[0-9a-f]{8}$/i.test(params.get("code") ?? "") ? (params.get("code") ?? "").toLowerCase() : "";
  return (
    <div className="space-y-4">
      <p className="max-w-3xl text-sm text-slate-600">
        Patching → Errors shows the meaning, likely cause and fix of each error code from this library. It started with common Windows Update and system error codes; meanings come from Microsoft's published references, the likely cause and fix are general guidance. Every change is audited.
      </p>
      <CauseForm key={`add-${prefill}`} label="Add a cause" initial={{ ...EMPTY, code: prefill }} withCode submit="Add" />
      <RestoreBuiltIn />
      <QueryBoundary query={query}>
        {(rows) => (
          <div className="overflow-x-auto rounded border border-slate-200 bg-white">
            <table className="w-full text-sm" aria-label="Patch error causes">
              <thead className="bg-slate-50 text-left text-xs text-slate-500">
                <tr><th scope="col" className="px-3 py-2">Code</th><th scope="col" className="px-3 py-2">Meaning</th><th scope="col" className="px-3 py-2">Likely cause and fix</th><th scope="col" className="px-3 py-2">Changed</th><th scope="col" className="px-3 py-2"><span className="sr-only">Actions</span></th></tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {rows.map((c) => editing === c.code ? (
                  <tr key={c.code}><td colSpan={5} className="p-3">
                    <CauseForm label={`Edit ${c.code}`} initial={{ code: c.code, meaning: c.meaning, likely_cause: c.likely_cause, fix: c.fix, reference_url: c.reference_url }} withCode={false} submit="Save" onDone={() => { setReturnTo(c.code); setEditing(null); }} />
                  </td></tr>
                ) : (
                  <tr key={c.code}>
                    <th scope="row" className="whitespace-nowrap px-3 py-2 text-left font-mono text-xs font-medium">{c.code}</th>
                    <td className="px-3 py-2">{c.meaning}{c.reference_url ? <> <a className="text-xs text-sky-800 underline" href={c.reference_url} target="_blank" rel="noreferrer noopener">reference</a></> : null}</td>
                    <td className="px-3 py-2 text-xs text-slate-600">{c.likely_cause}{c.fix ? <span className="block text-slate-800">Fix: {c.fix}</span> : null}</td>
                    <td className="whitespace-nowrap px-3 py-2 text-xs text-slate-500">{c.seeded ? "Seeded" : `${c.updated_by || "—"}, ${c.updated_at.slice(0, 10)}`}</td>
                    <td className="whitespace-nowrap px-3 py-2 text-right">
                      <button type="button" ref={(el) => { editButtons.current[c.code] = el; }} className="mr-3 text-xs font-medium text-sky-800 hover:underline" aria-label={`Edit ${c.code}`} onClick={() => setEditing(c.code)}>Edit</button>
                      <DeleteButton code={c.code} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </QueryBoundary>
    </div>
  );
}
