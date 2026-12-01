import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { Notice } from "../../components/ui";
import { api, apiUpload, describeError } from "../../lib/api";
import { formatUtc } from "../../lib/format";

type Branding = {
  company_name: string; accent_color: string; footer_text: string; has_logo: boolean;
  updated_by: string | null; updated_at: string | null; default_company_name: string;
};

/** A logo upload with preview and remove; used for the portal logo and each customer's logo. */
export function LogoField({ label, url, hasLogo, version, onChanged, canEdit = true }: {
  label: string; url: string; hasLogo: boolean; version: string; onChanged: () => void; canEdit?: boolean;
}) {
  const upload = useMutation({ mutationFn: (file: File) => apiUpload(url, file), onSuccess: onChanged });
  const remove = useMutation({ mutationFn: () => api.del(url), onSuccess: onChanged });
  return (
    <div className="space-y-2">
      <p className="text-xs font-medium text-slate-600">{label}</p>
      <div className="flex flex-wrap items-center gap-3">
        <div className="flex h-20 w-56 items-center justify-center rounded-lg border border-dashed border-slate-300 bg-white p-2">
          {hasLogo ? <img src={`/api/v1${url}?v=${encodeURIComponent(version)}`} alt={label} className="max-h-16 max-w-52 object-contain" />
            : <span className="text-xs text-slate-400">No logo</span>}
        </div>
        {canEdit ? (
          <div className="flex flex-col gap-1.5">
            <label className="btn-secondary cursor-pointer text-center">
              {upload.isPending ? "Uploading…" : hasLogo ? "Replace logo" : "Upload logo"}
              <input type="file" accept="image/png,image/jpeg" className="sr-only" disabled={upload.isPending}
                onChange={(e) => { const f = e.target.files?.[0]; if (f) upload.mutate(f); e.target.value = ""; }} />
            </label>
            {hasLogo ? <button type="button" className="text-xs text-red-700 underline" disabled={remove.isPending} onClick={() => remove.mutate()}>Remove</button> : null}
          </div>
        ) : null}
      </div>
      <p className="text-xs text-slate-500">PNG or JPEG, at most 2 MB; it is resized to fit 800 × 300 pixels. A wide logo on a transparent or white background works best.</p>
      {upload.isError ? <p role="alert" className="text-sm text-red-700">{describeError(upload.error)}</p> : null}
      {remove.isError ? <p role="alert" className="text-sm text-red-700">{describeError(remove.error)}</p> : null}
    </div>
  );
}

/** RPT-02: company name, colour, footer and logo on every PDF and Word report. */
export function BrandingPanel() {
  const qc = useQueryClient();
  const query = useQuery({ queryKey: ["report-branding"], queryFn: ({ signal }) => api.get<Branding>("/report-branding/", undefined, signal) });
  const [company, setCompany] = useState("");
  const [accent, setAccent] = useState("#1E3A5F");
  const [footer, setFooter] = useState("");
  useEffect(() => {
    if (query.data) { setCompany(query.data.company_name); setAccent(query.data.accent_color); setFooter(query.data.footer_text); }
  }, [query.data]);
  const save = useMutation({
    mutationFn: () => api.patch<Branding>("/report-branding/", { company_name: company, accent_color: accent, footer_text: footer }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["report-branding"] }),
  });
  const d = query.data;
  const validColor = /^#[0-9A-Fa-f]{6}$/.test(accent);
  return (
    <section aria-label="Report branding" className="list-workspace max-w-3xl space-y-4">
      <div>
        <h2 className="text-sm font-semibold text-slate-900">Report branding</h2>
        <p className="mt-1 text-sm text-slate-600">
          Shown on every PDF and Word report: your logo and company name in the page header and on the cover page, the
          colour of headers and tables, and a footer line. Each customer can add its own logo next to yours (customer
          page → <strong>Report branding</strong>). Excel shows the company name; CSV stays plain data.
        </p>
      </div>
      {query.isError ? <Notice tone="bad">{describeError(query.error)}</Notice> : null}
      {d ? (
        <>
          <LogoField label="Your logo" url="/report-branding/logo/" hasLogo={d.has_logo} version={d.updated_at ?? ""}
            onChanged={() => void qc.invalidateQueries({ queryKey: ["report-branding"] })} />
          <form className="grid gap-3 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
            <label className="list-label">Company name
              <input className="input" maxLength={120} value={company} placeholder={d.default_company_name} onChange={(e) => setCompany(e.target.value)} />
            </label>
            <label className="list-label">Colour
              <span className="flex items-center gap-2">
                <input type="color" aria-label="Pick a colour" className="h-9 w-12 rounded border border-slate-300" value={validColor ? accent : "#1E3A5F"} onChange={(e) => setAccent(e.target.value.toUpperCase())} />
                <input className="input w-28 font-mono" maxLength={7} value={accent} onChange={(e) => setAccent(e.target.value)} aria-invalid={!validColor} />
              </span>
            </label>
            <label className="list-label sm:col-span-2">Footer line
              <input className="input" maxLength={200} value={footer} placeholder="Confidential — customer scoped" onChange={(e) => setFooter(e.target.value)} />
            </label>
            <div className="flex items-center gap-3 sm:col-span-2">
              <button type="submit" className="btn-primary" disabled={save.isPending || !validColor}>{save.isPending ? "Saving…" : "Save"}</button>
              {save.isError ? <span role="alert" className="text-sm text-red-700">{describeError(save.error)}</span> : null}
              {save.isSuccess ? <span role="status" className="text-sm text-emerald-800">Saved.</span> : null}
              {d.updated_at && d.updated_by ? <span className="text-xs text-slate-500">Last changed {formatUtc(d.updated_at)}{d.updated_by ? ` by ${d.updated_by}` : ""}</span> : null}
            </div>
          </form>
        </>
      ) : null}
    </section>
  );
}
