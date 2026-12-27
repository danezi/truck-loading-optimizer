/**
 * Who may do what on the screens (SE-02). The server decides; this only hides buttons it would
 * refuse. The role lists are those of the API (`fleet.py`, `load_lists.py`).
 */
import type { Account, RoleGrant } from "../stores/session";

type Role = RoleGrant["role"];

/** May see vehicles, articles and load lists. */
export const DATA_READERS: readonly Role[] = [
  "planner",
  "dock_manager",
  "qhse",
  "data_manager",
  "admin",
];

/** May change vehicles and articles. */
export const FLEET_WRITERS: readonly Role[] = ["data_manager", "admin"];

/** May change plans, e.g. add an item (the API's `WRITE_ROLES` in `plans.py`). */
export const PLAN_WRITERS: readonly Role[] = ["planner", "admin"];

/** May change load lists. */
export const LIST_WRITERS: readonly Role[] = ["planner", "data_manager", "admin"];

/**
 * May manage API keys, webhooks and single sign-on: an administrator of every site and every
 * customer, since a key, a webhook or an identity provider reaches the whole company (the API's
 * `Requires(Role.ADMIN, tenant_wide=True)`, ADR-0051, ADR-0056).
 *
 * @param account - The signed-in user, or `null`.
 * @returns Whether the user may.
 */
export function mayManageIntegrations(account: Account | null): boolean {
  return (account?.roles ?? []).some(
    (grant) =>
      grant.role === "admin" &&
      (grant.site_id ?? null) === null &&
      (grant.customer_id ?? null) === null,
  );
}

/**
 * Whether the user has one of the roles.
 *
 * @param account - The signed-in user, or `null`.
 * @param roles - The roles that may.
 * @param site - Site of the record; `null` for a record of the whole company, which needs a role on
 *   every site; leave it out when a role on any site is enough.
 * @returns Whether the user may.
 */
export function may(
  account: Account | null,
  roles: readonly Role[],
  site?: string | null,
): boolean {
  return (account?.roles ?? []).some(
    (grant) =>
      roles.includes(grant.role) &&
      (site === undefined ||
        (grant.site_id ?? null) === null ||
        (site !== null && grant.site_id === site)),
  );
}
