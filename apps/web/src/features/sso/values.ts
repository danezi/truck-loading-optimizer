/**
 * The single sign-on form: its values, their checks and the request they become (IN-10, SE-02).
 *
 * The limits are those of the API (`oidc_routes.py`, `saml_routes.py`); the server checks again
 * and its word counts.
 */
import type { components } from "../../api/schema";
import { z } from "../../lib/zod";
import { ROLES, type OidcView, type ProviderKind, type RoleRule, type SamlView } from "./queries";

type Schemas = components["schemas"];

/** What happens to the stored client secret: kept, replaced, or none (public client with PKCE). */
export type SecretMode = "keep" | "new" | "none";
/** Where the SAML metadata comes from: kept as stored, an address, or pasted. */
export type MetadataMode = "keep" | "url" | "xml";

/** A rule as typed; `""` for "every site" and "every customer". */
export interface RuleValues {
  /** Tells the rows apart while they are added and removed. */
  key: number;
  value: string;
  role: RoleRule["role"];
  site: string;
  customer: string;
}

/** Everything the form holds. */
export interface SsoValues {
  kind: ProviderKind;
  enabled: boolean;
  rules: RuleValues[];
  issuer: string;
  clientId: string;
  secretMode: SecretMode;
  /** Typed only; never filled from the server, which never gives it back. */
  secret: string;
  /** Extra scopes, separated by spaces or commas. */
  scopes: string;
  roleClaim: string;
  metadataMode: MetadataMode;
  metadataUrl: string;
  metadataXml: string;
  roleAttribute: string;
}

/** What the form sends. */
export type SsoRequest =
  | { kind: "oidc"; body: Schemas["ProviderBody"] }
  | { kind: "saml"; body: Schemas["SamlProviderBody"] };

/** The most rules a provider takes. */
export const RULES_MAX = 100;
/** The most extra scopes. */
export const SCOPES_MAX = 10;

const ADDRESS = /^https?:\/\/[\x21-\x7e]+$/;
const PRINTABLE = /^[\x21-\x7e]+$/;
const SCOPE = /^[A-Za-z0-9_:./-]{1,64}$/;

/**
 * The extra scopes typed in a field.
 *
 * @param text - Scopes separated by spaces or commas.
 * @returns The scopes, without empty ones.
 */
export function scopeList(text: string): string[] {
  return text.split(/[\s,]+/).filter((scope) => scope !== "");
}

function ruleValues(rules: readonly RoleRule[]): RuleValues[] {
  return rules.map((rule, key) => ({
    key,
    value: rule.value,
    role: rule.role,
    site: rule.site_id ?? "",
    customer: rule.customer_id ?? "",
  }));
}

/**
 * The form for a company's provider, or for a new one of the kind first offered.
 *
 * @param oidc - The stored OpenID Connect provider, or `null`.
 * @param saml - The stored SAML provider, or `null`.
 * @param offered - The kind to start a new provider with.
 * @returns The values.
 */
export function initialValues(
  oidc: OidcView | null,
  saml: SamlView | null,
  offered: ProviderKind,
): SsoValues {
  const kind = oidc !== null ? "oidc" : saml !== null ? "saml" : offered;
  const rules = oidc?.rules ?? saml?.rules ?? [];
  return {
    kind,
    // A new provider starts off: it is turned on once TLO's addresses are registered at it.
    enabled: oidc?.enabled ?? saml?.enabled ?? false,
    rules: rules.length > 0 ? ruleValues(rules) : [newRule(0)],
    issuer: oidc?.issuer ?? "",
    clientId: oidc?.client_id ?? "",
    secretMode: oidc === null ? "new" : oidc.has_client_secret ? "keep" : "none",
    secret: "",
    scopes: oidc?.scopes.join(" ") ?? "",
    roleClaim: oidc?.role_claim ?? "groups",
    metadataMode: saml === null ? "url" : "keep",
    metadataUrl: saml?.metadata_url ?? "",
    metadataXml: "",
    roleAttribute: saml?.role_attribute ?? "",
  };
}

/**
 * An empty rule.
 *
 * @param key - Its key among the rows.
 * @returns The rule: a planner on every site and for every customer.
 */
export function newRule(key: number): RuleValues {
  return { key, value: "", role: "planner", site: "", customer: "" };
}

const text = (max: number) => z.string().trim().min(1, "required").max(max, "tooLong");

const RULES = z
  .array(
    z.object({
      value: text(200),
      role: z.enum(ROLES),
      site: z.string(),
      customer: z.string(),
    }),
  )
  .min(1, "chooseOne")
  .max(RULES_MAX, "tooLong");

