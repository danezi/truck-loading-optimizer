import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter } from "react-router";
import { RouterProvider } from "react-router/dom";

import { createApiClient } from "./api/client";
import { AppProviders, createQueryClient } from "./app/AppProviders";
import { ROUTES } from "./app/routes";
import { createI18n, initialLanguage } from "./i18n";
import { browserStorage, createPreferences, storedLanguage } from "./stores/preferences";
import { createWorkspace } from "./stores/workspace";
import "./styles/index.css";

const rootElement = document.getElementById("root");
if (rootElement === null) {
  throw new Error("Missing #root element in index.html");
}

const language = initialLanguage(storedLanguage(browserStorage()), navigator.languages);
const services = {
  preferences: createPreferences(language),
  workspace: createWorkspace(),
  // The API is served under /api by the web server (VITE_API_URL overrides it in development).
  api: createApiClient({ baseUrl: import.meta.env.VITE_API_URL ?? "/api" }),
};

createRoot(rootElement).render(
  <StrictMode>
    <AppProviders services={services} i18n={createI18n(language)} queryClient={createQueryClient()}>
      <RouterProvider router={createBrowserRouter(ROUTES)} />
    </AppProviders>
  </StrictMode>,
);
