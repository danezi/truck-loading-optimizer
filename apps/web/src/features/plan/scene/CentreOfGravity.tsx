import { useEffect, useMemo } from "react";
import { MeshBasicMaterial, RingGeometry, SpriteMaterial } from "three";
import { LineMaterial } from "three/addons/lines/LineMaterial.js";
import { LineSegments2 } from "three/addons/lines/LineSegments2.js";
import { LineSegmentsGeometry } from "three/addons/lines/LineSegmentsGeometry.js";

import type { Vector } from "../model";
import { FIELD_OF_VIEW } from "./camera";
import type { Palette } from "./palette";
import { cogTexture } from "./textures";
import { useDisposable } from "./useDisposable";

/** Size of the symbol as a share of the picture's height: the same at any distance. */
const SYMBOL_SHARE = 0.045;

// A sprite without size attenuation is drawn as if one unit from the camera, where the picture is
// 2·tan(fov/2) units high.
const SYMBOL_SCALE = SYMBOL_SHARE * 2 * Math.tan(((FIELD_OF_VIEW / 2) * Math.PI) / 180);

/** Dashes of the plumb line (cm). */
const DASH_CM = 6;
const GAP_CM = 4;

/** Radius of the foot on the floor (cm). */
const FOOT_CM = 12;

// A marker, not a target: clicks go to the goods behind it.
const NO_HIT = () => undefined;

// Drawn over the goods: the centre of gravity mostly lies inside the load.
const ON_TOP = 10;

/** Props of {@link CentreOfGravity}. */
export interface CentreOfGravityProps {
  /** Where it is, in the vehicle frame (cm), as the server computed it (SI-05). */
  at: Vector;
  /** Colours of the theme. */
  palette: Palette;
}

function dashes(x: number, y: number, z: number): number[] {
  const points: number[] = [];
  for (let low = 0; low < z; low += DASH_CM + GAP_CM) {
    points.push(x, y, low, x, y, Math.min(low + DASH_CM, z));
  }
  return points;
}

/**
 * The centre of gravity of the load on board (SI-05, RE-02): the quartered disc, a dashed plumb
 * line and its foot on the floor. The disc keeps its size on screen and shows through the goods;
 * the foot is hidden by what stands on it, with a faint trace through.
 *
 * @param props - Its place and the colours.
 * @returns The marker, in the vehicle frame.
 */
export function CentreOfGravity({ at, palette }: CentreOfGravityProps) {
  const [x, y, z] = at;
  const colour = palette["scene-cog"];
  const map = useDisposable(() => cogTexture(palette), [palette]);
  const symbol = useDisposable(
    () => new SpriteMaterial({ map, depthTest: false, sizeAttenuation: false, transparent: true }),
    [map],
  );
  const foot = useDisposable(() => new RingGeometry(FOOT_CM * 0.6, FOOT_CM, 32), []);
  const solid = useDisposable(() => new MeshBasicMaterial({ color: colour }), [colour]);
  const trace = useDisposable(
    () =>
      new MeshBasicMaterial({ color: colour, depthTest: false, transparent: true, opacity: 0.3 }),
    [colour],
  );
  const geometry = useDisposable(
    () => new LineSegmentsGeometry().setPositions(dashes(x, y, z)),
    [x, y, z],
  );
  const plumb = useMemo(() => {
    const line = new LineSegments2(
      geometry,
      new LineMaterial({ color: colour, linewidth: 2, depthTest: false, transparent: true }),
    );
    line.raycast = () => undefined;
    line.renderOrder = ON_TOP;
    return line;
  }, [geometry, colour]);
  useEffect(
    () => () => {
      plumb.material.dispose();
    },
    [plumb],
  );
  return (
    <group name="centre-of-gravity">
      <sprite
        raycast={NO_HIT}
        material={symbol}
        position={[x, y, z]}
        scale={[SYMBOL_SCALE, SYMBOL_SCALE, 1]}
        renderOrder={ON_TOP + 1}
      />
      <primitive object={plumb} />
      <mesh raycast={NO_HIT} geometry={foot} material={solid} position={[x, y, 0.3]} />
      <mesh
        raycast={NO_HIT}
        geometry={foot}
        material={trace}
        position={[x, y, 0.3]}
        renderOrder={ON_TOP}
      />
    </group>
  );
}
