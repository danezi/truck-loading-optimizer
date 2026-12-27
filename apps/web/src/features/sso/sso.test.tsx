import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ADMIN, PLANNER } from "../../test/account";
import type { SentRequest } from "../../test/data-server";
import { integrationsServer } from "../../test/integrations-server";
import { renderApp } from "../../test/render";
import {
  SSO_ADDRESSES,
  SSO_IDS,
  ssoState,
  UNREACHABLE_ISSUER,
  type SsoState,
} from "../../test/sso";
import type { Account } from "../../stores/session";
import { fieldOf, initialValues, scopeList, ssoSchema } from "./values";

const SECRET = "client-secret-FAKE-for-tests";

function open(state: SsoState = ssoState(), account: Account = ADMIN) {
  const sent: SentRequest[] = [];
  renderApp({ path: "/settings/sso", fetch: integrationsServer(undefined, sent, state), account });
  return { sent, state };
}

const field = (label: string | RegExp) => screen.getByLabelText(label);
const type = (label: string | RegExp, value: string) => {
  fireEvent.change(field(label), { target: { value } });
};
const click = (name: string | RegExp, scope: HTMLElement = document.body) => {
  fireEvent.click(within(scope).getByRole("button", { name }));
};
const choose = (name: string) => {
  fireEvent.click(screen.getByRole("radio", { name }));
};
const puts = (sent: SentRequest[], path: string) =>
  sent.filter((request) => request.method === "PUT" && request.path === path);

describe("[SE-02] the way to the single sign-on settings", () => {
  it("is offered in the settings to administrators of all sites only", async () => {
    renderApp({ path: "/settings", fetch: integrationsServer() });
    expect(await screen.findByRole("link", { name: "Set up single sign-on" })).toBeDefined();
  });

  it.each([
    ["a planner", PLANNER],
    [
      "an administrator of one site",
      { ...ADMIN, roles: [{ role: "admin", site_id: SSO_IDS.site }] },
    ],
    [
      "an administrator of one customer",
      { ...ADMIN, roles: [{ role: "admin", site_id: null, customer_id: SSO_IDS.retail }] },
    ],
  ] as [string, Account][])("is neither offered nor opened to %s", async (_, account) => {
    renderApp({ path: "/settings", fetch: integrationsServer(), account });
    await screen.findByRole("heading", { level: 1, name: "Settings" });
    expect(screen.queryByRole("link", { name: "Set up single sign-on" })).toBeNull();
    const { sent } = open(ssoState({ provider: "oidc" }), account);
    expect(await screen.findByText("Only for administrators of all sites")).toBeDefined();
    expect(sent.some(({ path }) => path.startsWith("/v1/auth/"))).toBe(false);
  });
});

