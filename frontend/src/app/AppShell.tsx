import { Suspense, useEffect, useRef, useState } from "react";
import { Link, Outlet, useLocation } from "react-router";

import { rememberPage } from "../lib/lastPage";
import { LoadingState } from "../components/States";
import { useMe } from "../lib/auth";
import { Header } from "./Header";
import { currentChild, isHere, NAV_GROUPS, type NavItem } from "./nav";
import { SearchEverything } from "./SearchEverything";

export { NAV_GROUPS, NAV_ITEMS } from "./nav";

// Main items someone opened or closed by hand (the current page's item is always open).
const OPEN_KEY = "okp.navOpen";

function readOpen(): Record<string, boolean> {
  try {
    const v = JSON.parse(window.localStorage.getItem(OPEN_KEY) ?? "{}");
    return v && typeof v === "object" && !Array.isArray(v) ? v : {};
  } catch {
    return {};
  }
}

const linkClass = (active: boolean, railed: boolean, child = false) =>
  `rail-item relative flex items-center gap-2.5 rounded-md py-1 text-[13px] ${child ? "pl-9 pr-3" : railed ? "md:justify-center md:gap-0 md:px-2 px-3" : "px-3"} ${active ? "bg-white/10 font-medium text-white before:absolute before:inset-y-1.5 before:left-0 before:w-0.5 before:rounded-full before:bg-sky-400" : "text-slate-300 hover:bg-white/5 hover:text-white"}`;

/** One main item: a link, plus (when it gathers several pages) a toggle that shows those pages under it. */
function NavEntry({ item, railed, onNavigate, open, onToggle }: {
  item: NavItem; railed: boolean; onNavigate: () => void; open: boolean; onToggle: () => void;
}) {
  const { pathname, search } = useLocation();
  const kids = (item.children ?? []);
  const currentKid = currentChild(item, pathname, search);
  const active = !currentKid && isHere(item, pathname, search) || (railed && Boolean(currentKid));
  return (
    <li>
      <div className="flex items-center">
        <Link to={item.to} onClick={onNavigate} title={railed ? item.label : undefined}
          aria-current={active ? "page" : undefined} className={`${linkClass(active, railed)} min-w-0 flex-1`}>
          <span className={active || currentKid ? "text-sky-300" : "text-slate-400"}>{item.icon}</span>
          <span className={railed ? "md:hidden" : ""}>{item.label}</span>
          {railed ? <span className="rail-tip hidden md:block">{item.label}</span> : null}
        </Link>
        {kids.length && !currentKid ? (
          <button type="button" onClick={onToggle} aria-expanded={open} aria-label={`${open ? "Hide" : "Show"} ${item.label} pages`}
            className={`ml-0.5 rounded p-1 text-slate-400 hover:bg-white/5 hover:text-white ${railed ? "md:absolute md:right-0 md:opacity-0 md:focus:opacity-100" : ""}`}>
            <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" className={`h-3.5 w-3.5 transition-transform ${open ? "rotate-90" : ""}`}><path d="M9 6l6 6-6 6" /></svg>
          </button>
        ) : null}
      </div>
      {kids.length && open && !railed ? (
        <ul className="mt-0.5 space-y-0.5">
          {kids.map((kid) => {
            const here = kid === currentKid;
            return (
              <li key={`${kid.to}:${kid.label}`}>
                <Link to={kid.to} onClick={onNavigate} aria-current={here ? "page" : undefined} className={linkClass(here, false, true)}>
                  {kid.label}
                </Link>
              </li>
            );
          })}
        </ul>
      ) : null}
    </li>
  );
}

