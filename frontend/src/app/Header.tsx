import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Fragment, useEffect, useRef, useState, type RefObject } from "react";
import { Link, useLocation, useNavigate } from "react-router";

import { COVERAGE_LABELS, useDataCoverage } from "../components/CoverageNote";
import { AlertBell } from "../features/alerts/AlertsPage";
import { api, describeError } from "../lib/api";
import { useMe } from "../lib/auth";
import { useCustomers } from "../lib/customerContext";
import { ThemeToggle } from "../lib/theme";
import { CAP, type CoverageKind, type Customer, type DataCoverage } from "../lib/types";
import { breadcrumbFor } from "./nav";

export { ThemeToggle };

/** "Main / Patching / Patch policies": the menu section, the item (a link) and the page. */
export function Breadcrumb() {
  const { pathname, search } = useLocation();
  const crumb = breadcrumbFor(pathname, search);
  const parts: { label: string; to?: string; current?: boolean }[] = [];
  if (crumb) {
    parts.push({ label: crumb.section });
    if (crumb.item) parts.push({ label: crumb.item, to: crumb.page && crumb.page !== crumb.item ? crumb.itemTo : undefined, current: !crumb.page || crumb.page === crumb.item });
    if (crumb.page && crumb.page !== crumb.item) parts.push({ label: crumb.page, current: true });
  }
  return (
    <nav aria-label="Breadcrumb" className="min-w-0 text-[13px] text-slate-500">
      <ol className="flex min-w-0 flex-wrap items-center">
        {parts.map((p, i) => (
          <Fragment key={`${i}:${p.label}`}>
            {i ? <li aria-hidden="true" className="px-1.5 text-slate-300">/</li> : null}
            <li className={p.current ? "truncate font-medium text-slate-900" : "truncate"} aria-current={p.current ? "page" : undefined}>
              {p.to ? <Link to={p.to} className="hover:text-slate-900 hover:underline">{p.label}</Link> : p.label}
            </li>
          </Fragment>
        ))}
      </ol>
    </nav>
  );
}

/** "just now", "5 min ago", "2 h ago", "3 d ago". */
export function ageText(iso: string, now = Date.now()): string {
  const minutes = Math.floor((now - new Date(iso).getTime()) / 60_000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  if (minutes < 24 * 60) return `${Math.floor(minutes / 60)} h ago`;
  return `${Math.floor(minutes / (24 * 60))} d ago`;
}

/** The header's one-line freshness text for a customer's coverage (spec §5). */
export function freshnessText(c: DataCoverage, now = Date.now()): string {
  if (!c.last_sync) return "Never synced";
  if (c.last_sync.state === "queued" || c.last_sync.state === "running" || !c.last_sync.ended_at) return "Syncing now";
  const age = ageText(c.last_sync.ended_at, now);
  if (c.last_sync.state !== "completed") return `Last sync failed · ${age}`;
  if (c.complete) return `All ${c.devices} devices read · ${age}`;
  const enabled = Object.values(c.kinds).filter((k) => k.enabled);
  const read = enabled.length ? Math.min(...enabled.map((k) => k.read + k.carried_forward)) : c.devices;
  return `${read} of ${c.devices} read · ${age}`;
}

function kindsTitle(c: DataCoverage): string {
  return (Object.keys(COVERAGE_LABELS) as CoverageKind[])
    .map((key) => {
      const k = c.kinds[key];
      return `${COVERAGE_LABELS[key]}: ${k.enabled ? `${k.read + k.carried_forward} of ${c.devices}` : "off"}`;
    })
    .join("\n");
}

export function Freshness({ customer }: { customer: Customer }) {
  const me = useMe();
  const coverage = useDataCoverage(customer.id);
  if (!coverage.data) return null;
  const text = freshnessText(coverage.data);
  const state = coverage.data.last_sync?.state;
  const tone = !coverage.data.last_sync ? "bg-slate-400"
    : state === "queued" || state === "running" ? "bg-sky-500"
      : state !== "completed" ? "bg-red-500" : coverage.data.complete ? "bg-emerald-500" : "bg-amber-500";
  const body = (
    <>
      <span aria-hidden="true" className={`h-2 w-2 shrink-0 rounded-full ${tone}`} />
      <span>{text}</span>
    </>
  );
  const cls = "flex items-center gap-1.5 whitespace-nowrap text-xs text-slate-600";
  return me.is_super_admin
    ? <Link to="/admin?tab=data-coverage" className={`${cls} hover:text-slate-900 hover:underline`} title={kindsTitle(coverage.data)}>{body}</Link>
    : <span className={cls} title={kindsTitle(coverage.data)}>{body}</span>;
}

export function SyncNowButton({ customer }: { customer: Customer }) {
  const qc = useQueryClient();
  const sync = useMutation({
    mutationFn: () => api.post<unknown>(`/customers/${customer.id}/sync-runs/`),
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: ["datasets", customer.id] });
      void qc.invalidateQueries({ queryKey: ["data-coverage", customer.id] });
    },
  });
  if (!customer.my_capabilities.includes(CAP.sync)) return null;
  return (
    <span className="flex items-center gap-2">
      <button type="button" className="btn-secondary h-9" disabled={sync.isPending || sync.isSuccess} onClick={() => sync.mutate()}>
        {sync.isPending ? "Syncing…" : sync.isSuccess ? "Sync started" : "Sync now"}
      </button>
      {sync.isError ? <span role="alert" className="max-w-60 text-xs text-red-700">{describeError(sync.error)}</span> : null}
    </span>
  );
}

