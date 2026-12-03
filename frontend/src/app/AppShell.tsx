import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Suspense, useEffect, useRef, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router";

import { LoadingState } from "../components/States";
import { api, describeError } from "../lib/api";
import { useMe } from "../lib/auth";
import { useCustomers } from "../lib/customerContext";
import { ThemeToggle } from "../lib/theme";
import { AlertBell } from "../features/alerts/AlertsPage";
import { isHere, NAV_GROUPS, type NavItem } from "./nav";
import { SearchEverything } from "./SearchEverything";

export { NAV_GROUPS, NAV_ITEMS } from "./nav";

function CustomerSelector() {
  const { customers, selected, select, isLoading, isError } = useCustomers();
  return (
    <div className="flex min-w-0 items-center gap-2">
      <label htmlFor="customer-selector" className="sr-only text-xs font-medium text-slate-500 sm:not-sr-only">Customer</label>
      <select id="customer-selector" className="input max-w-full bg-slate-50 pr-8 font-medium text-slate-900 sm:w-80 lg:w-96"
        value={selected?.id ?? ""} onChange={(e) => select(e.target.value || null)}
        disabled={isLoading || isError || customers.length === 0}>
        <option value="">{isLoading ? "Loading…" : customers.length === 0 ? "No assigned customers" : "Select a customer…"}</option>
        {customers.map((c) => <option key={c.id} value={c.id}>{c.code} — {c.name}</option>)}
      </select>
    </div>
  );
}

function initials(name: string) {
  const parts = name.replace(/@.*/, "").split(/[\s._-]+/).filter(Boolean);
  return ((parts[0]?.[0] ?? "") + (parts[1]?.[0] ?? "")).toUpperCase() || "?";
}

function AccountStatus() {
  const me = useMe();
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const logout = useMutation({
    mutationFn: () => api.post<undefined>("/auth/logout/"),
    onSuccess: () => {
      queryClient.clear();
      navigate("/login", { replace: true });
    },
  });
  return (
    <div className="flex min-w-0 items-center gap-2 text-sm">
      <ThemeToggle />
      <AlertBell />
      <span className="ml-1 hidden items-center gap-2 border-l border-slate-200 pl-3 lg:flex">
        <span aria-hidden="true" className="flex h-8 w-8 items-center justify-center rounded-full bg-sky-100 text-xs font-semibold text-sky-800">{initials(me.display_name || me.email)}</span>
        <span className="leading-tight">
          <span className="block max-w-40 truncate text-[13px] font-medium text-slate-800">{me.display_name || me.email}</span>
          <span className="text-[11px] text-slate-500">{me.is_super_admin ? "Super admin" : "Engineer"} · {me.auth_source === "oidc" ? "SSO" : "Local account"}</span>
        </span>
      </span>
      <button type="button" aria-label="Sign out" title="Sign out" className="btn-secondary h-9 w-9 px-0" disabled={logout.isPending} onClick={() => logout.mutate()}>
        <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round" className="h-4 w-4"><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9" /></svg>
      </button>
      {logout.isError ? <span role="alert" className="max-w-52 text-xs text-red-700">Sign out failed. {describeError(logout.error)}</span> : null}
    </div>
  );
}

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
  const currentKid = kids.find((c) => isHere(c, pathname, search));
  const active = !currentKid && isHere(item, pathname, search) || (railed && Boolean(currentKid));
  return (
    <li>
      <div className="flex items-center">
        <NavLink to={item.to} end onClick={onNavigate} title={railed ? item.label : undefined}
          aria-current={active ? "page" : undefined} className={() => `${linkClass(active, railed)} min-w-0 flex-1`}>
          <span className={active || currentKid ? "text-sky-300" : "text-slate-400"}>{item.icon}</span>
          <span className={railed ? "md:hidden" : ""}>{item.label}</span>
          {railed ? <span className="rail-tip hidden md:block">{item.label}</span> : null}
        </NavLink>
        {kids.length ? (
          <button type="button" onClick={onToggle} aria-expanded={open} aria-label={`${open ? "Hide" : "Show"} ${item.label} pages`}
            className={`ml-0.5 rounded p-1 text-slate-400 hover:bg-white/5 hover:text-white ${railed ? "md:hidden" : ""}`}>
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
                <NavLink to={kid.to} end onClick={onNavigate} aria-current={here ? "page" : undefined} className={() => linkClass(here, false, true)}>
                  {kid.label}
                </NavLink>
              </li>
            );
          })}
        </ul>
      ) : null}
    </li>
  );
}

