import type { ThreeEvent } from "@react-three/fiber";
import { useEffect, useLayoutEffect, useMemo, useRef } from "react";
import {
  DoubleSide,
  FrontSide,
  InstancedBufferAttribute,
  InstancedMesh,
  Matrix4,
  MeshStandardMaterial,
  Vector3,
  type BufferGeometry,
  type Intersection,
  type Plane,
  type Raycaster,
  type Texture,
} from "three";
import { LineMaterial } from "three/addons/lines/LineMaterial.js";
import { LineSegments2 } from "three/addons/lines/LineSegments2.js";
import { LineSegmentsGeometry } from "three/addons/lines/LineSegmentsGeometry.js";

import type { PlacedBox } from "../model";
import { edgePoints, unitBox, unitCylinder, unitPallet } from "./geometry";
import { bodyOf, LOOKS, type Look } from "./goods";
import { goodsMaterial, TAG } from "./goods-material";
import { labelGrid, type Palette } from "./palette";
import { goodsTexture, labelTexture } from "./textures";
import { useDisposable } from "./useDisposable";

/** Props of {@link LoadModel}. */
export interface LoadModelProps {
  /** The placed units. */
  boxes: readonly PlacedBox[];
  /** Line whose units are highlighted, or `null`. */
  selected: string | null;
  /** Called with the line of a unit the user points at. */
  onSelect: (lineId: string) => void;
  /** Section: what lies beyond this plane is cut away. */
  cut: Plane | null;
  /** Colours of the theme. */
  palette: Palette;
}

/**
 * The load. All units with the same surface are one draw call, however many there are (NF-03).
 *
 * @param props - Units, selection, section and colours.
 * @returns The meshes, in the vehicle frame.
 */
export function LoadModel({ boxes, selected, onSelect, cut, palette }: LoadModelProps) {
  const stops = useMemo(
    () =>
      [...new Set(boxes.flatMap((box) => (box.stop === null ? [] : [box.stop])))].sort(
        (a, b) => a - b,
      ),
    [boxes],
  );
  const labels = useDisposable(() => labelTexture(stops, palette), [stops, palette]);
  const groups = useMemo(
    () =>
      LOOKS.flatMap((look) =>
        [false, true].map((round) => ({
          look,
          round,
          boxes: boxes.filter(
            (box) => box.form.look === look && (box.form.axis !== null) === round,
          ),
        })),
      ).filter((group) => group.boxes.length > 0),
    [boxes],
  );
  const pallets = useMemo(() => boxes.filter((box) => box.form.palletCm > 0), [boxes]);
  const chosen = useMemo(() => boxes.filter((box) => box.lineId === selected), [boxes, selected]);
  return (
    <>
      {groups.map((group) => (
        <Units
          // Another number of units needs another buffer.
          key={`${group.look} ${String(group.round)} ${String(group.boxes.length)}`}
          {...group}
          {...{ labels, stops, selected, onSelect, cut, palette }}
        />
      ))}
      {pallets.length > 0 && (
        <Pallets key={pallets.length} boxes={pallets} {...{ cut, palette, onSelect }} />
      )}
      {chosen.length > 0 && <Outline boxes={chosen} colour={palette.primary} cut={cut} />}
    </>
  );
}

// For a cylinder along x, y or z: the direction of its own x, y and z axis (right-handed).
const TURNS: readonly (readonly [Vector3, Vector3, Vector3])[] = [
  [new Vector3(0, 1, 0), new Vector3(0, 0, 1), new Vector3(1, 0, 0)],
  [new Vector3(-1, 0, 0), new Vector3(0, 0, 1), new Vector3(0, 1, 0)],
  [new Vector3(1, 0, 0), new Vector3(0, 1, 0), new Vector3(0, 0, 1)],
];

function bodyMatrix({ origin, size, form }: PlacedBox): Matrix4 {
  const body = bodyOf(origin, size, form.palletCm);
  const [x, y, z] = TURNS[form.axis ?? 2] ?? [];
  const matrix = new Matrix4();
  if (x !== undefined && y !== undefined && z !== undefined) {
    matrix.makeBasis(x, y, z);
  }
  const along = (axis: Vector3 | undefined) =>
    axis === undefined ? 1 : Math.abs(axis.dot(new Vector3(...body.size)));
  matrix.scale(new Vector3(along(x), along(y), along(z)));
  return matrix.setPosition(...body.center);
}

interface UnitsProps extends LoadModelProps {
  look: Look;
  round: boolean;
  labels: Texture;
  stops: readonly number[];
}

// Further than this the pointer has turned the view and not pressed a unit.
const MOVED_PX = 4;

// Pressing a unit selects its line; what is cut away cannot be pressed.
function usePointer(
  boxes: readonly PlacedBox[],
  cut: Plane | null,
  onSelect: (lineId: string) => void,
) {
  return {
    // Before React Three Fiber keeps only the nearest hit of every unit: that one may be on its
    // part beyond the section, and the visible cut face behind it would be lost.
    raycast(this: InstancedMesh, raycaster: Raycaster, hits: Intersection[]) {
      const found: Intersection[] = [];
      InstancedMesh.prototype.raycast.call(this, raycaster, found);
      hits.push(...found.filter((hit) => cut === null || cut.distanceToPoint(hit.point) >= 0));
    },
    onClick: (event: ThreeEvent<MouseEvent>) => {
      const box = event.instanceId === undefined ? undefined : boxes[event.instanceId];
      if (box === undefined || event.delta > MOVED_PX) {
        return;
      }
      event.stopPropagation();
      onSelect(box.lineId);
    },
  };
}

