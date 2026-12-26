import { expect, test } from "@playwright/test";

import { IDS, SECRETS } from "../src/test/integrations.ts";
import { expectNoSeriousIssues } from "./axe.ts";
import { open, serve } from "./server.ts";

// An administrator of all sites connects other systems from the app alone (IN-01, P2.22): keys and
// webhooks are created, rotated, revoked and disabled, and the delivery log is read and used,
// without a single call to the API by hand.

test.use({
  contextOptions: { reducedMotion: "reduce" },
  permissions: ["clipboard-read", "clipboard-write"],
});

test("[IN-01] an administrator manages API keys from the settings", async ({ page }) => {
  const asked = await serve(page);
  await open(page, "/");
  await page.getByRole("link", { name: "Settings", exact: true }).click();
  await page.getByRole("link", { name: "Manage API keys and webhooks" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Integrations" })).toBeVisible();
  const keys = page.getByRole("list", { name: "API keys" });
  await expect(keys.getByRole("listitem")).toHaveCount(2);
  await expectNoSeriousIssues(page, "the API keys");

  // A new key: its rights, then the key itself, shown once and copied.
  await page.getByRole("button", { name: "Create key" }).click();
  const form = page.getByRole("dialog", { name: "Create an API key" });
  await form.getByLabel("System").fill("Yard TMS");
  await form.getByRole("checkbox", { name: "Read load plans" }).click();
  await form.getByRole("checkbox", { name: "Compute and change load plans" }).click();
  await expectNoSeriousIssues(page, "the new key form");
  await form.getByRole("button", { name: "Create key" }).click();
  const shown = page.getByRole("dialog", { name: "Key for Yard TMS created" });
  await expect(shown.getByLabel("API key")).toHaveValue(SECRETS.key);
  await shown.getByRole("button", { name: "Copy" }).click();
  await expect(shown.getByText("Copied to the clipboard.")).toBeVisible();
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(SECRETS.key);
  await expectNoSeriousIssues(page, "a key shown once");
  await shown.getByRole("button", { name: "I have stored it" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(keys.getByText("Yard TMS")).toBeVisible();
  const create = asked.find(({ method, path }) => method === "POST" && path === "/v1/api-keys");
  expect(JSON.parse(create?.body ?? "{}")).toEqual({
    name: "Yard TMS",
    scopes: ["plans:read", "plans:write"],
    expires_in_days: 90,
  });

  // Rotation with a day of overlap, then the old key of another system revoked.
  const erp = keys.getByRole("listitem").filter({ hasText: "SAP ERP production" });
  await erp.getByRole("button", { name: "Rotate" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Rotate" }).click();
  await page.getByRole("button", { name: "I have stored it" }).click();
  await expect(keys.getByText("Replacement")).toBeVisible();
  // The old key works for one more day, may be revoked, but never rotated again.
  const old = keys.getByRole("listitem").filter({ hasText: /Replaced, stops in/ });
  await expect(old.getByRole("button", { name: "Rotate" })).toHaveCount(0);
  await expect(old.getByRole("button", { name: "Revoke" })).toBeVisible();
  const wms = keys.getByRole("listitem").filter({ hasText: "WMS warehouse 3" });
  await wms.getByRole("button", { name: "Revoke" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Revoke" }).click();
  await expect(keys.getByText("WMS warehouse 3")).toHaveCount(0);
  expect(asked.map(({ method, path }) => `${method} ${path}`)).toEqual(
    expect.arrayContaining([
      `POST /v1/api-keys/${IDS.erp}/rotate`,
      `POST /v1/api-keys/${IDS.wms}/revoke`,
    ]),
  );

  // Nothing on the device keeps a key.
  const stored = await page.evaluate(() =>
    [localStorage, sessionStorage].map((storage) => JSON.stringify(storage)).join(),
  );
  expect(stored).not.toContain(SECRETS.key);
});

test("[IN-01] an administrator manages webhooks and their deliveries", async ({ page }) => {
  const asked = await serve(page);
  await open(page, "/settings/integrations");
  await page.getByRole("tab", { name: "Webhooks" }).click();
  await expect(page).toHaveURL(/\?tab=webhooks$/);
  await expectNoSeriousIssues(page, "the webhooks");

  // A new subscription, with the secret shown once.
  await page.getByRole("button", { name: "Add webhook" }).click();
  const form = page.getByRole("dialog", { name: "Add a webhook" });
  await form.getByLabel("System").fill("Yard TMS");
  await form.getByLabel("Address").fill("https://yard.example.com/tlo");
  await form.getByRole("checkbox", { name: "Plan ready" }).click();
  await form.getByRole("button", { name: "Add webhook" }).click();
  const shown = page.getByRole("dialog", { name: "Webhook Yard TMS added" });
  await expect(shown.getByLabel("Signing secret")).toHaveValue(SECRETS.webhook);
  await shown.getByRole("button", { name: "I have stored it" }).click();
  const hooks = page.getByRole("list", { name: "Webhooks" });
  await expect(hooks.getByRole("link")).toHaveCount(2);

  // The delivery log of the production webhook: a given-up event is sent again.
  await hooks.getByRole("link", { name: /TMS production/ }).click();
  await expect(page.getByRole("heading", { level: 1, name: "TMS production" })).toBeVisible();
  const log = page.getByRole("table");
  await expect(log.getByRole("row")).toHaveCount(4);
  await expectNoSeriousIssues(page, "the delivery log");
  await log.getByRole("button", { name: /^Send again: Loading finished/ }).click();
  await expect(page.getByText(/Queued again/)).toBeVisible();
  await expect(log.getByRole("row")).toHaveCount(5);

  // A new secret, then the webhook disabled for good.
  await page.getByRole("button", { name: "New secret" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "New secret" }).click();
  await expect(page.getByRole("dialog", { name: "New secret for TMS production" })).toBeVisible();
  await page.getByRole("button", { name: "I have stored it" }).click();
  await page.getByRole("button", { name: "Disable" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Disable" }).click();
  await expect(page.getByText(/This webhook is disabled/)).toBeVisible();
  await expect(page.getByRole("button", { name: /Send again/ })).toHaveCount(0);
  await expect(page.locator(":focus")).toHaveCount(1);
  expect(asked.map(({ method, path }) => `${method} ${path}`)).toEqual(
    expect.arrayContaining([
      "POST /v1/webhooks",
      `POST /v1/webhooks/deliveries/${IDS.dead}/resend`,
      `POST /v1/webhooks/${IDS.tms}/rotate-secret`,
      `POST /v1/webhooks/${IDS.tms}/disable`,
    ]),
  );

  // Back to the list, on the webhooks tab.
  await page.getByRole("link", { name: "Integrations" }).click();
  await expect(page.getByRole("tab", { name: "Webhooks", selected: true })).toBeVisible();
});
