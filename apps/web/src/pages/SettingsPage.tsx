import { useId } from "react";
import { useTranslation } from "react-i18next";

import { usePreferences } from "../app/context";
import { usePageTitle } from "../app/usePageTitle";
import { LANGUAGES, isLanguage } from "../i18n";
import { formatLength, formatMass, type UnitSystem } from "../lib/units";
import type { Theme } from "../stores/preferences";

const UNIT_SYSTEMS: readonly UnitSystem[] = ["metric", "imperial"];
const THEMES: readonly Theme[] = ["light", "dark", "system"];

// The three cards share one header row: a floated legend sits inside the padding like the label.
const card = "rounded-lg border border-border bg-surface p-4";
const heading = "float-left mb-2 block w-full text-sm font-medium";
const options = "clear-both space-y-1";
const option = "flex min-h-11 items-center gap-3 text-sm";
const radio = "size-4 accent-primary";

/**
 * Language, units and theme (ER-03).
 *
 * @returns The settings page.
 */
export function SettingsPage() {
  const { t } = useTranslation();
  const language = usePreferences((p) => p.language);
  const units = usePreferences((p) => p.units);
  const theme = usePreferences((p) => p.theme);
  const setLanguage = usePreferences((p) => p.setLanguage);
  const setUnits = usePreferences((p) => p.setUnits);
  const setTheme = usePreferences((p) => p.setTheme);
  const languageId = useId();
  usePageTitle(t("settings.title"));
  return (
    <section aria-labelledby="settings-title" className="max-w-xl space-y-6">
      <h1 id="settings-title" className="text-2xl font-semibold tracking-tight">
        {t("settings.title")}
      </h1>
      <div className={card}>
        <label htmlFor={languageId} className={heading}>
          {t("settings.language")}
        </label>
        <select
          id={languageId}
          value={language}
          onChange={(event) => {
            if (isLanguage(event.target.value)) {
              setLanguage(event.target.value);
            }
          }}
          className="clear-both block h-11 w-full rounded-md border border-input bg-surface px-3 text-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
        >
          {LANGUAGES.map((code) => (
            <option key={code} value={code} lang={code}>
              {t(`language.${code}`)}
            </option>
          ))}
        </select>
      </div>
      <fieldset className={card}>
        <legend className={heading}>{t("settings.units")}</legend>
        <div className={options}>
          {UNIT_SYSTEMS.map((system) => (
            <label key={system} className={option}>
              <input
                type="radio"
                name="units"
                value={system}
                checked={units === system}
                onChange={() => {
                  setUnits(system);
                }}
                className={radio}
              />
              {t(`settings.${system}`)}
            </label>
          ))}
        </div>
        <p className="mt-2 text-sm text-muted-foreground">
          {t("settings.example", {
            length: formatLength(120, units, language),
            mass: formatMass(1200, units, language),
          })}
        </p>
      </fieldset>
      <fieldset className={card}>
        <legend className={heading}>{t("settings.theme")}</legend>
        <div className={options}>
          {THEMES.map((value) => (
            <label key={value} className={option}>
              <input
                type="radio"
                name="theme"
                value={value}
                checked={theme === value}
                onChange={() => {
                  setTheme(value);
                }}
                className={radio}
              />
              {t(`settings.${value}`)}
            </label>
          ))}
        </div>
      </fieldset>
    </section>
  );
}
