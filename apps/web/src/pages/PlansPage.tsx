import { PackageOpen } from "lucide-react";
import { useTranslation } from "react-i18next";

import { usePageTitle } from "../app/usePageTitle";

/**
 * The list of load plans (empty state until the plan screens arrive in later steps).
 *
 * @returns The page.
 */
export function PlansPage() {
  const { t } = useTranslation();
  usePageTitle(t("plans.title"));
  return (
    <section aria-labelledby="plans-title" className="space-y-6">
      <h1 id="plans-title" className="text-2xl font-semibold tracking-tight">
        {t("plans.title")}
      </h1>
      <div className="flex flex-col items-center gap-3 rounded-lg border border-dashed border-border bg-surface px-6 py-16 text-center">
        <PackageOpen aria-hidden="true" className="size-10 text-muted-foreground" />
        <h2 className="text-lg font-medium">{t("plans.emptyTitle")}</h2>
        <p className="max-w-md text-sm text-muted-foreground">{t("plans.emptyBody")}</p>
      </div>
    </section>
  );
}
