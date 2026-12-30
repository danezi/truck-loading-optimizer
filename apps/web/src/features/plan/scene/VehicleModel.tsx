import { useLayoutEffect, useMemo, useRef } from "react";
import {
  BackSide,
  CylinderGeometry,
  DoubleSide,
  EdgesGeometry,
  FrontSide,
  Matrix4,
  Vector3,
  type InstancedMesh,
  type Plane,
} from "three";

import type { Vector } from "../model";
import {
  boxBetween,
  cabGeometry,
  doorLines,
  merged,
  panelGeometry,
  sectionLines,
  windowGeometry,
} from "./geometry";
import type { Palette } from "./palette";
import { floorTexture } from "./textures";
import { useDisposable } from "./useDisposable";
import type { Finish, Part, VehicleParts, Wheel } from "./vehicle-parts";

/** How walls, roof and doors are shown: open towards the viewer, see-through, or not at all. */
export const WALL_MODES = ["open", "glass", "hidden"] as const;

/** How walls, roof and doors are shown. */
export type WallMode = (typeof WALL_MODES)[number];

/** Props of {@link VehicleModel}. */
export interface VehicleModelProps {
  /** The parts. */
  drawing: VehicleParts;
  /** How the walls are shown. */
  walls: WallMode;
  /** Section: walls beyond any of these planes are cut away. */
  cut: readonly Plane[] | null;
  /** Distance of the section from the front wall (cm), or `null`. */
  sectionCm: number | null;
  /** Start of a slice: distance from the front wall (cm), or `null` (CF-03). */
  sliceFromCm?: number | null;
  /** Colours of the theme. */
  palette: Palette;
}

const FINISHES = ["paint", "steel", "lamp", "beam", "zone"] as const satisfies readonly Finish[];

const FINISH: Readonly<
  Record<(typeof FINISHES)[number], { roughness: number; metalness: number }>
> = {
  paint: { roughness: 0.42, metalness: 0.05 },
  steel: { roughness: 0.55, metalness: 0.45 },
  lamp: { roughness: 0.3, metalness: 0 },
  beam: { roughness: 0.15, metalness: 0.1 },
  zone: { roughness: 0.8, metalness: 0 },
};

/**
 * The vehicle: chassis, wheels, cab, floor and walls.
 *
 * @param props - Parts, walls, section and colours.
 * @returns The meshes, in the vehicle frame.
 */
export function VehicleModel(props: VehicleModelProps) {
  const { drawing, walls, cut, sectionCm, sliceFromCm = null, palette } = props;
  return (
    <>
      {FINISHES.flatMap((finish) =>
        [false, true].map((thin) => (
          <Solid
            key={`${finish} ${String(thin)}`}
            {...{ drawing, finish, thin }}
            // Zones belong to the cargo space: a section goes through them as through the load.
            cut={finish === "zone" ? cut : null}
            colour={palette[`scene-${finish}`]}
          />
        )),
      )}
      <Clearances drawing={drawing} cut={cut} palette={palette} />
      <Bulkheads drawing={drawing} cut={cut} palette={palette} />
      <Floor drawing={drawing} palette={palette} />
      <Wheels wheels={drawing.wheels} palette={palette} />
      {drawing.cab !== null && <CabModel cab={drawing.cab} palette={palette} />}
      {sectionCm !== null && <SectionFrame drawing={drawing} at={sectionCm} palette={palette} />}
      {sliceFromCm !== null && (
        <SectionFrame drawing={drawing} at={sliceFromCm} palette={palette} />
      )}
      {walls !== "hidden" && (
        <Walls drawing={drawing} glass={walls === "glass"} cut={cut} palette={palette} />
      )}
    </>
  );
}

