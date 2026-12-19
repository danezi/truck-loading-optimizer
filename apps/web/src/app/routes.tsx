import type { RouteObject } from "react-router";

import { ArticlePage, NewArticlePage } from "../features/articles/ArticlePage";
import { ArticlesPage } from "../features/articles/ArticlesPage";
import { FleetPage } from "../features/fleet/FleetPage";
import { NewVehiclePage } from "../features/fleet/NewVehiclePage";
import { VehiclePage } from "../features/fleet/VehiclePage";
import { ListPage, NewListPage } from "../features/lists/ListPage";
import { ListsPage } from "../features/lists/ListsPage";
import { DockPage } from "../features/plan/DockPage";
import { PlanPage } from "../features/plan/PlanPage";
import { RentalPage } from "../features/rental/RentalPage";
import { NotFoundPage } from "../pages/NotFoundPage";
import { PlansPage } from "../pages/PlansPage";
import { SettingsPage } from "../pages/SettingsPage";
import { Layout } from "./Layout";
import { SessionGate, SignOut } from "./SessionGate";
import { Shell } from "./Shell";

/** The routes of the app; the browser router and the tests use the same table. */
export const ROUTES: RouteObject[] = [
  {
    element: <Shell />,
    children: [
      {
        element: <SessionGate />,
        children: [
          { path: "plans/:planId", element: <PlanPage /> },
          // The loading bay: one step at a time on a tablet (ER-01, ADR-0044).
          { path: "plans/:planId/dock", element: <DockPage /> },
          // A private user loading a rented van: the same screen in everyday words (ADR-0045).
          { path: "rent/plans/:planId", element: <DockPage mode="rental" /> },
          {
            element: <Layout />,
            children: [
              { index: true, element: <PlansPage /> },
              { path: "rent", element: <RentalPage /> },
              { path: "lists", element: <ListsPage /> },
              { path: "lists/new", element: <NewListPage /> },
              { path: "lists/:listId", element: <ListPage /> },
              { path: "fleet", element: <FleetPage /> },
              { path: "fleet/new", element: <NewVehiclePage /> },
              { path: "fleet/:vehicleId", element: <VehiclePage /> },
              { path: "articles", element: <ArticlesPage /> },
              { path: "articles/new", element: <NewArticlePage /> },
              { path: "articles/:articleId", element: <ArticlePage /> },
            ],
          },
        ],
      },
      {
        element: <Layout />,
        children: [
          { path: "settings", element: <SettingsPage /> },
          { path: "sign-out", element: <SignOut /> },
          { path: "*", element: <NotFoundPage /> },
        ],
      },
    ],
  },
];
