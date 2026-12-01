import { useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "../../lib/api";
import type { Customer } from "../../lib/types";
import { LogoField } from "../admin/BrandingPanel";

/** RPT-02: the customer's logo, shown next to the portal logo on this customer's PDF and Word reports. */
export function ReportBrandingPanel({ customer }: { customer: Customer }) {
  const qc = useQueryClient();
  const url = `/customers/${customer.id}/report-logo/`;
  const meta = useQuery({
    queryKey: ["customer-report-logo", customer.id],
    queryFn: ({ signal }) => api.get<{ has_logo: boolean; updated_at: string | null }>(url, { meta: "1" }, signal),
  });
  return (
    <section aria-label="Report branding" className="list-workspace max-w-3xl space-y-3">
      <div>
        <h2 className="text-sm font-semibold text-slate-900">Report branding</h2>
        <p className="mt-1 text-sm text-slate-600">
          {customer.name}&apos;s logo appears next to your company logo in the header and on the cover page of this
          customer&apos;s PDF and Word reports. A report can leave logos out under <strong>Customize</strong>.
        </p>
      </div>
      {meta.data ? (
        <LogoField label={`${customer.name} logo`} url={url} hasLogo={meta.data.has_logo} version={meta.data.updated_at ?? ""}
          onChanged={() => void qc.invalidateQueries({ queryKey: ["customer-report-logo", customer.id] })} />
      ) : null}
    </section>
  );
}