describe("[IN-10] an OpenID Connect provider", () => {
  it("is set up with its rules, and its secret is never shown again", async () => {
    const { sent, state } = open();
    expect(await screen.findByText("No identity provider yet")).toBeDefined();
    type("Issuer", "https://login.example.com/realms/acme");
    type("Client ID", "tlo");
    type("New client secret", SECRET);
    expect(field("New client secret")).toHaveProperty("type", "password");
    type("Value", "tlo-planners");
    fireEvent.change(field("Site"), { target: { value: SSO_IDS.site } });
    await screen.findByRole("option", { name: "Retail chain (C-100)" });
    fireEvent.change(field("Customer"), { target: { value: SSO_IDS.retail } });
    click("Add rule");
    const second = screen.getByRole("group", { name: "Rule 2" });
    fireEvent.change(within(second).getByLabelText("Value"), { target: { value: "tlo-admins" } });
    fireEvent.change(within(second).getByLabelText("Role"), { target: { value: "admin" } });
    click("Save");

    expect(await screen.findByText(/^Saved\./)).toBeDefined();
    expect(puts(sent, "/v1/auth/oidc/config").map(({ body }) => body)).toEqual([
      {
        issuer: "https://login.example.com/realms/acme",
        client_id: "tlo",
        client_secret: SECRET,
        scopes: [],
        role_claim: "groups",
        rules: [
          {
            value: "tlo-planners",
            role: "planner",
            site_id: SSO_IDS.site,
            customer_id: SSO_IDS.retail,
          },
          { value: "tlo-admins", role: "admin", site_id: null, customer_id: null },
        ],
        enabled: true,
      },
    ]);
    // The address to register comes from the server; the secret is gone from the screen.
    expect(await screen.findByDisplayValue(SSO_ADDRESSES.redirect)).toBeDefined();
    expect(screen.getByText(/A client secret is stored/)).toBeDefined();
    expect(screen.queryByLabelText("New client secret")).toBeNull();
    const shown = [...document.querySelectorAll("input, textarea")].map(
      (control) => (control as HTMLInputElement).value,
    );
    expect([document.body.textContent, ...shown].join()).not.toContain(SECRET);
    expect(state.secrets).toEqual([SECRET]);
  });

  it("keeps the stored secret unless it is replaced or removed", async () => {
    const { sent } = open(ssoState({ provider: "oidc" }));
    expect(
      (await screen.findByRole("radio", { name: "Keep the stored secret" })).getAttribute(
        "aria-checked",
      ),
    ).toBe("true");
    expect(field("Issuer")).toHaveProperty("value", "https://login.example.com/realms/acme");
    click("Save");
    await screen.findByText(/^Saved\./);
    choose("No secret (public client)");
    click("Save");
    await waitFor(() => {
      expect(puts(sent, "/v1/auth/oidc/config")).toHaveLength(2);
    });
    const [kept, removed] = puts(sent, "/v1/auth/oidc/config").map(
      ({ body }) => body as Record<string, unknown>,
    );
    expect(kept).not.toHaveProperty("client_secret");
    expect(removed).toHaveProperty("client_secret", null);
    expect(await screen.findByText(/No client secret is stored/)).toBeDefined();
  });

  it("shows what is wrong before sending, and what the server refused at its field", async () => {
    const { sent } = open();
    await screen.findByText("No identity provider yet");
    click("Save");
    expect(await screen.findAllByText("Please fill this in.")).toHaveLength(4);
    expect(sent.some(({ method }) => method === "PUT")).toBe(false);

    type("Issuer", "login.example.com");
    type("Client ID", "tlo");
    type("New client secret", SECRET);
    type("Value", "tlo-planners");
    type(/More scopes/, "profile email!");
    click("Save");
    expect(await screen.findByText(/starts with https:\/\//)).toBeDefined();
    expect(screen.getByText(/A scope has 1 to 64/)).toBeDefined();

    type("Issuer", UNREACHABLE_ISSUER);
    type(/More scopes/, "profile, email");
    click("Save");
    expect(await screen.findByText("the issuer's discovery document cannot be read")).toBeDefined();
    expect(field("Issuer").getAttribute("aria-invalid")).toBe("true");
    expect(puts(sent, "/v1/auth/oidc/config")[0]?.body).toMatchObject({
      scopes: ["profile", "email"],
    });
  });

  it("is removed after a question, and the company signs in with passwords again", async () => {
    const { sent, state } = open(ssoState({ provider: "oidc" }));
    fireEvent.click(await screen.findByRole("button", { name: "Remove provider" }));
    const dialog = screen.getByRole("dialog", { name: "Remove the identity provider?" });
    click("Remove provider", dialog);
    expect(await screen.findByText("No identity provider yet")).toBeDefined();
    expect(sent.filter(({ method }) => method === "DELETE").map(({ path }) => path)).toEqual([
      "/v1/auth/oidc/config",
    ]);
    expect(state.oidc).toBeNull();
  });
});

describe("[IN-10] a SAML provider", () => {
  it("shows its certificates, addresses and a failed metadata refresh", async () => {
    open(ssoState({ provider: "saml", refreshError: true }));
    expect(await screen.findByRole("heading", { name: "SAML 2.0" })).toBeDefined();
    expect(screen.getByDisplayValue(SSO_ADDRESSES.entity)).toBeDefined();
    expect(screen.getByDisplayValue(SSO_ADDRESSES.acs)).toBeDefined();
    const certificates = screen.getByRole("list", { name: "Signing certificates" });
    expect(within(certificates).getByText("CN=login.example.com")).toBeDefined();
    expect(screen.getByText("The metadata could not be read again")).toBeDefined();
    expect(screen.getByText("the metadata address answered 404")).toBeDefined();
  });

  it("is set up from pasted metadata, and later keeps it while the rules change", async () => {
    const { sent } = open();
    await screen.findByText("No identity provider yet");
    choose("SAML 2.0");
    choose("Paste the document");
    type("Metadata document", "<EntityDescriptor/>");
    type("Attribute with the groups", "memberOf");
    type("Value", "TLO Planners");
    click("Save");
    expect(await screen.findByRole("heading", { name: "SAML 2.0" })).toBeDefined();
    expect(
      (await screen.findByRole("radio", { name: "Keep the stored metadata" })).getAttribute(
        "aria-checked",
      ),
    ).toBe("true");
    type("Value", "TLO Planning");
    click("Save");
    await waitFor(() => {
      expect(puts(sent, "/v1/auth/saml/config")).toHaveLength(2);
    });
    const [first, second] = puts(sent, "/v1/auth/saml/config").map(
      ({ body }) => body as Record<string, unknown>,
    );
    expect(first).toEqual({
      metadata_xml: "<EntityDescriptor/>",
      role_attribute: "memberOf",
      rules: [{ value: "TLO Planners", role: "planner", site_id: null, customer_id: null }],
      enabled: true,
    });
    expect(second).not.toHaveProperty("metadata_xml");
    expect(second).not.toHaveProperty("metadata_url");
  });

  it("is not offered when the server has no SAML", async () => {
    open(ssoState({ samlOff: true }));
    expect(await screen.findByRole("radio", { name: "SAML 2.0" })).toHaveProperty("disabled", true);
    expect(screen.getByText(/SAML 2.0 is not set up on this server/)).toBeDefined();
  });

  it("can be turned off without losing its settings", async () => {
    const { sent } = open(ssoState({ provider: "saml" }));
    fireEvent.click(
      await screen.findByRole("switch", { name: "Allow sign-in with this provider" }),
    );
    click("Save");
    expect(await screen.findByText("Sign-in off")).toBeDefined();
    expect(puts(sent, "/v1/auth/saml/config")[0]?.body).toMatchObject({ enabled: false });
  });
});

describe("[IN-10] the form's values", () => {
  it("reads scopes separated by spaces or commas", () => {
    expect(scopeList(" profile,email  groups ")).toEqual(["profile", "email", "groups"]);
    expect(scopeList("")).toEqual([]);
  });

  it("places the server's refusals at their fields", () => {
    expect(fieldOf("issuer")).toBe("issuer");
    expect(fieldOf("client_secret")).toBe("secret");
    expect(fieldOf("metadata_xml")).toBe("metadataXml");
    expect(fieldOf("rules.2.value")).toBe("rules.2.value");
    expect(fieldOf("rules.2.site_id")).toBe("rules");
    expect(fieldOf("enabled")).toBeNull();
  });

  it("asks for at least one rule and at most a hundred", () => {
    const values = initialValues(null, null, "oidc");
    const filled = { ...values, issuer: "https://a.example", clientId: "tlo", secret: "s" };
    const rule = { ...values.rules[0], value: "x" } as (typeof values.rules)[number];
    expect(ssoSchema(filled).safeParse({ ...filled, rules: [] }).success).toBe(false);
    expect(ssoSchema(filled).safeParse({ ...filled, rules: [rule] }).success).toBe(true);
    const many = Array.from({ length: 101 }, (_, key) => ({ ...rule, key }));
    expect(ssoSchema(filled).safeParse({ ...filled, rules: many }).success).toBe(false);
  });
});
