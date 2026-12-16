import { render } from "@testing-library/react";
import { createMemoryRouter } from "react-router";
import { RouterProvider } from "react-router/dom";

import { createApiClient } from "../api/client";
import { AppProviders, createQueryClient } from "../app/AppProviders";
import { ROUTES } from "../app/routes";
import { createI18n, type Language } from "../i18n";
import { createPreferences } from "../stores/preferences";
import { createWorkspace } from "../stores/workspace";
import { json, server } from "./plans";

/** Options of {@link renderApp}. */
export interface RenderAppOptions {
  /** Start address. */
  path?: string;
  /** Start language. */
  language?: Language;
  /** Answers of the stub server. */
  fetch?: typeof globalThis.fetch;
}

// Nothing but `/health`, and an empty list of plans.
export const healthyFetch = server({ "/v1/plans": () => json([]) });

/**
 * Render the whole app at an address with a stub server.
 *
 * @param options - Address, language and fetch stub.
 * @returns The render result and the services used.
 */
export function renderApp(options: RenderAppOptions = {}) {
  const language = options.language ?? "en";
  const services = {
    preferences: createPreferences(language),
    workspace: createWorkspace(),
    api: createApiClient({ baseUrl: "http://api.test", fetch: options.fetch ?? healthyFetch }),
  };
  const router = createMemoryRouter(ROUTES, { initialEntries: [options.path ?? "/"] });
  const queryClient = createQueryClient();
  const result = render(
    <AppProviders services={services} i18n={createI18n(language)} queryClient={queryClient}>
      <RouterProvider router={router} />
    </AppProviders>,
  );
  return { ...result, services, router, queryClient };
}
