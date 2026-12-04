import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type FormEvent } from "react";

import { QueryBoundary } from "../../components/States";
import { Field } from "../../components/ui";
import { api, describeError } from "../../lib/api";
import type { PortalSettings } from "../../lib/types";

const inRange = (v: string, low: number, high: number) => /^\d+$/.test(v) && Number(v) >= low && Number(v) <= high;

function PortalSettingsForm({ data }: { data: PortalSettings }) {
  const qc = useQueryClient();
  const [target, setTarget] = useState(String(data.patch_target_pct));
  const [days, setDays] = useState(String(data.onboarding_stuck_days));
  const [ring, setRing] = useState(data.ring_field_name);
  useEffect(() => { setTarget(String(data.patch_target_pct)); setDays(String(data.onboarding_stuck_days)); setRing(data.ring_field_name); }, [data]);
  const save = useMutation({
    mutationFn: () => api.patch<PortalSettings>("/system/portal-settings/", { patch_target_pct: Number(target), onboarding_stuck_days: Number(days), ring_field_name: ring.trim() }),
    onSuccess: (s) => {
      qc.setQueryData(["portal-settings"], s);
      void qc.invalidateQueries({ queryKey: ["operations-summary"] });
      void qc.invalidateQueries({ queryKey: ["issues"] });
      void qc.invalidateQueries({ queryKey: ["patching-overview"] });
    },
  });
  const ok = inRange(target, 50, 100) && inRange(days, 1, 365);
  const submit = (e: FormEvent) => { e.preventDefault(); if (ok) save.mutate(); };
  return (
    <form aria-label="Dashboard and alert settings" onSubmit={submit} className="max-w-xl space-y-3 rounded border border-slate-200 bg-white p-4">
      <Field label="Patch compliance target (%)" hint="50–100. The dashboard marks patch compliance below this value.">
        {(id, describedBy) => <input id={id} aria-describedby={describedBy} className="input w-28" type="number" min={50} max={100} value={target} onChange={(e) => { save.reset(); setTarget(e.target.value); }} />}
      </Field>
      <Field label="Stuck in onboarding after (days)" hint="1–365. Devices in an onboarding group longer than this raise an alert.">
        {(id, describedBy) => <input id={id} aria-describedby={describedBy} className="input w-28" type="number" min={1} max={365} value={days} onChange={(e) => { save.reset(); setDays(e.target.value); }} />}
      </Field>
      <Field label="Ring custom field" hint="Optional. The custom field whose value is a device's patch ring (for example Patch Ring); Patching → Overview breaks compliance down by it. The field must be on the customer's custom-field allowlist.">
        {(id, describedBy) => <input id={id} aria-describedby={describedBy} className="input w-64" maxLength={120} value={ring} onChange={(e) => { save.reset(); setRing(e.target.value); }} />}
      </Field>
      <div className="flex items-center gap-3">
        <button type="submit" className="btn-primary" disabled={!ok || save.isPending}>Save</button>
        {save.isSuccess ? <span role="status" className="text-sm text-emerald-800">Saved.</span> : null}
        {save.isError ? <span role="alert" className="text-sm text-red-700">{describeError(save.error)}</span> : null}
      </div>
    </form>
  );
}

/** OPS-03: Settings → Portal → Dashboard & alerts (super administrators). */
export function PortalSettingsPanel() {
  const query = useQuery({ queryKey: ["portal-settings"], queryFn: ({ signal }) => api.get<PortalSettings>("/system/portal-settings/", undefined, signal) });
  return <QueryBoundary query={query}>{(data) => <PortalSettingsForm data={data} />}</QueryBoundary>;
}
