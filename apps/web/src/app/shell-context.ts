/** What the shell offers to the screens inside it. */
import { createContext, use } from "react";

import type { Shortcut } from "./commands";

/** Opens the command palette (Ctrl+K, Cmd+K on a Mac). */
export const PALETTE_SHORTCUT: Shortcut = { key: "k" };

/** Id of every screen's `<main>`, the target of the skip link. */
export const MAIN_ID = "main";

/** Actions of the shell. */
export interface ShellActions {
  /** Open the command palette. */
  openPalette: () => void;
}

/** Provided by the shell around every route. */
export const ShellContext = createContext<ShellActions | null>(null);

/**
 * The shell's actions.
 *
 * @returns The actions.
 * @throws {Error} If no shell is above the component.
 */
export function useShell(): ShellActions {
  const shell = use(ShellContext);
  if (shell === null) {
    throw new Error("useShell needs the shell above it");
  }
  return shell;
}