function rules(values: SsoValues["rules"]): RoleRule[] {
  return values.map((rule) => ({
    value: rule.value.trim(),
    role: rule.role,
    site_id: rule.site === "" ? null : rule.site,
    customer_id: rule.customer === "" ? null : rule.customer,
  }));
}

/**
 * The checks of the form, for the kind of provider chosen.
 *
 * @param values - The values; the kind and the modes decide which fields count.
 * @returns The schema; its output is the request.
 */
export function ssoSchema(values: SsoValues): z.ZodType<SsoRequest> {
  if (values.kind === "oidc") {
    return z
      .object({
        issuer: text(2048).regex(ADDRESS, "address"),
        clientId: text(255).regex(PRINTABLE, "printable"),
        secret:
          values.secretMode === "new"
            ? z
                .string()
                .min(1, "required")
                .max(1024, "tooLong")
                // A pasted secret with a stray space would only fail at the next sign-in.
                .refine((typed) => typed.trim() === typed, "spaces")
            : z.string(),
        scopes: z
          .string()
          .refine((typed) => scopeList(typed).every((scope) => SCOPE.test(scope)), "scope")
          .refine((typed) => scopeList(typed).length <= SCOPES_MAX, "tooLong"),
        roleClaim: text(200).regex(PRINTABLE, "printable"),
        rules: RULES,
        enabled: z.boolean(),
      })
      .transform((checked): SsoRequest => {
        const body: Schemas["ProviderBody"] = {
          issuer: checked.issuer,
          client_id: checked.clientId,
          scopes: scopeList(checked.scopes),
          role_claim: checked.roleClaim,
          rules: rules(values.rules),
          enabled: checked.enabled,
        };
        // Left out, the stored secret stays; null makes a public client.
        if (values.secretMode === "new") {
          body.client_secret = checked.secret;
        } else if (values.secretMode === "none") {
          body.client_secret = null;
        }
        return { kind: "oidc", body };
      });
  }
  return z
    .object({
      metadataUrl:
        values.metadataMode === "url" ? text(2048).regex(ADDRESS, "address") : z.string(),
      metadataXml: values.metadataMode === "xml" ? text(1_048_576) : z.string(),
      roleAttribute: text(200).regex(PRINTABLE, "printable"),
      rules: RULES,
      enabled: z.boolean(),
    })
    .transform((checked): SsoRequest => {
      const body: Schemas["SamlProviderBody"] = {
        role_attribute: checked.roleAttribute,
        rules: rules(values.rules),
        enabled: checked.enabled,
      };
      if (values.metadataMode === "url") {
        body.metadata_url = checked.metadataUrl;
      } else if (values.metadataMode === "xml") {
        body.metadata_xml = checked.metadataXml;
      }
      return { kind: "saml", body };
    });
}

// The fields of the form by the API's names, for the server's refusals.
const FIELDS: Readonly<Record<string, keyof SsoValues>> = {
  issuer: "issuer",
  client_id: "clientId",
  client_secret: "secret",
  scopes: "scopes",
  role_claim: "roleClaim",
  metadata_url: "metadataUrl",
  metadata_xml: "metadataXml",
  role_attribute: "roleAttribute",
  rules: "rules",
};

// Whether a field is on the screen: a refusal about a hidden one is shown beside the form, e.g.
// "the stored client secret cannot be kept" while the secret is kept (CLAUDE.md 2.4).
function shown(field: keyof SsoValues, values: SsoValues): boolean {
  switch (field) {
    case "secret":
      return values.kind === "oidc" && values.secretMode === "new";
    case "metadataUrl":
      return values.kind === "saml" && values.metadataMode === "url";
    case "metadataXml":
      return values.kind === "saml" && values.metadataMode === "xml";
    case "issuer":
    case "clientId":
    case "scopes":
    case "roleClaim":
      return values.kind === "oidc";
    case "roleAttribute":
      return values.kind === "saml";
    default:
      return true;
  }
}

/**
 * The field of the form that a refusal of the server is about.
 *
 * @param path - The path in the server's answer, e.g. `issuer` or `rules.0.value`.
 * @param values - The values sent: a field that is not on the screen shows nothing.
 * @returns The field's path in the form, or `null` when no field shows it.
 */
export function fieldOf(path: string, values: SsoValues): string | null {
  const [first, ...rest] = path.split(".");
  const field = first === undefined ? undefined : FIELDS[first];
  if (field === undefined || !shown(field, values)) {
    return null;
  }
  // A rule's value or role has its own field; site and customer are offered from lists.
  return field === "rules" && rest.length === 2 && ["value", "role"].includes(rest[1] ?? "")
    ? `rules.${rest.join(".")}`
    : field;
}
