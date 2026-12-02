import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";

import { QueryBoundary } from "../../components/States";
import { Badge, Notice } from "../../components/ui";
import { api, apiUpload, describeError } from "../../lib/api";
import type { CfJob, Customer } from "../../lib/types";
import { useEditableFields } from "./CustomFieldsPage";

/**
 * NPS-01 "Rings by name": paste device names, the portal lists every workstation whose name starts with the same first
 * characters (13 by default); the ticked devices become a normal custom field job (preview, apply, read back).
 */
type Row = {
  line: number; input: string; key: string; status: string; note: string; asset_id: string | null;
  hostname: string; site: string; group: string; many: boolean;
};
type Check = { prefix_length: number; rows: Row[] };

const STATUS: Record<string, [string, "good" | "warn" | "neutral"]> = {
  matched: ["matched", "good"], excluded: ["excluded", "neutral"], not_found: ["not in VSA X", "warn"],
  too_short: ["shorter than 5 characters", "neutral"], invalid: ["not a device name", "neutral"], duplicate: ["same start as a line above", "neutral"],
};

export function RingsByName({ customer, onJob }: { customer: Customer; onJob: (id: string) => void }) {
  const fields = useEditableFields(customer);
  const [chosenField, setChosenField] = useState<string | null>(null);
  const [value, setValue] = useState("");
  const [text, setText] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [length, setLength] = useState("13");
  const [picked, setPicked] = useState<Record<string, boolean>>({});
  const ringFields = (fields.data ?? []).filter((f) => f.editable && f.type === "Text" && f.allowed_values.length > 0);
  const named = ringFields.filter((f) => /ring/i.test(f.name));
  const fieldId = chosenField ?? (named.length === 1 ? (named[0]?.id ?? "") : "");
  const allowed = ringFields.find((f) => f.id === fieldId)?.allowed_values ?? [];
  const lengthOk = /^\d+$/.test(length) && Number(length) >= 5 && Number(length) <= 63;
  const base = `/customers/${customer.id}/custom-field-jobs`;
  const check = useMutation({
    mutationFn: () => file
      ? apiUpload<Check>(`${base}/check-prefix/`, file, "file", { field: fieldId, prefix_length: length })
      : api.post<Check>(`${base}/check-prefix/`, { field: fieldId, text, prefix_length: Number(length) }),
    onSuccess: () => setPicked({}),
  });
  const rows = check.data?.rows ?? [];
  const ticked = (r: Row) => r.status === "matched" && Boolean(r.asset_id) && (picked[r.asset_id ?? ""] ?? !r.many);
  const chosen = rows.filter(ticked).map((r) => r.asset_id as string);
  const matched = rows.filter((r) => r.status === "matched").length;
  const create = useMutation({
    mutationFn: () => api.post<CfJob>(`${base}/`, { field: fieldId, value, source: "selection", assets: chosen, origin: "name_prefix" }),
    onSuccess: (job) => onJob(job.id),
  });
  const reset = () => { check.reset(); create.reset(); };
  return (
    <div className="space-y-3">
      <Notice tone="info" title="How rings by name work">
        Paste device names (one per line) or upload a file. For each line the portal lists every workstation whose name starts with the same first
        characters (13 unless you change it), so names that differ at the end still match. Tick the devices, then prepare the ring change: the next
        step shows each device&apos;s current ring (Assign / Update / Already correct) before anything is changed. Servers are never changed.
      </Notice>
      <QueryBoundary query={fields}>
        {() => ringFields.length ? (
          <section aria-label="Device list" className="list-workspace space-y-3">
            <div className="grid gap-3 lg:grid-cols-2">
              <label className="list-label">Devices
                <textarea className="input min-h-36 font-mono text-xs" value={text} disabled={Boolean(file)} maxLength={1_000_000}
                  placeholder={"MCWDCAL2CKALAPODAS\nMCWDFIN01ABCDEF"} onChange={(e) => { setText(e.target.value); reset(); }} />
              </label>
              <div className="space-y-3">
                <label className="list-label">Or upload a file (TXT, CSV, XLSX)
                  <input type="file" className="text-sm" accept=".txt,.csv,.xlsx" onChange={(e) => { setFile(e.target.files?.[0] ?? null); reset(); }} />
                </label>
                <div className="flex flex-wrap items-end gap-3">
                  <label className="list-label">Ring field
                    <select className="input w-56" value={fieldId} onChange={(e) => { setChosenField(e.target.value); setValue(""); reset(); }}>
                      <option value="">Choose a field…</option>
                      {ringFields.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
                    </select>
                  </label>
                  <label className="list-label">Ring
                    <select className="input w-40" value={value} disabled={!fieldId} onChange={(e) => setValue(e.target.value)}>
                      <option value="">Choose a ring…</option>
                      {allowed.map((v) => <option key={v} value={v}>{v}</option>)}
                    </select>
                  </label>
                  <label className="list-label">Characters to compare
                    <input className="input w-24" type="number" min={5} max={63} value={length} aria-invalid={!lengthOk}
                      onChange={(e) => { setLength(e.target.value); reset(); }} />
                  </label>
                </div>
                <button type="button" className="btn-primary" disabled={!fieldId || !lengthOk || (!file && !text.trim()) || check.isPending} onClick={() => check.mutate()}>
                  {check.isPending ? "Checking…" : "Check list"}
                </button>
                {check.isError ? <p role="alert" className="text-sm text-red-700">{describeError(check.error)}</p> : null}
              </div>
            </div>
          </section>
        ) : (
          <p className="text-sm text-slate-600">
            No editable text field has a value list yet. A super administrator adds one under <strong>Field overview</strong> (for example PatchRing with
            Ring 0, Ring 1, Ring 2).
          </p>
        )}
      </QueryBoundary>

      {check.data ? (
        <section aria-label="Matched devices" className="list-workspace space-y-3">
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <Badge tone={chosen.length ? "good" : "neutral"}>{chosen.length} of {matched} ticked</Badge>
            {Object.entries(STATUS).filter(([k]) => k !== "matched").map(([k, [label, tone]]) => {
              const n = rows.filter((r) => r.status === k).length;
              return n ? <Badge key={k} tone={tone}>{n} {label}</Badge> : null;
            })}
          </div>
          <div className="max-h-96 overflow-auto rounded border border-slate-200">
            <table className="data-table w-full text-sm" aria-label="Devices in the list">
              <thead className="sticky top-0 bg-slate-50 text-left text-xs text-slate-600">
                <tr>
                  <th className="px-2 py-1.5"><span className="sr-only">Include</span></th><th className="px-2 py-1.5">Line</th>
                  <th className="px-2 py-1.5">In the list</th><th className="px-2 py-1.5">Compared</th><th className="px-2 py-1.5">Device in VSA X</th>
                  <th className="px-2 py-1.5">Site · group</th><th className="px-2 py-1.5">Result</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => {
                  const [label, tone] = STATUS[r.status] ?? [r.status, "neutral"];
                  return (
                    <tr key={`${r.line}-${r.input}-${r.asset_id ?? ""}`} className="border-t border-slate-100">
                      <td className="px-2 py-1">
                        {r.status === "matched" && r.asset_id ? (
                          <input type="checkbox" aria-label={`Include ${r.hostname}`} checked={ticked(r)}
                            onChange={(e) => setPicked({ ...picked, [r.asset_id ?? ""]: e.target.checked })} />
                        ) : null}
                      </td>
                      <td className="px-2 py-1 text-xs text-slate-500">{r.line}</td>
                      <td className="px-2 py-1 font-mono text-xs">{r.input}</td>
                      <td className="px-2 py-1 font-mono text-xs text-slate-500">{r.key || "—"}</td>
                      <td className="px-2 py-1">{r.asset_id ? <Link className="text-sky-800 underline" to={`/assets/${r.asset_id}`}>{r.hostname}</Link> : <span className="text-slate-400">—</span>}</td>
                      <td className="px-2 py-1 text-xs">{[r.site, r.group].filter(Boolean).join(" · ") || "—"}</td>
                      <td className="px-2 py-1 text-xs">
                        <Badge tone={tone}>{label}</Badge> {r.note}{r.many ? " - more than 10 devices match this line: tick the ones to include" : ""}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button type="button" className="btn-primary" disabled={!chosen.length || !value || create.isPending} onClick={() => create.mutate()}>
              {create.isPending ? "Preparing…" : `Prepare ring change for ${chosen.length} device${chosen.length === 1 ? "" : "s"}`}
            </button>
            {!value ? <span className="text-xs text-slate-500">Choose the ring first.</span> : null}
            {create.isError ? <p role="alert" className="text-sm text-red-700">{describeError(create.error)}</p> : null}
          </div>
        </section>
      ) : null}
    </div>
  );
}
