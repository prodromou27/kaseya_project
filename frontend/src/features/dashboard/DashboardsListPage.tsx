import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";

import { SelectCustomer } from "../../components/SelectCustomer";
import { QueryBoundary } from "../../components/States";
import { Badge, Field, Notice, PageHeader } from "../../components/ui";
import { api, describeError } from "../../lib/api";
import { useCustomers } from "../../lib/customerContext";
import { CAP, type Customer, type CustomDashboard } from "../../lib/types";
import { starterWidgets } from "./customWidgets";

export function useDashboards(customer: Customer) {
  return useQuery({
    queryKey: ["dashboards", customer.id],
    queryFn: ({ signal }) => api.get<CustomDashboard[]>(`/customers/${customer.id}/dashboards/`, undefined, signal),
  });
}

function Section({ title, empty, items }: { title: string; empty: string; items: CustomDashboard[] }) {
  return (
    <section aria-label={title} className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <h2 className="mb-2 text-sm font-semibold text-slate-900">{title}</h2>
      {items.length ? (
        <ul className="divide-y divide-slate-100 text-sm">
          {items.map((d) => (
            <li key={d.id} className="flex flex-wrap items-center gap-2 py-2">
              <Link to={`/dashboards/${d.id}`} className="font-medium text-sky-800 hover:underline">{d.name}</Link>
              {d.visibility === "shared" ? <Badge tone="info">Shared</Badge> : <Badge>Private</Badge>}
              <span className="text-xs text-slate-500">{d.widgets.length} widget(s){d.is_mine ? "" : ` · by ${d.owner_name}`}</span>
            </li>
          ))}
        </ul>
      ) : <p className="text-sm text-slate-500">{empty}</p>}
    </section>
  );
}

function NewDashboard({ customer }: { customer: Customer }) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [start, setStart] = useState<"operations" | "empty">("operations");
  const create = useMutation({
    mutationFn: () => api.post<CustomDashboard>(`/customers/${customer.id}/dashboards/`, {
      name: name.trim(), visibility: "private", widgets: start === "operations" ? starterWidgets() : [], filters: {},
    }),
    onSuccess: (d) => {
      void qc.invalidateQueries({ queryKey: ["dashboards", customer.id] });
      navigate(`/dashboards/${d.id}`);
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (name.trim()) create.mutate();
  };
  if (!open) return <button type="button" className="btn-primary" onClick={() => setOpen(true)}>New dashboard</button>;
  return (
    <form onSubmit={submit} aria-label="New dashboard" className="flex flex-wrap items-end gap-3 rounded-xl border border-slate-200 bg-white p-3 shadow-sm">
      <Field label="Dashboard name">{(id) => <input id={id} className="input w-64" maxLength={120} required value={name} onChange={(e) => setName(e.target.value)} />}</Field>
      <Field label="Start with">{(id) => (
        <select id={id} className="input w-56" value={start} onChange={(e) => setStart(e.target.value as "operations" | "empty")}>
          <option value="operations">The Operations widgets</option>
          <option value="empty">An empty dashboard</option>
        </select>)}</Field>
      <button type="submit" className="btn-primary" disabled={create.isPending || !name.trim()}>Create dashboard</button>
      <button type="button" className="btn-secondary" onClick={() => setOpen(false)}>Cancel</button>
      {create.isError ? <div className="w-full"><Notice tone="bad">{describeError(create.error)}</Notice></div> : null}
    </form>
  );
}

/** DSH-02: the customer's dashboards — pinned for everyone, your own, and those shared with the team. */
export function DashboardsListPage() {
  const { selected } = useCustomers();
  if (!selected) {
    return <><PageHeader title="Dashboards" /><SelectCustomer>Choose a customer to see its dashboards.</SelectCustomer></>;
  }
  return <Dashboards key={selected.id} customer={selected} />;
}

function Dashboards({ customer }: { customer: Customer }) {
  const query = useDashboards(customer);
  const canCreate = customer.my_capabilities.includes(CAP.dashboardsManage);
  return (
    <>
      <PageHeader title="Dashboards" subtitle="Your own views of this customer's data. The Operations dashboard is always on the home page." />
      {canCreate ? <div className="mb-4"><NewDashboard customer={customer} /></div> : null}
      <QueryBoundary query={query}>
        {(all) => (
          <div className="space-y-4">
            <Section title="Pinned" empty="No dashboard is pinned for everyone." items={all.filter((d) => d.pinned)} />
            <Section title="My dashboards" empty={canCreate ? "You have no dashboards yet." : "You have no dashboards. Creating one needs the Dashboards permission."}
              items={all.filter((d) => d.is_mine && !d.pinned)} />
            <Section title="Shared with the team" empty="Nobody has shared a dashboard yet." items={all.filter((d) => !d.is_mine && !d.pinned)} />
          </div>
        )}
      </QueryBoundary>
    </>
  );
}
