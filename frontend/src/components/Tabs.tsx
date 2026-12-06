import { useId, useRef, type KeyboardEvent, type ReactNode } from "react";

export type TabDef = { id: string; label: string; content: ReactNode };

/**
 * WAI-ARIA tab behaviour for hand-built tab rows: spread `tab(id)` on each tab button and `panel` on the one panel.
 * Arrow keys, Home and End move and select; only the selected tab is in the Tab order; ids are unique per instance.
 */
export function useTabList(ids: string[], active: string, onChange: (id: string) => void) {
  const base = useId();
  const refs = useRef<Record<string, HTMLButtonElement | null>>({});
  const tabId = (id: string) => `${base}-tab-${id}`;
  const onKeyDown = (event: KeyboardEvent<HTMLButtonElement>, index: number) => {
    const next = event.key === "ArrowRight" ? (index + 1) % ids.length
      : event.key === "ArrowLeft" ? (index - 1 + ids.length) % ids.length
        : event.key === "Home" ? 0 : event.key === "End" ? ids.length - 1 : null;
    const id = next === null ? undefined : ids[next];
    if (id === undefined) return;
    event.preventDefault();
    onChange(id);
    refs.current[id]?.focus();
  };
  const tab = (id: string) => ({
    id: tabId(id),
    role: "tab" as const,
    "aria-selected": id === active,
    "aria-controls": `${base}-panel`,
    tabIndex: id === active ? 0 : -1,
    ref: (el: HTMLButtonElement | null) => { refs.current[id] = el; },
    onKeyDown: (e: KeyboardEvent<HTMLButtonElement>) => onKeyDown(e, ids.indexOf(id)),
  });
  const panel = { id: `${base}-panel`, role: "tabpanel" as const, "aria-labelledby": tabId(active), tabIndex: 0 };
  return { tab, panel };
}

/** WAI-ARIA tabs with arrow-key navigation. */
export function Tabs({ tabs, active, onChange, label }: { tabs: TabDef[]; active: string; onChange: (id: string) => void; label: string }) {
  const refs = useRef<Record<string, HTMLButtonElement | null>>({});
  const current = tabs.find((t) => t.id === active) ?? tabs[0];

  const onKeyDown = (event: KeyboardEvent<HTMLButtonElement>, index: number) => {
    let next = index;
    if (event.key === "ArrowRight") next = (index + 1) % tabs.length;
    else if (event.key === "ArrowLeft") next = (index - 1 + tabs.length) % tabs.length;
    else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = tabs.length - 1;
    else return;
    event.preventDefault();
    const tab = tabs[next];
    if (tab) {
      onChange(tab.id);
      refs.current[tab.id]?.focus();
    }
  };

  if (!current) return null;
  return (
    <div>
      <div role="tablist" aria-label={label} className="mb-4 flex max-w-full gap-1 overflow-x-auto border-b border-slate-200">
        {tabs.map((tab, index) => {
          const selected = tab.id === current.id;
          return (
            <button
              key={tab.id}
              ref={(el) => {
                refs.current[tab.id] = el;
              }}
              id={`tab-${tab.id}`}
              type="button"
              role="tab"
              aria-selected={selected}
              aria-controls={`panel-${tab.id}`}
              tabIndex={selected ? 0 : -1}
              onClick={() => onChange(tab.id)}
              onKeyDown={(e) => onKeyDown(e, index)}
              className={`-mb-px shrink-0 whitespace-nowrap border-b-2 px-3 py-2 text-sm ${
                selected ? "border-sky-700 font-medium text-sky-800" : "border-transparent text-slate-600 hover:text-slate-900"
              }`}
            >
              {tab.label}
            </button>
          );
        })}
      </div>
      <div role="tabpanel" id={`panel-${current.id}`} aria-labelledby={`tab-${current.id}`} tabIndex={0}>
        {current.content}
      </div>
    </div>
  );
}
