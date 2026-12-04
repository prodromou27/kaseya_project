import { AreaNav, type AreaPage } from "../../components/AreaNav";

/** DEV-02: the pages of the Devices area (spec §5). Existing pages keep their URLs. */
export const DEVICE_PAGES: readonly AreaPage[] = [
  { to: "/assets", label: "All devices", match: (p) => p === "/assets" },
  { to: "/devices/issues", label: "Issues" },
  { to: "/device-health", label: "Health" },
  { to: "/servers", label: "Servers" },
  { to: "/changes", label: "Changes" },
  { to: "/cleanup", label: "Cleanup" },
  { to: "/notifications", label: "Notifications" },
  { to: "/device-scopes", label: "Scopes" },
];

export function DevicesNav() {
  return <AreaNav label="Device pages" pages={DEVICE_PAGES} />;
}
