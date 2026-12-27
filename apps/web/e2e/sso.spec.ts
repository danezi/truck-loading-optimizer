import { expect, test } from "@playwright/test";

import { SSO_ADDRESSES, SSO_IDS, ssoState } from "../src/test/sso.ts";
import { expectNoSeriousIssues } from "./axe.ts";
import { open, serve } from "./server.ts";

// An administrator of all sites sets up the company's single sign-on from the app alone (IN-10,
// SE-02, P2.72): a provider, its rules, the addresses to register, on and off, without a single
// call to the API by hand. The client secret is typed once and never comes back.

const SECRET = "client-secret-FAKE-end-to-end";

test.use({
  contextOptions: { reducedMotion: "reduce" },
  permissions: ["clipboard-read", "clipboard-write"],
});

test("[IN-10] an administrator sets up OpenID Connect with its rules", async ({ page }) => {
  const sso = ssoState();
  const asked = await serve(page, { sso });
  await open(page, "/");
  await page.getByRole("link", { name: "Settings", exact: true }).click();
  await page.getByRole("link", { name: "Set up single sign-on" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Single sign-on" })).toBeVisible();
  await expect(page.getByText("No identity provider yet")).toBeVisible();
  await expectNoSeriousIssues(page, "the single sign-on settings without a provider");

  await page.getByLabel("Issuer").fill("https://login.example.com/realms/acme");
  await page.getByLabel("Client ID").fill("tlo");
  await page.getByLabel("New client secret").fill(SECRET);
  const first = page.getByRole("group", { name: "Rule 1" });
  await first.getByLabel("Value").fill("tlo-planners-north");
  await first.getByLabel("Site").selectOption({ label: "Depot North" });
  await first.getByLabel("Customer").selectOption({ label: "Retail chain (C-100)" });
  await page.getByRole("button", { name: "Add rule" }).click();
  const second = page.getByRole("group", { name: "Rule 2" });
  await expect(second.getByLabel("Value")).toBeFocused();
  await second.getByLabel("Value").fill("tlo-admins");
  await second.getByLabel("Role").selectOption({ label: "Administrator" });
  await expectNoSeriousIssues(page, "the filled-in provider form");
  await page.getByRole("button", { name: "Save" }).click();

  await expect(page.getByText(/^Saved\./)).toBeVisible();
  const redirect = page.getByRole("textbox", { name: "Redirect URI" });
  await expect(redirect).toHaveValue(SSO_ADDRESSES.redirect);
  await page.getByRole("button", { name: "Copy: Redirect URI" }).click();
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(SSO_ADDRESSES.redirect);
  await expect(page.getByText(/A client secret is stored/)).toBeVisible();
  await expect(page.getByRole("radio", { name: "Keep the stored secret" })).toBeChecked();
  await expectNoSeriousIssues(page, "a saved provider");

  const put = asked.find(({ method, path }) => method === "PUT" && path === "/v1/auth/oidc/config");
  expect(JSON.parse(put?.body ?? "{}")).toEqual({
    issuer: "https://login.example.com/realms/acme",
    client_id: "tlo",
    client_secret: SECRET,
    scopes: [],
    role_claim: "groups",
    rules: [
      {
        value: "tlo-planners-north",
        role: "planner",
        site_id: SSO_IDS.site,
        customer_id: SSO_IDS.retail,
      },
      { value: "tlo-admins", role: "admin", site_id: null, customer_id: null },
    ],
    // A new provider starts off, until TLO's addresses are registered at it.
    enabled: false,
  });
  await expect(page.getByText("Sign-in off")).toBeVisible();

  // Turned on once registered, and saved again: the secret is kept, never shown, never stored on
  // the device.
  await page.getByRole("switch", { name: "Allow sign-in with this provider" }).click();
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Sign-in on")).toBeVisible();
  const puts = asked.filter(({ method }) => method === "PUT");
  expect(JSON.parse(puts.at(-1)?.body ?? "{}")).not.toHaveProperty("client_secret");
  const values = await page
    .locator("input, textarea")
    .evaluateAll((controls) => controls.map((control) => (control as HTMLInputElement).value));
  expect(values).not.toContain(SECRET);
  await expect(page.getByText(SECRET)).toHaveCount(0);
  const stored = await page.evaluate(() =>
    [localStorage, sessionStorage].map((storage) => JSON.stringify(storage)).join(),
  );
  expect(stored).not.toContain(SECRET);
});

test("[IN-10] an administrator replaces OpenID Connect with SAML", async ({ page }) => {
  const sso = ssoState({ provider: "oidc" });
  const asked = await serve(page, { sso });
  await open(page, "/settings/sso");
  await expect(page.getByRole("heading", { name: "OpenID Connect" })).toBeVisible();

  await page.getByRole("button", { name: "Remove provider" }).click();
  const ask = page.getByRole("dialog", { name: "Remove the identity provider?" });
  await expectNoSeriousIssues(page, "the question before removing");
  await ask.getByRole("button", { name: "Remove provider" }).click();
  await expect(page.getByText("No identity provider yet")).toBeVisible();

  await page.getByRole("radio", { name: "SAML 2.0" }).click();
  await page.getByLabel("Metadata address").fill("https://idp.example.com/saml/metadata");
  await page.getByLabel("Groups attribute").fill("memberOf");
  await page.getByRole("group", { name: "Rule 1" }).getByLabel("Value").fill("TLO Planners");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("heading", { name: "SAML 2.0" })).toBeVisible();
  await expect(
    page.getByRole("textbox", { name: "Entity ID of TLO (metadata address)" }),
  ).toHaveValue(SSO_ADDRESSES.entity);
  await expect(page.getByRole("textbox", { name: "ACS URL (reply URL)" })).toHaveValue(
    SSO_ADDRESSES.acs,
  );
  await expect(page.getByRole("list", { name: "Signing certificates" })).toBeVisible();
  await expectNoSeriousIssues(page, "a saved SAML provider");
  expect(asked.map(({ method, path }) => `${method} ${path}`)).toEqual(
    expect.arrayContaining(["DELETE /v1/auth/oidc/config", "PUT /v1/auth/saml/config"]),
  );
});
