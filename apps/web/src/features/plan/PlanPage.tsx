import { PackageX } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { flushSync } from "react-dom";
import { useParams } from "react-router";

import { useMediaQuery, WORKSPACE_QUERY } from "../../app/media";
import { usePageTitle } from "../../app/usePageTitle";
import { useShowPanel, Workspace } from "../../app/Workspace";
import { Problem, StaleNote } from "../../components/problem";
import { Alert } from "../../components/ui/alert";
import { Button } from "../../components/ui/button";
import { EmptyState } from "../../components/ui/empty-state";
import { Skeleton } from "../../components/ui/skeleton";
import { FlatView } from "./FlatView";
import { LoadList } from "./LoadList";
import { isOutdated, type PlanView } from "./model";
import { FINDINGS_ID, PlanDetails } from "./PlanDetails";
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
  const { planId = "" } = useParams();
  // Another plan starts without a selection.
  return <PlanScreen key={planId} planId={planId} />;
}

// One workspace for every state: it keeps its place in the page, and with it the keyboard focus.
function PlanScreen({ planId }: { planId: string }) {
  const { t } = useTranslation();
  const { data: view, error, retry, retrying } = usePlan(planId);
  const name = view?.answer.plan.name ?? t("plan.title");
  usePageTitle(name);
  const wide = useMediaQuery(WORKSPACE_QUERY);
  const [selected, setSelected] = useState<string | null>(null);
  if (view === undefined) {
    return error === null ? (
      <Workspace
        title={name}
        figures={<PlanFiguresSkeleton />}
        list={<PanelSkeleton />}
        details={<PanelSkeleton />}
      >
        <ViewSkeleton />
      </Workspace>
    ) : (
      <Workspace title={name}>
        <Problem error={error} onRetry={retry} retrying={retrying} />
      </Workspace>
    );
  }
  const line =
    view.stops.flatMap((stop) => stop.lines).find((entry) => entry.id === selected) ?? null;
  return (
    <Workspace
      title={name}
      status={<StatusBadge status={view.answer.status} />}
      figures={<PlanFigures figures={view.answer.figures} />}
      message={
        <>
          {view.answer.status === "refused" && <RefusedAlert view={view} />}
          {error !== null && (
            <StaleNote title={t("problem.staleTitle")} onRetry={retry} retrying={retrying} />
          )}
        </>
      }
      list={
        <LoadList
          stops={view.stops}
          leftOut={view.leftOut}
          selected={selected}
          onSelect={setSelected}
          inline={!wide}
        />
      }
      details={<PlanDetails view={view} line={line} />}
    >
      <LoadDrawing view={view} selected={selected} />
    </Workspace>
  );
}

function LoadDrawing({ view, selected }: { view: PlanView; selected: string | null }) {
  const { t } = useTranslation();
  const { vehicle } = view.answer.plan;
  const { length_cm, width_cm, height_cm } = vehicle.interior;
  return view.boxes.length === 0 ? (
    <EmptyState icon={PackageX} title={t("plan.emptyTitle")} body={t("plan.emptyBody")} />
  ) : (
    <FlatView
      vehicle={vehicle.name}
      interior={[length_cm, width_cm, height_cm]}
      boxes={view.boxes}
      selected={selected}
    />
  );
}

function RefusedAlert({ view }: { view: PlanView }) {
  const { t } = useTranslation();
  const show = useShowPanel();
  return (
    <Alert
      tone="danger"
      title={t("plan.refusedTitle")}
      action={
        <Button
          variant="secondary"
          onClick={() => {
            // The heading must exist before it can take the focus.
            flushSync(() => {
              show("right");
            });
            document.getElementById(FINDINGS_ID)?.focus();
          }}
        >
          {t("plan.showFindings")}
        </Button>
      }
    >
      {isOutdated(view) ? t("plan.outdated") : null}
    </Alert>
  );
}

function ViewSkeleton() {
  const { t } = useTranslation();
  return (
    <div aria-busy="true" className="mx-auto w-full max-w-4xl space-y-6">
      <p role="status" className="text-center text-sm">
        {t("plan.loading")}
      </p>
      <Skeleton className="h-40 w-full bg-surface" />
      <Skeleton className="h-40 w-full bg-surface" />
    </div>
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
