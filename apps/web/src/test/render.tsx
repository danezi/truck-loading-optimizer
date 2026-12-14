import { render } from "@testing-library/react";
import { createMemoryRouter } from "react-router";
import { RouterProvider } from "react-router/dom";

import { createApiClient } from "../api/client";
import { AppProviders, createQueryClient } from "../app/AppProviders";
import { ROUTES } from "../app/routes";
import { createI18n, type Language } from "../i18n";
import { createPreferences } from "../stores/preferences";

/** Options of {@link renderApp}. */
export interface RenderAppOptions {
  /** Start address. */
  path?: string;
  /** Start language. */
  language?: Language;
  /** Answers of the stub server. */
  fetch?: typeof globalThis.fetch;
}

// A fetch stub answering `/health` with version 9.9.9.
export const healthyFetch: typeof globalThis.fetch = (input) => {
  const url = input instanceof Request ? input.url : String(input);
  const body = url.endsWith("/health")
    ? { status: "ok", version: "9.9.9", components: [] }
    : { error: { message: "not found" } };
  return Promise.resolve(
    new Response(JSON.stringify(body), {
      status: url.endsWith("/health") ? 200 : 404,
      headers: { "Content-Type": "application/json" },
    }),
  );
};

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
    api: createApiClient({ baseUrl: "http://api.test", fetch: options.fetch ?? healthyFetch }),
  };
  const router = createMemoryRouter(ROUTES, { initialEntries: [options.path ?? "/"] });
  const result = render(
    <AppProviders services={services} i18n={createI18n(language)} queryClient={createQueryClient()}>
      <RouterProvider router={router} />
    </AppProviders>,
  );
  return { ...result, services, router };
}
