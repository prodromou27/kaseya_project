import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useNavigate } from "react-router";

import { api, describeError } from "../lib/api";
import { useMe } from "../lib/auth";
import { useCustomers } from "../lib/customerContext";
import { NAV_GROUPS } from "./nav";

type DeviceHit = {
  asset_id: string; hostname: string; customer_id: string; customer_code: string; customer_name: string;
  site: string; group: string; os: string; last_seen_online: string | null;
};
type Result =
  | { kind: "page"; key: string; label: string; detail: string; to: string }
  | { kind: "device"; key: string; label: string; detail: string; hit: DeviceHit };

/**
 * FRM-02: the sidebar "Search everything" box. Pages of the menu match by name; devices (hostname, serial or ID, from
 * every customer you may read) come from the existing lookup. Ctrl-K / ⌘K focuses it.
 */
export function SearchEverything({ onNavigate }: { onNavigate: () => void }) {
  const me = useMe();
  const navigate = useNavigate();
  const { select } = useCustomers();
  const [text, setText] = useState("");
  const [term, setTerm] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  useEffect(() => {
    const t = setTimeout(() => setTerm(text.trim()), 250);
    return () => clearTimeout(t);
  }, [text]);
  const devices = useQuery({
    queryKey: ["device-lookup", term],
    queryFn: ({ signal }) => api.get<{ results: DeviceHit[] }>("/assets/lookup/", { q: term }, signal),
    enabled: term.length >= 2,
    staleTime: 30_000,
  });
  const q = text.trim().toLowerCase();
  const pages: Result[] = q
    ? NAV_GROUPS.flatMap((g) => g.items.filter((i) => !i.adminOnly || me.is_super_admin).flatMap((i) =>
        [i, ...(i.children ?? []).filter((c) => c.label !== i.label)].map((x) => ({ x, where: x === i ? g.label : `${g.label} / ${i.label}` }))))
        .filter(({ x, where }) => `${x.label} ${where}`.toLowerCase().includes(q))
        .slice(0, 6)
        .map(({ x, where }) => ({ kind: "page" as const, key: `page:${x.to}:${x.label}`, label: x.label, detail: where, to: x.to }))
    : [];
  // Device hits belong to the debounced term: while it lags the typed text they are not shown (or picked by Enter).
  const current = term === text.trim();
  const deviceResults: Result[] = current && term.length >= 2 ? (devices.data?.results ?? []).map((hit) => ({
    kind: "device" as const, key: `device:${hit.asset_id}`, label: hit.hostname,
    detail: [hit.customer_code, hit.site, hit.group, hit.os].filter(Boolean).join(" · "), hit,
  })) : [];
  const results = [...pages, ...deviceResults];
  const go = (r: Result) => {
    setOpen(false);
    setText("");
    onNavigate();
    if (r.kind === "page") navigate(r.to);
    else { select(r.hit.customer_id); navigate(`/assets/${r.hit.asset_id}`); }
  };
  const showList = open && q.length > 0;
  return (
    <form role="search" aria-label="Search" className="relative mx-1" onSubmit={(e) => {
      e.preventDefault();
      const r = results[active] ?? (results.length === 1 ? results[0] : undefined);
      if (r) go(r);
    }}>
      <label className="sr-only" htmlFor="search-everything">Search everything</label>
      <input id="search-everything" type="search" placeholder="Search everything…" maxLength={100} autoComplete="off"
        className="w-full min-w-0 rounded-md border border-white/15 bg-white/10 px-2.5 py-1.5 text-xs text-white placeholder:text-slate-300"
        role="combobox" aria-expanded={showList && results.length > 0} aria-controls="search-everything-results" aria-autocomplete="list"
        aria-activedescendant={showList && results[active] ? `search-hit-${active}` : undefined}
        value={text} onFocus={() => setOpen(true)} onBlur={() => setTimeout(() => setOpen(false), 150)}
        onChange={(e) => { setText(e.target.value); setActive(0); setOpen(true); }}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown") { e.preventDefault(); setActive((i) => Math.min(i + 1, Math.max(results.length - 1, 0))); }
          if (e.key === "ArrowUp") { e.preventDefault(); setActive((i) => Math.max(i - 1, 0)); }
          if (e.key === "Escape") setOpen(false);
        }} />
      {showList ? (
        <ul id="search-everything-results" role="listbox" aria-label="Search results"
          className="absolute left-0 top-full z-50 mt-1 max-h-96 w-80 overflow-auto rounded-md border border-slate-200 bg-white py-1 text-sm text-slate-800 shadow-lg">
          {results.map((r, i) => (
            <li key={r.key} id={`search-hit-${i}`} role="option" aria-selected={i === active}
              className={`cursor-pointer px-3 py-1.5 ${i === active ? "bg-sky-50" : ""}`}
              onMouseDown={(e) => { e.preventDefault(); go(r); }} onMouseEnter={() => setActive(i)}>
              <span className="mr-2 rounded bg-slate-100 px-1.5 text-[10px] font-semibold uppercase tracking-wide text-slate-600">{r.kind === "page" ? "Page" : "Device"}</span>
              <span className="font-medium text-slate-900">{r.label}</span>
              <span className="block truncate text-xs text-slate-500">{r.detail}</span>
            </li>
          ))}
          {text.trim().length >= 2 && (!current || devices.isFetching) && !deviceResults.length ? <li className="px-3 py-2 text-slate-500">Searching devices…</li> : null}
          {current && term.length >= 2 && devices.isSuccess && !results.length ? <li className="px-3 py-2 text-slate-500">Nothing matches “{term}”.</li> : null}
          {term.length < 2 && !pages.length ? <li className="px-3 py-2 text-slate-500">Type two or more characters to search devices.</li> : null}
          {devices.isError ? <li className="px-3 py-2 text-red-700">{describeError(devices.error)}</li> : null}
        </ul>
      ) : null}
    </form>
  );
}
