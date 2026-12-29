import { expect, test, type BrowserContext, type Page } from "@playwright/test";

import { open, pictureReady, PLAN, serve, signIn } from "./server.ts";

// The loading bay's tablet (ADR-0044) with the service worker on: the other specs block it, so
// that a cached file never hides a change (playwright.config.ts).
const COUNT = (PLAN as unknown as { plan: { placements: unknown[] } }).plan.placements.length;
test.use({ serviceWorkers: "allow", hasTouch: true, viewport: { width: 1180, height: 820 } });

const item = (rank: number) => `Item ${String(rank)} of ${String(COUNT)}`;

// Open the dock online, wait until the worker answers for the page, then cut the network.
async function dockOffline(page: Page, context: BrowserContext): Promise<void> {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await serve(page);
  await open(page, `/plans/${PLAN.id}/dock`);
  await expect
    .poll(() => page.evaluate(() => navigator.serviceWorker.controller !== null))
    .toBe(true);
  // Online, a page comes from the network, not from the cache.
  const online = await page.reload();
  expect(online?.headers()["x-tlo-source"]).toBeUndefined();
  await signIn(page);
  await context.setOffline(true);
  await expect(page.getByText("No network")).toBeVisible();
  await expect(page.getByText(item(1))).toBeVisible();
}

test.describe("[NF-04] offline at the dock", () => {
  test("the 3D steps, the plan and a reload work without a network; no API answer is stored", async ({
    page,
    context,
  }) => {
    await dockOffline(page, context);
    await pictureReady(page);
    // A few steps with the 3D picture: drawing it without a graphics card takes seconds a step.
    for (let rank = 2; rank <= 4; rank += 1) {
      await page.getByRole("button", { name: "Next" }).tap();
      await expect(page.getByText(item(rank))).toBeVisible();
    }

    // To the plan and back: the plan is kept in the page's memory.
    await page.getByRole("link", { name: "Plan", exact: true }).tap();
    await expect(page.getByRole("heading", { level: 1, name: "Tour 118" })).toBeVisible();
    await page.goBack();
    // Coming back mounts the dock and its 3D picture again; without a graphics card on the CI
    // runner that can take longer than the default wait.
    await expect(page.getByText(item(4))).toBeVisible({ timeout: 45_000 });

    // A reload opens the app from the cache, not the browser's error page. The session lives in
    // memory only (ADR-0038): the sign-in form comes back and says what is missing.
    const offline = await page.reload();
    expect(offline?.headers()["x-tlo-source"]).toBe("offline-copy");
    await expect(page.getByRole("heading", { level: 1, name: "Sign in" })).toBeVisible();
    await expect(page.getByText("Signing in needs the network.")).toBeVisible();

    // Only the app's own files are on the device, in the app's own caches: nothing else.
    const stored = await page.evaluate(async () => {
      const found: { cache: string; path: string }[] = [];
      for (const cache of await caches.keys()) {
        for (const request of await (await caches.open(cache)).keys()) {
          found.push({ cache, path: new URL(request.url).pathname });
        }
      }
      return found;
    });
    expect(stored.map(({ path }) => path)).toContain("/index.html");
    const STATIC =
      /^\/(index\.html|theme-init\.js|manifest\.webmanifest|assets\/[\w.-]+|icons\/[\w.-]+)$/;
    expect(
      stored.filter(({ cache, path }) => !cache.startsWith("tlo-shell-") || !STATIC.test(path)),
    ).toEqual([]);
  });

  test("every step to the end, without a network", async ({ page, context }) => {
    // Without WebGL the dock shows its drawing (LoadView): fast enough to walk all the steps.
    await page.addInitScript(() => {
      const canvas = HTMLCanvasElement.prototype;
      const original = Object.getOwnPropertyDescriptor(canvas, "getContext")?.value as (
        this: HTMLCanvasElement,
        ...args: unknown[]
      ) => unknown;
      Object.defineProperty(canvas, "getContext", {
        value(this: HTMLCanvasElement, type: string, ...rest: unknown[]): unknown {
          return type === "webgl2" ? null : original.call(this, type, ...rest);
        },
      });
    });
    await dockOffline(page, context);
    for (let rank = 2; rank <= COUNT; rank += 1) {
      await page.getByRole("button", { name: "Next" }).tap();
      await expect(page.getByText(item(rank))).toBeVisible();
    }
    await page.getByRole("button", { name: "Done" }).tap();
    await expect(page.getByText(`All ${String(COUNT)} items are loaded`).first()).toBeVisible();
  });
});
