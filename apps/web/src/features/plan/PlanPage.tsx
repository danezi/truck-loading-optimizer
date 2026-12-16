import { PackageX } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useParams } from "react-router";

import { usePageTitle } from "../../app/usePageTitle";
import { Workspace } from "../../app/Workspace";
import { Problem } from "../../components/problem";
import { Alert } from "../../components/ui/alert";
import { Button } from "../../components/ui/button";
import { EmptyState } from "../../components/ui/empty-state";
import { Skeleton } from "../../components/ui/skeleton";
import { FlatView } from "./FlatView";
import { LoadList } from "./LoadList";
import type { PlanView } from "./model";
import { PlanDetails } from "./PlanDetails";
import { PlanFigures, PlanFiguresSkeleton } from "./PlanFigures";
import { usePlan } from "./queries";
import { StatusBadge } from "./StatusBadge";

/**
 * One load plan in the workspace: loading, not available, empty or shown, also without a
 * connection as long as it was loaded before.
 *
 * @returns The screen.
 */
export function PlanPage() {
  const { t } = useTranslation();
  const { planId = "" } = useParams();
  const query = usePlan(planId);
  usePageTitle(query.data?.answer.plan.name ?? t("plan.title"));
  const retry = () => void query.refetch();
  if (query.data !== undefined) {
    return (
      <LoadedPlan
        // Another plan starts without a selection.
        key={planId}
        view={query.data}
        {...(query.isError ? { onRetry: retry, retrying: query.isFetching } : {})}
      />
    );
  }
  if (query.isError) {
    return (
      <Workspace title={t("plan.title")}>
        <Problem error={query.error} onRetry={retry} retrying={query.isFetching} />
      </Workspace>
    );
  }
  return (
    <Workspace
      title={t("plan.title")}
      figures={<PlanFiguresSkeleton />}
      list={<PanelSkeleton />}
      details={<PanelSkeleton />}
    >
      <div aria-busy="true" className="mx-auto w-full max-w-4xl space-y-6">
        <p role="status" className="text-center text-sm">
          {t("plan.loading")}
        </p>
        <Skeleton className="h-40 w-full bg-surface" />
        <Skeleton className="h-40 w-full bg-surface" />
      </div>
    </Workspace>
  );
}

interface LoadedPlanProps {
  view: PlanView;
  onRetry?: () => void;
  retrying?: boolean;
}

function LoadedPlan({ view, onRetry, retrying = false }: LoadedPlanProps) {
  const { t } = useTranslation();
  const [selected, setSelected] = useState<string | null>(null);
  const { plan, status, figures } = view.answer;
  const { length_cm, width_cm, height_cm } = plan.vehicle.interior;
  const line =
    view.stops.flatMap((stop) => stop.lines).find((entry) => entry.id === selected) ?? null;
  return (
    <Workspace
      title={plan.name}
      status={<StatusBadge status={status} />}
      figures={<PlanFigures figures={figures} />}
      message={
        <>
          {status === "refused" && (
            <Alert tone="danger" title={t("plan.refusedTitle")}>
              {t("plan.refusedBody")}
            </Alert>
          )}
          {onRetry && (
            <Alert
              tone="warning"
              title={t("problem.staleTitle")}
              action={
                <Button variant="secondary" onClick={onRetry} loading={retrying}>
                  {t("problem.retry")}
                </Button>
              }
            />
          )}
        </>
      }
      list={
        <LoadList
          stops={view.stops}
          leftOut={view.leftOut}
          selected={selected}
          onSelect={setSelected}
        />
      }
      details={<PlanDetails line={line} axles={figures.axles} findings={view.findings} />}
    >
      {view.boxes.length === 0 ? (
        <EmptyState icon={PackageX} title={t("plan.emptyTitle")} body={t("plan.emptyBody")} />
      ) : (
        <FlatView
          vehicle={plan.vehicle.name}
          interior={[length_cm, width_cm, height_cm]}
          boxes={view.boxes}
          selected={selected}
        />
      )}
    </Workspace>
  );
}

function PanelSkeleton() {
  return (
    <div className="space-y-4 p-2">
      {["w-3/4", "w-full", "w-5/6", "w-2/3", "w-full", "w-3/4"].map((width, index) => (
        <Skeleton key={index} className={`h-5 ${width}`} />
      ))}
    </div>
  );
}
