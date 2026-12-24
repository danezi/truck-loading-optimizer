/**
 * Internationalisation of the web app (CLAUDE.md section 8: fr, de and en from the start; ER-03).
 *
 * One JSON file per language in `locales/`. English is the reference: `i18next.d.ts` types every
 * `t()` key against it, so a key that does not exist fails the type check, and `i18n.test.ts`
 * fails when a language misses a key, has an extra one or changes a placeholder.
 *
 * Only English is in the start file. German and French are files of their own, loaded before the
 * first render when the user needs them, so that a phone parses one language, not three (P1.50,
 * ADR-0049). Tests and stories use all three at once from `./resources`.
 */
import i18next, { type i18n } from "i18next";
import { initReactI18next } from "react-i18next";

import en from "./locales/en.json";

/** The languages of the interface. */
export const LANGUAGES = ["en", "de", "fr"] as const;

/** One language of the interface. */
export type Language = (typeof LANGUAGES)[number];

/** The translations of one language: the shape of the English reference. */
export type Translation = typeof en;

/** Translations by language; English is always there. */
export type Resources = { en: Translation } & Partial<Record<Language, Translation>>;

// The other languages, each a file of its own in the build.
const LOADERS: Record<Exclude<Language, "en">, () => Promise<{ default: Translation }>> = {
  de: () => import("./locales/de.json"),
  fr: () => import("./locales/fr.json"),
};

/**
 * The translations needed to start in a language: English, and the language itself.
 *
 * @param language - The language to start with.
 * @returns English, plus the language's own file when it is not English.
 * @throws {Error} When the language file cannot be fetched (no network before the app is cached).
 */
export async function loadTranslations(language: Language): Promise<Resources> {
  if (language === "en") {
    return { en };
  }
  const own = await LOADERS[language]();
  return { en, [language]: own.default };
}

/**
 * Make a language ready in a running instance: fetch its file once, then switch to it.
 *
 * When the user picks another language while a file is still on its way, the older request must
 * not win: `isCurrent` is asked after the fetch, and a stale request only keeps the file for later.
 *
 * @param instance - The app's i18next instance.
 * @param language - The language the user chose.
 * @param isCurrent - Whether this choice is still the latest one (always, by default).
 * @returns `true` when the instance switched, `false` when the choice was stale.
 * @throws {Error} When the file cannot be fetched; the previous language then stays.
 */
export async function switchLanguage(
  instance: i18n,
  language: Language,
  isCurrent: () => boolean = () => true,
): Promise<boolean> {
  if (!instance.hasResourceBundle(language, "translation")) {
    const resources = await loadTranslations(language);
    instance.addResourceBundle(language, "translation", resources[language]);
  }
  if (!isCurrent()) {
    return false;
  }
  await instance.changeLanguage(language);
  return true;
}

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
 * Create and initialise an i18next instance.
 *
 * @param language - The language to start with; its translations must be in `resources`.
 * @param resources - The translations at hand, from {@link loadTranslations} (English by default).
 * @returns The ready instance; the translations are given, so initialisation is synchronous.
 * @throws {Error} When `resources` lacks the language: the screen would show raw keys otherwise.
 */
export function createI18n(language: Language, resources: Resources = { en }): i18n {
  if (resources[language] === undefined) {
    throw new Error(`createI18n: no translations for "${language}"`);
  }
  const instance = i18next.createInstance();
  void instance.use(initReactI18next).init({
    resources: Object.fromEntries(
      Object.entries(resources).map(([key, translation]) => [key, { translation }]),
    ),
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
