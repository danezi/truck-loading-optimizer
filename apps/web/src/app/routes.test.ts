import type { RouteObject } from "react-router";
import { describe, expect, it } from "vitest";

import { loadedRoutes, ROUTES } from "./routes";

/**
 * Every path of a route table with whether its screen is loaded on demand.
 *
 * @param routes - The table.
 * @returns Pairs of path and "has `lazy`", in table order.
 */
function paths(routes: RouteObject[]): [string, boolean][] {
  return routes.flatMap((route) => [
    ...(route.path === undefined
      ? []
      : [[route.path, route.lazy !== undefined] as [string, boolean]]),
    ...paths(route.children ?? []),
  ]);
}

describe("routes", () => {
  it("loads every feature screen on demand and keeps the first screens in the start file", () => {
    const table = Object.fromEntries(paths(ROUTES));
    for (const path of [
      "plans/:planId",
      "plans/new",
      "plans/:planId/dock",
      "rent/plans/:planId",
      "rent",
      "lists",
      "lists/new",
      "lists/:listId",
      "fleet",
      "fleet/new",
      "fleet/:vehicleId",
      "articles",
      "articles/new",
      "articles/:articleId",
      // Language, units and theme: not needed for the first screen (P1.50, ADR-0049).
      "settings",
    ]) {
      expect(table[path], path).toBe(true);
    }
    for (const path of ["sign-out", "*"]) {
      expect(table[path], path).toBe(false);
    }
  });

  it("gives the tests and stories the same table with every screen loaded", async () => {
    const loaded = await loadedRoutes();
    expect(paths(loaded).every(([, lazy]) => !lazy)).toBe(true);
    expect(paths(loaded).map(([path]) => path)).toEqual(paths(ROUTES).map(([path]) => path));
    // Each screen that was loaded on demand has its component now.
    const all = (routes: RouteObject[]): RouteObject[] =>
      routes.flatMap((route) => [route, ...all(route.children ?? [])]);
    for (const route of all(loaded).filter(({ path }) => path !== undefined)) {
      expect(route.Component ?? route.element, route.path).toBeDefined();
    }
  });

  it("refuses a lazy that is not a function instead of dropping the screen", async () => {
    const table = [
      { path: "x", lazy: { Component: () => Promise.resolve(() => null) } },
    ] as RouteObject[];
    await expect(loadedRoutes(table)).rejects.toThrow(/only lazy functions/);
  });
});
