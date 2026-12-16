import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { createMemoryRouter } from "react-router";
import { RouterProvider } from "react-router/dom";

import { createApiClient } from "../api/client";
import { createI18n } from "../i18n";
import { createPreferences } from "../stores/preferences";
import { createWorkspace } from "../stores/workspace";
import {
  EMPTY,
  INCOMPLETE,
  json,
  PLAN,
  PLAN_LIST,
  PLAN_PAGE,
  PLAN_PATH,
  OUTDATED,
  REFUSED,
  server,
} from "../test/plans";
import { AppProviders, createQueryClient } from "./AppProviders";
import { ROUTES } from "./routes";

interface ScreenProps {
  /** Address in the app. */
  path: string;
  /** The stub server. */
  fetch: typeof globalThis.fetch;
  /** Theme of the toolbar. */
  theme?: "light" | "dark";
}

// The whole app at an address, with a stub server.
function Screen({ path, fetch, theme = "light" }: ScreenProps) {
  const [app] = useState(() => {
    const preferences = createPreferences("en");
    preferences.setState({ theme });
    return {
      services: {
        preferences,
        workspace: createWorkspace(),
        api: createApiClient({ baseUrl: "http://api.test", fetch }),
      },
      i18n: createI18n("en"),
      queryClient: createQueryClient(),
      router: createMemoryRouter(ROUTES, { initialEntries: [path] }),
    };
  });
  return (
    <AppProviders services={app.services} i18n={app.i18n} queryClient={app.queryClient}>
      <RouterProvider router={app.router} />
    </AppProviders>
  );
}

/** Whole screens in every state, with a stub server. */
const meta: Meta<typeof Screen> = {
  title: "Screens",
  component: Screen,
  parameters: { layout: "fullscreen" },
  render: (args, { globals }) => {
    const theme = globals.theme === "dark" ? "dark" : "light";
    return <Screen key={theme} {...args} theme={theme} />;
  },
};
export default meta;

type Story = StoryObj<typeof Screen>;

const never = () => new Promise<Response>(() => undefined);
const down: typeof globalThis.fetch = () => Promise.reject(new TypeError("network down"));
const plan = (answer: unknown) => server({ [PLAN_PATH]: () => json(answer) });

export const Plan: Story = { args: { path: PLAN_PAGE, fetch: plan(PLAN) } };
export const PlanRefused: Story = { args: { path: PLAN_PAGE, fetch: plan(REFUSED) } };
export const PlanOutdated: Story = { args: { path: PLAN_PAGE, fetch: plan(OUTDATED) } };
export const PlanIncomplete: Story = { args: { path: PLAN_PAGE, fetch: plan(INCOMPLETE) } };
export const PlanEmpty: Story = { args: { path: PLAN_PAGE, fetch: plan(EMPTY) } };
export const PlanLoading: Story = {
  args: { path: PLAN_PAGE, fetch: server({ [PLAN_PATH]: never }) },
};
export const PlanNotFound: Story = { args: { path: PLAN_PAGE, fetch: server({}) } };
export const PlanOffline: Story = { args: { path: PLAN_PAGE, fetch: down } };
export const Plans: Story = {
  args: { path: "/", fetch: server({ "/v1/plans": () => json(PLAN_LIST) }) },
};
export const PlansEmpty: Story = {
  args: { path: "/", fetch: server({ "/v1/plans": () => json([]) }) },
};
export const PlansSignedOut: Story = {
  args: {
    path: "/",
    fetch: server({ "/v1/plans": () => json({ error: { message: "sign in" } }, 401) }),
  },
};
export const SettingsPage: Story = { args: { path: "/settings", fetch: server({}) } };