export function CustomerSelector() {
  const { customers, selected, select, isLoading, isError } = useCustomers();
  return (
    <div className="flex min-w-0 items-center gap-2">
      <label htmlFor="customer-selector" className="sr-only">Customer</label>
      <select id="customer-selector" className="input max-w-full bg-slate-50 pr-8 font-medium text-slate-900 sm:w-64 lg:w-72"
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

function useDismiss(open: boolean, close: () => void, box: RefObject<HTMLElement | null>, button: RefObject<HTMLButtonElement | null>) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") { close(); button.current?.focus(); } };
    const onDown = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) close(); };
    document.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onDown);
    return () => { document.removeEventListener("keydown", onKey); document.removeEventListener("mousedown", onDown); };
  }, [open, close, box, button]);
}

export function UserMenu() {
  const me = useMe();
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const close = useRef(() => setOpen(false)).current;
  useDismiss(open, close, box, button);
  const logout = useMutation({
    mutationFn: () => api.post<undefined>("/auth/logout/"),
    onSuccess: () => {
      queryClient.clear();
      navigate("/login", { replace: true });
    },
  });
  const name = me.display_name || me.email;
  const role = `${me.is_super_admin ? "Super admin" : "Engineer"} · ${me.auth_source === "oidc" ? "SSO" : "Local account"}`;
  return (
    <div ref={box} className="relative">
      <button ref={button} type="button" aria-label="Account" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((o) => !o)}
        className="flex items-center gap-2 rounded-md px-1.5 py-1 text-sm hover:bg-slate-100">
        <span aria-hidden="true" className="flex h-8 w-8 items-center justify-center rounded-full bg-sky-100 text-xs font-semibold text-sky-800">{initials(name)}</span>
        <span className="hidden max-w-36 truncate text-[13px] font-medium text-slate-800 xl:block">{name}</span>
      </button>
      {open ? (
        <div role="menu" aria-label="Account" className="absolute right-0 z-40 mt-1 w-64 rounded-md border border-slate-200 bg-white p-1 shadow-lg">
          <div className="border-b border-slate-100 px-3 py-2">
            <p className="truncate text-sm font-medium text-slate-900">{name}</p>
            <p className="text-xs text-slate-500">{role}</p>
          </div>
          <button type="button" role="menuitem" className="mt-1 w-full rounded px-3 py-2 text-left text-sm text-slate-700 hover:bg-slate-100"
            disabled={logout.isPending} onClick={() => logout.mutate()}>Sign out</button>
          {logout.isError ? <p role="alert" className="px-3 pb-2 text-xs text-red-700">Sign out failed. {describeError(logout.error)}</p> : null}
        </div>
      ) : null}
    </div>
  );
}

/** FRM-03: breadcrumb on the left; freshness, Sync now, customer, theme, alerts and the account menu on the right. */
export function Header({ menuButton }: { menuButton?: React.ReactNode }) {
  const { selected } = useCustomers();
  return (
    <header className="sticky top-0 z-20 flex min-h-14 flex-wrap items-center gap-x-3 gap-y-2 border-b border-slate-200 bg-white/95 px-4 py-2 backdrop-blur lg:px-6">
      {menuButton}
      <Breadcrumb />
      <span className="flex-1" />
      {selected ? <Freshness key={selected.id} customer={selected} /> : null}
      {selected ? <SyncNowButton key={`sync-${selected.id}`} customer={selected} /> : null}
      <CustomerSelector />
      <ThemeToggle />
      <AlertBell />
      <UserMenu />
    </header>
  );
}
