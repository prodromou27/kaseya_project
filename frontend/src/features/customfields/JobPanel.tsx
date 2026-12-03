import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";

import { ApproveChoices } from "../../components/ApproveChoices";
import { QueryBoundary } from "../../components/States";
import { Badge, Notice, type Tone } from "../../components/ui";
import { api, describeError } from "../../lib/api";
import { useMe } from "../../lib/auth";
import { formatUtc } from "../../lib/format";
import { CAP, type CfItem, type CfJob, type Customer, type Paginated } from "../../lib/types";

const BUSY = new Set(["previewing", "queued", "running"]);
const DONE = new Set(["completed", "cancelled", "failed", "rejected"]);
const RETRYABLE = new Set(["failed", "unknown", "verification_failed", "verification_pending", "skipped", "cancelled"]);

export const ACTION_TONE: Record<string, Tone> = { assign: "info", update: "warn", skip: "good", blocked: "bad", review: "warn" };
export const RESULT_TONE: Record<string, Tone> = {
  verified: "good", already_correct: "good", failed: "bad", unknown: "bad", verification_failed: "bad",
  verification_pending: "warn", skipped: "neutral", cancelled: "neutral", not_run: "neutral", pending: "neutral", sending: "info",
};
/** Plain-language result codes (backend ``jobs._execute_item`` / ``_verify``); unknown codes are shown as they are. */
const RESULT_REASON: Record<string, string> = {
  updates_blocked: "Not sent: the updates before it were answered OK but not applied (often a firewall in front of VSA X). Use Retry failed once the firewall allows the update calls.",
  update_not_applied: "VSA X answered OK but the device still has its previous value, so the change was not applied. Check the value in VSA X; use Retry failed once the cause is fixed (the device is read first, nothing is sent twice if it already has the value).",
  value_not_confirmed: "VSA X answered OK but reading the device back shows a different value.",
  read_back_failed: "Sent, but the value could not be read back yet; Retry failed reads it again first.",
  changed_since_preview: "The value changed in VSA X after the preview; nothing was sent.",
  has_value_now: "The device got a value after the preview; left unchanged.",
  device_no_longer_eligible: "No longer a workstation in the current inventory; nothing was sent.",
  field_not_editable: "The field can no longer be edited from the portal; nothing was sent.",
  read_failed_before_write: "The current value could not be read just before sending; nothing was sent.",
  timeout_or_connection: "VSA X did not answer in time and reading back did not show the new value.",
};
export function resultReason(code: string): string {
  if (!code) return "";
  if (RESULT_REASON[code]) return RESULT_REASON[code];
  if (code.startsWith("confirmed_after_")) return "VSA X's answer was lost, but reading back confirmed the new value.";
  const rejected = /^vsa_rejected_(\d+)$/.exec(code);
  return rejected ? `VSA X refused the change (HTTP ${rejected[1]}).` : code.replace(/_/g, " ");
}

const MATCH_TONE: Record<string, Tone> = { matched: "good", multiple: "warn", not_found: "bad", invalid: "bad", duplicate: "neutral", other_customer: "bad", unsupported: "neutral" };

function base(customer: Customer, jobId: string) {
  return `/customers/${customer.id}/custom-field-jobs/${jobId}`;
}

export function useJob(customer: Customer, jobId: string) {
  return useQuery({
    queryKey: ["cf-job", customer.id, jobId],
    queryFn: ({ signal }) => api.get<CfJob>(`${base(customer, jobId)}/`, undefined, signal),
    refetchInterval: (q) => (q.state.data && BUSY.has(q.state.data.state) ? 2000 : false),
  });
}

function Count({ label, value, tone = "neutral" }: { label: string; value: number | undefined; tone?: Tone }) {
  return (
    <div className="rounded border border-slate-200 bg-white px-3 py-2">
      <div className="text-xs text-slate-500">{label}</div>
      <div className="text-lg font-semibold tabular-nums"><Badge tone={value ? tone : "neutral"}>{value ?? 0}</Badge></div>
    </div>
  );
}

function current(i: CfItem) {
  if (i.current_source === "unknown") return <span className="text-amber-900">Unknown</span>;
  if (i.current_source === "none") return <span className="text-slate-500">Unassigned</span>;
  if (i.current_value === null) return <span className="text-slate-400">—</span>;
  return <span>{i.current_value || <em className="text-slate-500">(empty)</em>}{i.current_source === "inherited" ? <span className="block text-xs text-slate-500">inherited</span> : null}</span>;
}

