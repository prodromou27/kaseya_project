import { useId } from "react";

/** RPT-02: what a report contains and how it looks. Only non-default values are sent. */
export type ReportOptions = {
  title: string; intro: string; cover: boolean; details: boolean; logos: boolean;
  columns: string[]; exclude_sections: string[];
};
export const DEFAULT_OPTIONS: ReportOptions = { title: "", intro: "", cover: false, details: true, logos: true, columns: [], exclude_sections: [] };

export const FORMAT_LABEL: Record<string, string> = { csv: "CSV", xlsx: "Excel", pdf: "PDF", docx: "Word" };
export const formatLabel = (f: string) => FORMAT_LABEL[f] ?? f.toUpperCase();

export function cleanOptions(o: ReportOptions): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  if (o.title.trim()) out.title = o.title.trim();
  if (o.intro.trim()) out.intro = o.intro.trim();
  if (o.cover) out.cover = true;
  if (!o.details) out.details = false;
  if (!o.logos) out.logos = false;
  if (o.columns.length) out.columns = o.columns;
  if (o.exclude_sections.length) out.exclude_sections = o.exclude_sections;
  return out;
}

const words = (c: string) => c.replace(/_/g, " ");

/** "Customize": title, introduction, cover page, logos, details page, columns and the report's parts. */
export function ReportCustomizer({ format, columns, sections, value, onChange }: {
  format: string; columns: string[]; sections: string[]; value: ReportOptions; onChange: (next: ReportOptions) => void;
}) {
  const id = useId();
  const set = (next: Partial<ReportOptions>) => onChange({ ...value, ...next });
  const paged = format === "pdf" || format === "docx";
  const allColumns = value.columns.length === 0;
  const changed = Object.keys(cleanOptions(value)).length;
  return (
    <details className="rounded-lg border border-slate-200 bg-slate-50/60 px-3 py-2">
      <summary className="cursor-pointer text-sm font-medium text-slate-700">
        Customize <span className="font-normal text-slate-500">({changed ? `${changed} change${changed === 1 ? "" : "s"}` : "title, logos, cover page, columns, parts"})</span>
      </summary>
      <div className="mt-3 space-y-3 text-sm">
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="list-label">Title (optional)
            <input className="input" maxLength={150} value={value.title} placeholder="e.g. Ring 0 patching - November" onChange={(e) => set({ title: e.target.value })} />
          </label>
          <label className="list-label">Introduction (optional)
            <textarea className="input min-h-16" maxLength={2000} value={value.intro} placeholder="A short note shown at the start of the report"
              onChange={(e) => set({ intro: e.target.value })} />
          </label>
        </div>
        <fieldset className="flex flex-wrap gap-x-5 gap-y-1">
          <legend className="sr-only">Layout</legend>
          <label className="inline-flex items-center gap-1.5"><input type="checkbox" checked={value.cover} onChange={(e) => set({ cover: e.target.checked })} />Cover page</label>
          <label className="inline-flex items-center gap-1.5"><input type="checkbox" checked={value.logos} onChange={(e) => set({ logos: e.target.checked })} />Logos</label>
          <label className="inline-flex items-center gap-1.5"><input type="checkbox" checked={value.details} onChange={(e) => set({ details: e.target.checked })} />Report details page (source, filters, limitations)</label>
        </fieldset>
        {!paged ? <p className="text-xs text-slate-500">Cover page, logos and the details page apply to PDF and Word. Excel shows the title, company name and introduction on its first sheet.</p> : null}
        {sections.length ? (
          <fieldset>
            <legend className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">Parts of the report</legend>
            <div className="flex flex-wrap gap-x-5 gap-y-1">
              {sections.map((s) => (
                <label key={s} className="inline-flex items-center gap-1.5">
                  <input type="checkbox" checked={!value.exclude_sections.includes(s)}
                    onChange={(e) => set({ exclude_sections: e.target.checked ? value.exclude_sections.filter((x) => x !== s) : [...value.exclude_sections, s] })} />
                  {s}
                </label>
              ))}
            </div>
            {format === "csv" ? <p className="mt-1 text-xs text-slate-500">CSV holds the main table only.</p> : null}
          </fieldset>
        ) : null}
        {columns.length ? (
          <fieldset>
            <legend className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">Columns</legend>
            <label className="mb-1 inline-flex items-center gap-1.5">
              <input type="checkbox" checked={allColumns} onChange={(e) => set({ columns: e.target.checked ? [] : [...columns] })} />
              {paged ? "Standard columns" : "All columns"}
            </label>
            {!allColumns ? (
              <div id={id} className="grid max-h-48 gap-x-5 gap-y-1 overflow-y-auto sm:grid-cols-3">
                {columns.map((c) => (
                  <label key={c} className="inline-flex items-center gap-1.5">
                    <input type="checkbox" checked={value.columns.includes(c)}
                      onChange={(e) => {
                        const next = e.target.checked ? [...value.columns, c] : value.columns.filter((x) => x !== c);
                        set({ columns: next.length ? next : value.columns });
                      }} />
                    {words(c)}
                  </label>
                ))}
              </div>
            ) : null}
          </fieldset>
        ) : null}
      </div>
    </details>
  );
}
