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
const checked = async (name: string) =>
  (await screen.findByRole("radio", { name })).getAttribute("aria-checked");
const save = () => {
  click("Save");
};
const puts = (sent: SentRequest[], path: string) =>
  sent.filter((request) => request.method === "PUT" && request.path === path);
const rule = (number: number) => screen.getByRole("group", { name: `Rule ${String(number)}` });

const SITE_ADMIN: Account = { ...ADMIN, roles: [{ role: "admin", site_id: SSO_IDS.site }] };
const CUSTOMER_ADMIN: Account = {
  ...ADMIN,
  roles: [{ role: "admin", site_id: null, customer_id: SSO_IDS.retail }],
};

describe("[SE-02] the way to the single sign-on settings", () => {
  it("is offered in the settings to administrators of all sites only", async () => {
    renderApp({ path: "/settings", fetch: integrationsServer() });
    expect(await screen.findByRole("link", { name: "Set up single sign-on" })).toBeDefined();
  });

  it.each([
    ["a planner", PLANNER],
    ["an administrator of one site", SITE_ADMIN],
    ["an administrator of one customer", CUSTOMER_ADMIN],
  ])("is not offered to %s", async (_, account) => {
    renderApp({ path: "/settings", fetch: integrationsServer(), account });
    await screen.findByRole("heading", { level: 1, name: "Settings" });
    expect(screen.queryByRole("link", { name: "Set up single sign-on" })).toBeNull();
  });

  it.each([
    ["a planner", PLANNER],
    ["an administrator of one site", SITE_ADMIN],
    ["an administrator of one customer", CUSTOMER_ADMIN],
  ])("is not opened to %s", async (_, account) => {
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
    expect(field("New client secret").getAttribute("autocomplete")).toBe("off");
    expect(field("New client secret").getAttribute("data-1p-ignore")).toBe("true");
    fireEvent.change(within(rule(1)).getByLabelText("Value"), {
      target: { value: "tlo-planners" },
    });
    await within(rule(1)).findByRole("option", { name: "Retail chain (C-100)" });
    fireEvent.change(within(rule(1)).getByLabelText("Site"), { target: { value: SSO_IDS.site } });
    fireEvent.change(within(rule(1)).getByLabelText("Customer"), {
      target: { value: SSO_IDS.retail },
    });
    click("Add rule");
    fireEvent.change(within(rule(2)).getByLabelText("Value"), { target: { value: "tlo-admins" } });
    fireEvent.change(within(rule(2)).getByLabelText("Role"), { target: { value: "admin" } });
    // A group made administrator of the whole company is flagged.
    expect(
      within(rule(2)).getByText(
        "Everyone in this group becomes administrator of the whole company",
      ),
    ).toBeDefined();
    expect(screen.getByText("Not saved yet")).toBeDefined();
    save();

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
        // A new provider starts off, until TLO's addresses are registered at it.
        enabled: false,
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
    // The focus stays on the button that saved, which the new form does not replace.
    await waitFor(() => {
      expect(document.activeElement).toBe(screen.getByRole("button", { name: "Save" }));
    });
  });

  it("keeps the stored secret unless it is replaced or removed", async () => {
    const { sent } = open(ssoState({ provider: "oidc" }));
    expect(await checked("Keep the stored secret")).toBe("true");
    expect(field("Issuer")).toHaveProperty("value", "https://login.example.com/realms/acme");
    save();
    await screen.findByText(/^Saved\./);
    choose("No secret (public client)");
    save();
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

  it("says why a stored secret cannot be kept, though its field is hidden", async () => {
    open(ssoState({ provider: "oidc", noSecretKey: true }));
    expect(await checked("Keep the stored secret")).toBe("true");
    save();
    expect(
      await screen.findByText(
        "the stored client secret cannot be kept: the server has no TLO_OIDC_SECRET_KEY",
      ),
    ).toBeDefined();
    expect(screen.queryByText(/^Saved\./)).toBeNull();
  });

  it("starts anew after a save that changed nothing on the server", async () => {
    const { sent } = open(ssoState({ provider: "oidc", sameTime: true }));
    await screen.findByDisplayValue("tlo");
    type("Client ID", "tlo-2");
    type("Client ID", "tlo");
    expect(screen.getByText("Not saved yet")).toBeDefined();
    save();
    expect(await screen.findByText(/^Saved\./)).toBeDefined();
    expect(screen.queryByText("Not saved yet")).toBeNull();
    // Typing again is "not saved yet" again, and the notice goes.
    type("Client ID", "tlo-3");
    expect(screen.getByText("Not saved yet")).toBeDefined();
    expect(screen.queryByText(/^Saved\./)).toBeNull();
    expect(puts(sent, "/v1/auth/oidc/config")).toHaveLength(1);
  });

  it("shows what is wrong before sending, and what the server refused at its field", async () => {
    const { sent } = open();
    await screen.findByText("No identity provider yet");
    save();
    expect(await screen.findAllByText("Please fill this in.")).toHaveLength(4);
    expect(sent.some(({ method }) => method === "PUT")).toBe(false);

    type("Issuer", "login.example.com");
    type("Client ID", "tlo");
    type("New client secret", ` ${SECRET}`);
    type("Value", "tlo-planners");
    type(/Additional scopes/, "profile email!");
    save();
    expect(await screen.findByText(/starts with https:\/\//)).toBeDefined();
    expect(screen.getByText(/A scope has 1 to 64/)).toBeDefined();
    expect(screen.getByText(/Remove the spaces/)).toBeDefined();

    type("Issuer", UNREACHABLE_ISSUER);
    type("New client secret", SECRET);
    type(/Additional scopes/, "profile, email");
    save();
    expect(await screen.findByText("the issuer's discovery document cannot be read")).toBeDefined();
    expect(field("Issuer").getAttribute("aria-invalid")).toBe("true");
    expect(puts(sent, "/v1/auth/oidc/config")[0]?.body).toMatchObject({
      scopes: ["profile", "email"],
    });
  });

  it("warns before sign-in is turned off, and says the server gives no address", async () => {
    const { sent } = open(ssoState({ provider: "oidc", noAddress: true }));
    expect(await screen.findByText(/The server has no public address set/)).toBeDefined();
    fireEvent.click(screen.getByRole("switch", { name: "Allow sign-in with this provider" }));
    expect(screen.getByText("Sign-in with this provider stops when you save")).toBeDefined();
    save();
    expect(await screen.findByText("Sign-in off")).toBeDefined();
    expect(puts(sent, "/v1/auth/oidc/config")[0]?.body).toMatchObject({ enabled: false });
  });

  it("is removed after a question, and the company signs in with passwords again", async () => {
    const { sent, state } = open(ssoState({ provider: "oidc" }));
    fireEvent.click(await screen.findByRole("button", { name: "Remove provider" }));
    const dialog = screen.getByRole("dialog", { name: "Remove the identity provider?" });
    expect(within(dialog).getByText(/possibly including you/)).toBeDefined();
    click("Remove provider", dialog);
    expect(await screen.findByText("No identity provider yet")).toBeDefined();
    expect(screen.getByText(/^Provider removed\./)).toBeDefined();
    expect(sent.filter(({ method }) => method === "DELETE").map(({ path }) => path)).toEqual([
      "/v1/auth/oidc/config",
    ]);
    expect(state.oidc).toBeNull();
    await waitFor(() => {
      expect(document.activeElement).toBe(screen.getByRole("button", { name: "Save" }));
    });
  });
});

describe("[IN-10] the rules", () => {
  it("say when sites and customers cannot be loaded, and offer to try again", async () => {
    open(ssoState({ provider: "saml", customersFail: true }));
    expect(await screen.findByText(/The sites and customers could not be loaded/)).toBeDefined();
    expect(screen.getByRole("button", { name: "Try again" })).toBeDefined();
    // The stored customer is kept, and not called unknown while there is no list.
    const customer = within(rule(1)).getByLabelText("Customer");
    expect(customer).toHaveProperty("value", SSO_IDS.retail);
    expect(customer).toHaveProperty("disabled", true);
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
    expect(within(certificates).queryByText("Expires soon")).toBeNull();
    expect(screen.getByText("The metadata could not be read again")).toBeDefined();
    expect(screen.getByText("the metadata address answered 404")).toBeDefined();
    // The stored address is offered again, to read it now.
    choose("Read from an address");
    expect(field("Metadata address")).toHaveProperty(
      "value",
      "https://idp.example.com/saml/metadata",
    );
  });

  it.each([
    [10, "Expires soon"],
    [-1, "Expired"],
  ])("flags a certificate that ends in %i days", async (days, badge) => {
    open(ssoState({ provider: "saml", certificateEnds: days }));
    const certificates = await screen.findByRole("list", { name: "Signing certificates" });
    expect(within(certificates).getByText(badge)).toBeDefined();
  });

  it("is set up from pasted metadata, and later keeps it while the rules change", async () => {
    const { sent } = open();
    await screen.findByText("No identity provider yet");
    choose("SAML 2.0");
    choose("Paste the document");
    type("Metadata document", "<EntityDescriptor/>");
    type("Groups attribute", "memberOf");
    type("Value", "TLO Planners");
    fireEvent.click(screen.getByRole("switch", { name: "Allow sign-in with this provider" }));
    save();
    expect(await screen.findByRole("heading", { name: "SAML 2.0" })).toBeDefined();
    expect(await checked("Keep the stored metadata")).toBe("true");
    type("Value", "TLO Planning");
    save();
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

  it("is not offered when the server has no SAML, and says why", async () => {
    open(ssoState({ samlOff: true }));
    const saml = await screen.findByRole("radio", { name: "SAML 2.0" });
    expect(saml).toHaveProperty("disabled", true);
    const group = screen.getByRole("radiogroup", { name: "Provider type" });
    const described = group.getAttribute("aria-describedby") ?? "";
    const hint = described
      .split(" ")
      .map((id) => document.getElementById(id)?.textContent ?? "")
      .join(" ");
    expect(hint).toContain("SAML 2.0 is not set up on this server");
  });
});

describe("[IN-10] the form's values", () => {
  const values = initialValues(null, null, "oidc");

  it("reads scopes separated by spaces or commas", () => {
    expect(scopeList(" profile,email  groups ")).toEqual(["profile", "email", "groups"]);
    expect(scopeList("")).toEqual([]);
  });

  it("places the server's refusals at the fields on the screen only", () => {
    expect(fieldOf("issuer", values)).toBe("issuer");
    expect(fieldOf("client_secret", values)).toBe("secret");
    expect(fieldOf("client_secret", { ...values, secretMode: "keep" })).toBeNull();
    expect(fieldOf("metadata_xml", values)).toBeNull();
    expect(fieldOf("metadata_xml", { ...values, kind: "saml", metadataMode: "xml" })).toBe(
      "metadataXml",
    );
    expect(fieldOf("rules.2.value", values)).toBe("rules.2.value");
    expect(fieldOf("rules.2.site_id", values)).toBe("rules");
    expect(fieldOf("enabled", values)).toBeNull();
  });

  it("asks for at least one rule and at most a hundred", () => {
    const filled = { ...values, issuer: "https://a.example", clientId: "tlo", secret: "s" };
    const one = { ...values.rules[0], value: "x" } as (typeof values.rules)[number];
    expect(ssoSchema(filled).safeParse({ ...filled, rules: [] }).success).toBe(false);
    expect(ssoSchema(filled).safeParse({ ...filled, rules: [one] }).success).toBe(true);
    const many = Array.from({ length: 101 }, (_, key) => ({ ...one, key }));
    expect(ssoSchema(filled).safeParse({ ...filled, rules: many }).success).toBe(false);
  });
});
