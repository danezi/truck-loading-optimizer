import { describe, expect, it } from "vitest";

import {
  LANGUAGES,
  createI18n,
  initialLanguage,
  isLanguage,
  loadTranslations,
  switchLanguage,
} from ".";
import startFile from "./index.ts?raw";
import { RESOURCES } from "./resources";

type Tree = Record<string, unknown>;

// Every leaf key of a nested translation object, as `a.b.c`, with its text.
function leaves(tree: Tree, prefix = ""): Map<string, string> {
  const found = new Map<string, string>();
  for (const [key, value] of Object.entries(tree)) {
    const path = prefix ? `${prefix}.${key}` : key;
    if (typeof value === "string") {
      found.set(path, value);
    } else {
      for (const [k, v] of leaves(value as Tree, path)) {
        found.set(k, v);
      }
    }
  }
  return found;
}

function placeholders(text: string): string[] {
  return [...text.matchAll(/\{\{\s*(\w+)\s*\}\}/g)].map((m) => m[1] ?? "").sort();
}

// The app's own source files as text (Vite inlines them at test time; tests and types excluded).
const SOURCES = Object.entries(
  import.meta.glob<string>("../**/*.{ts,tsx}", { query: "?raw", import: "default", eager: true }),
)
  .filter(([path]) => !/\.(test|d)\.tsx?$/.test(path) && !path.includes("/test/"))
  .map(([, text]) => text);

const reference = leaves(RESOURCES.en);

describe("[ER-03] translations", () => {
  it.each(LANGUAGES)("%s has exactly the keys of English, none empty", (language) => {
    const keys = leaves(RESOURCES[language]);
    expect([...keys.keys()].sort()).toEqual([...reference.keys()].sort());
    for (const [key, text] of keys) {
      expect(text.trim(), key).not.toBe("");
    }
  });

  it.each(LANGUAGES)("%s keeps the placeholders of every English text", (language) => {
    const keys = leaves(RESOURCES[language]);
    for (const [key, text] of reference) {
      expect(placeholders(keys.get(key) ?? ""), key).toEqual(placeholders(text));
    }
  });

  it("every literal key used in the source exists in English", () => {
    const used = new Set<string>();
    for (const text of SOURCES) {
      for (const match of text.matchAll(/\bt\(\s*"([\w.]+)"/g)) {
        used.add(match[1] ?? "");
      }
    }
    expect(used.size).toBeGreaterThan(5);
    // An i18next plural key is present when both its forms are (`key_one`, `key_other`).
    const missing = [...used].filter(
      (key) =>
        !reference.has(key) && !(reference.has(`${key}_one`) && reference.has(`${key}_other`)),
    );
    expect(missing).toEqual([]);
  });

  it("a missing key is shown as the key, never silently replaced by another language", () => {
    const i18n = createI18n("de", RESOURCES);
    expect(i18n.t("nav.plans")).toBe("Ladepläne");
    // @ts-expect-error: an unknown key is a type error; at run time it shows as itself.
    expect(i18n.t("no.such.key")).toBe("no.such.key");
  });
});

describe("[ER-03] initial language", () => {
  it("prefers the stored choice, then the browser, then English", () => {
    expect(initialLanguage("fr", ["de"])).toBe("fr");
    expect(initialLanguage(null, ["it-IT", "de-CH", "en"])).toBe("de");
    expect(initialLanguage("xx", ["it"])).toBe("en");
    expect(isLanguage("de")).toBe(true);
    expect(isLanguage("DE")).toBe(false);
  });
});

describe("[ER-03] languages loaded on demand (ADR-0049)", () => {
  it("starts in English with English only, and fetches German or French with English", async () => {
    expect(Object.keys(await loadTranslations("en"))).toEqual(["en"]);
    const german = await loadTranslations("de");
    expect(german.en).toEqual(RESOURCES.en);
    expect(german.de).toEqual(RESOURCES.de);
    expect((await loadTranslations("fr")).fr).toEqual(RESOURCES.fr);
  });

  it("switches a running instance to a language it does not have yet", async () => {
    const i18n = createI18n("en");
    expect(i18n.hasResourceBundle("fr", "translation")).toBe(false);
    await switchLanguage(i18n, "fr");
    expect(i18n.language).toBe("fr");
    expect(i18n.t("nav.plans")).toBe(RESOURCES.fr.nav.plans);
  });

  it("lets only the latest choice switch when an older fetch lands late", async () => {
    const i18n = createI18n("en");
    // The user picked German, then French before the German file arrived.
    expect(await switchLanguage(i18n, "de", () => false)).toBe(false);
    expect(i18n.language).toBe("en");
    // The late file is kept, so a later choice of German needs no second fetch.
    expect(i18n.hasResourceBundle("de", "translation")).toBe(true);
    expect(await switchLanguage(i18n, "fr")).toBe(true);
    expect(i18n.language).toBe("fr");
  });

  it("refuses to start in a language whose translations are missing", () => {
    expect(() => createI18n("de")).toThrow(/no translations for "de"/);
  });

  it("keeps German and French out of the start file", () => {
    expect(startFile).not.toMatch(/^import .* from "\.\/locales\/(de|fr)\.json";$/m);
    expect(startFile).toMatch(/import\("\.\/locales\/de\.json"\)/);
  });
});
