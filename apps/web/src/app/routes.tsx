import type { RouteObject } from "react-router";

import { NotFoundPage } from "../pages/NotFoundPage";
import { PlansPage } from "../pages/PlansPage";
import { Layout } from "./Layout";
import { ScreenLoading, ScreenProblem } from "./ScreenStatus";
import { SessionGate, SignOut } from "./SessionGate";
import { Shell } from "./Shell";
import { SsoCallback } from "./SsoCallback";

// The feature screens are loaded when first opened (NF-02, ADR-0047): the first screen needs none
// of them, and on a phone their code alone blocked the page for most of a second. The service
// worker keeps every chunk, so they open offline as well (ADR-0046).
const articlePages = () => import("../features/articles/ArticlePage");
const listPages = () => import("../features/lists/ListPage");
const dockPage = () => import("../features/plan/DockPage");
const integrationPages = () => import("../features/integrations/IntegrationsPage");

/** The routes of the app; the browser router and the tests use the same table. */
export const ROUTES: RouteObject[] = [
  {
    element: <Shell />,
    // Opening the app at a screen whose code is still on its way (ADR-0047).
    HydrateFallback: ScreenLoading,
    children: [
      {
        // A screen that cannot load or fails shows its error inside the shell, translated.
        errorElement: <ScreenProblem />,
        children: [
          {
            element: <SessionGate />,
            children: [
              {
                path: "plans/:planId",
                lazy: async () => ({
                  Component: (await import("../features/plan/PlanPage")).PlanPage,
                }),
              },
              // The loading bay: one step at a time on a tablet (ER-01, ADR-0044).
              {
                path: "plans/:planId/dock",
                lazy: async () => ({ Component: (await dockPage()).DockPage }),
              },
              // A private user loading a rented van: the same screen in everyday words (ADR-0045).
              {
                path: "rent/plans/:planId",
                lazy: async () => {
                  const { DockPage } = await dockPage();
                  return { element: <DockPage mode="rental" /> };
                },
              },
              {
                element: <Layout />,
                children: [
                  { index: true, element: <PlansPage /> },
                  // A planner computes a new plan from a load list and a vehicle (P1.51).
                  {
                    path: "plans/new",
                    lazy: async () => ({
                      Component: (await import("../features/plan/NewPlanPage")).NewPlanPage,
                    }),
                  },
                  // A planner splits a load list over several fleet vehicles (P2.27).
                  {
                    path: "plans/split",
                    lazy: async () => ({
                      Component: (await import("../features/split/SplitPage")).SplitPage,
                    }),
                  },
                  // A planner compares variants of one plan (P2.28).
                  {
                    path: "plans/variants",
                    lazy: async () => ({
                      Component: (await import("../features/variants/VariantsPage")).VariantsPage,
                    }),
                  },
                  {
                    path: "rent",
                    lazy: async () => ({
                      Component: (await import("../features/rental/RentalPage")).RentalPage,
                    }),
                  },
                  {
                    path: "lists",
                    lazy: async () => ({
                      Component: (await import("../features/lists/ListsPage")).ListsPage,
                    }),
                  },
                  {
                    path: "lists/new",
                    lazy: async () => ({ Component: (await listPages()).NewListPage }),
                  },
                  {
                    path: "lists/:listId",
                    lazy: async () => ({ Component: (await listPages()).ListPage }),
                  },
                  {
                    path: "fleet",
                    lazy: async () => ({
                      Component: (await import("../features/fleet/FleetPage")).FleetPage,
                    }),
                  },
                  {
                    path: "fleet/new",
                    lazy: async () => ({
                      Component: (await import("../features/fleet/NewVehiclePage")).NewVehiclePage,
                    }),
                  },
                  {
                    path: "fleet/:vehicleId",
                    lazy: async () => ({
                      Component: (await import("../features/fleet/VehiclePage")).VehiclePage,
                    }),
                  },
                  {
                    path: "articles",
                    lazy: async () => ({
                      Component: (await import("../features/articles/ArticlesPage")).ArticlesPage,
                    }),
                  },
                  {
                    path: "articles/new",
                    lazy: async () => ({ Component: (await articlePages()).NewArticlePage }),
                  },
                  {
                    path: "articles/:articleId",
                    lazy: async () => ({ Component: (await articlePages()).ArticlePage }),
                  },
                  // API keys and webhooks, for administrators of all sites (IN-01, P2.22).
                  {
                    path: "settings/integrations",
                    lazy: async () => ({ Component: (await integrationPages()).IntegrationsPage }),
                  },
                  // Single sign-on, for administrators of all sites (IN-10, P2.72).
                  {
                    path: "settings/sso",
                    lazy: async () => ({
                      Component: (await import("../features/sso/SsoPage")).SsoPage,
                    }),
                  },
                  {
                    path: "settings/integrations/webhooks/:webhookId",
                    lazy: async () => ({
                      Component: (await import("../features/integrations/WebhookPage")).WebhookPage,
                    }),
                  },
                ],
              },
            ],
          },
          {
            element: <Layout />,
            children: [
              // Language, units and theme: its form controls stay out of the start file (P1.50).
              {
                path: "settings",
                lazy: async () => ({
                  Component: (await import("../pages/SettingsPage")).SettingsPage,
                }),
              },
              { path: "sign-out", element: <SignOut /> },
              // Where the company's identity provider sends the person back (ADR-0054). Part of
              // the start file, not loaded on demand: small, and as a lazy route here the dock's
              // link to its plan stopped working offline (e2e/offline.spec.ts, NF-04).
              { path: "auth/callback", element: <SsoCallback /> },
              { path: "*", element: <NotFoundPage /> },
            ],
          },
        ],
      },
    ],
  },
];

/**
 * The same routes with every screen already loaded, for the tests and the stories: their first
 * render shows the screen at once instead of waiting for the router to fetch its code.
 *
 * @param routes - A route table whose `lazy` entries are functions.
 * @returns The table without `lazy`, each route with what its function returned.
 */
export async function loadedRoutes(routes: RouteObject[] = ROUTES): Promise<RouteObject[]> {
  return Promise.all(
    routes.map(async ({ lazy, children, ...route }) => {
      if (lazy !== undefined && typeof lazy !== "function") {
        throw new TypeError(`Route ${route.path ?? "(layout)"}: only lazy functions are supported`);
      }
      const loaded = lazy === undefined ? {} : await lazy();
      const nested = children === undefined ? {} : { children: await loadedRoutes(children) };
      return { ...route, ...loaded, ...nested } as RouteObject;
    }),
  );
}
