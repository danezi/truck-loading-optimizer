import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { renderApp } from "../test/render";
import { json, PLAN, PLAN_PAGE, PLAN_PATH, server } from "../test/plans";
import { isShortcut, shortcutText } from "./commands";

const plan = server({ [PLAN_PATH]: () => json(PLAN), "/v1/plans": () => json([]) });

function wideWindow() {
  vi.spyOn(window, "matchMedia").mockImplementation(
    (media) =>
      ({
        matches: media.includes("min-width"),
        media,
        addEventListener: () => undefined,
        removeEventListener: () => undefined,
      }) as unknown as MediaQueryList,
  );
}

afterEach(() => {
  vi.restoreAllMocks();
});

const press = (key: string, modifiers: KeyboardEventInit = {}) =>
  fireEvent.keyDown(window, { key, ctrlKey: true, ...modifiers });

describe("[ER-04] command palette", () => {
  it("opens with Ctrl+K and Cmd+K, finds a command and runs it with Enter", async () => {
    const { router, services } = renderApp();
    press("k");
    const search = screen.getByRole("combobox");
    fireEvent.change(search, { target: { value: "sett" } });
    expect(screen.getAllByRole("option")).toHaveLength(1);
    fireEvent.keyDown(search, { key: "Enter" });
    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/settings");
    });
    expect(screen.queryByRole("dialog")).toBeNull();

    press("k", { ctrlKey: false, metaKey: true });
    fireEvent.change(screen.getByRole("combobox", { name: "What do you want to do?" }), {
      target: { value: "theme dark" },
    });
    fireEvent.click(screen.getByRole("option", { name: "Theme: Dark" }));
    expect(services.preferences.getState().theme).toBe("dark");
  });

  it("moves with the arrow keys, round the ends, and says when nothing matches", () => {
    renderApp({ language: "fr" });
    press("k");
    const search = screen.getByRole("combobox");
    const active = () =>
      document.getElementById(search.getAttribute("aria-activedescendant") ?? "")?.textContent;
    // Without accents and capitals.
    fireEvent.change(search, { target: { value: "parametres" } });
    expect(active()).toBe("Paramètres");
    fireEvent.change(search, { target: { value: "langue" } });
    expect(active()).toBe("English");
    fireEvent.keyDown(search, { key: "ArrowUp" });
    expect(active()).toBe("Français");
    fireEvent.keyDown(search, { key: "ArrowDown" });
    expect(active()).toBe("English");
    fireEvent.change(search, { target: { value: "xyz" } });
    expect(screen.queryAllByRole("option")).toHaveLength(0);
    expect(screen.getByText("Aucune commande ne correspond.")).toBeDefined();
    fireEvent.keyDown(search, { key: "Enter" });
    expect(screen.getByRole("combobox")).toBeDefined();
  });

  it("moves the focus to the page after navigation", async () => {
    renderApp();
    fireEvent.click(screen.getByRole("link", { name: "Settings" }));
    expect(await screen.findByRole("heading", { name: "Settings" })).toBeDefined();
    expect(document.activeElement).toBe(screen.getByRole("main"));
  });
});

describe("[ER-04] shortcuts", () => {
  const event = (init: KeyboardEventInit) => new KeyboardEvent("keydown", init);

  it("needs Ctrl or Cmd, never a letter alone (WCAG 2.1.4)", () => {
    expect(isShortcut(event({ key: "b" }), { key: "b" })).toBe(false);
    expect(isShortcut(event({ key: "B", ctrlKey: true }), { key: "b" })).toBe(true);
    expect(isShortcut(event({ key: "b", ctrlKey: true, shiftKey: true }), { key: "b" })).toBe(
      false,
    );
    expect(isShortcut(event({ key: "b", ctrlKey: true, altKey: true }), { key: "b" })).toBe(false);
    // Option+B types another character on a Mac.
    const option = event({ key: "∫", code: "KeyB", metaKey: true, altKey: true });
    expect(isShortcut(option, { key: "b", alt: true })).toBe(true);
  });

  it("is written as on the user's keyboard", () => {
    const shortcut = { key: "b", alt: true };
    expect(shortcutText(shortcut, "Strg", "Mozilla/5.0 (Windows NT 10.0)")).toBe("Strg Alt B");
    expect(shortcutText(shortcut, "Strg", "Mozilla/5.0 (Macintosh; Intel Mac OS X)")).toBe("⌥ ⌘ B");
  });
});

describe("[ER-04] workspace panels", () => {
  it("hides, shows and resizes the panels from the keyboard and remembers it", async () => {
    wideWindow();
    const { services } = renderApp({ path: PLAN_PAGE, fetch: plan });
    expect(await screen.findByRole("heading", { level: 1, name: "Tour 118" })).toBeDefined();
    expect(screen.getByRole("complementary", { name: "Load list" })).toBeDefined();
    press("b");
    expect(screen.queryByRole("complementary", { name: "Load list" })).toBeNull();
    press("b", { altKey: true });
    expect(screen.queryByRole("complementary", { name: "Details" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Show the load list" }));
    const grip = screen.getByRole("separator", { name: "Width of the load list" });
    const width = () => services.workspace.getState().left.width;
    expect(width()).toBe(296);
    fireEvent.keyDown(grip, { key: "Home" });
    expect(width()).toBe(240);
    fireEvent.keyDown(grip, { key: "ArrowRight" });
    expect(width()).toBe(256);
    // jsdom's window is 1024 px wide: a panel takes at most a quarter of it.
    fireEvent.keyDown(grip, { key: "End" });
    expect(width()).toBe(256);
    expect(localStorage.getItem("tlo.workspace")).toContain("256");
    press("k");
    fireEvent.click(screen.getByRole("option", { name: "View: Reset the panels" }));
    expect(services.workspace.getState().right.open).toBe(true);
    expect(width()).toBe(296);
  });

  it("shows the parts as tabs on a narrow screen", async () => {
    renderApp({ path: PLAN_PAGE, fetch: plan });
    expect(await screen.findByRole("heading", { level: 1, name: "Tour 118" })).toBeDefined();
    expect(screen.getByRole("tab", { name: "View" }).getAttribute("aria-selected")).toBe("true");
    press("b");
    expect(screen.getByRole("tab", { name: "Load list" }).getAttribute("aria-selected")).toBe(
      "true",
    );
    expect(screen.getByRole("button", { name: /Drinks, Euro pallet/ })).toBeDefined();
  });

  it("ignores damaged stored widths", () => {
    localStorage.setItem(
      "tlo.workspace",
      JSON.stringify({ state: { left: { open: "yes", width: 99999 }, right: 3 }, version: 1 }),
    );
    const { services } = renderApp();
    const { left, right } = services.workspace.getState();
    expect(left).toEqual({ open: true, width: 480 });
    expect(right).toEqual({ open: true, width: 304 });
    act(() => {
      services.workspace.getState().setWidth("right", -5);
    });
    expect(services.workspace.getState().right.width).toBe(240);
  });
});
