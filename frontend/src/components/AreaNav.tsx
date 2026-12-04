import { Link, useLocation } from "react-router";

export type AreaPage = {
  to: string;
  label: string;
  /** Custom "is this the current page" test (for pages that share a path or use a query string). */
  match?: (pathname: string, params: URLSearchParams) => boolean;
};

/** Stage 4/6 area nav: the pages of one menu area as a row of links under the page title. */
export function AreaNav({ label, pages }: { label: string; pages: readonly AreaPage[] }) {
  const { pathname, search } = useLocation();
  const params = new URLSearchParams(search);
  return (
    <nav aria-label={label} className="mb-4 flex flex-wrap gap-1 border-b border-slate-200">
      {pages.map((p) => {
        const here = p.match ? p.match(pathname, params) : pathname === p.to.split("?")[0];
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
