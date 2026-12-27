import { describe, expect, it } from "vitest";

import { ADMIN, DOCK, PLANNER } from "../test/account";
import type { Account } from "../stores/session";
import {
  DATA_READERS,
  FLEET_WRITERS,
  LIST_WRITERS,
  may,
  mayManageIntegrations,
} from "./permissions";

const ofSite: Account = { ...ADMIN, roles: [{ role: "data_manager", site_id: "north" }] };

describe("[SE-02] what a role may do", () => {
  it("follows the roles of the API", () => {
    expect(may(ADMIN, FLEET_WRITERS, null)).toBe(true);
    expect(may(PLANNER, FLEET_WRITERS, null)).toBe(false);
    expect(may(PLANNER, LIST_WRITERS)).toBe(true);
    expect(may(DOCK, DATA_READERS)).toBe(true);
    expect(may(DOCK, LIST_WRITERS)).toBe(false);
    expect(may(null, DATA_READERS)).toBe(false);
  });

  it("keeps a role of one site to that site", () => {
    expect(may(ofSite, FLEET_WRITERS)).toBe(true);
    expect(may(ofSite, FLEET_WRITERS, "north")).toBe(true);
    expect(may(ofSite, FLEET_WRITERS, "south")).toBe(false);
    expect(may(ofSite, FLEET_WRITERS, null)).toBe(false);
  });
});

describe("[SE-02] who manages what reaches the whole company", () => {
  it("is an administrator of every site and every customer only (ADR-0056)", () => {
    const admin = (grant: Account["roles"][number]): Account => ({ ...ADMIN, roles: [grant] });
    expect(mayManageIntegrations(ADMIN)).toBe(true);
    expect(mayManageIntegrations(admin({ role: "admin", site_id: null, customer_id: null }))).toBe(
      true,
    );
    expect(mayManageIntegrations(admin({ role: "admin", site_id: "north" }))).toBe(false);
    expect(mayManageIntegrations(admin({ role: "admin", customer_id: "retail" }))).toBe(false);
    expect(mayManageIntegrations(PLANNER)).toBe(false);
    expect(mayManageIntegrations(null)).toBe(false);
  });
});
