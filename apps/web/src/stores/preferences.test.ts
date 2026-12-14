import { describe, expect, it } from "vitest";

import { STORAGE_KEY, createPreferences, storedLanguage } from "./preferences";

describe("[ER-03] preferences", () => {
  it("start with metric units and the device theme, and persist changes", () => {
    const store = createPreferences("fr");
    expect(store.getState()).toMatchObject({ language: "fr", units: "metric", theme: "system" });
    store.getState().setUnits("imperial");
    store.getState().setLanguage("de");
    store.getState().setTheme("dark");
    expect(storedLanguage(localStorage)).toBe("de");
    const again = createPreferences("en");
    expect(again.getState()).toMatchObject({ language: "de", units: "imperial", theme: "dark" });
  });

  it("ignore stored values they do not know", () => {
    localStorage.setItem(
      STORAGE_KEY,
      JSON.stringify({ state: { language: "xx", units: "parsecs", theme: 3 }, version: 1 }),
    );
    expect(createPreferences("en").getState()).toMatchObject({
      language: "en",
      units: "metric",
      theme: "system",
    });
  });

  it("read no language from an empty or corrupt entry", () => {
    expect(storedLanguage(localStorage)).toBeNull();
    localStorage.setItem(STORAGE_KEY, "{not json");
    expect(storedLanguage(localStorage)).toBeNull();
    localStorage.setItem(STORAGE_KEY, JSON.stringify({ state: { language: 3 } }));
    expect(storedLanguage(localStorage)).toBeNull();
    for (const raw of ["null", "3", '"de"', '{"state":null}', "{}"]) {
      localStorage.setItem(STORAGE_KEY, raw);
      expect(storedLanguage(localStorage)).toBeNull();
    }
    expect(storedLanguage(null)).toBeNull();
    const blocked = {
      getItem: () => {
        throw new DOMException("blocked", "SecurityError");
      },
    };
    expect(storedLanguage(blocked)).toBeNull();
  });
});
