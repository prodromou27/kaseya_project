import { useEffect, useRef, useState, type ReactNode, type RefObject, useId } from "react";
import { Link } from "react-router";

/**
 * FRM-04: shared frame pieces from the redesign spec (§6): status icons that never rely on colour alone, the page
 * command bar, dashboard widgets and KPI tiles.
 */

export type Status = "ok" | "warn" | "fail" | "info" | "unknown";

const STATUS_STYLE: Record<Status, { glyph: string; cls: string; label: string }> = {
  ok: { glyph: "✓", cls: "bg-emerald-100 text-emerald-800", label: "Fine" },
  warn: { glyph: "!", cls: "bg-amber-100 text-amber-900", label: "Review" },
  fail: { glyph: "✕", cls: "bg-red-100 text-red-800", label: "Problem" },
  info: { glyph: "i", cls: "bg-sky-100 text-sky-800", label: "Information" },
  unknown: { glyph: "?", cls: "bg-slate-100 text-slate-700", label: "Unknown" },
};

/**
 * A small circle with ✓ ! ✕ i ?; the label is its accessible name (and tooltip), so meaning never depends on colour.
 * `decorative` hides it from screen readers when the same words are already written next to it.
 */
export function StatusIcon({ status, label, decorative = false }: { status: Status; label?: string; decorative?: boolean }) {
  const s = STATUS_STYLE[status];
  const name = label ?? s.label;
  return (
    <span {...(decorative ? { "aria-hidden": true } : { role: "img", "aria-label": name })} title={name}
      className={`inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-full text-[10px] font-bold leading-none ${s.cls}`}>
      <span aria-hidden="true">{s.glyph}</span>
    </span>
  );
}

/** The row of page-level commands (export, sync, create…), under or beside the page title. */
export function CommandBar({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <div role="toolbar" aria-label="Page commands" className={`flex flex-wrap items-center gap-2 ${className}`}>{children}</div>;
}

export type WidgetMenuItem = { label: string; onSelect: () => void };

/**
 * Menu-button behaviour (WAI-ARIA menu pattern): opening moves focus to the first item; Arrow keys, Home and End move
 * between items; Escape closes and returns focus to the button; a click outside closes.
 */
export function useMenu(open: boolean, close: () => void, box: RefObject<HTMLElement | null>, button: RefObject<HTMLButtonElement | null>) {
  useEffect(() => {
    if (!open) return;
    const items = () => Array.from(box.current?.querySelectorAll<HTMLElement>('[role="menuitem"]:not(:disabled)') ?? []);
    items()[0]?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") { close(); button.current?.focus(); return; }
      const list = items();
      if (!list.length || !["ArrowDown", "ArrowUp", "Home", "End"].includes(e.key)) return;
      if (!box.current?.contains(document.activeElement)) return;
      e.preventDefault();
      const at = list.indexOf(document.activeElement as HTMLElement);
      const next = e.key === "Home" ? 0 : e.key === "End" ? list.length - 1
        : e.key === "ArrowDown" ? (at + 1) % list.length : (at - 1 + list.length) % list.length;
      list[next]?.focus();
    };
    const onDown = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) close(); };
    document.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onDown);
    return () => { document.removeEventListener("keydown", onKey); document.removeEventListener("mousedown", onDown); };
  }, [open, close, box, button]);
}

/** A "⋯" button with a small menu; `label` is the accessible name of both (e.g. "Patching options"). */
export function OptionsMenu({ label, items }: { label: string; items: WidgetMenuItem[] }) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const close = useRef(() => setOpen(false)).current;
  useMenu(open, close, box, button);
  return (
    <div ref={box} className="relative">
      <button ref={button} type="button" aria-label={label} aria-haspopup="menu" aria-expanded={open}
        onClick={() => setOpen((o) => !o)} className="rounded px-1.5 text-lg leading-none text-slate-500 hover:bg-slate-100 hover:text-slate-800">⋯</button>
      {open ? (
        <div role="menu" aria-label={label} className="absolute right-0 z-30 mt-1 min-w-40 rounded-md border border-slate-200 bg-white p-1 shadow-lg">
          {items.map((item) => (
            <button key={item.label} type="button" role="menuitem" className="w-full rounded px-3 py-1.5 text-left text-sm text-slate-700 hover:bg-slate-100"
              onClick={() => { setOpen(false); item.onSelect(); }}>{item.label}</button>
          ))}
        </div>
      ) : null}
    </div>
  );
}

/** A dashboard card: an h2 title, an optional ⋯ options menu and an optional "View details" link. */
export function Widget({ title, menu, detailsTo, children, className = "" }: {
  title: string; menu?: WidgetMenuItem[]; detailsTo?: string; children: ReactNode; className?: string;
}) {
  const id = useId(); // unique even when a dashboard shows two widgets with the same title
  return (
    <section aria-labelledby={id} className={`rounded-[var(--radius-card)] border border-slate-200 bg-white p-4 ${className}`}>
      <div className="mb-3 flex items-center justify-between gap-2">
        <h2 id={id} className="text-sm font-semibold text-slate-900">{title}</h2>
        <div className="flex items-center gap-2">
          {detailsTo ? <Link to={detailsTo} className="text-xs font-medium text-sky-800 hover:underline">View details</Link> : null}
          {menu?.length ? <OptionsMenu label={`${title} options`} items={menu} /> : null}
        </div>
      </div>
      {children}
    </section>
  );
}

/** One figure: label, a tabular value, an optional hint and status icon. The whole tile is a link when `to` is given. */
export function KpiTile({ label, value, hint, status, statusLabel, to }: {
  label: string; value: ReactNode; hint?: ReactNode; status?: Status; statusLabel?: string; to?: string;
}) {
  const body = (
    <>
      <span className="flex items-center justify-between gap-2 text-xs font-medium text-slate-500">
        <span>{label}</span>
        {status ? <StatusIcon status={status} label={statusLabel} /> : null}
      </span>
      <span className="mt-1 block text-2xl font-semibold tabular-nums text-slate-900">{value}</span>
      {hint ? <span className="mt-0.5 block text-xs text-slate-500">{hint}</span> : null}
    </>
  );
  const cls = "block rounded-[var(--radius-card)] border border-slate-200 bg-white p-3";
  return to
    ? <Link to={to} className={`${cls} hover:border-[var(--color-action)] focus-visible:border-[var(--color-action)]`}>{body}</Link>
    : <div className={cls}>{body}</div>;
}
