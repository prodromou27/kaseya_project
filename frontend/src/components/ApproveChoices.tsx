import { useState, type ReactNode } from "react";

/**
 * APR-01: before any change is pushed to VSA X through the API, an administrator must press Approve.
 * Approve then offers exactly three choices: Apply (send now), Download python script (run it from a workstation the
 * firewall allows; nothing is sent from the portal) or Discard.
 */
export function ApproveChoices({
  label,
  summary,
  onApply,
  applyLabel = "Apply",
  applyDisabled = false,
  applyNote,
  script,
  onDiscard,
  busy = false,
  extra,
}: {
  label: string;
  summary: ReactNode;
  onApply: () => void;
  applyLabel?: string;
  applyDisabled?: boolean;
  applyNote?: ReactNode;
  script: { href: string } | { onClick: () => void; busy?: boolean };
  onDiscard: () => void;
  busy?: boolean;
  extra?: ReactNode;
}) {
  const [approved, setApproved] = useState(false);
  return (
    <div role="group" aria-label={label} className="space-y-2">
      <p className="text-sm">{summary}</p>
      {!approved ? (
        <div className="flex flex-wrap gap-2">
          <button type="button" className="btn-primary" disabled={busy} onClick={() => setApproved(true)}>Approve</button>
          {extra}
        </div>
      ) : (
        <>
          <p role="status" className="text-sm font-medium">Approved. Choose what to do:</p>
          <div className="flex flex-wrap gap-2">
            <button type="button" className="btn-primary" disabled={busy || applyDisabled} onClick={onApply}>{applyLabel}</button>
            {"href" in script ? (
              <a className="btn-secondary" href={script.href}>Download python script</a>
            ) : (
              <button type="button" className="btn-secondary" disabled={busy || script.busy} onClick={script.onClick}>
                {script.busy ? "Preparing…" : "Download python script"}
              </button>
            )}
            <button type="button" className="btn-secondary" disabled={busy} onClick={() => { setApproved(false); onDiscard(); }}>Discard</button>
          </div>
          {applyNote}
        </>
      )}
    </div>
  );
}