function Units(props: UnitsProps) {
  const { look, round, boxes, labels, stops, selected, onSelect, cut, palette } = props;
  const mesh = useRef<InstancedMesh>(null);
  const geometry = useDisposable(() => (round ? unitCylinder() : unitBox()), [round]);
  const map = useDisposable(() => goodsTexture(look, palette), [look, palette]);
  const material = useDisposable(
    () => goodsMaterial({ look, round, map, labels, grid: labelGrid(stops.length), palette, cut }),
    [look, round, map, labels, stops, palette, cut],
  );
  useLayoutEffect(() => {
    place(mesh.current, boxes.map(bodyMatrix));
  }, [boxes]);
  useLayoutEffect(() => {
    const tags = boxes.flatMap((box) => [
      box.stop === null ? -1 : stops.indexOf(box.stop),
      selected !== null && box.lineId !== selected ? 1 : 0,
      box.form.axis === 2 ? 1 : 0,
    ]);
    geometry.setAttribute(TAG, new InstancedBufferAttribute(new Float32Array(tags), 3));
  }, [geometry, boxes, stops, selected]);
  const pointer = usePointer(boxes, cut, onSelect);
  return (
    <instancedMesh
      ref={mesh}
      name="goods"
      // As props, not as arguments: new ones must not replace the mesh and lose its places.
      args={[undefined, undefined, boxes.length]}
      geometry={geometry}
      material={material}
      castShadow
      receiveShadow
      {...pointer}
    />
  );
}

function place(mesh: InstancedMesh | null, matrices: readonly Matrix4[]): void {
  if (mesh === null) {
    return;
  }
  matrices.forEach((matrix, i) => {
    mesh.setMatrixAt(i, matrix);
  });
  mesh.instanceMatrix.needsUpdate = true;
  mesh.computeBoundingSphere();
  mesh.computeBoundingBox();
}

const QUARTER_TURN = new Matrix4().makeRotationZ(Math.PI / 2);

function Pallets({ boxes, cut, palette, onSelect }: Omit<LoadModelProps, "selected">) {
  const mesh = useRef<InstancedMesh>(null);
  const pointer = usePointer(boxes, cut, onSelect);
  const geometry = useDisposable<BufferGeometry>(unitPallet, []);
  const material = useDisposable(
    () =>
      new MeshStandardMaterial({
        color: palette["scene-wood"],
        roughness: 0.9,
        // A cut pallet shows the inner sides of its boards.
        side: cut === null ? FrontSide : DoubleSide,
        clippingPlanes: cut === null ? [] : [cut],
        clipShadows: true,
      }),
    [palette, cut],
  );
  useLayoutEffect(() => {
    place(
      mesh.current,
      boxes.map(({ origin, size, form }) => {
        const height = form.palletCm;
        const matrix = new Matrix4().makeTranslation(
          origin[0] + size[0] / 2,
          origin[1] + size[1] / 2,
          origin[2] + height / 2,
        );
        // The boards run along the longer side.
        return size[0] >= size[1]
          ? matrix.scale(new Vector3(size[0] - 1, size[1] - 1, height))
          : matrix.multiply(QUARTER_TURN).scale(new Vector3(size[1] - 1, size[0] - 1, height));
      }),
    );
  }, [boxes]);
  return (
    <instancedMesh
      ref={mesh}
      name="pallets"
      args={[undefined, undefined, boxes.length]}
      geometry={geometry}
      material={material}
      castShadow
      receiveShadow
      {...pointer}
    />
  );
}

// Thick lines around the selected units: strong where they are in sight, faint behind others and
// beyond the section, so that a selected unit never seems to be missing.
function Outline({
  boxes,
  colour,
  cut,
}: {
  boxes: readonly PlacedBox[];
  colour: string;
  cut: Plane | null;
}) {
  const geometry = useDisposable(
    () =>
      new LineSegmentsGeometry().setPositions(
        edgePoints(boxes.map((box) => bodyOf(box.origin, box.size, 0))),
      ),
    [boxes],
  );
  const lines = useMemo(() => {
    const clippingPlanes = cut === null ? [] : [cut];
    const line = (options: ConstructorParameters<typeof LineMaterial>[0]) => {
      const result = new LineSegments2(geometry, new LineMaterial({ color: colour, ...options }));
      result.raycast = () => undefined;
      return result;
    };
    return [
      line({ linewidth: 1.5, transparent: true, opacity: 0.25, depthTest: false }),
      line({ linewidth: 3, polygonOffset: true, polygonOffsetFactor: -2, clippingPlanes }),
    ];
  }, [geometry, colour, cut]);
  useEffect(
    () => () => {
      for (const line of lines) {
        line.material.dispose();
      }
    },
    [lines],
  );
  return lines.map((line, i) => <primitive key={i} object={line} name="outline" />);
}
