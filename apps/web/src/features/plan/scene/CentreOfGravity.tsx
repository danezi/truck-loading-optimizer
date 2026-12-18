import { CylinderGeometry, MeshBasicMaterial, RingGeometry, SphereGeometry } from "three";

import type { Vector } from "../model";
import type { Palette } from "./palette";
import { useDisposable } from "./useDisposable";

/** Radius of the marker (cm): seen in a whole trailer, small beside a parcel. */
const RADIUS_CM = 11;

/** Width of the light ring around it, so that it stands out on any goods (cm). */
const HALO_CM = 4;

// Drawn over the goods: the centre of gravity mostly lies inside the load.
const ON_TOP = 10;

/** Props of {@link CentreOfGravity}. */
export interface CentreOfGravityProps {
  /** Where it is, in the vehicle frame (cm), as the server computed it (SI-05). */
  at: Vector;
  /** Colours of the theme. */
  palette: Palette;
}

/**
 * The centre of gravity of the load on board (SI-05, RE-01): a ball, its plumb line and its foot on
 * the floor, visible through the goods.
 *
 * @param props - Its place and the colours.
 * @returns The marker, in the vehicle frame.
 */
export function CentreOfGravity({ at, palette }: CentreOfGravityProps) {
  const [x, y, z] = at;
  const colour = palette["scene-focus"];
  const back = palette["scene-ground"];
  const solid = useDisposable(
    () => new MeshBasicMaterial({ color: colour, depthTest: false, transparent: true }),
    [colour],
  );
  const faint = useDisposable(
    () =>
      new MeshBasicMaterial({ color: colour, depthTest: false, transparent: true, opacity: 0.55 }),
    [colour],
  );
  const ground = useDisposable(
    () => new MeshBasicMaterial({ color: back, depthTest: false, transparent: true }),
    [back],
  );
  const ball = useDisposable(() => new SphereGeometry(RADIUS_CM, 24, 16), []);
  const halo = useDisposable(() => new SphereGeometry(RADIUS_CM + HALO_CM, 24, 16), []);
  const plumb = useDisposable(() => new CylinderGeometry(1, 1, 1, 8), []);
  const foot = useDisposable(() => new RingGeometry(RADIUS_CM * 0.9, RADIUS_CM * 1.3, 32), []);
  return (
    <group name="centre-of-gravity">
      <mesh geometry={halo} material={ground} position={[x, y, z]} renderOrder={ON_TOP} />
      <mesh geometry={ball} material={solid} position={[x, y, z]} renderOrder={ON_TOP + 1} />
      {z > RADIUS_CM && (
        // The cylinder stands along its own y axis: a quarter turn stands it on the floor.
        <mesh
          geometry={plumb}
          material={faint}
          position={[x, y, z / 2]}
          rotation={[Math.PI / 2, 0, 0]}
          scale={[1, z, 1]}
          renderOrder={ON_TOP}
        />
      )}
      <mesh geometry={foot} material={faint} position={[x, y, 0.2]} renderOrder={ON_TOP} />
    </group>
  );
}
