/** Storybook of the design system (plan step P1.35, ADR-0035). It reuses the app's Vite config. */
import type { StorybookConfig } from "@storybook/react-vite";

import { WORKER_PLUGIN } from "../pwa/plugin.ts";

const config: StorybookConfig = {
  framework: "@storybook/react-vite",
  stories: ["../src/**/*.stories.tsx"],
  addons: ["@storybook/addon-docs", "@storybook/addon-a11y"],
  // No usage data. The scripts also pass --disable-telemetry, which covers errors raised before
  // this file is read. The development interface may still fetch Storybook's public news feed.
  core: { disableTelemetry: true },
  // The app's service worker (ADR-0046) belongs to the app's build, not to the Storybook build.
  viteFinal: (vite) => ({
    ...vite,
    plugins: (vite.plugins ?? [])
      .flat()
      .filter(
        (plugin) =>
          !(
            plugin &&
            typeof plugin === "object" &&
            "name" in plugin &&
            plugin.name === WORKER_PLUGIN
          ),
      ),
  }),
};

export default config;
