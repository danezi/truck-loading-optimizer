import { useEffect, useMemo, useState } from "react";

import type { components } from "../../../api/schema";
import { usePreferences } from "../../../app/context";
import { useMediaQuery } from "../../../app/media";
import { standingAt, type SetBulkhead } from "../bulkheads";
import type { Volume } from "../fill";
import type { StrapStep } from "../straps";
import type { PlacedBox, Vector } from "../model";
import type { Highlight } from "./LoadModel";
import { lightFor, readPalette, type SceneToken } from "./palette";
import { Studio, type CameraMove } from "./Studio";
import { vehicleParts } from "./vehicle-parts";
import type { WallMode } from "./VehicleModel";

/** Props of {@link PlanScene}. */
export interface PlanSceneProps {
  /** The vehicle of the plan. */
  vehicle: components["schemas"]["Vehicle"];
  /** Its tractor, or `null`. */
  tractor: components["schemas"]["Tractor"] | null;
  /** The placed units. */
  boxes: readonly PlacedBox[];
  /** The selected units and what carries them, outlined, or `null` (CF-02). */
  highlight: Highlight | null;
  /** Units drawn faded, or `null` (CF-03). */
  dimmed: ReadonlySet<string> | null;
  /** Called with the unit the user points at. */
  onSelect: (unitId: string) => void;
  /** How the walls are shown. */
  walls: WallMode;
  /** Distance of the section from the front wall (cm), or `null`. */
  sectionCm: number | null;
  /** Start of a slice along the length (cm), or `null` (CF-03). */
  sliceFromCm: number | null;
  /** The last wish of the toolbar. */
  move: CameraMove;
  /** Called when the user has left the ready-made view. */
  onFree: () => void;
  /** Called when the first picture is complete. */
  onReady: () => void;
  /** Called when the graphics card gives up. */
  onLost: () => void;
  /** Index of the playback step shown, or `null` for the whole load (SI-02). */
  stepIndex: number | null;
  /** Whether the step's unit moves into place. */
  entering: boolean;
  /** How long that takes (ms); 0 for no motion. */
  motionMs: number;
  /** Centre of gravity of the load on board (cm), or `null` to hide it (SI-05). */
  centre: Vector | null;
  /** Colour of every unit in a colour mode, or `null` for the natural look (SI-04). */
  tints: ReadonlyMap<string, SceneToken> | null;
  /** Whether the stop numbers are drawn on the goods. */
  stopLabels: boolean;
  /** Free spaces and places for one more item, or `null` (CF-04, RP-01). */
  volumes: readonly Volume[] | null;
  /** The plan's movable bulkheads; each is drawn from the step it is set before (TE-02). */
  bulkheads?: readonly SetBulkhead[];
  /** Number of loading steps, for the bulkheads set after the last one; 0 when unknown. */
  steps?: number;
  /** The plan's top-over straps; each is drawn from the step it is applied after (ADR-0079). */
  straps?: readonly StrapStep[];
}

/**
 * The load of a plan in 3D. Loaded only when it is shown: three.js is by far the largest part of
 * the app.
 *
 * @param props - Plan, selection and what the toolbar asks for.
 * @returns The picture; it fills its parent.
 */
export default function PlanScene({ vehicle, tractor, bulkheads = [], ...props }: PlanSceneProps) {
  const theme = usePreferences((p) => p.theme);
  const darkDevice = useMediaQuery("(prefers-color-scheme: dark)");
  const reducedMotion = useMediaQuery("(prefers-reduced-motion: reduce)");
  const dark = theme === "dark" || (theme === "system" && darkDevice);
  // Drawn again only when a bulkhead is set or taken away, not at every step.
  const standing = standingAt(bulkheads, props.stepIndex, props.steps);
  const standingKey = standing.map((b) => b.label).join(" ");
  const drawing = useMemo(
    () => vehicleParts(vehicle, tractor, standing),
    // eslint-disable-next-line react-hooks/exhaustive-deps -- standingKey stands for the step
    [vehicle, tractor, bulkheads, standingKey],
  );
  // The theme class changes in an effect of the app: read the colours after it.
  const [palette, setPalette] = useState(readPalette);
  useEffect(() => {
    const frame = requestAnimationFrame(() => {
      setPalette((current) => {
        const next = readPalette();
        return JSON.stringify(next) === JSON.stringify(current) ? current : next;
      });
    });
    return () => {
      cancelAnimationFrame(frame);
    };
  }, [dark]);
  return (
    <Studio
      {...props}
      drawing={drawing}
      palette={palette}
      light={lightFor(dark)}
      reducedMotion={reducedMotion}
    />
  );
}
