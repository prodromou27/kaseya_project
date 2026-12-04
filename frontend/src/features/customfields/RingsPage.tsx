import { SelectCustomer } from "../../components/SelectCustomer";
import { PageHeader } from "../../components/ui";
import { useCustomers } from "../../lib/customerContext";
import { useUrlFilters } from "../../lib/useUrlFilters";
import { CustomFieldTools } from "./CustomFieldsPage";

/** Page tab id -> custom-field tool id and label. */
const RING_TOOLS: [string, string, string][] = [
  ["rings", "rings", "Rings by name"],
  ["assignments", "devices", "Device assignments"],
  ["import", "import", "Import list"],
  ["history", "history", "History"],
];

/** OPS-01: the ring tools of the custom-field workflow (preview, confirm, verified in VSA X). */
export function RingsPage() {
  const { selected } = useCustomers();
  const { filters: { tab, search }, update } = useUrlFilters({ tab: "rings", search: "" });
  const toolOf = (page: string) => RING_TOOLS.find(([p]) => p === page)?.[1] ?? "rings";
  const pageOf = (tool: string) => RING_TOOLS.find(([, t]) => t === tool)?.[0] ?? "rings";
  return (
    <>
      <PageHeader title="Rings" subtitle="Put devices in patch rings by setting the ring custom field in VSA X: preview, confirm, and verified in VSA X. Other custom fields are under Settings → Custom fields." />
      {!selected ? <SelectCustomer /> : (
        <CustomFieldTools key={selected.id} customer={selected} only={RING_TOOLS.map(([, id, label]) => [id, label])}
          tab={toolOf(tab)} onTab={(id) => update({ tab: pageOf(id) })} initialSearch={search} />
      )}
    </>
  );
}
