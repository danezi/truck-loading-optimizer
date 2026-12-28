import { ChevronRight, Columns3, PackageOpen, Plus, Split } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { usePreferences, useSession } from "../app/context";
import { LoadedContent, MoreNote, Page, rowLinkClass, rowListClass } from "../components/page";
import { Button } from "../components/ui/button";
import { EmptyState } from "../components/ui/empty-state";
import { PLANS_SHOWN, usePlans } from "../features/plan/queries";
import { StatusBadge } from "../features/plan/StatusBadge";
import { may, PLAN_WRITERS } from "../lib/permissions";

/**
 * The list of load plans.
 *
 * @returns The page.
 */
export function PlansPage() {
  const { t } = useTranslation();
  const language = usePreferences((p) => p.language);
  const mayPlan = useSession((s) => may(s.account, PLAN_WRITERS));
  const number = new Intl.NumberFormat(language);
  const loaded = usePlans();
  // Planners compute new plans here (P1.51); the others only read them.
  const add = mayPlan ? (
    <>
      <Button asChild variant="secondary">
        <Link to="/plans/variants">
          <Columns3 aria-hidden="true" />
          {t("plans.variants")}
        </Link>
      </Button>
      <Button asChild variant="secondary">
        <Link to="/plans/split">
          <Split aria-hidden="true" />
          {t("plans.split")}
        </Link>
      </Button>
      <Button asChild>
        <Link to="/plans/new">
          <Plus aria-hidden="true" />
          {t("plans.add")}
        </Link>
      </Button>
    </>
  ) : null;
  // An empty page has the button in its middle instead.
  const empty = loaded.data?.length === 0;
  return (
    <Page title={t("plans.title")} actions={!empty && add}>
      <LoadedContent loaded={loaded}>
        {(plans) =>
          plans.length === 0 ? (
            <EmptyState
              icon={PackageOpen}
              title={t("plans.emptyTitle")}
              body={t("plans.emptyBody")}
              action={add}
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
