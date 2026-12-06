import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type FormEvent } from "react";

import { QueryBoundary } from "../../components/States";
import { Field } from "../../components/ui";
import { api, describeError } from "../../lib/api";
import { formatUtc } from "../../lib/format";

type Security = "starttls" | "ssl";
type Smtp = {
  enabled: boolean;
  host: string;
  port: number;
  security: Security;
  username: string;
  from_address: string;
  has_password: boolean;
  updated_at: string | null;
  updated_by: string | null;
};
type Draft = Omit<Smtp, "has_password" | "updated_at" | "updated_by" | "port"> & { port: string };

const toDraft = (s: Smtp): Draft => ({
  enabled: s.enabled, host: s.host, port: String(s.port), security: s.security, username: s.username, from_address: s.from_address,
});

function SmtpForm({ data }: { data: Smtp }) {
  const qc = useQueryClient();
  const [draft, setDraft] = useState<Draft>(() => toDraft(data));
  const [password, setPassword] = useState("");
  const [clearPassword, setClearPassword] = useState(false);
  useEffect(() => { setDraft(toDraft(data)); setClearPassword(false); }, [data]);
  const set = <K extends keyof Draft>(k: K, v: Draft[K]) => setDraft((d) => ({ ...d, [k]: v }));
  const save = useMutation({
    // An empty password field is never sent, so the stored password is kept.
    mutationFn: () => api.patch<Smtp>("/system/smtp/", {
      ...draft, port: Number(draft.port),
      ...(clearPassword ? { clear_password: true } : password ? { password } : {}),
    }),
    onSuccess: (s) => { setPassword(""); qc.setQueryData(["smtp-settings"], s); },
  });
  const test = useMutation({ mutationFn: () => api.post<{ sent: boolean }>("/system/smtp/test/", {}) });
  const portOk = /^\d+$/.test(draft.port) && Number(draft.port) >= 1 && Number(draft.port) <= 65535;
  const submit = (e: FormEvent) => { e.preventDefault(); test.reset(); save.mutate(); };
  return (
    <form onSubmit={submit} aria-label="Email (SMTP) settings" className="list-workspace max-w-3xl space-y-4">
      <div>
        <h2 className="text-sm font-semibold text-slate-900">Email (SMTP)</h2>
        <p className="mt-1 text-sm text-slate-600">
          The mail server the portal sends email through. An encrypted connection is required (STARTTLS or SSL/TLS) and
          the server&apos;s certificate is always checked. The password is stored encrypted and never shown again.
        </p>
      </div>
      <label className="inline-flex items-center gap-2 text-sm">
        <input type="checkbox" checked={draft.enabled} onChange={(e) => set("enabled", e.target.checked)} />
        Send email from the portal
      </label>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Server">
          {(id) => <input id={id} className="input w-full" value={draft.host} autoComplete="off" placeholder="smtp.example.com"
            onChange={(e) => set("host", e.target.value.trim())} />}
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Port">
            {(id) => <input id={id} className="input w-full" type="number" min={1} max={65535} value={draft.port} aria-invalid={!portOk}
              onChange={(e) => set("port", e.target.value)} />}
          </Field>
          <Field label="Security">
            {(id) => (
              <select id={id} className="input w-full" value={draft.security}
                onChange={(e) => {
                  const v = e.target.value as Security;
                  setDraft((d) => ({ ...d, security: v, port: d.port === "587" && v === "ssl" ? "465" : d.port === "465" && v === "starttls" ? "587" : d.port }));
                }}>
                <option value="starttls">STARTTLS (usually port 587)</option>
                <option value="ssl">SSL/TLS (usually port 465)</option>
              </select>
            )}
          </Field>
        </div>
        <Field label="Username">
          {(id) => <input id={id} className="input w-full" value={draft.username} autoComplete="off" onChange={(e) => set("username", e.target.value)} />}
        </Field>
        <Field label="Password">
          {(id) => (
            <>
              <input id={id} className="input w-full" type="password" autoComplete="new-password" value={clearPassword ? "" : password}
                disabled={clearPassword}
                placeholder={clearPassword ? "Will be removed on save" : data.has_password ? "Saved – leave empty to keep" : "Not set"}
                onChange={(e) => setPassword(e.target.value)} />
              {data.has_password ? (
                <label className="mt-1 inline-flex items-center gap-2 text-xs text-slate-600">
                  <input type="checkbox" checked={clearPassword} onChange={(e) => setClearPassword(e.target.checked)} />
                  Remove the saved password
                </label>
              ) : null}
            </>
          )}
        </Field>
        <Field label="From address">
          {(id) => <input id={id} className="input w-full" type="email" value={draft.from_address} placeholder="portal@example.com"
            onChange={(e) => set("from_address", e.target.value.trim())} />}
        </Field>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <button type="submit" className="btn-primary" disabled={save.isPending || !portOk}>{save.isPending ? "Saving…" : "Save"}</button>
        <button type="button" className="btn-secondary" disabled={test.isPending || save.isPending}
          title="Sends a test email to your own address using the saved settings" onClick={() => test.mutate()}>
          {test.isPending ? "Sending…" : "Send test email"}
        </button>
        {save.isSuccess ? <span role="status" className="text-sm text-emerald-800">Saved.</span> : null}
        {test.isSuccess ? <span role="status" className="text-sm text-emerald-800">Test email sent to your address. Check your inbox.</span> : null}
      </div>
      {save.isError ? <p role="alert" className="text-sm text-red-700">{describeError(save.error)}</p> : null}
      {test.isError ? <p role="alert" className="text-sm text-red-700">{describeError(test.error)}</p> : null}
      <p className="text-xs text-slate-500">
        The test uses the saved settings, so save first. {data.updated_at ? <>Last changed {formatUtc(data.updated_at)}{data.updated_by ? ` by ${data.updated_by}` : ""}.</> : null}
      </p>
    </form>
  );
}

/** DSF-06: Settings → Portal → Email (SMTP). */
export function SmtpPanel() {
  const query = useQuery({ queryKey: ["smtp-settings"], queryFn: ({ signal }) => api.get<Smtp>("/system/smtp/", undefined, signal) });
  return <QueryBoundary query={query}>{(d) => <SmtpForm data={d} />}</QueryBoundary>;
}
