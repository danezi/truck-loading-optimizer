/** Storybook of the design system (plan step P1.35, ADR-0035). It reuses the app's Vite config. */
import type { StorybookConfig } from "@storybook/react-vite";

const config: StorybookConfig = {
  framework: "@storybook/react-vite",
  stories: ["../src/**/*.stories.tsx"],
  addons: ["@storybook/addon-docs", "@storybook/addon-a11y"],
  // No usage data. The scripts also pass --disable-telemetry, which covers errors raised before
  // this file is read. The development interface may still fetch Storybook's public news feed.
  core: { disableTelemetry: true },
};

export default config;
