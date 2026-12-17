import { Box, Scissors } from "lucide-react";
import { Component, lazy, Suspense, useCallback, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { usePreferences, useWorkspace } from "../../app/context";
import { useMediaQuery, WORKSPACE_QUERY } from "../../app/media";
import { Button } from "../../components/ui/button";
import { Skeleton } from "../../components/ui/skeleton";
import { cn } from "../../lib/utils";
import { formatLength } from "../../lib/units";
import { FlatView } from "./FlatView";
import type { PlanView } from "./model";
import type { SceneView } from "./scene/camera";
import { hasUnknownSpacing, USUAL_AXLE_SPACING_CM } from "./scene/vehicle-parts";
import type { CameraMove } from "./scene/Studio";
import type { WallMode } from "./scene/VehicleModel";
import { SceneToolbar } from "./SceneToolbar";

// A download that failed stays failed: trying again needs a new one.
const loadPicture = () => lazy(() => import("./scene/PlanScene"));

// Without WebGL 2 the drawing takes the place of the scene; asked once, the answer never changes.
let graphics: boolean | undefined;
function hasGraphics(): boolean {
  graphics ??= document.createElement("canvas").getContext("webgl2") != null;
  return graphics;
}

/** Props of {@link LoadView}. */
export interface LoadViewProps {
  /** The plan; it has placed units. */
  view: PlanView;
  /** Line whose units are highlighted, or `null`. */
  selected: string | null;
  /** Called with the line of a unit the user points at. */
  onSelect: (lineId: string) => void;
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
        selected={props.selected}
      />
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

// The 3D picture must never take the plan down with it (CLAUDE.md 2.5).
class Guard extends Component<{ onError: () => void; children: ReactNode }, { failed: boolean }> {
  override state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  override componentDidCatch() {
    this.props.onError();
  }

  override render() {
    return this.state.failed ? null : this.props.children;
  }
}

interface SceneProps extends LoadViewProps {
  PlanScene: ReturnType<typeof loadPicture>;
  onLost: () => void;
}

function Scene({ view, selected, onSelect, PlanScene, onLost }: SceneProps) {
  const { t } = useTranslation();
  const setView = useWorkspace((w) => w.setView);
  const units = usePreferences((p) => p.units);
  const language = usePreferences((p) => p.language);
  const wide = useMediaQuery(WORKSPACE_QUERY);
  const { vehicle, tractor } = view.answer.plan;
  const [walls, setWalls] = useState<WallMode>("open");
  const [sectionCm, setSectionCm] = useState<number | null>(null);
  const [move, setMove] = useState<CameraMove>({ kind: "view", view: "overview" });
  const [preset, setPreset] = useState<SceneView | null>("overview");
  const [ready, setReady] = useState(false);
  const showDrawing = useCallback(() => {
    setView("drawing");
  }, [setView]);
  const moveTo = useCallback((next: CameraMove) => {
    setMove(next);
    setPreset(next.kind === "view" ? next.view : null);
  }, []);
  const free = useCallback(() => {
    setPreset(null);
  }, []);
  const done = useCallback(() => {
    setReady(true);
  }, []);
  const chosen = view.boxes.filter((box) => box.lineId === selected);
  const selectedHidden =
    sectionCm !== null && chosen.length > 0 && chosen.every((box) => box.origin[0] >= sectionCm);
  return (
    <div className={cn("flex flex-col gap-3", wide ? "h-[max(22rem,calc(100cqh-1rem))]" : "")}>
      <figure
        className={cn("relative min-h-0", wide ? "flex-1" : "h-[42dvh] min-h-64 sm:h-[58dvh]")}
      >
        <div
          role="img"
          aria-label={t("view.description", {
            view: t("scene.title"),
            vehicle: vehicle.name,
            units: view.boxes.length,
          })}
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
              {...{ selected, onSelect, walls, sectionCm, move, onLost }}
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
        {sectionCm !== null && (
          <SectionNote
            hidden={selectedHidden}
            sectionCm={sectionCm}
            onEnd={() => {
              setSectionCm(null);
            }}
          />
        )}
      </figure>
      <SceneToolbar
        lengthCm={vehicle.interior.length_cm}
        onWallsChange={setWalls}
        onSectionChange={setSectionCm}
        onMove={moveTo}
        view={preset}
        onDrawing={showDrawing}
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
  sectionCm,
  onEnd,
}: {
  hidden: boolean;
  sectionCm: number;
  onEnd: () => void;
}) {
  const { t } = useTranslation();
  const units = usePreferences((p) => p.units);
  const language = usePreferences((p) => p.language);
  return (
    <div className="absolute inset-x-0 top-0 flex justify-center">
      <div className="flex flex-wrap items-center justify-center gap-x-2 rounded-lg bg-surface py-1 pr-1 pl-4 text-sm text-surface-foreground shadow-panel">
        <Scissors aria-hidden="true" className="size-4 shrink-0" />
        <span>{t("scene.sectionAt", { distance: formatLength(sectionCm, units, language) })}</span>
        <span role="status" className="font-medium">
          {hidden && t("scene.selectedCut")}
        </span>
        <Button variant="ghost" className="px-3" onClick={onEnd}>
          {t("scene.showAll")}
        </Button>
      </div>
    </div>
  );
}
