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
import { ASK_ON_OPENING, useLoaded, useRecord } from "../../api/useLoaded";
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

/** Both kinds of provider of the company: stored, or not set up (`null`). */
export interface SsoSetup {
  /** The OpenID Connect provider. */
  oidc: OidcView | null;
  /**
   * The SAML provider; `"off"` when this server does not offer SAML (the operator has not set
   * `TLO_SAML_BASE_URL`).
   */
  saml: SamlView | null | "off";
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

/** The API's reason when the server does not offer SAML (`saml_routes.py`). */
export const SAML_OFF_REASON = "SAML sign-in is not configured on this server";

// 404 means "not set up": an answer, not a failure. Any other refusal, a passing 503 (busy, a
// provider out of reach) included, is a failure the screen shows with a way to retry: it must not
// look like "nothing set up" for a security setting.
async function stored<T>(ask: () => Promise<{ data?: T; error?: unknown; response: Response }>) {
  try {
    return answered(await ask());
  } catch (error) {
    if (error instanceof ApiProblem && error.status === 404) {
      return null;
    }
    throw error;
  }
}

/**
 * Whether a request was refused because this server does not offer SAML.
 *
 * @param error - What the request threw.
 * @returns Whether it is that refusal, and only that one.
 */
export function samlOff(error: unknown): boolean {
  return error instanceof ApiProblem && error.status === 503 && error.reason === SAML_OFF_REASON;
}

/**
 * The company's provider of each kind, for its editor (ADR-0038): asked anew on opening, since
 * another administrator may have changed it, and kept once shown.
 *
 * @returns Its state (see {@link useRecord}).
 */
export function useSsoSetup() {
  const { api } = useServices();
  return useRecord(
    useQuery({
      queryKey: [...SSO_KEY, "setup"],
      queryFn: async ({ signal }): Promise<SsoSetup> => {
        const [oidc, saml] = await Promise.all([
          stored(() => api.GET("/v1/auth/oidc/config", { signal })),
          stored(() => api.GET("/v1/auth/saml/config", { signal })).catch((error: unknown) => {
            if (samlOff(error)) {
              return "off" as const;
            }
            throw error;
          }),
        ]);
        return { oidc, saml };
      },
      ...ASK_AGAIN,
      ...ASK_ON_OPENING,
    }),
    "sso",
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
