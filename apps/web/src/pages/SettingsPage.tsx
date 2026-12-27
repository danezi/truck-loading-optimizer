import { ChevronRight, KeySquare, Plug } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { usePreferences, useSession } from "../app/context";
import { usePageTitle } from "../app/usePageTitle";
import { Card } from "../components/ui/card";
import { Field } from "../components/ui/field";
import { RadioGroup } from "../components/ui/radio-group";
import { Select } from "../components/ui/select";
import { LANGUAGES, isLanguage } from "../i18n";
import { mayManageIntegrations } from "../lib/permissions";
import { formatLength, formatMass, type UnitSystem } from "../lib/units";
import type { Theme } from "../stores/preferences";

const UNIT_SYSTEMS: readonly UnitSystem[] = ["metric", "imperial"];
const THEMES: readonly Theme[] = ["light", "dark", "system"];

/**
 * Language, units and theme (ER-03); for administrators of all sites, the way to the API keys
 * and webhooks (IN-01) and to single sign-on (IN-10).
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
  const integrations = useSession(
    (s) => s.status === "signedIn" && mayManageIntegrations(s.account),
  );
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
      {integrations && (
        <Card className="space-y-3 shadow-panel">
          <h2 className="text-lg font-semibold">{t("settings.integrations")}</h2>
          <p className="text-sm text-muted-foreground">{t("settings.integrationsBody")}</p>
          <Link
            to="/settings/integrations"
            className="focus-ring -mx-2 flex min-h-11 items-center gap-3 rounded-md px-2 text-sm font-medium hover:bg-accent active:bg-accent"
          >
            <Plug aria-hidden="true" className="size-5 shrink-0 text-muted-foreground" />
            <span className="flex-1">{t("settings.integrationsOpen")}</span>
            <ChevronRight aria-hidden="true" className="size-5 shrink-0 text-muted-foreground" />
          </Link>
        </Card>
      )}
      {integrations && (
        <Card className="space-y-3 shadow-panel">
          <h2 className="text-lg font-semibold">{t("settings.sso")}</h2>
          <p className="text-sm text-muted-foreground">{t("settings.ssoBody")}</p>
          <Link
            to="/settings/sso"
            className="focus-ring -mx-2 flex min-h-11 items-center gap-3 rounded-md px-2 text-sm font-medium hover:bg-accent active:bg-accent"
          >
            <KeySquare aria-hidden="true" className="size-5 shrink-0 text-muted-foreground" />
            <span className="flex-1">{t("settings.ssoOpen")}</span>
            <ChevronRight aria-hidden="true" className="size-5 shrink-0 text-muted-foreground" />
          </Link>
        </Card>
      )}
    </section>
  );
}
