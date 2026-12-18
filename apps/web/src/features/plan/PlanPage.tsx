import { useQueryClient } from "@tanstack/react-query";
import { PackageX, Tablet } from "lucide-react";
import { useMemo, useState } from "react";
import { useCommands, type Command } from "../../app/commands";
import { useTranslation } from "react-i18next";
import { flushSync } from "react-dom";
import { Link, useLocation, useNavigate, useParams } from "react-router";

import { usePreferences, useWorkspace } from "../../app/context";
import { useMediaQuery, WORKSPACE_QUERY } from "../../app/media";
import { usePageTitle } from "../../app/usePageTitle";
import { useShowPanel, Workspace } from "../../app/Workspace";
import { Problem, StaleNote } from "../../components/problem";
import { Alert } from "../../components/ui/alert";
import { Button } from "../../components/ui/button";
import { EmptyState } from "../../components/ui/empty-state";
import { Skeleton } from "../../components/ui/skeleton";
import { Tabs } from "../../components/ui/tabs";
import { formatSize } from "../../lib/units";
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
import { areaIsSmaller, useFreeSpaces, volumeOf, type Volume } from "./fill";
import { FreeSpacePanel, sizeOf, type PlacePreview } from "./FreeSpacePanel";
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

/** Router state of a plan made by adding one more item. */
interface AddedState {
  /** Id of the plan the item was added to; that plan is unchanged. */
  addedFrom: string;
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
  // A plan just made by adding an item says so, and links back to the plan it came from.
  const addedFrom = (useLocation().state as AddedState | null)?.addedFrom ?? null;
  const [tab, setTab] = useState(addedFrom === null ? "lines" : "space");
  // "auto" until the user picks: then the best space that may take a load is shown.
  const [picked, setSpace] = useState<number | null | "auto">("auto");
  const [place, setPlace] = useState<PlacePreview | null>(null);
  const filling = tab === "space";
  const spaces = useFreeSpaces(
    planId,
    filling && view !== undefined && view.answer.status !== "refused",
  );
  const units = usePreferences((p) => p.units);
  const language = usePreferences((p) => p.language);
  const navigate = useNavigate();
  const queries = useQueryClient();
  // The free space chosen glows with its size; a place for one more item glows as a ghost.
  const space =
    picked === "auto"
      ? (spaces.data?.spaces.find((s) => s.admissible_load_kg > 0)?.rank ??
        spaces.data?.spaces[0]?.rank ??
        null)
      : picked;
  const shownSpace = filling ? (spaces.data?.spaces.find((s) => s.rank === space) ?? null) : null;
  const volumes = useMemo((): Volume[] | null => {
    if (!filling) {
      return null;
    }
    const found: Volume[] = [];
    // While a place is previewed it is the only glow: the eye goes to where the item would go.
    if (shownSpace !== null && place === null) {
      found.push({
        key: `space ${String(shownSpace.rank)}`,
        ...volumeOf(shownSpace.box),
        label: formatSize(sizeOf(shownSpace), units, language),
        kind: "space",
      });
      // The admissible load holds on its load area only, not on the whole space (CF-04).
      if (shownSpace.load_area !== null && areaIsSmaller(shownSpace)) {
        found.push({
          key: `area ${String(shownSpace.rank)}`,
          ...volumeOf(shownSpace.load_area),
          label: null,
          kind: "area",
        });
      }
    }
    if (place !== null) {
      const { x_cm, y_cm, z_cm, size_cm } = place.suggestion;
      found.push({
        key: `place ${place.item} ${String(place.suggestion.rank)}`,
        origin: [x_cm, y_cm, z_cm],
        size: [size_cm[0] ?? 0, size_cm[1] ?? 0, size_cm[2] ?? 0],
        label: `${t("space.place", { rank: place.suggestion.rank })} · ${place.name}`,
        kind: "place",
      });
    }
    return found;
  }, [filling, shownSpace, place, units, language, t]);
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
  const fillText = [
    shownSpace === null
      ? ""
      : t("view.spaceShown", {
          rank: shownSpace.rank,
          size: formatSize(sizeOf(shownSpace), units, language),
        }),
    place === null ? "" : t("view.placeShown", { rank: place.suggestion.rank, name: place.name }),
  ];
  const marksText = [
    ...fillText,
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
      status={
        <>
          <StatusBadge status={view.answer.status} />
          {view.simulation !== null && view.boxes.length > 0 && <DockLink planId={planId} />}
        </>
      }
      figures={<PlanFigures figures={view.answer.figures} />}
      message={
        <>
          {view.answer.status === "refused" && <RefusedAlert view={view} />}
          {addedFrom !== null && (
            <Alert
              tone="success"
              title={t("space.added")}
              action={
                <Link
                  to={`/plans/${encodeURIComponent(addedFrom)}`}
                  className="focus-ring inline-flex min-h-11 items-center rounded-md text-sm font-medium text-primary underline underline-offset-4"
                >
                  {t("space.backToPlan")}
                </Link>
              }
            >
              {t("space.addedBody")}
            </Alert>
          )}
          {error !== null && (
            <StaleNote title={t("problem.staleTitle")} onRetry={retry} retrying={retrying} />
          )}
        </>
      }
      list={
        <Tabs
          label={t("list.views")}
          value={tab}
          onValueChange={setTab}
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
            {
              value: "space",
              label: t("list.bySpace"),
              content: (
                <FreeSpacePanel
                  view={view}
                  planId={planId}
                  spaces={spaces}
                  space={space}
                  onSpaceChange={setSpace}
                  place={place}
                  onPlaceChange={setPlace}
                  onSelectRank={selectRank}
                  onAdded={(added) => {
                    void queries.invalidateQueries({ queryKey: ["plans"] });
                    void navigate(`/plans/${encodeURIComponent(added)}`, {
                      state: { addedFrom: planId } satisfies AddedState,
                    });
                  }}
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
          volumes={volumes}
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

// The loading bay mode of the plan (ER-01, ADR-0044), also from the command palette.
function DockLink({ planId }: { planId: string }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const to = `/plans/${encodeURIComponent(planId)}/dock`;
  const commands = useMemo<Command[]>(
    () => [
      {
        id: "plan.dock",
        group: t("dock.title"),
        label: t("dock.openLong"),
        run: () => void navigate(to),
      },
    ],
    [t, navigate, to],
  );
  useCommands(commands);
  return (
    <Button asChild variant="secondary">
      <Link to={to}>
        <Tablet aria-hidden="true" />
        {t("dock.open")}
      </Link>
    </Button>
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