function Solid({
  drawing,
  finish,
  thin,
  cut,
  colour,
}: {
  drawing: VehicleParts;
  finish: (typeof FINISHES)[number];
  thin: boolean;
  cut: readonly Plane[] | null;
  colour: string;
}) {
  const parts = useMemo(
    () => drawing.parts.filter((part) => part.finish === finish && (part.thin ?? false) === thin),
    [drawing, finish, thin],
  );
  const geometry = useDisposable(
    () => merged(parts.map((part) => boxBetween(part.min, part.max))),
    [parts],
  );
  if (parts.length === 0) {
    return null;
  }
  return (
    <mesh name={finish} geometry={geometry} castShadow={!thin} receiveShadow>
      <meshStandardMaterial
        color={colour}
        {...FINISH[finish]}
        side={cut === null ? FrontSide : DoubleSide}
        clippingPlanes={cut === null ? [] : [...cut]}
      />
    </mesh>
  );
}

// Air that has to stay free (FL-07).
function Clearances({
  drawing,
  cut,
  palette,
}: {
  drawing: VehicleParts;
  cut: readonly Plane[] | null;
  palette: Palette;
}) {
  const parts = useMemo(
    () => drawing.parts.filter((part) => part.finish === "clearance"),
    [drawing],
  );
  const geometry = useDisposable(
    () => merged(parts.map((part) => boxBetween(part.min, part.max))),
    [parts],
  );
  if (parts.length === 0) {
    return null;
  }
  return (
    <mesh name="clearance" geometry={geometry}>
      <meshBasicMaterial
        color={palette["scene-zone"]}
        transparent
        opacity={0.2}
        depthWrite={false}
        clippingPlanes={cut === null ? [] : [...cut]}
      />
    </mesh>
  );
}

// Movable bulkheads the loader sets (TE-02, ADR-0062): see-through with crisp edges, so that the
// compartment in front stays visible and the wall is not taken for a forbidden zone.
function Bulkheads({
  drawing,
  cut,
  palette,
}: {
  drawing: VehicleParts;
  cut: readonly Plane[] | null;
  palette: Palette;
}) {
  const parts = useMemo(
    () => drawing.parts.filter((part) => part.finish === "bulkhead"),
    [drawing],
  );
  // Edges need a geometry with corners: nothing is built without a bulkhead.
  return parts.length === 0 ? null : <BulkheadMeshes parts={parts} cut={cut} palette={palette} />;
}

function BulkheadMeshes({
  parts,
  cut,
  palette,
}: {
  parts: readonly Part[];
  cut: readonly Plane[] | null;
  palette: Palette;
}) {
  const geometry = useDisposable(
    () => merged(parts.map((part) => boxBetween(part.min, part.max))),
    [parts],
  );
  const edges = useDisposable(() => new EdgesGeometry(geometry), [geometry]);
  const clippingPlanes = cut === null ? [] : [...cut];
  return (
    <>
      <mesh name="bulkhead" geometry={geometry}>
        <meshStandardMaterial
          color={palette["scene-bulkhead"]}
          roughness={0.6}
          transparent
          opacity={0.4}
          depthWrite={false}
          side={DoubleSide}
          clippingPlanes={clippingPlanes}
        />
      </mesh>
      <lineSegments name="bulkhead edges" geometry={edges}>
        <lineBasicMaterial color={palette["scene-bulkhead"]} clippingPlanes={clippingPlanes} />
      </lineSegments>
    </>
  );
}

const TILE_CM = 180;

function Floor({ drawing, palette }: { drawing: VehicleParts; palette: Palette }) {
  const floor = drawing.parts.find((part) => part.finish === "floor");
  const size: Vector = floor
    ? [floor.max[0] - floor.min[0], floor.max[1] - floor.min[1], floor.max[2] - floor.min[2]]
    : [1, 1, 1];
  const [length, width] = size;
  const texture = useDisposable(() => {
    const result = floorTexture(palette);
    result.repeat.set(length / TILE_CM, width / TILE_CM);
    return result;
  }, [palette, length, width]);
  if (floor === undefined) {
    return null;
  }
  return (
    <mesh
      name="floor"
      position={[length / 2, width / 2, (floor.min[2] + floor.max[2]) / 2]}
      castShadow
      receiveShadow
    >
      <boxGeometry args={[...size]} />
      <meshStandardMaterial map={texture} roughness={0.85} />
    </mesh>
  );
}

