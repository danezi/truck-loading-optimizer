/**
 * A stub of the single sign-on settings routes (IN-10, SE-02): the company's OpenID Connect or
 * SAML provider and the customers its rules may name. It keeps what the screen changes and, like
 * the API, never gives a client secret back.
 *
 * Unit tests, stories and end-to-end tests share it: type imports only, so that Playwright can
 * load it.
 */
import type { components } from "../api/schema";

type Schemas = components["schemas"];

// A request as the stub sees it: the path without the base address, the body as text.
interface Asked {
  method: string;
  path: string;
  body: string;
}

// An answer; `body` undefined for one without content.
interface Answer {
  status: number;
  body: unknown;
}

/** Ids of the fixture's records. */
export const SSO_IDS = {
  company: "00000000-0000-4000-8000-0000000000c0",
  site: "00000000-0000-4000-8000-000000000001",
  retail: "00000000-0000-4000-8000-0000000000b1",
  pharma: "00000000-0000-4000-8000-0000000000b2",
} as const;

/** The addresses the stub gives to register at the provider. */
export const SSO_ADDRESSES = {
  redirect: "https://tlo.example.com/sso/callback",
  entity: `https://tlo.example.com/api/v1/auth/saml/metadata/${SSO_IDS.company}`,
  acs: `https://tlo.example.com/api/v1/auth/saml/acs/${SSO_IDS.company}`,
} as const;

/** An issuer the stub refuses, as the API does when it cannot read the discovery document. */
export const UNREACHABLE_ISSUER = "https://unreachable.example.com";

/** What the stub holds; the screen changes it through the routes. */
export interface SsoState {
  /** The OpenID Connect provider, with whether a secret is stored; `null` when none is set. */
  oidc: Schemas["ProviderView"] | null;
  /** The SAML provider; `null` when none is set. */
  saml: Schemas["SamlProviderView"] | null;
  /** The server has no SAML set up: its routes answer 503, as the API does. */
  samlOff: boolean;
  /** The company's customers. */
  customers: Schemas["CustomerOut"][];
  /** Every client secret the screen sent, to show it never comes back. */
  secrets: string[];
  /** The server has no `TLO_OIDC_SECRET_KEY`: a stored secret cannot be kept, as in the API. */
  noSecretKey: boolean;
  /** A save keeps the change time when nothing changed, as the database trigger does. */
  sameTime: boolean;
  /** The server has no public address: no redirect URI. */
  noAddress: boolean;
  /** The customers cannot be read: the list answers 500. */
  customersFail: boolean;
}

const UPDATED = "2026-12-20T09:00:00Z";

function oidcProvider(): Schemas["ProviderView"] {
  return {
    issuer: "https://login.example.com/realms/acme",
    client_id: "tlo",
    has_client_secret: true,
    scopes: [],
    role_claim: "groups",
    rules: [
      { value: "tlo-admins", role: "admin", site_id: null, customer_id: null },
      { value: "tlo-planners-north", role: "planner", site_id: SSO_IDS.site, customer_id: null },
    ],
    enabled: true,
    redirect_uri: SSO_ADDRESSES.redirect,
    updated_at: UPDATED,
  };
}

const CERTIFICATE = {
  sha256:
    "3f:a1:9c:07:52:be:44:d0:8e:61:2b:7a:c9:15:f3:0d:a8:e2:46:9b:1c:73:5e:0f:d4:b8:27:96:6a:c1:e5:30",
  subject: "CN=login.example.com",
  not_after: "2028-06-30T00:00:00Z",
};

function samlProvider(): Schemas["SamlProviderView"] {
  return {
    idp_entity_id: "https://idp.example.com/saml",
    sso_url: "https://idp.example.com/saml/sso",
    certificates: [CERTIFICATE],
    metadata_url: "https://idp.example.com/saml/metadata",
    metadata_refreshed_at: UPDATED,
    refresh_error: null,
    role_attribute: "memberOf",
    rules: [{ value: "TLO Planners", role: "planner", site_id: null, customer_id: SSO_IDS.retail }],
    enabled: true,
    sp_entity_id: SSO_ADDRESSES.entity,
    acs_url: SSO_ADDRESSES.acs,
    updated_at: UPDATED,
  };
}

/**
 * A fresh copy of the fixture.
 *
 * @param options - How the company starts.
 * @param options.provider - The provider set up: none by default.
 * @param options.samlOff - The server has no SAML set up.
 * @param options.refreshError - The SAML metadata could not be read again.
 * @param options.noSecretKey - A stored client secret cannot be kept.
 * @param options.sameTime - Saves keep the change time.
 * @param options.noAddress - The server gives no redirect URI.
 * @param options.customersFail - The customers cannot be read.
 * @param options.certificateEnds - Days until the SAML signing certificate ends.
 * @returns The state.
 */
