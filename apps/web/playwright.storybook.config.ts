import { defineConfig, devices } from "@playwright/test";

const PORT = 6007;

/**
 * Accessibility checks of the design system: every story of the static Storybook build, in both
 * themes. Run through `pnpm storybook:test`, which builds Storybook first.
 */
export default defineConfig({
  testDir: "storybook-tests",
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  reporter: process.env.CI ? [["github"], ["html", { open: "never" }]] : "dot",
  // Without a graphics card the processor draws the 3D view of the plan story, beside other tests.
  timeout: 90_000,
  use: {
    ...devices["Desktop Chrome"],
    baseURL: `http://127.0.0.1:${String(PORT)}`,
    // Animations end at once, so axe never measures a half-faded colour.
    contextOptions: { reducedMotion: "reduce" },
  },
  webServer: {
    command: `pnpm exec vite preview --outDir storybook-static --host 127.0.0.1 --port ${String(PORT)} --strictPort`,
    url: `http://127.0.0.1:${String(PORT)}/index.json`,
    reuseExistingServer: !process.env.CI,
  },
});
