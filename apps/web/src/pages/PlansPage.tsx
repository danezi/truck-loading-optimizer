import { PackageOpen } from "lucide-react";
import { useTranslation } from "react-i18next";

import { usePageTitle } from "../app/usePageTitle";
import { EmptyState } from "../components/ui/empty-state";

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
      <EmptyState icon={PackageOpen} title={t("plans.emptyTitle")} body={t("plans.emptyBody")} />
    </section>
  );
}