function Wheels({ wheels, palette }: { wheels: readonly Wheel[]; palette: Palette }) {
  const tyres = useRef<InstancedMesh>(null);
  const rims = useRef<InstancedMesh>(null);
  // Cylinders stand along y in three.js, which is across the vehicle: just like a wheel.
  const tyre = useDisposable(() => new CylinderGeometry(1, 1, 1, 44), []);
  const rim = useDisposable(() => new CylinderGeometry(0.56, 0.5, 1.04, 32), []);
  useLayoutEffect(() => {
    wheels.forEach(({ center, radius, width }, i) => {
      const matrix = new Matrix4()
        .makeScale(radius, width, radius)
        .setPosition(new Vector3(...center));
      tyres.current?.setMatrixAt(i, matrix);
      rims.current?.setMatrixAt(i, matrix);
    });
    for (const mesh of [tyres.current, rims.current]) {
      if (mesh !== null) {
        mesh.instanceMatrix.needsUpdate = true;
        mesh.computeBoundingSphere();
      }
    }
  }, [wheels]);
  if (wheels.length === 0) {
    return null;
  }
  return (
    <group key={wheels.length}>
      <instancedMesh ref={tyres} name="tyres" args={[tyre, undefined, wheels.length]} castShadow>
        <meshStandardMaterial color={palette["scene-rubber"]} roughness={0.92} />
      </instancedMesh>
      <instancedMesh ref={rims} name="rims" args={[rim, undefined, wheels.length]}>
        <meshStandardMaterial color={palette["scene-rim"]} roughness={0.35} metalness={0.7} />
      </instancedMesh>
    </group>
  );
}

function CabModel({ cab, palette }: { cab: NonNullable<VehicleParts["cab"]>; palette: Palette }) {
  const body = useDisposable(() => cabGeometry(cab), [cab]);
  const windows = useDisposable(() => windowGeometry(cab), [cab]);
  return (
    <>
      <mesh name="cab" geometry={body} castShadow receiveShadow>
        <meshStandardMaterial color={palette["scene-paint"]} {...FINISH.paint} />
      </mesh>
      <mesh name="windows" geometry={windows}>
        <meshStandardMaterial
          color={palette["scene-window"]}
          roughness={0.08}
          metalness={0.3}
          side={DoubleSide}
        />
      </mesh>
    </>
  );
}

function Walls({
  drawing,
  glass,
  cut,
  palette,
}: {
  drawing: VehicleParts;
  glass: boolean;
  cut: readonly Plane[] | null;
  palette: Palette;
}) {
  const surface = useDisposable(() => panelGeometry(drawing.panels), [drawing]);
  const doors = useDisposable(() => doorLines(drawing.panels), [drawing]);
  const clippingPlanes = cut === null ? [] : [...cut];
  return (
    <>
      <mesh name="walls" geometry={surface} receiveShadow={!glass}>
        {glass ? (
          <meshBasicMaterial
            color={palette["scene-glass"]}
            side={DoubleSide}
            transparent
            opacity={0.24}
            depthWrite={false}
            clippingPlanes={clippingPlanes}
          />
        ) : (
          // Drawn from the inside only: whatever stands between viewer and load is open. Slightly
          // behind the posts that touch them, so that their edges do not flicker.
          <meshStandardMaterial
            color={palette["scene-wall"]}
            roughness={0.7}
            side={BackSide}
            polygonOffset
            polygonOffsetFactor={1}
            polygonOffsetUnits={1}
            clippingPlanes={clippingPlanes}
          />
        )}
      </mesh>
      {glass && (
        <lineSegments name="doors" geometry={doors}>
          <lineBasicMaterial color={palette["scene-steel"]} clippingPlanes={clippingPlanes} />
        </lineSegments>
      )}
    </>
  );
}

// The section's outline on floor, walls and roof: a wanted cut, not a broken picture.
function SectionFrame({
  drawing,
  at,
  palette,
}: {
  drawing: VehicleParts;
  at: number;
  palette: Palette;
}) {
  const geometry = useDisposable(() => sectionLines(drawing.panels, at), [drawing, at]);
  return (
    <lineSegments name="section" geometry={geometry}>
      <lineBasicMaterial color={palette.primary} />
    </lineSegments>
  );
}