export function ssoState(
  options: {
    provider?: "oidc" | "saml" | undefined;
    samlOff?: boolean | undefined;
    refreshError?: boolean | undefined;
    noSecretKey?: boolean | undefined;
    sameTime?: boolean | undefined;
    noAddress?: boolean | undefined;
    customersFail?: boolean | undefined;
    certificateEnds?: number | undefined;
  } = {},
): SsoState {
  const saml = options.provider === "saml" ? samlProvider() : null;
  if (saml !== null && options.refreshError === true) {
    saml.refresh_error = "the metadata address answered 404";
  }
  if (saml !== null && options.certificateEnds !== undefined) {
    const ends = new Date(Date.now() + options.certificateEnds * 86_400_000).toISOString();
    saml.certificates = [{ ...CERTIFICATE, not_after: ends }];
  }
  const oidc = options.provider === "oidc" ? oidcProvider() : null;
  if (oidc !== null && options.noAddress === true) {
    oidc.redirect_uri = null;
  }
  return {
    oidc,
    saml,
    samlOff: options.samlOff === true,
    customers: [
      { id: SSO_IDS.retail, name: "Retail chain", reference: "C-100", archived: false },
      { id: SSO_IDS.pharma, name: "Pharma wholesale", reference: "C-200", archived: false },
    ],
    secrets: [],
    noSecretKey: options.noSecretKey === true,
    sameTime: options.sameTime === true,
    noAddress: options.noAddress === true,
    customersFail: options.customersFail === true,
  };
}

const changed = (state: SsoState, before: string | null | undefined): string =>
  state.sameTime && typeof before === "string" ? before : new Date().toISOString();

const ok = (body: unknown, status = 200): Answer => ({ status, body });
const refused = (status: number, code: string, message: string, path?: string): Answer => ({
  status,
  body: {
    // As the API: a refused field has its own message, the answer a general one.
    error: {
      code,
      message: path === undefined ? message : "the request is invalid",
      details: path === undefined ? [] : [{ path, message, type: "value_error" }],
    },
  },
});
const notSetUp = refused(404, "not_found", "no identity provider is set up");
const otherKind = refused(409, "conflict", "the company already signs in with another provider");

function putOidc(state: SsoState, text: string): Answer {
  if (state.saml !== null) {
    return otherKind;
  }
  // Fields with a default may be left out of a request.
  const body = JSON.parse(text) as Partial<Schemas["ProviderBody"]> &
    Pick<Schemas["ProviderBody"], "issuer" | "client_id" | "rules">;
  if (body.issuer.startsWith(UNREACHABLE_ISSUER)) {
    return refused(
      422,
      "validation_error",
      "the issuer's discovery document cannot be read",
      "issuer",
    );
  }
  const keep = !("client_secret" in body);
  if (keep && state.noSecretKey && state.oidc?.has_client_secret === true) {
    return refused(
      422,
      "validation_error",
      "the stored client secret cannot be kept: the server has no TLO_OIDC_SECRET_KEY",
      "client_secret",
    );
  }
  if (typeof body.client_secret === "string") {
    state.secrets.push(body.client_secret);
  }
  state.oidc = {
    issuer: body.issuer,
    client_id: body.client_id,
    has_client_secret: keep ? (state.oidc?.has_client_secret ?? false) : body.client_secret != null,
    scopes: body.scopes ?? [],
    role_claim: body.role_claim ?? "groups",
    rules: body.rules.map((rule) => ({ ...rule })),
    enabled: body.enabled ?? true,
    redirect_uri: state.noAddress ? null : SSO_ADDRESSES.redirect,
    updated_at: changed(state, state.oidc?.updated_at),
  };
  return ok(state.oidc);
}

function putSaml(state: SsoState, text: string): Answer {
  if (state.oidc !== null) {
    return otherKind;
  }
  const body = JSON.parse(text) as Partial<Schemas["SamlProviderBody"]> &
    Pick<Schemas["SamlProviderBody"], "role_attribute" | "rules">;
  const given = body.metadata_url != null || body.metadata_xml != null;
  if (!given && state.saml === null) {
    return refused(422, "validation_error", "give the provider's metadata", "metadata_xml");
  }
  const before = state.saml ?? samlProvider();
  state.saml = {
    ...before,
    metadata_url: given ? (body.metadata_url ?? null) : before.metadata_url,
    metadata_refreshed_at: given ? new Date().toISOString() : before.metadata_refreshed_at,
    refresh_error: given ? null : before.refresh_error,
    role_attribute: body.role_attribute,
    rules: body.rules.map((rule) => ({ ...rule })),
    enabled: body.enabled ?? true,
    updated_at: changed(state, before.updated_at),
  };
  return ok(state.saml);
}

/**
 * The stub's answer to a request, or `undefined` for a route it does not know.
 *
 * @param state - What the stub holds; changed by PUT and DELETE.
 * @param request - Method, path and body of the request.
 * @returns The answer.
 */
export function ssoAnswer(state: SsoState, request: Asked): Answer | undefined {
  const { method, path, body } = request;
  if (method === "GET" && path === "/v1/customers") {
    return state.customersFail
      ? refused(500, "internal_error", "the server could not answer")
      : ok(state.customers);
  }
  if (path === "/v1/auth/oidc/config") {
    switch (method) {
      case "GET":
        return state.oidc === null ? notSetUp : ok(state.oidc);
      case "PUT":
        return putOidc(state, body);
      case "DELETE":
        if (state.oidc === null) {
          return notSetUp;
        }
        state.oidc = null;
        return { status: 204, body: undefined };
    }
  }
  if (path === "/v1/auth/saml/config") {
    if (state.samlOff) {
      return refused(503, "service_unavailable", "SAML sign-in is not configured on this server");
    }
    switch (method) {
      case "GET":
        return state.saml === null
          ? refused(404, "not_found", "no SAML provider is set up")
          : ok(state.saml);
      case "PUT":
        return putSaml(state, body);
      case "DELETE":
        if (state.saml === null) {
          return refused(404, "not_found", "no SAML provider is set up");
        }
        state.saml = null;
        return { status: 204, body: undefined };
    }
  }
  return undefined;
}
