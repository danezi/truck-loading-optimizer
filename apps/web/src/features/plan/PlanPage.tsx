import { useQueryClient } from "@tanstack/react-query";
import type { TFunction } from "i18next";

import { ApiProblem } from "../../api/problem";
import { CircleX, PackageX, RefreshCw, Tablet } from "lucide-react";
import { useMemo, useState } from "react";
import { useCommands, type Command } from "../../app/commands";
import { useTranslation } from "react-i18next";
import { flushSync } from "react-dom";
import { Link, useLocation, useNavigate, useParams } from "react-router";

import { usePreferences, useSession, useWorkspace } from "../../app/context";
import { useMediaQuery, WORKSPACE_QUERY } from "../../app/media";
import { usePageTitle } from "../../app/usePageTitle";
import { useShowPanel, Workspace } from "../../app/Workspace";
import type { components } from "../../api/schema";
import { SendProblemNote } from "../../components/form";
import { Problem, StaleNote } from "../../components/problem";
import { Alert } from "../../components/ui/alert";
import { Button } from "../../components/ui/button";
import { EmptyState } from "../../components/ui/empty-state";
import { Skeleton } from "../../components/ui/skeleton";
import { Tabs } from "../../components/ui/tabs";
import { TONES } from "../../components/ui/tone";
import { may, PLAN_WRITERS } from "../../lib/permissions";
import { cn } from "../../lib/utils";
import { formatLength, formatSize } from "../../lib/units";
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
import { barIndex, barKey, barsOf, barText, stopName } from "./bars";
import { useComputeAgain, type ComputeAgain } from "./compute";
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
  // Planners compute the plan again after its load list changed (CA-07, LI-06).
  const mayPlan = useSession((session) => may(session.account, PLAN_WRITERS));
  const again = useComputeAgain(planId);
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
          {/* Always there, so that the start of a recomputation is read out (CA-07). */}
          <p role="status" className="empty:hidden text-sm text-muted-foreground">
            {again.pending ? t("plan.computingAgain") : ""}
          </p>
          {again.error !== null && (
            <SendProblemNote
              problem={{
                error: again.error,
                rest: again.error instanceof ApiProblem ? again.error.details : [],
              }}
              texts="plan.recomputeProblem"
            />
          )}
          {view.answer.status === "refused" && (
            <RefusedAlert view={view} again={mayPlan ? again : null} />
          )}
          {/* Never hidden: the plan holds only with its straps (ADR-0079 section 1). */}
          {view.answer.status !== "refused" && view.answer.plan.valid_only_with_straps && (
            <Alert tone="warning" title={t("plan.strapsTitle")}>
              {t("plan.strapsBody", { count: view.answer.plan.straps.length })}
            </Alert>
          )}
          {/* Never hidden either: the equipment the plan relies on (AR-06, ADR-0082 rule 8). */}
          {view.answer.status !== "refused" && planEquipment(view.answer.plan).length > 0 && (
            <Alert tone="warning" title={t("plan.equipmentTitle")}>
              <p>
                {[
                  t("plan.equipmentBody"),
                  ...[...new Set(planEquipment(view.answer.plan).map((item) => item.kind))].map(
                    (kind) => t(`plan.equipmentBodyKind.${kind}`),
                  ),
                ].join(" ")}
              </p>
              <ul className="mt-1 list-disc pl-5 tabular-nums">
                {planEquipment(view.answer.plan).map((item) => {
                  if (item.kind === "locking_bar") {
                    const line = barLine(item, view.answer, t, units, language);
                    const stop = item.stop_id ?? "";
                    // A bar the check cannot use stands out, never as an ordinary action.
                    return (
                      <li
                        key={`${item.kind} ${stop} ${item.unit_ids.join(" ")}`}
                        className={line.problem ? cn(TONES.danger.text, "font-medium") : undefined}
                      >
                        {line.problem && (
                          <>
                            <CircleX
                              aria-hidden="true"
                              className="mr-1 inline size-4 align-[-2px]"
                            />
                            <span className="sr-only">{t("steps.severity.error")}: </span>
                          </>
                        )}
                        {line.text}
                      </li>
                    );
                  }
                  const step =
                    item.kind === "edge_protector"
                      ? strapStep(view.answer.plan.straps, strapNumbers(item))
                      : view.answer.plan.placements.find((p) => p.unit_id === item.unit_ids[0])
                          ?.loading_rank;
                  const values = {
                    unit: item.unit_ids.join(", "),
                    ...edgeValues(item, view.answer, t, language),
                  };
                  return (
                    <li key={`${item.kind} ${item.unit_ids.join(" ")}`}>
                      {step === undefined
                        ? t(`plan.equipmentNoStep.${item.kind}`, values)
                        : t(`plan.equipment.${item.kind}`, { ...values, step })}
                    </li>
                  );
                })}
              </ul>
            </Alert>
          )}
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

// Compute an outdated plan again (CA-07, LI-06), also from the command palette.
function ComputeAgainButton({ again }: { again: ComputeAgain }) {
  const { t } = useTranslation();
  const { run } = again;
  const commands = useMemo<Command[]>(
    () => [{ id: "plan.computeAgain", group: t("plan.title"), label: t("plan.computeAgain"), run }],
    [t, run],
  );
  useCommands(commands);
  return (
    <Button variant="secondary" loading={again.pending} onClick={run}>
      <RefreshCw aria-hidden="true" />
      {t("plan.computeAgain")}
    </Button>
  );
}

