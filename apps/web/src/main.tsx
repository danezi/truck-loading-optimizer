import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter } from "react-router";
import { RouterProvider } from "react-router/dom";

import { createApiClient } from "./api/client";
import { AppProviders, createQueryClient } from "./app/AppProviders";
import { ROUTES } from "./app/routes";
import { createI18n, initialLanguage, loadTranslations } from "./i18n";
import { registerServiceWorker } from "./pwa/register";
import { browserStorage, createPreferences, storedLanguage } from "./stores/preferences";
import { createSession } from "./stores/session";
import { createWorkspace } from "./stores/workspace";
import "./styles/index.css";

const rootElement = document.getElementById("root");
if (rootElement === null) {
  throw new Error("Missing #root element in index.html");
}

const language = initialLanguage(storedLanguage(browserStorage()), navigator.languages);
const session = createSession();
const services = {
  preferences: createPreferences(language),
  workspace: createWorkspace(),
  session,
  // The API is served under /api by the web server (VITE_API_URL overrides it in development).
  api: createApiClient({
    baseUrl: import.meta.env.VITE_API_URL ?? "/api",
    token: () => session.getState().token,
    onRefused: (token) => {
      session.getState().expire(token);
    },
  }),
};

const root = createRoot(rootElement);

function start(i18n: ReturnType<typeof createI18n>): void {
  root.render(
    <StrictMode>
      <AppProviders services={services} i18n={i18n} queryClient={createQueryClient()}>
        <RouterProvider router={createBrowserRouter(ROUTES)} />
      </AppProviders>
    </StrictMode>,
  );
}

// Only English is in this file; German and French are fetched before the first render (ADR-0049).
// If that fails, the app starts in English rather than not at all, and the browser reports why.
loadTranslations(language).then(
  (resources) => {
    start(createI18n(language, resources));
  },
  (error: unknown) => {
    reportError(error);
    services.preferences.getState().setLanguage("en");
    start(createI18n("en"));
  },
);

// The app opens offline from the next visit on (NF-04, ADR-0046). After the page has loaded: the
// worker's downloads must not slow down the first screen.
if (import.meta.env.PROD) {
  window.addEventListener("load", () => {
    registerServiceWorker(navigator.serviceWorker);
  });
}
