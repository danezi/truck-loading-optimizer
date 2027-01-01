import { Box, ListFilter, Scissors } from "lucide-react";
import { Component, lazy, Suspense, useCallback, useMemo, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { usePreferences, useWorkspace } from "../../app/context";
import { useMediaQuery, WORKSPACE_QUERY } from "../../app/media";
import { Button } from "../../components/ui/button";
import { Skeleton } from "../../components/ui/skeleton";
import { cn } from "../../lib/utils";
import { formatLength } from "../../lib/units";
import { bulkheadsOf } from "./bulkheads";
import { strapsOf } from "./straps";
import { ColourLegend } from "./ColourLegend";
import { colouring, type ColourMode } from "./colour-modes";
import type { Marks } from "./control";
import type { Volume } from "./fill";
import { FlatView } from "./FlatView";
import type { PlacedBox } from "./model";
import { MOTION_MS, type StepPlayback } from "./playback";
import type { LoadedPlan } from "./queries";
import { PlaybackBar, StepCard } from "./StepPlayer";
import type { SceneView } from "./scene/camera";
import { hasUnknownSpacing, USUAL_AXLE_SPACING_CM } from "./scene/vehicle-parts";
import type { CameraMove } from "./scene/Studio";
import type { WallMode } from "./scene/VehicleModel";
import { SceneToolbar } from "./SceneToolbar";

/**
 * A lazy 3D picture; a download that failed stays failed, so trying again needs a new one.
 *
 * @returns The lazy component.
 */
export const loadPicture = () => lazy(() => import("./scene/PlanScene"));

// Without WebGL 2 the drawing takes the place of the scene; asked once, the answer never changes.
let graphics: boolean | undefined;
/**
 * Whether the device draws 3D (WebGL 2).
 *
 * @returns The answer, asked once.
 */
export function hasGraphics(): boolean {
  graphics ??= document.createElement("canvas").getContext("webgl2") != null;
  return graphics;
}

/** Props of {@link LoadView}. */
export interface LoadViewProps {
  /** The plan; it has placed units. */
  view: LoadedPlan;
  /** Outlined and faded units: the selection and the filters (CF-02, CF-03). */
  marks: Marks;
  /** What the marks show, in words for screen readers; empty when nothing is marked. */
  marksText: string;
  /** Called with the unit the user points at. */
  onSelect: (unitId: string) => void;
  /** Units the filters keep, or `null` without a filter (CF-03). */
  filtered: { shown: number; total: number } | null;
  /** Free spaces and places for one more item to show, or `null` (CF-04, RP-01). */
  volumes?: readonly Volume[] | null;
  /** Ends the filters. */
  onResetFilter: () => void;
  /** The step-by-step playback (SI-02). */
  playback: StepPlayback;
}

/**
 * The load in its vehicle: in 3D (SI-01), or drawn from the side and from above. The drawing also
 * serves devices without 3D graphics.
 *
 * @param props - Plan and selection.
 * @returns The view.
 */
export function LoadView(props: LoadViewProps) {
  const { t } = useTranslation();
  const view = useWorkspace((w) => w.view);
  const setView = useWorkspace((w) => w.setView);
  const [failed, setFailed] = useState(false);
  const { vehicle } = props.view.answer.plan;
  const { length_cm, width_cm, height_cm } = vehicle.interior;
  const bulkheads = useMemo(() => bulkheadsOf(props.view.answer), [props.view.answer]);
  const [PlanScene, setPlanScene] = useState(loadPicture);
  const possible = hasGraphics() && !failed;
  const giveUp = useCallback(() => {
    setFailed(true);
  }, []);
  if (view === "scene" && possible) {
    return (
      <Guard onError={giveUp}>
        <Scene {...props} PlanScene={PlanScene} onLost={giveUp} />
      </Guard>
    );
  }
  return (
    <div className="flex flex-col items-center gap-4">
      <FlatView
        vehicle={vehicle.name}
        interior={[length_cm, width_cm, height_cm]}
        boxes={props.view.boxes}
        marks={props.marks}
        bulkheads={bulkheads}
      />
      {/* The drawing says what is marked and filtered too, with the way back (CF-02, CF-03). */}
      {props.marksText !== "" && <p className="sr-only">{props.marksText}</p>}
      {props.filtered !== null && <FilterNote {...props.filtered} onReset={props.onResetFilter} />}
      {failed && (
        <p role="status" className="text-center text-sm">
          {t("scene.failed")}
        </p>
      )}
      {hasGraphics() ? (
        <Button
          variant="secondary"
          onClick={() => {
            if (failed) {
              setPlanScene(loadPicture);
              setFailed(false);
            }
            setView("scene");
          }}
        >
          <Box aria-hidden="true" />
          {t(failed ? "scene.retry" : "scene.show")}
        </Button>
      ) : (
        <p className="text-sm text-muted-foreground">{t("scene.unavailable")}</p>
      )}
    </div>
  );
}

/** Keeps a failing 3D picture from taking the page down with it (CLAUDE.md 2.5). */
export class Guard extends Component<
  { onError: () => void; children: ReactNode },
  { failed: boolean }
> {
  override state = { failed: false };

  /**
   * The state after an error below.
   *
   * @returns Failed.
   */
  static getDerivedStateFromError() {
    return { failed: true };
  }

  /** Tells the page, which shows the drawing instead. */
  override componentDidCatch() {
    this.props.onError();
  }

  /**
   * The picture, or nothing once it failed.
   *
   * @returns The children or `null`.
   */
  override render() {
    return this.state.failed ? null : this.props.children;
  }
}

interface SceneProps extends LoadViewProps {
  PlanScene: ReturnType<typeof loadPicture>;
  onLost: () => void;
}

// How much of the cargo space around the step's unit the camera shows when it follows (cm).
const FOLLOW_MARGIN_CM = 220;

/**
 * Where the camera goes when it follows the steps: the cargo space around the step's unit, or
 * the whole vehicle without a step (SI-02).
 *
 * @param focus - The unit of the step, or `null`.
 * @param lengthCm - Length of the cargo space (cm).
 * @param widthCm - Its width (cm).
 * @param heightCm - Its height (cm).
 * @returns The camera move.
 */
export function followMove(
  focus: PlacedBox | null,
  lengthCm: number,
  widthCm: number,
  heightCm: number,
): CameraMove {
  if (focus === null) {
    return { kind: "view", view: "overview" };
  }
  const start = Math.max(0, focus.origin[0] - FOLLOW_MARGIN_CM);
  const end = Math.min(lengthCm, focus.origin[0] + focus.size[0] + FOLLOW_MARGIN_CM);
  return { kind: "frame", min: [start, 0, 0], max: [end, widthCm, heightCm] };
}

function Scene(props: SceneProps) {
  const { view, marks, marksText, onSelect, PlanScene, onLost, playback } = props;
  const { filtered, onResetFilter, volumes = null } = props;
  const { t } = useTranslation();
  const { simulation } = view;
  const { state: playState, dispatch } = playback;
  // The inspector shows the step's instruction; without it, the picture does.
  const inspector = useWorkspace((w) => w.right.open);
  const [follow, setFollow] = useState(true);
  const reducedMotion = useMediaQuery("(prefers-reduced-motion: reduce)");
  const stepIndex = simulation === null ? null : playState.current;
  const step = stepIndex === null ? null : (simulation?.steps[stepIndex] ?? null);
  const setView = useWorkspace((w) => w.setView);
  const units = usePreferences((p) => p.units);
  const language = usePreferences((p) => p.language);
  const wide = useMediaQuery(WORKSPACE_QUERY);
  const { vehicle, tractor } = view.answer.plan;
  const bulkheads = useMemo(() => bulkheadsOf(view.answer), [view.answer]);
  const straps = useMemo(() => strapsOf(view.answer), [view.answer]);
  const [walls, setWalls] = useState<WallMode>("open");
  const [sectionCm, setSectionCm] = useState<number | null>(null);
  const [sliceFromCm, setSliceFromCm] = useState<number | null>(null);
  const [move, setMove] = useState<CameraMove>({ kind: "view", view: "overview" });
  const [preset, setPreset] = useState<SceneView | null>("overview");
  const [ready, setReady] = useState(false);
  const [colourMode, setColourMode] = useState<ColourMode>("packaging");
  const [centreShown, setCentreShown] = useState(true);
  // The legend counts what is on board at the step on screen.
  const onBoard = useMemo(
    () =>
      stepIndex === null ? null : new Set(view.boxes.slice(0, stepIndex + 1).map((box) => box.id)),
    [view.boxes, stepIndex],
  );
  const colours = useMemo(
    () => colouring(colourMode, view.answer, simulation, onBoard),
    [colourMode, view.answer, simulation, onBoard],
  );
  // The centre of gravity of the load on board: at the step, else with the full load (the last
  // step). A refused plan has no steps, and no figures to show it from.
  const lastStep = simulation?.steps.at(-1) ?? null;
  const centre = centreShown ? ((step ?? lastStep)?.load.centreOfGravityCm ?? null) : null;
  const legend =
    colourMode !== "packaging" && colours.legend.length > 0 ? (
      <ColourLegend mode={colourMode} classes={colours.legend} />
    ) : null;
  const showDrawing = useCallback(() => {
    setView("drawing");
  }, [setView]);
  const moveTo = useCallback((next: CameraMove) => {
    setMove(next);
    setPreset(next.kind === "view" ? next.view : null);
  }, []);
  const free = useCallback(() => {
    setPreset(null);
    // Turning the picture by hand ends the cinematic camera: the user decides now.
    setFollow(false);
  }, []);
  const { length_cm: cargoLength, width_cm: cargoWidth, height_cm: cargoHeight } = vehicle.interior;
  const focus = step?.box ?? null;
  // The camera frames each new step while it follows (adjusted while rendering, as React advises
  // for state that depends on other state).
  const [framed, setFramed] = useState<{ focus: PlacedBox | null; follow: boolean }>({
    focus: null,
    follow,
  });
  if (framed.focus !== focus || framed.follow !== follow) {
    setFramed({ focus, follow });
    if (follow) {
      const next = followMove(focus, cargoLength, cargoWidth, cargoHeight);
      setMove(next);
      setPreset(next.kind === "view" ? next.view : null);
    }
  }
  const done = useCallback(() => {
    setReady(true);
  }, []);
  const chosen = view.boxes.filter((box) => marks.chosen.has(box.id));
  const cutting = sectionCm !== null || sliceFromCm !== null;
  const selectedHidden =
    cutting &&
    chosen.length > 0 &&
    chosen.every(
      (box) =>
        box.origin[0] >= (sectionCm ?? cargoLength) ||
        box.origin[0] + box.size[0] <= (sliceFromCm ?? 0),
    );
  const highlight = useMemo(
    () => ({ chosen: marks.chosen, support: marks.support }),
    [marks.chosen, marks.support],
  );
  return (
    <div className={cn("flex flex-col gap-3", wide ? "h-[max(22rem,calc(100cqh-1rem))]" : "")}>
      <figure
        className={cn("relative min-h-0", wide ? "flex-1" : "h-[42dvh] min-h-64 sm:h-[58dvh]")}
      >
        <div
          role="img"
          aria-label={[
            t("view.description", {
              view: t("scene.title"),
              vehicle: vehicle.name,
              units: view.boxes.length,
            }),
            marksText,
          ]
            .filter((part) => part !== "")
            .join(" ")}
          data-ready={ready}
          className="scene-fade absolute inset-0"
        >
          <Suspense fallback={null}>
            <PlanScene
              vehicle={vehicle}
              tractor={tractor ?? null}
              boxes={view.boxes}
              onReady={done}
              onFree={free}
              stepIndex={stepIndex}
              entering={playState.entering}
              motionMs={reducedMotion ? 0 : MOTION_MS / playState.speed}
              centre={centre}
              tints={colourMode === "packaging" ? null : colours.tints}
              stopLabels={colourMode === "packaging" || colourMode === "stop"}
              dimmed={marks.dimmed}
              bulkheads={bulkheads}
              straps={straps}
              steps={view.boxes.length}
              {...{ highlight, onSelect, walls, sectionCm, sliceFromCm, move, onLost, volumes }}
            />
          </Suspense>
        </div>
        {!ready && (
          <div role="status" className="absolute inset-0 grid place-items-center bg-transparent">
            <div className="w-2/3 space-y-3 text-center text-sm">
              <Skeleton className="h-40 w-full bg-surface" />
              {t("scene.loading")}
            </div>
          </div>
        )}
        {wide && !inspector && simulation !== null && step !== null && (
          <StepCard
            simulation={simulation}
            step={step}
            playing={playState.playing}
            className="absolute top-3 right-3 max-h-[calc(100%-1.5rem)] w-80"
          />
        )}
        {wide && legend !== null && (
          <div className="absolute bottom-3 left-3 max-h-[calc(100%-1.5rem)] w-72 overflow-y-auto">
            {legend}
          </div>
        )}
        {(cutting || filtered !== null) && (
          <div className="pointer-events-none absolute inset-x-0 top-0 flex flex-col items-center gap-2">
            {cutting && (
              <SectionNote
                hidden={selectedHidden}
                fromCm={sliceFromCm}
                toCm={sectionCm}
                lengthCm={cargoLength}
                onEnd={() => {
                  setSectionCm(null);
                  setSliceFromCm(null);
                }}
              />
            )}
            {filtered !== null && <FilterNote {...filtered} onReset={onResetFilter} />}
          </div>
        )}
      </figure>
      {/* On a narrow screen the colours are explained right under the picture. */}
      {!wide && legend}
      {simulation === null ? (
        <p role="status" className="text-center text-sm">
          {t("steps.refused")}
        </p>
      ) : (
        <div className="grid gap-1">
          <PlaybackBar
            state={playState}
            dispatch={dispatch}
            follow={follow}
            onFollowChange={setFollow}
          />
          <p className="text-center text-xs text-muted-foreground">
            <span className="pointer-coarse:hidden">{t("steps.keys")} </span>
            {t("steps.motion")}
          </p>
        </div>
      )}
      {!wide && simulation !== null && step !== null && (
        <StepCard simulation={simulation} step={step} playing={playState.playing} />
      )}
      <SceneToolbar
        lengthCm={vehicle.interior.length_cm}
        onWallsChange={setWalls}
        onSectionChange={setSectionCm}
        sliceFromCm={sliceFromCm}
        onSliceFromChange={setSliceFromCm}
        onMove={moveTo}
        view={preset}
        onDrawing={showDrawing}
        colourMode={colourMode}
        onColourModeChange={setColourMode}
        capacityKnown={simulation !== null}
        centre={centreShown}
        onCentreChange={setCentreShown}
        {...{ walls, sectionCm }}
      />
      <p className="text-center text-xs text-muted-foreground">
        {t("scene.simplified")}
        {hasUnknownSpacing(vehicle, tractor ?? null) &&
          ` ${t("scene.spacingAssumed", {
            spacing: formatLength(USUAL_AXLE_SPACING_CM, units, language),
          })}`}
      </p>
    </div>
  );
}

// A section hides part of the load: the picture says so, above all when the selected item is gone.
function SectionNote({
  hidden,
  fromCm,
  toCm,
  lengthCm,
  onEnd,
}: {
  hidden: boolean;
  fromCm: number | null;
  toCm: number | null;
  lengthCm: number;
  onEnd: () => void;
}) {
  const { t } = useTranslation();
  const units = usePreferences((p) => p.units);
  const language = usePreferences((p) => p.language);
  const length = (cm: number) => formatLength(cm, units, language);
  return (
    <div className="pointer-events-auto flex flex-wrap items-center justify-center gap-x-2 rounded-lg bg-surface py-1 pr-1 pl-4 text-sm text-surface-foreground shadow-panel">
      <Scissors aria-hidden="true" className="size-4 shrink-0" />
      <span>
        {fromCm === null && toCm !== null
          ? t("scene.sectionAt", { distance: length(toCm) })
          : t("scene.sliceAt", { from: length(fromCm ?? 0), to: length(toCm ?? lengthCm) })}
      </span>
      <span role="status" className="font-medium">
        {hidden && t("scene.selectedCut")}
      </span>
      <Button variant="ghost" className="px-3" onClick={onEnd}>
        {t("scene.showAll")}
      </Button>
    </div>
  );
}

// The filters fade part of the load: the picture says so, with the way back (CF-03).
function FilterNote({
  shown,
  total,
  onReset,
}: {
  shown: number;
  total: number;
  onReset: () => void;
}) {
  const { t } = useTranslation();
  return (
    <div className="pointer-events-auto flex flex-wrap items-center justify-center gap-x-2 rounded-lg bg-surface py-1 pr-1 pl-4 text-sm text-surface-foreground shadow-panel">
      <ListFilter aria-hidden="true" className="size-4 shrink-0" />
      <span>
        {t(total === 1 ? "control.filteredOne" : "control.filteredMany", { shown, total })}
      </span>
      <Button variant="ghost" className="px-3" onClick={onReset}>
        {t("control.reset")}
      </Button>
    </div>
  );
}
