/**
 * The company's single sign-on provider and the customers its rules may name (IN-10, SE-02,
 * ADR-0054, ADR-0055, ADR-0056).
 *
 * The client secret of an OpenID Connect provider is never in the cache: the API never gives it
 * back, only whether one is stored.
 */
import { useQuery } from "@tanstack/react-query";

import { ApiProblem, answered, ASK_AGAIN } from "../../api/problem";
import type { components } from "../../api/schema";
import { ASK_ON_OPENING, useLoaded } from "../../api/useLoaded";
import { useServices } from "../../app/context";
import { RECORDS_SHOWN } from "../../components/page";

/** The OpenID Connect provider as stored. */
export type OidcView = components["schemas"]["ProviderView"];
/** The SAML provider as stored. */
export type SamlView = components["schemas"]["SamlProviderView"];
/** A rule that maps a value of the provider to a role, a site and a customer. */
export type RoleRule = components["schemas"]["RoleRuleBody"];
/** A role of TLO. */
export type Role = components["schemas"]["Role"];
/** A customer of the company. */
export type Customer = components["schemas"]["CustomerOut"];

/** The kinds of provider; a company has at most one (ADR-0055). */
export type ProviderKind = "oidc" | "saml";

/**
 * One kind of provider: stored, not set up (`null`), or not offered by this server (`"off"`, the
 * API answered 503 because the operator has not configured it).
 */
export type Setup<T> = T | null | "off";

/** Both kinds of provider of the company. */
export interface SsoSetup {
  /** The OpenID Connect provider. */
  oidc: Setup<OidcView>;
  /** The SAML provider. */
  saml: Setup<SamlView>;
}

/** Key of everything about single sign-on in the query cache. */
export const SSO_KEY = ["sso"] as const;

/** Every role, in the order the screen offers them: the most used first. */
export const ROLES: readonly Role[] = [
  "planner",
  "loader",
  "dock_manager",
  "driver",
  "qhse",
  "data_manager",
  "admin",
];

// 404 means "not set up" and 503 "not offered here": both are answers, not failures.
async function setup<T>(ask: () => Promise<{ data?: T; error?: unknown; response: Response }>) {
  try {
    return answered(await ask());
  } catch (error) {
    if (error instanceof ApiProblem && error.status === 404) {
      return null;
    }
    if (error instanceof ApiProblem && error.status === 503) {
      return "off" as const;
    }
    throw error;
  }
}

/**
 * The company's provider of each kind. Always asked anew on opening: another administrator may
 * have changed it.
 *
 * @returns Its state (see {@link useLoaded}).
 */
export function useSsoSetup() {
  const { api } = useServices();
  return useLoaded(
    useQuery({
      queryKey: [...SSO_KEY, "setup"],
      queryFn: async ({ signal }): Promise<SsoSetup> => {
        const [oidc, saml] = await Promise.all([
          setup(() => api.GET("/v1/auth/oidc/config", { signal })),
          setup(() => api.GET("/v1/auth/saml/config", { signal })),
        ]);
        return { oidc, saml };
      },
      ...ASK_AGAIN,
      ...ASK_ON_OPENING,
    }),
  );
}

/**
 * The company's customers, for rules limited to one of them.
 *
 * @returns Its state (see {@link useLoaded}).
 */
export function useCustomers() {
  const { api } = useServices();
  return useLoaded(
    useQuery({
      queryKey: ["customers"],
      queryFn: async ({ signal }) => {
        const query = { limit: RECORDS_SHOWN };
        return answered(await api.GET("/v1/customers", { params: { query }, signal }));
      },
      ...ASK_AGAIN,
    }),
  );
}
