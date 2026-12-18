import { PackageX } from "lucide-react";
import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { flushSync } from "react-dom";
import { useParams } from "react-router";

import { useWorkspace } from "../../app/context";

import { useMediaQuery, WORKSPACE_QUERY } from "../../app/media";
import { usePageTitle } from "../../app/usePageTitle";
import { useShowPanel, Workspace } from "../../app/Workspace";
import { Problem, StaleNote } from "../../components/problem";
import { Alert } from "../../components/ui/alert";
import { Button } from "../../components/ui/button";
import { EmptyState } from "../../components/ui/empty-state";
import { Skeleton } from "../../components/ui/skeleton";
import { Tabs } from "../../components/ui/tabs";
import {
  isFiltered,
  marksOf,
  matches,
  NO_FILTER,
  unitRows,
  unitSelection,
  type ControlFilter,
  type Selection,
} from "./control";
import { LoadList } from "./LoadList";
import { LoadView } from "./LoadView";
import { isOutdated, type PlanView } from "./model";
import { FINDINGS_ID, PlanDetails, UNIT_TITLE_ID, UnitDetails } from "./PlanDetails";
import { PlanFigures, PlanFiguresSkeleton } from "./PlanFigures";
import { usePlayback } from "./playback";
import { usePlan } from "./queries";
import { StepCard } from "./StepPlayer";
import { StatusBadge } from "./StatusBadge";
import { UnitList } from "./UnitList";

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
  const [selection, setSelection] = useState<Selection | null>(null);
  const [filter, setFilter] = useState<ControlFilter>(NO_FILTER);
  const [state, dispatch] = usePlayback(view?.simulation?.steps ?? null);
  const scene = useWorkspace((w) => w.view) === "scene";
  const rows = useMemo(() => (view === undefined ? [] : unitRows(view, view.simulation)), [view]);
  const marks = useMemo(() => marksOf(rows, selection, filter), [rows, selection, filter]);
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
  const step =
    scene && state.current !== null ? (view.simulation?.steps[state.current] ?? null) : null;
  const line =
    view.stops.flatMap((stop) => stop.lines).find((entry) => entry.id === selection?.line) ?? null;
  const unit = rows.find((row) => row.id === selection?.unit) ?? null;
  const selectUnit = (unitId: string | null) => {
    setSelection(unitId === null ? null : unitSelection(unitId));
  };
  const clearUnit = () => {
    setSelection(null);
  };
  const selectRank = (rank: number) => {
    const found = rows.find((row) => row.rank === rank);
    if (found !== undefined) {
      // The button pressed goes away with the old card: the focus moves to the new one.
      flushSync(() => {
        setSelection(unitSelection(found.id));
      });
      document.getElementById(UNIT_TITLE_ID)?.focus();
    }
  };
  const changeFilter = (next: ControlFilter) => {
    setFilter(next);
    // A unit the filters hide is no longer selected: it would be outlined but faded.
    if (unit !== null && !matches(unit, next)) {
      setSelection(null);
    }
  };
  const refused = view.answer.status === "refused";
  const shown = rows.filter((row) => matches(row, filter)).length;
  const filtered = isFiltered(filter) ? { shown, total: rows.length } : null;
  const unitText = (found: NonNullable<typeof unit>) => {
    const values = { rank: found.rank, name: found.name };
    if (refused) {
      return t("view.selectedPosition", values);
    }
    return (found.support ?? []).length === 0
      ? t("view.selectedUnitFloor", values)
      : t("view.selectedUnit", values);
  };
  const marksText = [
    unit !== null
      ? unitText(unit)
      : line !== null
        ? t("view.selectedLine", { name: line.name })
        : "",
    filtered === null
      ? ""
      : t(filtered.total === 1 ? "view.filteredOne" : "view.filteredMany", filtered),
  ]
    .filter((part) => part !== "")
    .join(" ");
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
        <Tabs
          label={t("list.views")}
          items={[
            {
              value: "lines",
              label: t("list.byLine"),
              content: (
                <LoadList
                  stops={view.stops}
                  leftOut={view.leftOut}
                  selected={selection?.line ?? null}
                  onSelect={(lineId) => {
                    setSelection(lineId === null ? null : { line: lineId, unit: null });
                  }}
                  inline={!wide}
                />
              ),
            },
            {
              value: "units",
              label: t("list.byUnit"),
              content: (
                <UnitList
                  rows={rows}
                  stops={view.stops}
                  refused={refused}
                  filter={filter}
                  onFilterChange={changeFilter}
                  selected={selection?.unit ?? null}
                  onSelect={selectUnit}
                  details={
                    !wide && unit !== null ? (
                      <UnitDetails
                        row={unit}
                        refused={refused}
                        onSelectRank={selectRank}
                        onClear={clearUnit}
                      />
                    ) : null
                  }
                />
              ),
            },
          ]}
        />
      }
      details={
        step !== null && view.simulation !== null ? (
          <PlanDetails
            view={view}
            line={line}
            unit={unit}
            onSelectRank={selectRank}
            onClear={clearUnit}
            hint={false}
            step={step}
            card={
              <StepCard
                simulation={view.simulation}
                step={step}
                playing={state.playing}
                className="shadow-none"
              />
            }
          />
        ) : (
          <PlanDetails
            view={view}
            line={line}
            unit={unit}
            onSelectRank={selectRank}
            onClear={clearUnit}
            fullLoad={view.simulation?.steps.at(-1)?.load ?? null}
          />
        )
      }
    >
      {view.boxes.length === 0 ? (
        <EmptyState icon={PackageX} title={t("plan.emptyTitle")} body={t("plan.emptyBody")} />
      ) : (
        <LoadView
          view={view}
          marks={marks}
          marksText={marksText}
          onSelect={selectUnit}
          filtered={filtered}
          onResetFilter={() => {
            changeFilter(NO_FILTER);
          }}
          playback={{ state, dispatch }}
        />
      )}
    </Workspace>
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
