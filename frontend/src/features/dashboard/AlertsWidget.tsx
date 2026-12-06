import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";

import { OptionsMenu, StatusIcon, Widget } from "../../components/frame";
import { ErrorState, LoadingState } from "../../components/States";
import { useTabList } from "../../components/Tabs";
import { api, describeError } from "../../lib/api";
import type { Customer, Issue, IssueCategory, IssueList } from "../../lib/types";

const TABS: { id: "all" | IssueCategory; label: string }[] = [
  { id: "all", label: "All" },
  { id: "patching", label: "Patching" },
  { id: "health", label: "Health" },
  { id: "placement", label: "Placement" },
];

const hidden = (i: Issue) => i.acknowledged || i.snoozed_until !== null;
const day = (iso: string) => iso.slice(0, 10);

/** OPS-03: computed issues for the selected customer, with per-user acknowledge and snooze (spec §8.1). */
export function AlertsWidget({ customer, category = "all", title }: { customer: Customer; category?: "all" | IssueCategory; title?: string }) {
  const qc = useQueryClient();
  const key = ["issues", customer.id];
  const query = useQuery({
    queryKey: key,
    queryFn: ({ signal }) => api.get<IssueList>(`/customers/${customer.id}/issues/`, undefined, signal),
    staleTime: 60_000, // computed server-side from the current snapshot; no need to recompute on every focus
  });
  const [tab, setTab] = useState<(typeof TABS)[number]["id"]>(category);
  const tabs = useTabList(TABS.map((t) => t.id), tab, (id) => setTab(id as (typeof TABS)[number]["id"]));
  const [showHidden, setShowHidden] = useState(false);
  const act = useMutation({
    mutationFn: ({ path, body }: { path: string; body: Record<string, unknown> }) => api.post<unknown>(`/customers/${customer.id}/issues/${path}/`, body),
    onSuccess: (_r, { path, body }) => {
      // Show the change as soon as the server accepted it; the refetch confirms it.
      qc.setQueryData<IssueList>(key, (old) => old && {
        ...old,
        issues: old.issues.map((i) => i.key !== body.key ? i
          : path === "restore" ? { ...i, acknowledged: false, snoozed_until: null }
            : path === "acknowledge" ? { ...i, acknowledged: true }
              : { ...i, snoozed_until: new Date(Date.now() + Number(body.days ?? 7) * 86_400_000).toISOString() }),
      });
      void qc.invalidateQueries({ queryKey: key });
    },
  });
  const all = query.data?.issues ?? [];
  const inTab = all.filter((i) => tab === "all" || i.category === tab);
  const visible = inTab.filter((i) => showHidden || !hidden(i));
  const hiddenCount = inTab.filter(hidden).length;
  return (
    <Widget title={title || "Alerts"}>
      {query.isPending ? <LoadingState label="Checking for alerts…" /> : null}
      {query.isError ? <ErrorState error={query.error} onRetry={() => void query.refetch()} /> : null}
      {query.data ? (
        <>
          <div role="tablist" aria-label="Alert categories" className="mb-2 flex flex-wrap gap-1 border-b border-slate-200">
            {TABS.map((t) => {
              const n = all.filter((i) => !hidden(i) && (t.id === "all" || i.category === t.id)).length;
              return (
                <button key={t.id} type="button" {...tabs.tab(t.id)} onClick={() => setTab(t.id)}
                  className={`-mb-px border-b-2 px-2.5 py-1.5 text-xs font-medium ${tab === t.id ? "border-[var(--color-action)] text-slate-900" : "border-transparent text-slate-500 hover:text-slate-800"}`}>
                  {t.label} <span className="tabular-nums text-slate-500">{n}</span>
                </button>
              );
            })}
          </div>
          <div {...tabs.panel}>
            {visible.length ? (
              <ul className="divide-y divide-slate-100">
                {visible.map((i) => (
                  <li key={i.key} className="flex items-center gap-3 py-2 text-sm">
                    <StatusIcon status={hidden(i) ? "unknown" : i.category === "patching" ? "fail" : "warn"} label={hidden(i) ? "Hidden for you" : "Needs attention"} />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate font-medium text-slate-900">{i.title}</span>
                      <span className="text-xs text-slate-500">
                        <span className="tabular-nums">{i.devices}</span> {i.devices === 1 ? "device" : "devices"} · since {day(i.since)}
                        {i.snoozed_until ? ` · snoozed until ${day(i.snoozed_until)}` : i.acknowledged ? " · acknowledged" : ""}
                      </span>
                    </span>
                    <Link to={i.link} className="shrink-0 text-xs font-medium text-sky-800 hover:underline">{i.action_label}</Link>
                    <OptionsMenu label={`${i.title} options`} items={hidden(i)
                      ? [{ label: "Show again", onSelect: () => act.mutate({ path: "restore", body: { key: i.key } }) }]
                      : [
                        { label: "Acknowledge", onSelect: () => act.mutate({ path: "acknowledge", body: { key: i.key } }) },
                        { label: "Snooze 7 days", onSelect: () => act.mutate({ path: "snooze", body: { key: i.key, days: 7 } }) },
                      ]} />
                  </li>
                ))}
              </ul>
            ) : (
              <p className="flex items-center gap-2 py-3 text-sm text-slate-600"><StatusIcon status="ok" label="No alerts" />Nothing needs attention here.</p>
            )}
            {hiddenCount ? (
              <button type="button" className="mt-2 text-xs font-medium text-sky-800 hover:underline" onClick={() => setShowHidden((s) => !s)}>
                {showHidden ? `Hide ${hiddenCount} acknowledged or snoozed` : `Show ${hiddenCount} hidden`}
              </button>
            ) : null}
            {act.isError ? <p role="alert" className="mt-2 text-xs text-red-700">{describeError(act.error)}</p> : null}
          </div>
        </>
      ) : null}
    </Widget>
  );
}
