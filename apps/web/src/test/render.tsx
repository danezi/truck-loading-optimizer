import { render } from "@testing-library/react";
import { createMemoryRouter, type RouteObject } from "react-router";
import { RouterProvider } from "react-router/dom";

import { createApiClient } from "../api/client";
import { AppProviders, createQueryClient } from "../app/AppProviders";
import { loadedRoutes } from "../app/routes";
import { createI18n, type Language } from "../i18n";
import { RESOURCES } from "../i18n/resources";
import { createPreferences } from "../stores/preferences";
import { createSession, type Account } from "../stores/session";
import { createWorkspace } from "../stores/workspace";
import { json, server } from "./plans";
import { ADMIN } from "./account";

/** Options of {@link renderApp}. */
export interface RenderAppOptions {
  /** Start address. */
  path?: string;
  /** Start language. */
  language?: Language;
  /** Answers of the stub server. */
  fetch?: typeof globalThis.fetch;
  /** Who is signed in: an administrator unless said otherwise, `null` for nobody. */
  account?: Account | null;
  /** Another route table, e.g. one with screens that load slowly or fail. */
  routes?: RouteObject[];
}

// Every screen loaded up front: a test sees its first screen in the first render.
const ROUTES = await loadedRoutes();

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
  const session = createSession();
  const account = options.account === undefined ? ADMIN : options.account;
  if (account !== null) {
    session.getState().start("token-1", account);
  }
  const services = {
    preferences: createPreferences(language),
    workspace: createWorkspace(),
    session,
    api: createApiClient({
      baseUrl: "http://api.test",
      fetch: options.fetch ?? healthyFetch,
      token: () => session.getState().token,
      onRefused: (token) => {
        session.getState().expire(token);
      },
    }),
  };
  const router = createMemoryRouter(options.routes ?? ROUTES, {
    initialEntries: [options.path ?? "/"],
  });
  const queryClient = createQueryClient();
  const result = render(
    <AppProviders
      services={services}
      i18n={createI18n(language, RESOURCES)}
      queryClient={queryClient}
    >
      <RouterProvider router={router} />
    </AppProviders>,
  );
  return { ...result, services, router, queryClient };
}