// The refusal of a plan, with the way to its findings. An outdated plan also offers to compute it
// again to those who may plan.
function RefusedAlert({ view, again }: { view: PlanView; again: ComputeAgain | null }) {
  const { t } = useTranslation();
  const show = useShowPanel();
  const outdated = isOutdated(view);
  return (
    <Alert
      tone="danger"
      title={t("plan.refusedTitle")}
      action={
        <div className="flex flex-wrap gap-2">
          {outdated && again !== null && <ComputeAgainButton again={again} />}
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
        </div>
      }
    >
      {outdated ? t("plan.outdated") : null}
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

/**
 * The plan's securing equipment (ADR-0082). The server leaves the key out when the list is empty,
 * so that older plans keep their bytes; the generated type marks it required because it has a
 * default, so it is read defensively here.
 *
 * @param plan - The plan as the server sends it.
 * @returns Its equipment, empty when the key is absent.
 */
function planEquipment(plan: { equipment?: PlanEquipment[] }): PlanEquipment[] {
  return plan.equipment ?? [];
}

/**
 * The strap numbers of an edge protector (ADR-0083). Mats have none; the server leaves the key
 * out then.
 *
 * @param item - The equipment item.
 * @param item.straps - Its strap numbers, when the server sends them.
 * @returns The numbers, empty for a mat.
 */
function strapNumbers(item: { straps?: number[] }): number[] {
  return item.straps ?? [];
}

/**
 * The step after which an edge protector goes on: with its first strap (ADR-0083 section 6).
 *
 * @param straps - The plan's straps, in order.
 * @param numbers - The 1-based numbers of the protector's straps.
 * @returns The earliest `after_rank` of those straps, or `undefined` if none is listed.
 */
function strapStep(straps: { after_rank: number }[], numbers: number[]): number | undefined {
  const ranks = numbers.flatMap((n) => {
    const strap = straps[n - 1];
    return strap === undefined ? [] : [strap.after_rank];
  });
  return ranks.length === 0 ? undefined : Math.min(...ranks);
}

/**
 * The strap numbers, their count and the purpose of an edge protector, for its line (ADR-0083).
 * The purpose is the one the server derives for the straps' step notes (never the listed one,
 * which the check does not read); the conservative packaging text when none is given.
 *
 * @param item - The equipment item.
 * @param answer - The plan answer, whose instructions carry the derived purposes.
 * @param t - The translation function.
 * @param language - The display language, for the list of numbers.
 * @returns The values for the translated line.
 */
function edgeValues(
  item: PlanEquipment,
  answer: { instructions?: { straps: components["schemas"]["StrapStepOut"][] } | null },
  t: TFunction,
  language: string,
): { straps: string; purpose: string; count: number } {
  const numbers = strapNumbers(item);
  const derived = (answer.instructions?.straps ?? [])
    .flatMap((strap) => strap.edge_protectors)
    .find((edge) => edge.unit_id === item.unit_ids[0])?.purpose;
  return {
    straps: new Intl.ListFormat(language, { type: "conjunction" }).format(numbers.map(String)),
    purpose: t(`plan.edgePurpose.${derived ?? "packaging"}`),
    count: numbers.length,
  };
}

/**
 * The line of a locking bar (ADR-0084 section 8): where it goes, in which rail and what it must
 * take, as the validator reads it. A bar the server could not read keeps its units only.
 *
 * @param item - The equipment item.
 * @param answer - The plan answer, whose instructions carry the validator's reading.
 * @param t - The translation function.
 * @param units - The user's unit system.
 * @param language - The display language.
 * @returns The translated line, and whether the check cannot use the bar.
 */
function barLine(
  item: PlanEquipment,
  answer: Parameters<typeof barsOf>[0],
  t: TFunction,
  units: Parameters<typeof formatLength>[1],
  language: string,
): { text: string; problem: boolean } {
  const unit = item.unit_ids.join(", ");
  const stop = item.stop_id ?? null;
  const bar = barIndex(answer).get(barKey(stop, item.unit_ids));
  // A bar after a stop says so in every line, also when it cannot be read (ADR-0084 §9).
  const after = stop === null ? "" : ` ${t("plan.barWhenStop", { stop: stopName(answer, stop) })}`;
  if (bar?.problem != null) {
    // Never the neutral line for a bar the check cannot use: the reason and what to do.
    return {
      text: t("plan.barProblem", {
        unit: `${unit}${after}`,
        problem: bar.problem.replace(/\.$/, ""),
      }),
      problem: true,
    };
  }
  const read = bar?.problem === null ? bar : undefined;
  if (read?.xCm == null) {
    return {
      text: `${t("plan.equipmentNoStep.locking_bar", { unit })}${after}`,
      problem: false,
    };
  }
  const xCm = read.xCm;
  const length = (cm: number) => formatLength(Math.round(cm * 10) / 10, units, language);
  const { rail, force, board } = barText(read, t, length, language, "plan");
  // A bar after a stop is set when the truck has been unloaded there (ADR-0084 section 9).
  const text = t(read.stopId === null ? "plan.equipment.locking_bar" : "plan.barAfterStop", {
    number: read.number,
    unit,
    step: read.afterStep,
    stop: read.stopId === null ? null : stopName(answer, read.stopId),
    position: length(xCm),
    rail,
    force,
    board: board === null ? "" : ` ${board}`,
  });
  // What becomes of the bar at the later stops: put back, stowed or replaced (ADR-0084 §9).
  const fate = [
    ...(read.putBack ? [t("plan.barBack")] : []),
    ...(read.endedAt === null
      ? []
      : [
          read.replacedBy === null
            ? t("plan.barStow", { stop: stopName(answer, read.endedAt) })
            : t("plan.barReplaced", {
                stop: stopName(answer, read.endedAt),
                number: read.replacedBy,
              }),
        ]),
  ];
  return { text: [text, ...fate].join(" "), problem: false };
}

/** One item of a plan's securing equipment, as the server sends it. */
type PlanEquipment = components["schemas"]["EquipmentItem"];
