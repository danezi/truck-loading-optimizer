import { useTranslation } from "react-i18next";

import { usePreferences } from "../app/context";
import { usePageTitle } from "../app/usePageTitle";
import { Card } from "../components/ui/card";
import { Field } from "../components/ui/field";
import { RadioGroup } from "../components/ui/radio-group";
import { Select } from "../components/ui/select";
import { LANGUAGES, isLanguage } from "../i18n";
import { formatLength, formatMass, type UnitSystem } from "../lib/units";
import type { Theme } from "../stores/preferences";

const UNIT_SYSTEMS: readonly UnitSystem[] = ["metric", "imperial"];
const THEMES: readonly Theme[] = ["light", "dark", "system"];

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
  usePageTitle(t("settings.title"));
  return (
    <section aria-labelledby="settings-title" className="max-w-xl space-y-6">
      <h1 id="settings-title" className="text-2xl font-semibold tracking-tight">
        {t("settings.title")}
      </h1>
      <Card className="shadow-panel">
        <Field label={t("settings.language")}>
          {(control) => (
            <Select
              {...control}
              value={language}
              onChange={(event) => {
                if (isLanguage(event.target.value)) {
                  setLanguage(event.target.value);
                }
              }}
            >
              {LANGUAGES.map((code) => (
                <option key={code} value={code} lang={code}>
                  {t(`language.${code}`)}
                </option>
              ))}
            </Select>
          )}
        </Field>
      </Card>
      <Card className="space-y-2 shadow-panel">
        <RadioGroup
          label={t("settings.units")}
          options={UNIT_SYSTEMS.map((system) => ({
            value: system,
            label: t(`settings.${system}`),
          }))}
          value={units}
          onValueChange={setUnits}
        />
        <p className="text-sm text-muted-foreground">
          {t("settings.example", {
            length: formatLength(120, units, language),
            mass: formatMass(1200, units, language),
          })}
        </p>
      </Card>
      <Card className="shadow-panel">
        <RadioGroup
          label={t("settings.theme")}
          options={THEMES.map((value) => ({ value, label: t(`settings.${value}`) }))}
          value={theme}
          onValueChange={setTheme}
        />
      </Card>
    </section>
  );
}
