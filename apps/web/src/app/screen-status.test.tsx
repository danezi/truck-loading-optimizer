import { act, fireEvent, screen } from "@testing-library/react";
import type { RouteObject } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import { renderApp } from "../test/render";
import { isLoadFailure, ScreenLoading, ScreenProblem } from "./ScreenStatus";
import { Shell } from "./Shell";

const CHUNK_LOST = new TypeError(
  "Failed to fetch dynamically imported module: http://localhost/assets/FleetPage-x.js",
);

/**
 * A promise settled from outside.
 *
 * @returns The promise and its resolve function.
 */
function deferred<T>() {
  let resolve: (value: T) => void = () => undefined;
  const promise = new Promise<T>((done) => {
    resolve = done;
  });
  return { promise, resolve };
}

/**
 * The shell as the app has it, around test screens.
 *
 * @param children - The screens.
 * @returns A route table.
 */
function shellWith(children: RouteObject[]): RouteObject[] {
  return [
    {
      element: <Shell />,
      HydrateFallback: ScreenLoading,
      children: [{ errorElement: <ScreenProblem />, children }],
    },
  ];
}

const home: RouteObject = { index: true, element: <h1>Home</h1> };

afterEach(() => {
  vi.restoreAllMocks();
});

describe("screens loaded on demand", () => {
  it("knows the browsers' wordings of a screen that could not be fetched", () => {
    expect(isLoadFailure(CHUNK_LOST)).toBe(true);
    expect(isLoadFailure(new TypeError("Importing a module script failed."))).toBe(true);
    expect(isLoadFailure(new TypeError("error loading dynamically imported module"))).toBe(true);
    expect(isLoadFailure(new TypeError("x is undefined"))).toBe(false);
    expect(isLoadFailure(new Error("Failed to fetch dynamically imported module"))).toBe(false);
  });

  it("says that a screen could not be loaded, and loads it on Try again", async () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    const lazy = vi
      .fn<() => Promise<{ element: React.ReactNode }>>()
      .mockRejectedValueOnce(CHUNK_LOST)
      .mockResolvedValueOnce({ element: <h1>Fleet</h1> });
    renderApp({ path: "/fleet", routes: shellWith([home, { path: "fleet", lazy }]) });
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("This screen could not be loaded");
    expect(screen.getByRole("link", { name: "Go to load plans" }).getAttribute("href")).toBe("/");
    // Still the app's frame: the way to other screens stays.
    expect(screen.getByRole("link", { name: "Skip to the content" })).toBeDefined();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Fleet" })).toBeDefined();
    expect(lazy).toHaveBeenCalledTimes(2);
  });

  it("shows a translated error for a screen that fails in another way", async () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    function Broken(): never {
      throw new Error("bug");
    }
    renderApp({
      path: "/broken",
      language: "de",
      routes: shellWith([home, { path: "broken", element: <Broken /> }]),
    });
    expect((await screen.findByRole("alert")).textContent).toContain(
      "In dieser Ansicht ist ein Fehler aufgetreten",
    );
    expect(screen.getByRole("button", { name: "Erneut versuchen" })).toBeDefined();
  });

  it("shows the frame as loading when the app opens at a screen still on its way", async () => {
    const screenCode = deferred<{ element: React.ReactNode }>();
    renderApp({
      path: "/slow",
      routes: shellWith([home, { path: "slow", lazy: () => screenCode.promise }]),
    });
    expect(screen.getByRole("status").textContent).toBe("Loading…");
    expect(screen.getByRole("main").getAttribute("aria-busy")).toBe("true");
    await act(async () => {
      screenCode.resolve({ element: <h1>Slow</h1> });
      await screenCode.promise;
    });
    expect(await screen.findByRole("heading", { level: 1, name: "Slow" })).toBeDefined();
  });

  it("shows a bar while the next screen loads, only when it takes a moment", async () => {
    const screenCode = deferred<{ element: React.ReactNode }>();
    const { router } = renderApp({
      path: "/",
      routes: shellWith([home, { path: "slow", lazy: () => screenCode.promise }]),
    });
    expect(await screen.findByRole("heading", { level: 1, name: "Home" })).toBeDefined();
    // The navigation stays pending until the screen's code arrives.
    await act(async () => {
      void router.navigate("/slow");
      await Promise.resolve();
    });
    expect(screen.queryByRole("progressbar")).toBeNull();
    expect((await screen.findByRole("progressbar", { name: "Loading…" })).isConnected).toBe(true);
    await act(async () => {
      screenCode.resolve({ element: <h1>Slow</h1> });
      await screenCode.promise;
    });
    expect(await screen.findByRole("heading", { level: 1, name: "Slow" })).toBeDefined();
    expect(screen.queryByRole("progressbar")).toBeNull();
  });
});
