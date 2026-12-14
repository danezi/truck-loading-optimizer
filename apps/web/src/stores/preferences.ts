/**
 * User interface preferences: language, unit system and theme (ER-03, CLAUDE.md 8c).
 *
 * UI state lives in Zustand; server data lives in TanStack Query. The preferences are kept in
 * the browser's local storage: they are not personal data beyond a display choice (GDPR) and are
 * never sent to the server.
 */
import { create } from "zustand";
import { createJSONStorage, persist } from "zustand/middleware";

import { isLanguage, type Language } from "../i18n";
import type { UnitSystem } from "../lib/units";

/** Colour theme: fixed light or dark, or the device's setting. */
export type Theme = "light" | "dark" | "system";

/** The preferences and their setters. */
export interface Preferences {
  /** Interface language. */
  language: Language;
  /** Unit system for lengths and masses. */
  units: UnitSystem;
  /** Colour theme. */
  theme: Theme;
  /** Change the language. */
  setLanguage: (language: Language) => void;
  /** Change the unit system. */
  setUnits: (units: UnitSystem) => void;
  /** Change the theme. */
  setTheme: (theme: Theme) => void;
}

/** Key of the preferences in local storage. */
export const STORAGE_KEY = "tlo.preferences";

/**
 * Create the preferences store.
 *
 * @param language - Language to use until the user picks one.
 * @returns A Zustand store hook, persisted in local storage.
 */
export function createPreferences(language: Language) {
  return create<Preferences>()(
    persist(
      (set) => ({
        language,
        units: "metric",
        theme: "system",
        setLanguage: (value) => {
          set({ language: value });
        },
        setUnits: (value) => {
          set({ units: value });
        },
        setTheme: (value) => {
          set({ theme: value });
        },
      }),
      {
        name: STORAGE_KEY,
        version: 1,
        // createJSONStorage turns a throwing getter into "no persistence".
        storage: createJSONStorage(() => localStorage),
        partialize: ({ language: l, units, theme }) => ({ language: l, units, theme }),
        // Never trust stored values blindly (CLAUDE.md 2.5): unknown values keep the defaults.
        merge: (stored, current) => {
          const value = (stored ?? {}) as Partial<Record<string, unknown>>;
          return {
            ...current,
            language:
              typeof value.language === "string" && isLanguage(value.language)
                ? value.language
                : current.language,
            units:
              value.units === "imperial" || value.units === "metric" ? value.units : current.units,
            theme:
              value.theme === "light" || value.theme === "dark" || value.theme === "system"
                ? value.theme
                : current.theme,
          };
        },
      },
    ),
  );
}

/**
 * The browser's local storage, or `null` when the browser blocks it (site data disabled, some
 * embedded web views throw a `SecurityError` on access). The app then runs without remembering
 * preferences instead of not starting (degraded mode, CLAUDE.md 2.5).
 *
 * @returns Local storage, or `null`.
 */
export function browserStorage(): Storage | null {
  try {
    return window.localStorage;
  } catch (error) {
    if (error instanceof DOMException) {
      return null;
    }
    throw error;
  }
}

/** The preferences store type. */
export type PreferencesStore = ReturnType<typeof createPreferences>;

/**
 * Read the stored language without creating the store (to choose the first language).
 *
 * @param storage - Where the preferences are kept, or `null` when storage is blocked.
 * @returns The stored language string, or `null`.
 */
export function storedLanguage(storage: Pick<Storage, "getItem"> | null): string | null {
  if (storage === null) {
    return null;
  }
  try {
    const raw = storage.getItem(STORAGE_KEY);
    if (raw === null) {
      return null;
    }
    const parsed: unknown = JSON.parse(raw);
    // Any shape can be stored (an extension, a manual edit, an older format): check, never assume.
    if (typeof parsed !== "object" || parsed === null || !("state" in parsed)) {
      return null;
    }
    const state: unknown = parsed.state;
    if (typeof state !== "object" || state === null || !("language" in state)) {
      return null;
    }
    return typeof state.language === "string" ? state.language : null;
  } catch (error) {
    if (error instanceof SyntaxError || error instanceof DOMException) {
      return null; // a corrupt entry or a blocked storage is ignored, not fatal
    }
    throw error;
  }
}
