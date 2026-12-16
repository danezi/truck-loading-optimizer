import { ChevronRight, PackageOpen } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { usePreferences } from "../app/context";
import { usePageTitle } from "../app/usePageTitle";
import { Problem, StaleNote } from "../components/problem";
import { EmptyState } from "../components/ui/empty-state";
import { Skeleton } from "../components/ui/skeleton";
import { PLANS_SHOWN, usePlans } from "../features/plan/queries";
import { StatusBadge } from "../features/plan/StatusBadge";

/**
 * The list of load plans.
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
      <PlanList />
    </section>
  );
}

function PlanList() {
  const { t } = useTranslation();
  const language = usePreferences((p) => p.language);
  const plans = usePlans();
  const number = new Intl.NumberFormat(language);
  if (plans.data === undefined) {
    return plans.error !== null ? (
      <Problem error={plans.error} onRetry={plans.retry} retrying={plans.retrying} />
    ) : (
      <div aria-busy="true" className="space-y-3">
        <p role="status" className="sr-only">
          {t("plans.loading")}
        </p>
        {[1, 2, 3].map((row) => (
          <Skeleton key={row} className="h-16 w-full rounded-lg" />
        ))}
      </div>
    );
  }
  const stale = plans.error !== null && (
    <StaleNote
      title={t("problem.staleListTitle")}
      onRetry={plans.retry}
      retrying={plans.retrying}
    />
  );
  if (plans.data.length === 0) {
    return (
      <>
        {stale}
        <EmptyState icon={PackageOpen} title={t("plans.emptyTitle")} body={t("plans.emptyBody")} />
      </>
    );
  }
  return (
    <>
      {stale}
      <ul className="divide-y divide-border overflow-hidden rounded-lg bg-surface text-surface-foreground shadow-panel">
        {plans.data.map((plan) => (
          <li key={plan.id}>
            <Link
              to={`/plans/${plan.id}`}
              className="flex min-h-16 flex-wrap items-center gap-x-4 gap-y-1 px-4 py-3 text-sm transition-colors duration-[var(--duration-fast)] ease-standard hover:bg-accent focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring active:bg-accent"
            >
              <span className="min-w-0 flex-1 text-base font-medium break-words">{plan.name}</span>
              <span className="text-muted-foreground">
                {t("plans.total", {
                  loaded: number.format(plan.placed),
                  total: number.format(plan.placed + plan.unplaced),
                })}
              </span>
              <StatusBadge status={plan.status} />
              <ChevronRight aria-hidden="true" className="size-5 shrink-0 text-muted-foreground" />
            </Link>
          </li>
        ))}
      </ul>
      {plans.data.length === PLANS_SHOWN && (
        <p className="text-sm">{t("plans.more", { shown: PLANS_SHOWN })}</p>
      )}
    </>
  );
}
