import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useSearchParams } from "react-router";

import { api } from "../../lib/api";
import { CAP, type Customer, type ReportTemplate } from "../../lib/types";
import { ExportButton } from "../reports/ExportButton";
import { cleanOptions, DEFAULT_OPTIONS, ReportCustomizer, type ReportOptions } from "../reports/reportOptions";
import { EMPTY_SCOPE, ScopePicker, type Scope } from "../reports/ScopePicker";

/** PRP-01: the full patch status report for a chosen scope (customer, device scope, site or group). */
export function PatchReport({ customer }: { customer: Customer }) {
  const [params] = useSearchParams();
  const [scope, setScope] = useState<Scope>({ ...EMPTY_SCOPE, device_scope: params.get("device_scope") ?? "" });
  const [role, setRole] = useState("");
  const [options, setOptions] = useState<ReportOptions>(DEFAULT_OPTIONS);
  const templates = useQuery({ queryKey: ["report-templates"], queryFn: () => api.get<ReportTemplate[]>("/report-templates/"), staleTime: 300_000 });
  const template = templates.data?.find((t) => t.key === "patch_status");
  const filters = Object.fromEntries(Object.entries({ ...scope, role }).filter(([, v]) => v));
  const canExport = customer.my_capabilities.includes(CAP.export);
  return (
    <section aria-label="Patch status report" className="list-workspace max-w-4xl space-y-4">
      <div>
        <h2 className="text-sm font-semibold text-slate-900">Patch status report</h2>
        <p className="mt-1 text-sm text-slate-600">
          One row per device with OS updates installed and pending (Critical, Important, optional), OS and third-party patch
          failures, outdated third-party software, the patch policy and an overall status: <strong>Failed</strong>,{" "}
          <strong>Pending</strong> (updates the patch policy approves are waiting), <strong>Up to date</strong> or{" "}
          <strong>Not reported</strong>. Optional updates and outdated third-party programs do not make a device Pending. The report starts with the
          scope, a summary by status and totals per site and group; <strong>Excel</strong> also lists every pending update,
          installed update and patch failure, <strong>PDF</strong> and <strong>Word</strong> the failures. Use{" "}
          <strong>Customize</strong> for your own title and introduction, a cover page with the logos, and which parts and
          columns to include.
        </p>
      </div>
      <div className="flex flex-wrap items-end gap-3">
        <ScopePicker customer={customer} value={scope} onChange={setScope} withDeviceScope />
        <label className="list-label">Devices
          <select className="input" value={role} onChange={(e) => setRole(e.target.value)}>
            <option value="">Workstations and servers</option>
            <option value="workstation">Workstations</option>
            <option value="server">Servers</option>
          </select>
        </label>
      </div>
      {canExport ? (
        <>
          <ReportCustomizer format="pdf" columns={template?.columns ?? []} sections={template?.sections ?? []} value={options} onChange={setOptions} />
          <ExportButton customer={customer} reportType="patch_status" label="Create report" formats={["xlsx", "pdf", "docx", "csv"]} filters={filters} options={cleanOptions(options)} />
        </>
      ) : <p className="text-sm text-slate-600">Creating reports needs the export permission.</p>}
      <p className="text-xs text-slate-500">
        Need another scope? Filter the devices any way you like on <Link className="text-sky-800 underline" to="/assets">Devices</Link>{" "}
        (including saved views) and press <strong>Patch report</strong> there. To send it regularly, choose
        "Patch status by device" under <Link className="text-sky-800 underline" to="/reports">Reports</Link> and use
        "Send this report regularly".
      </p>
    </section>
  );
}
