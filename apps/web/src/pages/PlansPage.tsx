import { ChevronRight, PackageOpen } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { usePreferences } from "../app/context";
import { LoadedContent, MoreNote, Page, rowLinkClass, rowListClass } from "../components/page";
import { EmptyState } from "../components/ui/empty-state";
import { PLANS_SHOWN, usePlans } from "../features/plan/queries";
import { StatusBadge } from "../features/plan/StatusBadge";

/**
 * The list of load plans.
 *
 * @returns The page.
 */
export function PlansPage() {
  const { t } = useTranslation();
  const language = usePreferences((p) => p.language);
  const number = new Intl.NumberFormat(language);
  return (
    <Page title={t("plans.title")}>
      <LoadedContent loaded={usePlans()}>
        {(plans) =>
          plans.length === 0 ? (
            <EmptyState
              icon={PackageOpen}
              title={t("plans.emptyTitle")}
              body={t("plans.emptyBody")}
            />
          ) : (
            <>
              <ul className={rowListClass}>
                {plans.map((plan) => (
                  <li key={plan.id}>
                    <Link to={`/plans/${plan.id}`} className={rowLinkClass}>
                      <span className="min-w-0 flex-1 text-base font-medium break-words">
                        {plan.name}
                      </span>
                      <span className="text-muted-foreground">
                        {t("plans.total", {
                          loaded: number.format(plan.placed),
                          total: number.format(plan.placed + plan.unplaced),
                        })}
                      </span>
                      <StatusBadge status={plan.status} />
                      <ChevronRight
                        aria-hidden="true"
                        className="size-5 shrink-0 text-muted-foreground"
                      />
                    </Link>
                  </li>
                ))}
              </ul>
              <MoreNote shown={plans.length} limit={PLANS_SHOWN} />
            </>
          )
        }
      </LoadedContent>
    </Page>
  );
}
