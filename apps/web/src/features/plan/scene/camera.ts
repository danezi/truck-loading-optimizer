/**
 * Where the camera stands (SI-01). Directions and points are in the vehicle frame (cm): the camera
 * looks from a direction at a box that has to fit into the picture.
 */
import type { Vector } from "../model";

/** The ready-made views. */
export const VIEWS = ["overview", "doors", "side", "top"] as const;

/** A ready-made view. */
export type SceneView = (typeof VIEWS)[number];

/** Vertical opening angle of the camera (degrees): long enough for nearly straight lines. */
export const FIELD_OF_VIEW = 28;

// From where each view looks: along the vehicle, across it, and up. The left wall is in front.
const FROM: Readonly<Record<SceneView, Vector>> = {
  overview: [0.62, -1, 0.5],
  doors: [1, -0.12, 0.26],
  side: [0, -1, 0.06],
  top: [0, -0.001, 1],
};

// A little air around the vehicle.
const MARGIN = 1.06;

/** A place of the camera, as the orbit controls take it. */
export interface CameraPlace {
  /** Angle around the vertical axis (rad); 0 looks straight at the left wall. */
  azimuth: number;
  /** Angle from straight above (rad). */
  polar: number;
  /** Distance to the target (cm). */
  distance: number;
  /** What it looks at (cm). */
  target: Vector;
}

const dot = (a: Vector, b: Vector) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];

/**
 * Where the camera stands so that a box fits into the picture.
 *
 * @param view - The view.
 * @param box - Lowest and highest corner of what must be visible (cm).
 * @param box.min - Lowest corner.
 * @param box.max - Highest corner.
 * @param aspect - Width over height of the picture.
 * @returns The place.
 */
export function placeFor(
  view: SceneView,
  box: { min: Vector; max: Vector },
  aspect: number,
): CameraPlace {
  const { min, max } = box;
  const target: Vector = [(min[0] + max[0]) / 2, (min[1] + max[1]) / 2, (min[2] + max[2]) / 2];
  const from = FROM[view];
  const length = Math.hypot(...from);
  const back: Vector = [from[0] / length, from[1] / length, from[2] / length];
  const azimuth = Math.atan2(back[0], -back[1]);
  const polar = Math.acos(back[2]);
  const right: Vector = [Math.cos(azimuth), Math.sin(azimuth), 0];
  const up: Vector = [
    right[1] * -back[2],
    right[0] * back[2],
    right[1] * back[0] - right[0] * back[1],
  ];
  const tall = Math.tan((FIELD_OF_VIEW * Math.PI) / 360);
  let distance = 0;
  for (const x of [min[0], max[0]]) {
    for (const y of [min[1], max[1]]) {
      for (const z of [min[2], max[2]]) {
        const corner: Vector = [x - target[0], y - target[1], z - target[2]];
        const needed = Math.max(
          Math.abs(dot(corner, right)) / (tall * aspect),
          Math.abs(dot(corner, up)) / tall,
        );
        // Corners nearer to the camera need more room than those behind the target.
        distance = Math.max(distance, needed + dot(corner, back));
      }
    }
  }
  return { azimuth, polar, distance: distance * MARGIN, target };
}
