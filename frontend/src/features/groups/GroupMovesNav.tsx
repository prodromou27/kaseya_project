import { AreaNav, type AreaPage } from "../../components/AreaNav";
import { useCustomers } from "../../lib/customerContext";

const tabIs = (tab: string) => (pathname: string, params: URLSearchParams) =>
  pathname === "/group-moves" && (params.get("tab") || "results") === tab;

/** OPS-01: the Group moves area. Pages that need the propose permission are listed only to users who have it. */
export function GroupMovesNav() {
  const { selected } = useCustomers();
  const canList = Boolean(selected?.my_capabilities.includes("customer.group_move.propose"));
  const pages: AreaPage[] = [
    ...(canList ? [
      { to: "/group-moves?tab=list", label: "By list", match: tabIs("list") },
      { to: "/group-moves?tab=prefix", label: "By name", match: tabIs("prefix") },
      { to: "/group-moves?tab=placement", label: "By custom fields", match: tabIs("placement") },
    ] : []),
    { to: "/groups?view=list&purpose=onboarding", label: "Onboarding destinations",
      match: (p, q) => p === "/groups" && q.get("purpose") === "onboarding" },
    { to: "/placement", label: "Placement" },
    { to: "/group-moves?tab=results", label: "History & jobs", match: tabIs("results") },
    { to: "/onboarding", label: "Onboarding check" },
  ];
  return <AreaNav label="Group moves pages" pages={pages} />;
}
