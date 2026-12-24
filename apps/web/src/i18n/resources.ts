/**
 * All three languages at once, for tests and stories (ER-03). The app itself loads only the
 * language it needs (`loadTranslations` in `./index`, ADR-0049): never import this from app code.
 */
import type { Resources } from ".";
import de from "./locales/de.json";
import en from "./locales/en.json";
import fr from "./locales/fr.json";

/** Translations by language, English first (the reference). */
export const RESOURCES = { en, de, fr } as const satisfies Resources;
