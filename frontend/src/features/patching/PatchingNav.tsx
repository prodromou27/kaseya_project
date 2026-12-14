import { Link, useLocation } from "react-router";

/** PAT-05: the pages of the Patching area (spec §8.2). Policies, Windows updates and Third-party keep their URLs. */
export const PATCHING_PAGES = [
  { to: "/patching", label: "Overview" },
  { to: "/patching/status", label: "Status" },
  { to: "/patching/history", label: "History" },
  { to: "/patching/errors", label: "Errors" },
  { to: "/patching/pending", label: "Pending" },
  { to: "/patch-policies", label: "Policies" },
  { to: "/windows-updates", label: "Windows updates" },
  { to: "/software?view=third-party", label: "Third-party" },
] as const;

export function PatchingNav() {
  const { pathname } = useLocation();
  return (
    <nav aria-label="Patching pages" className="mb-4 flex flex-wrap gap-1 border-b border-slate-200">
      {PATCHING_PAGES.map((p) => {
        const here = pathname === p.to;
        return (
          <Link key={p.to} to={p.to} aria-current={here ? "page" : undefined}
            className={`-mb-px border-b-2 px-3 py-1.5 text-sm font-medium ${here ? "border-[var(--color-action)] text-slate-900" : "border-transparent text-slate-500 hover:text-slate-800"}`}>
            {p.label}
          </Link>
        );
      })}
    </nav>
  );
}
