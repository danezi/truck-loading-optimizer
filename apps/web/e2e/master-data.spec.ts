import { expect, test, type Page } from "@playwright/test";

import { DATA, open, serve, signIn, USER } from "./server.ts";

async function importFile(page: Page, name: string, content: string): Promise<void> {
  await page.getByRole("button", { name: "Import a file" }).click();
  await page.getByLabel("CSV or Excel file").setInputFiles({
    name,
    mimeType: "text/csv",
    buffer: Buffer.from(content),
  });
  await page.getByRole("button", { name: "Import", exact: true }).click();
}

test("[SE-02] a user signs in, works in the same session and signs out", async ({ page }) => {
  const asked = await serve(page);
  await page.goto("/lists");
  await page.getByLabel("Company number").fill(USER.company);
  await page.getByLabel("User name").fill(USER.login);
  await page.getByLabel("Password", { exact: true }).fill("a wrong password");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByText("Company number, user name or password is wrong")).toBeVisible();
  await signIn(page);

  // The address that was opened, and every other page, in one session.
  await expect(page).toHaveURL(/\/lists$/);
  const navigation = page.getByRole("navigation");
  for (const name of ["Fleet", "Articles", "Load plans", "Load lists"]) {
    await navigation.getByRole("link", { name, exact: true }).click();
    await expect(page.getByRole("heading", { level: 1, name })).toBeVisible();
  }
  expect(asked.filter(({ path }) => path === "/v1/auth/login")).toHaveLength(2);
  // Nothing on the device could be used to act for the user.
  const stored = await page.evaluate(
    () =>
      [localStorage, sessionStorage].map((storage) => JSON.stringify(storage)).join() +
      document.cookie,
  );
  expect(stored).not.toMatch(/token-of|correct horse|planner/);

  await page.getByRole("link", { name: "Sign out" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Sign in" })).toBeVisible();
  await expect.poll(() => asked.some(({ path }) => path === "/v1/auth/logout")).toBe(true);
  await page.goBack();
  await expect(page.getByRole("heading", { level: 1, name: "Sign in" })).toBeVisible();
  await expect(page.getByLabel("Company number")).toHaveValue(USER.company);
});

test("[SE-02] a session that ends in the middle of the work loses nothing", async ({ page }) => {
  await serve(page);
  await open(page, "/articles/new");
  await page.getByLabel("Name", { exact: true }).fill("Cable drum");
  await serve(page, { ended: true });
  for (const [label, value] of Object.entries({
    "Article number": "CD-1",
    Length: "80",
    Width: "80",
    Height: "60",
    Weight: "145",
  })) {
    await page.getByLabel(label, { exact: true }).fill(value);
  }
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Your session has ended")).toBeVisible();
  await expect(page.getByLabel("Password", { exact: true })).toBeFocused();
  // The hidden page is still guarded.
  await page.getByRole("link", { name: "Settings" }).click();
  await page.getByRole("button", { name: "Stay here" }).click();
  const asked = await serve(page);
  await page.getByLabel("Password", { exact: true }).fill(USER.password);
  await page.keyboard.press("Enter");
  await expect(page.getByLabel("Name", { exact: true })).toHaveValue("Cable drum");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Saved", { exact: true })).toBeVisible();
  const saved = asked.find((r) => r.method === "POST" && r.path === "/v1/articles");
  expect(JSON.parse(saved?.body ?? "null")).toMatchObject({ designation: "Cable drum" });
});

test("[LI-01] a user creates a load list and imports a CSV file", async ({ page }) => {
  const asked = await serve(page);
  await open(page, "/lists");
  await page.getByRole("link", { name: "New load list" }).click();
  await importFile(page, "Tour 121.csv", DATA.files.tour.content);
  const lines = page.getByRole("list", { name: "Lines" });
  await expect(lines.getByRole("listitem")).toHaveCount(4);
  await expect(page.getByText("Data complete, no problems found.")).toBeVisible();
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Saved", { exact: true })).toBeVisible();
  await expect(page).toHaveURL(/\/lists$/);

  const saved = asked.find((r) => r.method === "POST" && r.path === "/v1/load-lists");
  const { load_list } = DATA.files.tour.answer as {
    load_list: { stops: readonly { id: string }[] };
  };
  const stops = load_list.stops.map((stop) => ({ ...stop, name: stop.id }));
  expect(JSON.parse(saved?.body ?? "null")).toEqual({ ...load_list, stops, name: "Tour 121" });
});

test("[SA-05] suspicious data is shown before any calculation, with a fix", async ({ page }) => {
  const asked = await serve(page);
  await open(page, "/lists/new");
  await importFile(page, "removal.csv", DATA.files.removal.content);
  const findings = page.getByRole("region", { name: "Check the data" });
  await expect(findings.getByText("Size missing (1)")).toBeVisible();
  await expect(findings.getByText("Size and weight do not go together (1)")).toBeVisible();
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText(/Not saved. Findings to fix first: 1/)).toBeVisible();
  expect(asked.some((r) => r.method === "POST" && r.path === "/v1/load-lists")).toBe(false);

  // From the finding straight to the field, with the keyboard alone.
  await findings.getByRole("button", { name: "Enter the size: Washing machine" }).focus();
  await page.keyboard.press("Enter");
  const dialog = page.getByRole("dialog", { name: "Edit Washing machine" });
  await expect(dialog.getByLabel("Length", { exact: true })).toBeFocused();
  for (const value of ["60", "55", "85"]) {
    await page.keyboard.type(value);
    await page.keyboard.press("Tab");
  }
  await dialog.getByRole("button", { name: "Apply" }).click();
  await expect(findings.getByText("Size missing (1)")).toHaveCount(0);
  // The finding took its button with it: the focus stays with the findings.
  await expect(page.locator(":focus")).toContainText("Check the data");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Saved", { exact: true })).toBeVisible();
  const saved = asked.find((r) => r.method === "POST" && r.path === "/v1/load-lists");
  const { lines } = JSON.parse(saved?.body ?? "null") as { lines: unknown[] };
  expect(lines[0]).toMatchObject({
    id: "L2",
    article: { shape: { size: { length_cm: 60, width_cm: 55, height_cm: 85 } } },
  });
});

test("[FL-08, LO-09] a catalogue model is copied only with its sources in view", async ({
  page,
}) => {
  const asked = await serve(page);
  await open(page, "/fleet");
  await page.getByRole("link", { name: "New vehicle" }).click();
  await page
    .getByText(/All values with their sources/)
    .first()
    .click();
  const row = page.getByRole("row", { name: /^Inner length/ });
  await expect(row.getByText("Unverified")).toBeVisible();
  await expect(row.getByRole("link")).toHaveAttribute("rel", "noreferrer");
  await page.getByRole("link", { name: "Use this model: 20' general purpose container" }).click();
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Check the values and confirm, or enter your own.")).toBeVisible();
  await page.getByLabel(/I have compared these values/).click();
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Saved", { exact: true })).toBeVisible();
  const copy = asked.find((r) => r.path === "/v1/vehicles/from-catalogue");
  expect(JSON.parse(copy?.body ?? "null")).toMatchObject({ accept_unverified: true });
});
