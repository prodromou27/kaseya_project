import { createContext, useCallback, useContext, useEffect, useId, useRef, useState, type ReactNode } from "react";

/** CONFIRM-01: one in-app confirmation window instead of the browser's confirm() box (themed, explains the
 * consequence, a red button for destructive actions, optional "type the name", focus kept inside and returned). */
export interface ConfirmOptions {
  title: string;
  message?: ReactNode;
  confirmLabel: string;
  danger?: boolean;
  /** When set, the action stays disabled until exactly this text is typed. */
  typeToConfirm?: string;
}

type Ask = (options: ConfirmOptions) => Promise<boolean>;
const ConfirmContext = createContext<Ask | null>(null);

export function useConfirm(): Ask {
  const ask = useContext(ConfirmContext);
  if (!ask) throw new Error("useConfirm needs a ConfirmProvider.");
  return ask;
}

interface Pending { options: ConfirmOptions; resolve: (ok: boolean) => void; returnTo: HTMLElement | null }

export function ConfirmProvider({ children }: { children: ReactNode }) {
  const [pending, setPending] = useState<Pending | null>(null);
  const ask = useCallback<Ask>((options) => new Promise<boolean>((resolve) => {
    const active = document.activeElement;
    setPending({ options, resolve, returnTo: active instanceof HTMLElement ? active : null });
  }), []);
  const close = (ok: boolean) => {
    if (!pending) return;
    pending.resolve(ok);
    setPending(null);
    pending.returnTo?.focus();
  };
  return (
    <ConfirmContext.Provider value={ask}>
      {children}
      {pending ? <Window key={pending.options.title} options={pending.options} onClose={close} /> : null}
    </ConfirmContext.Provider>
  );
}

function Window({ options, onClose }: { options: ConfirmOptions; onClose: (ok: boolean) => void }) {
  const id = useId();
  const panel = useRef<HTMLDivElement>(null);
  const first = useRef<HTMLButtonElement | HTMLInputElement | null>(null);
  const [typed, setTyped] = useState("");
  const ready = !options.typeToConfirm || typed === options.typeToConfirm;
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  useEffect(() => {
    first.current?.focus();
    // Escape cancels; Tab and Shift+Tab stay inside the window (it is modal).
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") { e.preventDefault(); closeRef.current(false); return; }
      if (e.key !== "Tab" || !panel.current) return;
      const items = [...panel.current.querySelectorAll<HTMLElement>("button:not(:disabled), input")];
      if (!items.length) return;
      const at = items.indexOf(document.activeElement as HTMLElement);
      const next = e.shiftKey ? (at <= 0 ? items.length - 1 : at - 1) : (at === items.length - 1 ? 0 : at + 1);
      e.preventDefault();
      items[next]?.focus();
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, []);
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
      <button type="button" aria-hidden="true" tabIndex={-1} className="absolute inset-0 cursor-default bg-slate-900/40" onClick={() => onClose(false)} />
      <div ref={panel} role="alertdialog" aria-modal="true" aria-labelledby={`${id}-t`} aria-describedby={options.message ? `${id}-m` : undefined}
        className="relative w-full max-w-md rounded-lg border border-slate-200 bg-white p-5 shadow-xl">
        <h2 id={`${id}-t`} className="text-base font-semibold text-slate-900">{options.title}</h2>
        {options.message ? <div id={`${id}-m`} className="mt-2 text-sm text-slate-600">{options.message}</div> : null}
        <form className="mt-4" onSubmit={(e) => { e.preventDefault(); if (ready) onClose(true); }}>
          {options.typeToConfirm ? (
            <div className="mb-4">
              <label htmlFor={`${id}-i`} className="block text-sm font-medium text-slate-700">Type {options.typeToConfirm} to confirm</label>
              <input id={`${id}-i`} ref={(el) => { first.current = el; }} className="input mt-1 w-full" autoComplete="off" spellCheck={false}
                value={typed} onChange={(e) => setTyped(e.target.value)} />
            </div>
          ) : null}
          <div className="flex justify-end gap-2">
            <button type="button" className="btn-secondary" onClick={() => onClose(false)}
              ref={options.typeToConfirm ? undefined : (el) => { first.current = el; }}>Cancel</button>
            <button type="submit" className={options.danger ? "btn-danger" : "btn-primary"} disabled={!ready}>{options.confirmLabel}</button>
          </div>
        </form>
      </div>
    </div>
  );
}