function Items({ customer, job, phase }: { customer: Customer; job: CfJob; phase: "match" | "preview" | "result" }) {
  const qc = useQueryClient();
  const [page, setPage] = useState(1);
  const [filter, setFilter] = useState("");
  const key = phase === "match" ? "match" : phase === "preview" ? "action" : "result";
  const items = useQuery({
    queryKey: ["cf-items", job.id, phase, filter, page, job.state],
    queryFn: ({ signal }) => api.get<Paginated<CfItem>>(`${base(customer, job.id)}/items/`, { page, ...(filter ? { [key]: filter } : {}) }, signal),
    refetchInterval: BUSY.has(job.state) ? 2000 : false,
  });
  const resolve = useMutation({
    mutationFn: (v: { item: string; asset: string | null }) => api.post<CfItem>(`${base(customer, job.id)}/resolve/`, v),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ["cf-items", job.id] }); void qc.invalidateQueries({ queryKey: ["cf-job", customer.id, job.id] }); },
  });
  const options = phase === "match"
    ? [["matched", "Matched"], ["multiple", "Multiple matches"], ["not_found", "Not found"], ["duplicate", "Duplicate"], ["invalid", "Invalid"], ["other_customer", "Other customer"], ["unsupported", "Unsupported"]]
    : phase === "preview"
      ? [["assign", "Assign"], ["update", "Update"], ["skip", "Already correct"], ["review", "Requires review"], ["blocked", "Blocked"]]
      : [["verified", "Verified"], ["already_correct", "Already correct"], ["failed", "Failed"], ["unknown", "Unknown outcome"], ["verification_failed", "Verification failed"], ["verification_pending", "Verification pending"], ["skipped", "Skipped"], ["cancelled", "Cancelled"], ["not_run", "Not run"]];
  return (
    <div className="space-y-2">
      <label className="list-label">Show
        <select className="input w-56" value={filter} onChange={(e) => { setFilter(e.target.value); setPage(1); }}>
          <option value="">All lines</option>
          {options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        </select>
      </label>
      <QueryBoundary query={items}>
        {(data) => (
          <div className="overflow-x-auto">
            <table className="min-w-full text-sm" aria-label={phase === "match" ? "Matched devices" : phase === "preview" ? "Preview of changes" : "Results"}>
              <thead><tr className="text-left text-xs text-slate-500">
                <th className="py-1 pr-3">Input</th><th className="pr-3">Device</th><th className="pr-3">Site / group</th>
                {phase === "match" ? <th className="pr-3">Match</th> : <><th className="pr-3">Current value</th><th className="pr-3">New value</th><th className="pr-3">Action</th></>}
                {phase === "result" ? <><th className="pr-3">Result</th><th className="pr-3">VSA value now</th></> : null}
                <th>Details</th>
              </tr></thead>
              <tbody>
                {data.results.map((i) => (
                  <tr key={i.id} className="border-t border-slate-100 align-top">
                    <td className="py-1 pr-3">{i.input_identifier}{i.input_row ? <span className="block text-xs text-slate-500">row {i.input_row}</span> : null}</td>
                    <td className="pr-3">{i.hostname || "—"}</td>
                    <td className="pr-3 text-xs">{i.site}{i.group ? ` · ${i.group}` : ""}</td>
                    {phase === "match" ? (
                      <td className="pr-3"><Badge tone={MATCH_TONE[i.match_status] ?? "neutral"}>{i.match_label}</Badge>
                        {i.match_status === "multiple" && job.state === "draft" ? (
                          <fieldset className="mt-1 space-y-0.5 text-xs">
                            <legend className="sr-only">Choose the device for {i.input_identifier}</legend>
                            {i.candidates.map((c) => (
                              <label key={c.asset_id} className="flex items-center gap-1">
                                <input type="radio" name={`pick-${i.id}`} onChange={() => resolve.mutate({ item: i.id, asset: c.asset_id })} />
                                {c.hostname} · {c.site} · {c.group}
                              </label>
                            ))}
                          </fieldset>
                        ) : null}
                      </td>
                    ) : (
                      <>
                        <td className="pr-3">{i.match_status === "matched" ? current(i) : "—"}</td>
                        <td className="pr-3">{i.requested_value || job.value}</td>
                        <td className="pr-3">{i.action ? <Badge tone={ACTION_TONE[i.action] ?? "neutral"}>{i.action_label}</Badge> : <span className="text-xs text-slate-500">{i.match_label}</span>}</td>
                      </>
                    )}
                    {phase === "result" ? (
                      <><td className="pr-3"><Badge tone={RESULT_TONE[i.result] ?? "neutral"}>{i.result_label}</Badge></td>
                        <td className="pr-3">{i.final_value ?? "—"}</td></>
                    ) : null}
                    <td className="text-xs text-slate-600">{[i.match_note, i.action_note, resultReason(i.error_code)].filter(Boolean).join("; ")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {data.count > 100 ? (
              <div className="mt-2 flex items-center gap-2 text-sm">
                <button type="button" className="btn-secondary" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>Previous</button>
                <span>Page {page} of {Math.ceil(data.count / 100)}</span>
                <button type="button" className="btn-secondary" disabled={!data.next} onClick={() => setPage((p) => p + 1)}>Next</button>
              </div>
            ) : null}
          </div>
        )}
      </QueryBoundary>
      {resolve.isError ? <p role="alert" className="text-sm text-red-700">{describeError(resolve.error)}</p> : null}
    </div>
  );
}

/** One job, from match review to verified results. Used by every entry point (selection, list, import, device page). */
export function JobPanel({ customer, jobId, onClose, onRetry }: { customer: Customer; jobId: string; onClose?: () => void; onRetry?: (id: string) => void }) {
  const qc = useQueryClient();
  const me = useMe();
  const job = useJob(customer, jobId);
  const caps = customer.my_capabilities;
  // Engineers prepare and preview; only administrators (customer.custom_field.approve) apply or retry.
  const canApply = caps.includes(CAP.cfApprove);
  const canPrepare = caps.includes(CAP.cfAssign);
  const act = useMutation({
    mutationFn: ({ path, body }: { path: string; body?: unknown }) => api.post<CfJob>(`${base(customer, jobId)}/${path}/`, body),
    onSuccess: (data, v) => {
      if (v.path === "retry" && onRetry) { onRetry(data.id); return; }
      void qc.invalidateQueries({ queryKey: ["cf-job", customer.id, jobId] });
      void qc.invalidateQueries({ queryKey: ["cf-items", jobId] });
      void qc.invalidateQueries({ queryKey: ["cf-jobs", customer.id] });
    },
  });
  // Fewer clicks: preview starts by itself when no line needs a choice, and an out-of-date preview is refreshed
  // when someone who can act on it opens the job. Each happens at most once per job state.
  const auto = useRef("");
  const data = job.data;
  useEffect(() => {
    if (!data || act.isPending) return;
    const c = data.counts;
    const expired = data.state === "previewed" && data.preview_expires_at && new Date(data.preview_expires_at).getTime() < Date.now();
    const draftReady = data.state === "draft" && canPrepare && !c.match?.multiple && (c.match?.matched ?? 0) > 0;
    const key = `${data.id}:${data.state}:${data.previewed_at ?? ""}`;
    if ((draftReady || (expired && (canApply || canPrepare))) && auto.current !== key) {
      auto.current = key;
      act.mutate({ path: "preview" });
    }
  }, [data, act, canApply, canPrepare]);
  return (
    <QueryBoundary query={job}>
      {(j) => {
        const c = j.counts;
        const done = DONE.has(j.state);
        const retryable = Object.entries(c.result ?? {}).some(([k, n]) => RETRYABLE.has(k) && n > 0);
        // Devices VSA X did not apply (often a proxy/WAF answering OK): offer the stand-alone apply script.
        const notApplied = (["failed", "verification_failed", "verification_pending", "unknown"] as const).some((k) => (c.result?.[k] ?? 0) > 0);
        const ownJob = me.email === j.created_by || me.email === j.confirmed_by;
        return (
          <section aria-label="Custom field job" className="space-y-3 rounded border border-slate-200 bg-white p-3">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h3 className="font-semibold">
                Set <span className="font-mono">{j.field_name}</span> = <span className="font-mono">{j.per_device_values ? "(per device)" : j.value}</span>{j.only_if_empty ? <> <Badge tone="info">only devices without a value</Badge></> : null}
                <span className="ml-2"><Badge tone={j.state === "completed" ? "good" : j.state === "failed" || j.state === "rejected" ? "bad" : "info"}>{j.state_label}</Badge></span>
              </h3>
              <span className="text-xs text-slate-500">{j.source_label}{j.source_filename ? ` (${j.source_filename})` : ""} · {j.created_by} · {formatUtc(j.created_at)}{onClose ? <> · <button type="button" className="text-sky-800 underline" onClick={onClose}>Close</button></> : null}</span>
            </div>

            {j.state === "draft" ? (
              <>
                <div className="grid grid-cols-2 gap-2 md:grid-cols-6">
                  <Count label="Matched" value={c.match?.matched} tone="good" />
                  <Count label="Multiple matches" value={c.match?.multiple} tone="warn" />
                  <Count label="Not found" value={c.match?.not_found} tone="bad" />
                  <Count label="Duplicate" value={c.match?.duplicate} />
                  <Count label="Invalid / other customer" value={(c.match?.invalid ?? 0) + (c.match?.other_customer ?? 0)} tone="bad" />
                  <Count label="Unsupported (not a workstation)" value={c.match?.unsupported} />
                </div>
                <p className="text-sm text-slate-600">
                  Only matched workstations are changed.{c.match?.multiple ? " Choose the right device for each line with several matches, then preview." : ""}
                </p>
                <Items customer={customer} job={j} phase="match" />
                <button type="button" className="btn-primary" disabled={act.isPending || !canPrepare} onClick={() => act.mutate({ path: "preview" })}>
                  {act.isPending ? "Starting preview…" : "Preview changes"}
                </button>
              </>
            ) : null}

            {j.state === "previewing" ? <p role="status" className="text-sm">Reading the current values from VSA X…</p> : null}

            {j.state === "previewed" ? (
              <>
                <div className="grid grid-cols-2 gap-2 md:grid-cols-5">
                  <Count label="Ready to assign" value={c.action?.assign} tone="info" />
                  <Count label="Ready to update" value={c.action?.update} tone="warn" />
                  <Count label="Already correct" value={c.action?.skip} tone="good" />
                  <Count label="Requires review" value={c.action?.review} tone="warn" />
                  <Count label="Blocked" value={c.action?.blocked} tone="bad" />
                </div>
                <Items customer={customer} job={j} phase="preview" />
                {!j.writes.available ? <Notice tone="warn">Cannot apply yet: {j.writes.reason}</Notice> : null}
                {!c.to_change ? (
                  <div role="status" className="rounded px-3 py-2 text-sm ring-1 ring-inset bg-amber-50 text-amber-900 ring-amber-200">
                    <p><strong>Nothing to apply:</strong> no device needs this value{j.only_if_empty ? " (only devices without any value are changed)" : ""}.</p>
                    {Object.keys(c.not_changed ?? {}).length ? (
                      <ul aria-label="Why devices are not changed" className="mt-1 list-disc pl-5">
                        {Object.entries(c.not_changed ?? {}).sort((x, y) => y[1] - x[1]).map(([why, n]) => <li key={why}>{n} device{n === 1 ? "" : "s"}: {why}</li>)}
                      </ul>
                    ) : null}
                    {c.not_changed?.["Has a value from the organisation, site or group; left unchanged"] ? (
                      <p className="mt-1">These devices already show a value that VSA X sets on their organisation, site or group (or for the whole field). To put the placeholder on them anyway, use <em>Device assignments</em>, which sets a device value and leaves the inherited one in place.</p>
                    ) : null}
                    {c.action?.review ? <p className="mt-1">Devices under <em>Requires review</em> could not be read from VSA X; try <em>Preview again</em>.</p> : null}
                  </div>
                ) : null}
                {!canApply ? (
                  <Notice tone="info" title="Ready for an administrator">
                    Nothing else to do here. The job now appears at the top of the Custom fields page for administrators
                    under <em>Waiting for you to apply</em>.
                  </Notice>
                ) : null}
                {canApply && c.to_change ? (
                  <ApproveChoices
                    label="Approve the change"
                    summary={<>
                      Set <strong>{j.field_name}</strong> on <strong>{c.to_change}</strong> workstation{c.to_change === 1 ? "" : "s"} in VSA X
                      {c.updates ? <>, overwriting a different value on <strong>{c.updates}</strong> of them</> : null}. Press
                      <em> Approve</em>, then choose <em>Apply</em>, <em>Download python script</em> or <em>Discard</em>.
                    </>}
                    onApply={() => act.mutate({ path: "confirm", body: { confirm: true, acknowledge_overwrite: Boolean(c.updates) } })}
                    applyDisabled={!j.writes.available}
                    script={{ href: `/api/v1${base(customer, j.id)}/script/` }}
                    onDiscard={() => act.mutate({ path: "cancel" })}
                    busy={act.isPending}
                    extra={<button type="button" className="btn-secondary" disabled={act.isPending} onClick={() => act.mutate({ path: "preview" })}>Preview again</button>}
                    applyNote={<p className="text-xs text-slate-500">
                      The script contains only the {c.to_change} device{c.to_change === 1 ? "" : "s"} above that need the change. Run it from a
                      workstation the firewall allows; it asks for the API token when it runs, and the token is never written into the file.
                      Downloading it sends nothing to VSA X and leaves this job open.
                    </p>}
                  />
                ) : (
                  <div className="flex flex-wrap gap-2">
                    <button type="button" className="btn-secondary" disabled={act.isPending} onClick={() => act.mutate({ path: "preview" })}>Preview again</button>
                    <button type="button" className="btn-secondary" disabled={act.isPending} onClick={() => act.mutate({ path: "cancel" })}>Discard</button>
                  </div>
                )}
              </>
            ) : null}

            {j.state === "awaiting_approval" ? (
              <Notice tone="info">
                {j.self_approval_allowed ? `Waiting for an administrator to apply (${c.to_change} devices).` : `Waiting for a different administrator to approve (${c.to_change} devices).`}
                {caps.includes(CAP.cfApprove) && (!ownJob || j.self_approval_allowed) ? (
                  <span className="mt-2 flex gap-2">
                    <button type="button" className="btn-primary" onClick={() => act.mutate({ path: "approve" })}>Approve and run</button>
                    <button type="button" className="btn-danger" onClick={() => act.mutate({ path: "reject" })}>Reject</button>
                  </span>
                ) : null}
              </Notice>
            ) : null}

            {j.state === "queued" || j.state === "running" ? (() => {
              const total = c.to_change ?? 0;
              const left = (c.result?.pending ?? 0) + (c.result?.sending ?? 0);
              const processed = Math.max(0, total - left);
              return (
                <div className="space-y-2">
                  <p role="status" className="text-sm">{j.cancel_requested ? "Stopping after the current device…" : `Applying: ${processed} of ${total} devices processed.`}</p>
                  <div className="h-2 w-full rounded bg-slate-100" aria-hidden="true"><div className="h-2 rounded bg-sky-600" style={{ width: `${total ? (100 * processed) / total : 0}%` }} /></div>
                  {!j.cancel_requested ? (
                    <div className="flex flex-wrap items-center gap-2">
                      <button type="button" className="btn-secondary" disabled={act.isPending} onClick={() => act.mutate({ path: "cancel" })}>Stop job</button>
                      <span className="text-xs text-slate-600">Stops now: devices not started are not sent. A device being sent at that moment shows <em>Unknown outcome</em>; Retry failed reads it first.</span>
                    </div>
                  ) : null}
                </div>
              );
            })() : null}

            {done ? (
              <>
                {j.error_code === "stopped" ? <Notice tone="info">Stopped by an administrator.</Notice> : j.error_code ? <Notice tone="warn">Stopped: {j.error_code.replace(/_/g, " ")}.</Notice> : null}
                <div className="grid grid-cols-2 gap-2 md:grid-cols-6">
                  <Count label="Verified" value={c.result?.verified} tone="good" />
                  <Count label="Already correct" value={c.result?.already_correct} tone="good" />
                  <Count label="Failed" value={c.result?.failed} tone="bad" />
                  <Count label="Unknown / not verified" value={(c.result?.unknown ?? 0) + (c.result?.verification_failed ?? 0) + (c.result?.verification_pending ?? 0)} tone="bad" />
                  <Count label="Skipped" value={c.result?.skipped} />
                  <Count label="Cancelled / not run" value={(c.result?.cancelled ?? 0) + (c.result?.not_run ?? 0)} />
                </div>
                <p className="text-xs text-slate-500">"Verified" means the value was read back from VSA X after the change.</p>
                <Items customer={customer} job={j} phase="result" />
                <div className="flex flex-wrap gap-2">
                  {caps.includes(CAP.export) ? <>
                    <a className="btn-secondary" href={`/api/v1${base(customer, j.id)}/report/?type=xlsx`}>Download results (Excel)</a>
                    <a className="btn-secondary" href={`/api/v1${base(customer, j.id)}/report/?type=csv`}>Download results (CSV)</a>
                  </> : null}
                  {retryable && canApply ? <button type="button" className="btn-secondary" onClick={() => act.mutate({ path: "retry" })}>Prepare a new job for the failed devices</button> : null}
                  {notApplied && canApply ? <a className="btn-secondary" href={`/api/v1${base(customer, j.id)}/script/`}>Download apply script (Python)</a> : null}
                </div>
                {notApplied && canApply ? (
                  <p className="text-xs text-slate-500">
                    If VSA X answered OK but the value did not change (a proxy or firewall may be answering), download the script and run it
                    from a workstation that is allowed through the firewall. It uses the documented VSA X API and asks you for the API token when
                    it runs (on your workstation, secret hidden); the token is never written into the file or fetched from the server.
                  </p>
                ) : null}
              </>
            ) : null}
            {act.isError ? <p role="alert" className="text-sm text-red-700">{describeError(act.error)}</p> : null}
          </section>
        );
      }}
    </QueryBoundary>
  );
}