function MainNav({ onNavigate, railed, onToggleRail, onExpand }: { onNavigate: () => void; railed: boolean; onToggleRail: () => void; onExpand: () => void }) {
  const me = useMe();
  const { pathname, search } = useLocation();
  const [manual, setManual] = useState<Record<string, boolean>>(readOpen);
  const hide = railed ? "md:hidden" : "";
  // The item of the current page is always open; others follow what was chosen by hand (closed by default).
  const isOpen = (item: NavItem) => (item.children ?? []).some((c) => isHere(c, pathname, search)) || (manual[item.label] ?? false);
  const toggle = (item: NavItem) => {
    const opening = !isOpen(item);
    if (railed && opening) onExpand(); // the collapsed menu has no room for pages: expand it first
    setManual((prev) => {
      const next = { ...prev, [item.label]: opening };
      try { window.localStorage.setItem(OPEN_KEY, JSON.stringify(next)); } catch { /* per-browser convenience only */ }
      return next;
    });
  };
  return (
    <nav aria-label="Main" className="flex h-full flex-col gap-4 px-3 py-4">
      <div className={`flex items-center gap-2.5 px-2 ${railed ? "md:justify-center md:px-0" : ""}`}>
        <span aria-hidden="true" className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-sm font-bold text-white" style={{ background: "var(--color-action)" }}>O</span>
        <span className={`leading-tight ${hide}`}>
          <span className="block text-[15px] font-semibold tracking-tight text-white">Odyssey</span>
          <span className="block text-[11px] text-slate-400">VSA X operations</span>
        </span>
      </div>
      <div className={hide}><SearchEverything onNavigate={onNavigate} /></div>
      <div className="space-y-4">
        {NAV_GROUPS.map((group) => {
          const items = group.items.filter((item) => !item.adminOnly || me.is_super_admin);
          if (!items.length) return null;
          return (
            <section key={group.label} aria-labelledby={`nav-${group.label}`}>
              <h2 id={`nav-${group.label}`} className={`mb-1 px-3 text-[10px] font-semibold uppercase tracking-[0.1em] text-slate-400 ${hide}`}>{group.label}</h2>
              <ul className="space-y-0.5">
                {items.map((item) => (
                  <NavEntry key={item.label} item={item} railed={railed} onNavigate={onNavigate} open={isOpen(item)} onToggle={() => toggle(item)} />
                ))}
              </ul>
            </section>
          );
        })}
      </div>
      <div className="mt-auto space-y-3">
        <p className={`border-t border-white/10 px-3 pt-3 text-[10px] leading-relaxed text-slate-400 ${hide}`}>VSA source access is read-only.<br />Customer permissions apply to every view.</p>
        <button type="button" onClick={onToggleRail} aria-pressed={railed} title={railed ? "Expand menu" : "Collapse menu"}
          className={`hidden w-full items-center gap-2 rounded-md px-3 py-1.5 text-[11px] font-medium text-slate-400 hover:bg-white/5 hover:text-white md:flex ${railed ? "md:justify-center md:px-2" : ""}`}>
          <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round" className={`h-4 w-4 transition-transform ${railed ? "rotate-180" : ""}`}><path d="M15 6l-6 6 6 6" /></svg>
          <span className={railed ? "md:hidden" : ""}>Collapse menu</span>
        </button>
      </div>
    </nav>
  );
}

const RAIL_KEY = "okp.navRail";

export function AppShell() {
  const location = useLocation();
  useEffect(() => rememberPage(location.pathname, location.search), [location.pathname, location.search]);
  const [menuOpen, setMenuOpen] = useState(false);
  const [railed, setRailed] = useState(() => {
    try { return window.localStorage.getItem(RAIL_KEY) === "1"; } catch { return false; }
  });
  const menuButton = useRef<HTMLButtonElement>(null);
  const setRail = (next: boolean) => {
    setRailed(next);
    try { window.localStorage.setItem(RAIL_KEY, next ? "1" : "0"); } catch { /* per-browser convenience only */ }
  };
  const toggleRail = () => setRail(!railed);
  const expandRef = useRef(() => setRail(false));
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape" && menuOpen) { setMenuOpen(false); menuButton.current?.focus(); }
      // ⌘K / Ctrl-K jumps to Search everything, like the command palette in most dashboards.
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        // The search box is hidden in the collapsed menu and in the closed mobile menu: show it, then focus it.
        expandRef.current();
        setMenuOpen(true);
        window.requestAnimationFrame(() => document.getElementById("search-everything")?.focus());
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [menuOpen]);
  return (
    <div className="min-h-screen bg-canvas text-slate-800">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-2 focus:top-2 focus:z-50 focus:bg-white focus:p-2">Skip to content</a>
      <aside id="main-nav" className={`nav-scope ${menuOpen ? "block" : "hidden"} fixed inset-y-0 left-0 z-30 w-60 overflow-y-auto overflow-x-hidden shadow-xl transition-[width] duration-200 md:block md:shadow-none ${railed ? "md:w-16" : "md:w-60"}`}>
        <MainNav onNavigate={() => setMenuOpen(false)} railed={railed} onToggleRail={toggleRail} onExpand={() => setRail(false)} />
      </aside>
      <div className={`min-w-0 transition-[margin] duration-200 ${railed ? "md:ml-16" : "md:ml-60"}`}>
        <Header menuButton={
          <button ref={menuButton} type="button" className="btn-secondary z-40 md:hidden" aria-expanded={menuOpen} aria-controls="main-nav" onClick={() => setMenuOpen((open) => !open)}>{menuOpen ? "Close menu" : "Menu"}</button>
        } />
        {menuOpen ? <button type="button" aria-label="Close navigation" className="fixed inset-0 z-20 bg-slate-900/40 md:hidden" onClick={() => { setMenuOpen(false); menuButton.current?.focus(); }} /> : null}
        <main id="main" tabIndex={-1} className="mx-auto min-w-0 max-w-[1600px] p-4 lg:px-6 lg:py-5"><Suspense fallback={<LoadingState label="Loading workspace..." />}><Outlet /></Suspense></main>
      </div>
    </div>
  );
}