function MainNav({ onNavigate, railed, onToggleRail }: { onNavigate: () => void; railed: boolean; onToggleRail: () => void }) {
  const me = useMe();
  const { pathname, search } = useLocation();
  const [manual, setManual] = useState<Record<string, boolean>>(readOpen);
  const hide = railed ? "md:hidden" : "";
  const isOpen = (item: NavItem) => manual[item.label] ?? (item.children ?? []).some((c) => isHere(c, pathname, search));
  const toggle = (item: NavItem) => setManual((prev) => {
    const next = { ...prev, [item.label]: !isOpen(item) };
    try { window.localStorage.setItem(OPEN_KEY, JSON.stringify(next)); } catch { /* per-browser convenience only */ }
    return next;
  });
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
  const [menuOpen, setMenuOpen] = useState(false);
  const [railed, setRailed] = useState(() => {
    try { return window.localStorage.getItem(RAIL_KEY) === "1"; } catch { return false; }
  });
  const menuButton = useRef<HTMLButtonElement>(null);
  const toggleRail = () => setRailed((on) => {
    const next = !on;
    try { window.localStorage.setItem(RAIL_KEY, next ? "1" : "0"); } catch { /* per-browser convenience only */ }
    return next;
  });
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape" && menuOpen) { setMenuOpen(false); menuButton.current?.focus(); }
      // ⌘K / Ctrl-K jumps to Search everything, like the command palette in most dashboards.
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        document.getElementById("search-everything")?.focus();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [menuOpen]);
  return (
    <div className="min-h-screen bg-canvas text-slate-800">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-2 focus:top-2 focus:z-50 focus:bg-white focus:p-2">Skip to content</a>
      <aside id="main-nav" className={`nav-scope ${menuOpen ? "block" : "hidden"} fixed inset-y-0 left-0 z-30 w-60 overflow-y-auto overflow-x-hidden shadow-xl transition-[width] duration-200 md:block md:shadow-none ${railed ? "md:w-16" : "md:w-60"}`}>
        <MainNav onNavigate={() => setMenuOpen(false)} railed={railed} onToggleRail={toggleRail} />
      </aside>
      <div className={`min-w-0 transition-[margin] duration-200 ${railed ? "md:ml-16" : "md:ml-60"}`}>
        <header className="sticky top-0 z-20 flex min-h-14 flex-wrap items-center gap-3 border-b border-slate-200 bg-white/95 px-4 py-2 backdrop-blur lg:px-6">
          <button ref={menuButton} type="button" className="btn-secondary z-40 md:hidden" aria-expanded={menuOpen} aria-controls="main-nav" onClick={() => setMenuOpen((open) => !open)}>{menuOpen ? "Close menu" : "Menu"}</button>
          <CustomerSelector />
          <AccountStatus />
        </header>
        {menuOpen ? <button type="button" aria-label="Close navigation" className="fixed inset-0 z-20 bg-slate-900/40 md:hidden" onClick={() => { setMenuOpen(false); menuButton.current?.focus(); }} /> : null}
        <main id="main" tabIndex={-1} className="mx-auto min-w-0 max-w-[1600px] p-4 lg:px-6 lg:py-5"><Suspense fallback={<LoadingState label="Loading workspace..." />}><Outlet /></Suspense></main>
      </div>
    </div>
  );
}
