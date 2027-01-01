import { useEffect, useMemo } from "react";
import { LineMaterial } from "three/addons/lines/LineMaterial.js";
import { LineSegments2 } from "three/addons/lines/LineSegments2.js";
import { LineSegmentsGeometry } from "three/addons/lines/LineSegmentsGeometry.js";
import type { Plane } from "three";

import type { StrapStep } from "../straps";
import type { Palette } from "./palette";
import { useDisposable } from "./useDisposable";

/** Width of a strap on screen (px): webbing, clearly thinner than an edge of the goods. */
const WIDTH_PX = 3;

/** Width of its dark casing (px): the strap reads on any colour of the goods. */
const CASING_PX = 6;

/** Lift off the goods' tops (cm), so that the strap is not hidden in their faces. */
const LIFT_CM = 0.8;

/** Props of {@link Straps}. */
export interface StrapsProps {
  /** The straps in place at the step shown. */
  straps: readonly StrapStep[];
  /** Colours of the theme. */
  palette: Palette;
  /** Section planes, or `null`. */
  cut: Plane[] | null;
}

/**
 * The strap lines as segment end points (cm, vehicle frame): from the left lashing point over the
 * corners on the goods, at the strap's x, to the right lashing point. A strap whose path the check
 * could not read is left out: a line through the goods would mislead.
 *
 * @param straps - The straps in place.
 * @returns x, y, z of every segment's two ends, one after the other.
 */
export function segments(straps: readonly StrapStep[]): number[] {
  const points: number[] = [];
  for (const strap of straps) {
    if (strap.problem !== null || strap.path.length < 3) {
      continue;
    }
    const last = strap.path.length - 1;
    const at = (index: number): [number, number, number] => {
      const corner = strap.path[index] ?? [0, 0];
      if (index === 0) {
        return [strap.left[0], strap.left[1], strap.left[2]];
      }
      if (index === last) {
        return [strap.right[0], strap.right[1], strap.right[2]];
      }
      return [strap.xCm, corner[0], corner[1] + LIFT_CM];
    };
    for (let i = 1; i <= last; i += 1) {
      points.push(...at(i - 1), ...at(i));
    }
  }
  return points;
}

/**
 * The listed top-over straps (ADR-0079): each from its left lashing point over the tops it
 * crosses to its right one, along the path the validator reads. Drawn only, never judged.
 *
 * @param props - The straps, the colours and the section.
 * @returns The lines, in the vehicle frame.
 */
export function Straps({ straps, palette, cut }: StrapsProps) {
  const colour = palette["scene-strap"];
  const casing = palette["scene-shadow"];
  const geometry = useDisposable(
    () => new LineSegmentsGeometry().setPositions(segments(straps)),
    [straps],
  );
  const lines = useMemo(() => {
    const make = (color: string, linewidth: number, order: number) => {
      const line = new LineSegments2(
        geometry,
        new LineMaterial({ color, linewidth, clippingPlanes: cut ?? [] }),
      );
      line.raycast = () => undefined; // a marker: clicks go to the goods
      line.renderOrder = order;
      return line;
    };
    // The casing first, the webbing over it.
    return [make(casing, CASING_PX, 0), make(colour, WIDTH_PX, 1)];
  }, [geometry, colour, casing, cut]);
  useEffect(
    () => () => {
      for (const line of lines) {
        line.material.dispose();
      }
    },
    [lines],
  );
  return (
    <group name="straps">
      {lines.map((line, index) => (
        <primitive key={index} object={line} />
      ))}
    </group>
  );
}
