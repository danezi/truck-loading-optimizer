/**
 * Internationalisation of the web app (CLAUDE.md section 8: fr, de and en from the start; ER-03).
 *
 * One JSON file per language in `locales/`. English is the reference: `i18next.d.ts` types every
 * `t()` key against it, so a key that does not exist fails the type check, and `i18n.test.ts`
 * fails when a language misses a key, has an extra one or changes a placeholder.
 */
import i18next, { type i18n } from "i18next";
import { initReactI18next } from "react-i18next";

import de from "./locales/de.json";
import en from "./locales/en.json";
import fr from "./locales/fr.json";

/** The languages of the interface. */
export const LANGUAGES = ["en", "de", "fr"] as const;

/** One language of the interface. */
export type Language = (typeof LANGUAGES)[number];

/** Translations by language, English first (the reference). */
export const RESOURCES = { en, de, fr } as const;

/**
 * Whether a value is a supported language.
 *
 * @param value - Any string, e.g. a stored preference or a browser language.
 * @returns `true` for `en`, `de` or `fr`.
 */
export function isLanguage(value: string): value is Language {
  return (LANGUAGES as readonly string[]).includes(value);
}

/**
 * The language to start with: the stored preference, else the first browser language we support,
 * else English.
 *
 * @param stored - The user's saved language, if any.
 * @param browser - The browser's languages in order of preference, e.g. `["de-CH", "en"]`.
 * @returns A supported language.
 */
export function initialLanguage(stored: string | null, browser: readonly string[]): Language {
  if (stored !== null && isLanguage(stored)) {
    return stored;
  }
  for (const tag of browser) {
    const base = tag.toLowerCase().split("-")[0] ?? "";
    if (isLanguage(base)) {
      return base;
    }
  }
  return "en";
}

/**
 * Create and initialise an i18next instance with the three languages.
 *
 * @param language - The language to start with.
 * @returns The ready instance; translations are bundled, so initialisation is synchronous.
 */
export function createI18n(language: Language): i18n {
  const instance = i18next.createInstance();
  void instance.use(initReactI18next).init({
    resources: {
      en: { translation: RESOURCES.en },
      de: { translation: RESOURCES.de },
      fr: { translation: RESOURCES.fr },
    },
    lng: language,
    fallbackLng: false,
    supportedLngs: LANGUAGES,
    // React already escapes text; double escaping would show entities. So t() output must only
    // reach React text nodes and attributes, never an HTML sink (threat T29; lint bans them).
    interpolation: { escapeValue: false },
    initAsync: false,
    returnNull: false,
  });
  return instance;
}
