import { InfoTip } from "../../components/InfoTip";
import type { PatchStatusRow } from "../../lib/types";

/* PST-01/PST-02: the "Reboot pending" and "Failing updates" cells, shared by Patching → Status and the device page. */

const REASONS: Record<string, string> = {
  ComponentServicing: "Windows servicing (CBS) needs a restart",
  WindowsUpdate: "Windows Update needs a restart",
  FileRename: "Files waiting to be replaced at restart (often left by installers; not counted on its own)",
};

export const SCRIPT_STATE: Record<PatchStatusRow["script"], string> = {
  collected: "", never_run: "Script has not run", failed: "Could not be read", not_read: "Not read yet",
};

export function day(iso: string) {
  return iso.slice(0, 10);
}

/** "failed 3 times" when the script (format 2) reported the count. */
function times(n: number | null) {
  return n && n > 1 ? ` · failed ${n} times` : "";
}

export function Reboot({ r }: { r: PatchStatusRow }) {
  if (r.reboot_pending === null) return <span className="text-slate-400">Not collected</span>;
  if (!r.reboot_pending) return <span className="text-slate-600">No</span>;
  return (
    <span className="inline-flex items-center gap-1">
      <span className="font-medium text-amber-800">Yes{r.reboot_days !== null ? `, ${r.reboot_days} d` : ""}</span>
      <InfoTip label={`Why ${r.hostname} needs a restart`}>
        {`${r.reboot_reasons.map((x) => REASONS[x] ?? x).join("\n")}${r.reboot_since ? `\n\nFirst read as pending by the portal on ${day(r.reboot_since)}. Windows does not record when it started.` : ""}`}
      </InfoTip>
    </span>
  );
}

export function Failure({ r }: { r: PatchStatusRow }) {
  if (r.failed_attempts_30d === null && !r.failing_updates.length) return <span className="text-slate-400">Not collected</span>;
  const f = r.last_failure;
  if (!f) return <span className="text-slate-600">None{r.failed_attempts_30d ? ` (${r.failed_attempts_30d} earlier attempts, later fixed)` : ""}</span>;
  const more = r.failing_updates.length - 1;
  return (
    <span className="inline-flex items-start gap-1">
      <span>
        <span className="font-medium text-red-800">{f.kb || "Update"}</span>{" "}
        <span className="font-mono text-xs">{f.code}</span>
        <span className={`block text-xs ${(f.attempts ?? 0) > 1 ? "font-medium text-red-800" : "text-slate-500"}`}>{day(f.at)}{times(f.attempts)}{more > 0 ? ` · +${more} more failing` : ""}</span>
      </span>
      <InfoTip label={`Failing updates on ${r.hostname}`}>
        {[
          f.meaning ? `${f.code}: ${f.meaning}` : `${f.code}: not in the cause library yet.`,
          f.attempts ? `${f.kb || "This update"} failed ${f.attempts === 1 ? "once" : `${f.attempts} times`} in 30 days.` : "",
          f.likely_cause ? `Likely cause: ${f.likely_cause}` : "",
          f.fix ? `Fix: ${f.fix}` : "",
          more > 0 ? `\nAlso failing:\n${r.failing_updates.slice(1).map((x) => `${x.kb || "Update"} ${x.code} on ${day(x.at)}${times(x.attempts)}`).join("\n")}` : "",
          r.failed_attempts_30d !== null ? `\n${r.failed_attempts_30d} failed attempts in 30 days.` : "",
        ].filter(Boolean).join("\n")}
      </InfoTip>
    </span>
  );
}
