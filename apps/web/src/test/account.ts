/** Signed-in users for tests and stories. */
import type { Account } from "../stores/session";

export const ADMIN: Account = {
  userId: "00000000-0000-4000-8000-00000000000a",
  company: "00000000-0000-4000-8000-0000000000c0",
  login: "admin",
  roles: [{ role: "admin", site_id: null }],
};

// Plans and edits load lists, reads vehicles and articles.
export const PLANNER: Account = {
  ...ADMIN,
  userId: "00000000-0000-4000-8000-00000000000b",
  login: "planner",
  roles: [{ role: "planner", site_id: null }],
};

// Reads everything, changes nothing.
export const DOCK: Account = {
  ...ADMIN,
  userId: "00000000-0000-4000-8000-00000000000d",
  login: "dock",
  roles: [{ role: "dock_manager", site_id: null }],
};
