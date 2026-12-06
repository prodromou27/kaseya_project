import type { Customer, Me } from "./types";

export const ROLE_LABEL: Record<string, string> = { admin: "Customer admin", engineer: "Engineer", viewer: "Viewer" };

/** The user's role on one customer ("Engineer"), or null when they have no membership there. */
export function roleOn(me: Me, customer: Pick<Customer, "id">): string | null {
  const m = me.memberships.find((x) => x.customer.id === customer.id);
  return m ? (ROLE_LABEL[m.role] ?? m.role) : null;
}

/** The account menu's role line: Super admin, the role on the selected customer, or a neutral fallback. */
export function accountRole(me: Me, selected: Pick<Customer, "id"> | null | undefined): string {
  if (me.is_super_admin) return "Super admin";
  return (selected && roleOn(me, selected)) || "Portal user";
}
