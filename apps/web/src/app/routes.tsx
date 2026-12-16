import type { RouteObject } from "react-router";

import { PlanPage } from "../features/plan/PlanPage";
import { NotFoundPage } from "../pages/NotFoundPage";
import { PlansPage } from "../pages/PlansPage";
import { SettingsPage } from "../pages/SettingsPage";
import { Layout } from "./Layout";
import { Shell } from "./Shell";

/** The routes of the app; the browser router and the tests use the same table. */
export const ROUTES: RouteObject[] = [
  {
    element: <Shell />,
    children: [
      { path: "plans/:planId", element: <PlanPage /> },
      {
        element: <Layout />,
        children: [
          { index: true, element: <PlansPage /> },
          { path: "settings", element: <SettingsPage /> },
          { path: "*", element: <NotFoundPage /> },
        ],
      },
    ],
  },
];
