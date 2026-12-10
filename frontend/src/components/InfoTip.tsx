import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";

const WIDTH = 288;

/** HINT-01: a hint that opens on click, tap or keyboard, so it is not reachable by mouse hover only. It is drawn in a
 * fixed layer on top of the page, so a table that scrolls sideways does not cut it off. Escape, a click elsewhere,
 * scrolling or resizing closes it. */
export function InfoTip({ label, children, className = "" }: { label: string; children: ReactNode; className?: string }) {
  const [at, setAt] = useState<{ top: number; left: number } | null>(null);
  const button = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const id = useId();
  const open = at !== null;

  useEffect(() => {
    if (!open) return undefined;
    const close = () => setAt(null);
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") { close(); button.current?.focus(); }
    };
    const onDown = (e: PointerEvent) => {
      const t = e.target as Node;
      if (!panel.current?.contains(t) && !button.current?.contains(t)) close();
    };
    document.addEventListener("keydown", onKey);
    document.addEventListener("pointerdown", onDown);
    window.addEventListener("resize", close);
    window.addEventListener("scroll", close, true);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("pointerdown", onDown);
      window.removeEventListener("resize", close);
      window.removeEventListener("scroll", close, true);
    };
  }, [open]);

  const toggle = () => {
    if (open || !button.current) { setAt(null); return; }
    const r = button.current.getBoundingClientRect();
    const left = Math.max(8, Math.min(r.left + r.width / 2 - WIDTH / 2, window.innerWidth - WIDTH - 8));
    setAt({ top: r.bottom + 6, left });
  };

  return (
    <>
      <button ref={button} type="button" aria-label={label} aria-expanded={open} aria-describedby={open ? id : undefined}
        onClick={toggle}
        className={`inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full align-middle text-slate-500 hover:bg-slate-100 hover:text-sky-800 ${className}`}>
        <span aria-hidden="true" className="inline-flex h-3.5 w-3.5 items-center justify-center rounded-full border border-current text-[9px] font-semibold normal-case leading-none">i</span>
      </button>
      {at ? createPortal(
        <div ref={panel} id={id} role="note" style={{ position: "fixed", top: at.top, left: at.left, width: WIDTH }}
          className="z-50 whitespace-pre-line rounded-lg border border-slate-200 bg-white p-3 text-left text-xs font-normal normal-case leading-relaxed tracking-normal text-slate-700 shadow-lg">
          {children}
        </div>,
        document.body,
      ) : null}
    </>
  );
}
