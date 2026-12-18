import { useFrame, useThree, type ThreeEvent } from "@react-three/fiber";
import {
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
  type RefObject,
} from "react";
import {
  Color,
  DoubleSide,
  FrontSide,
  InstancedBufferAttribute,
  InstancedMesh,
  Matrix4,
  MeshBasicMaterial,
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
import { goodsMaterial, TAG, TINT, TINT_STRENGTH } from "./goods-material";
import { arrivalShift } from "./motion";
import { labelGrid, type Palette, type SceneToken } from "./palette";
import { goodsTexture, labelTexture } from "./textures";
import { useDisposable } from "./useDisposable";

/** Props of {@link LoadModel}. */
export interface LoadModelProps {
  /** The placed units. */
  boxes: readonly PlacedBox[];
  /** The selected units and those that carry them, outlined, or `null` (CF-02). */
  highlight?: Highlight | null;
  /** Units drawn faded: not selected, or left out by a filter (CF-03); `null` for none. */
  dimmed?: ReadonlySet<string> | null;
  /** Called with the unit the user points at. */
  onSelect: (unitId: string) => void;
  /** Section: what lies beyond any of these planes is cut away. */
  cut: readonly Plane[] | null;
  /** Colours of the theme. */
  palette: Palette;
  /** The unit moving into place in the playback, or `null` (SI-02). */
  arriving?: Arrival | null;
  /** Every unit of the plan, when `boxes` shows only those loaded so far. */
  all?: readonly PlacedBox[];
  /** The unit of the step shown, outlined, or `null`. */
  current?: PlacedBox | null;
  /** The unit of the next step, shown as a ghost, or `null`. */
  ghost?: PlacedBox | null;
  /** Colour of every unit in a colour mode (SI-04), or `null` for the natural look. */
  tints?: ReadonlyMap<string, SceneToken> | null;
  /** Whether the stop numbers are drawn on the goods; off in modes they would contradict. */
  stopLabels?: boolean;
}

/** Units outlined in the picture. */
export interface Highlight {
  /** The selected units: one, or every unit of a line. Strong outline. */
  chosen: ReadonlySet<string>;
  /** The units the selected one rests on. Thin outline. */
  support: ReadonlySet<string>;
}

/** A unit moving into place. */
export interface Arrival {
  /** The unit. */
  id: string;
  /** How long it takes (ms). */
  motionMs: number;
  /** Distance of the doors from the front wall (cm). */
  entryCm: number;
}

/**
 * The load. All units with the same surface are one draw call, however many there are (NF-03).
 *
 * @param props - Units, selection, section and colours.
 * @returns The meshes, in the vehicle frame.
 */
export function LoadModel(props: LoadModelProps) {
  const { boxes, onSelect, cut, palette, highlight = null, dimmed = null } = props;
  const { arriving = null, current = null, ghost = null, all = boxes } = props;
  const { tints = null, stopLabels = true } = props;
  // From the whole load: stepping must not draw the labels again or compile new materials.
  const stops = useMemo(
    () =>
      [...new Set(all.flatMap((box) => (box.stop === null ? [] : [box.stop])))].sort(
        (a, b) => a - b,
      ),
    [all],
  );
  const labels = useDisposable(() => labelTexture(stops, palette), [stops, palette]);
  // The meshes hold every unit of the plan and draw only those on board: a step changes one
  // number, never the buffers or the materials (NF-03, the dock mode on a tablet, ADR-0044).
  const groups = useMemo(
    () =>
      LOOKS.flatMap((look) =>
        [false, true].map((round) => ({
          look,
          round,
          boxes: all.filter((box) => box.form.look === look && (box.form.axis !== null) === round),
        })),
      ).filter((group) => group.boxes.length > 0),
    [all],
  );
  const pallets = useMemo(() => all.filter((box) => box.form.palletCm > 0), [all]);
  const onBoard = useMemo(() => new Set(boxes.map((box) => box.id)), [boxes]);
  const chosen = useMemo(
    () => boxes.filter((box) => highlight?.chosen.has(box.id) === true),
    [boxes, highlight],
  );
  const support = useMemo(
    () => boxes.filter((box) => highlight?.support.has(box.id) === true),
    [boxes, highlight],
  );
  return (
    <>
      {groups.map((group) => (
        <Units
          // Another plan needs other buffers.
          key={`${group.look} ${String(group.round)} ${String(group.boxes.length)}`}
          {...group}
          shown={shownOf(group.boxes, onBoard)}
          {...{ labels, stops, dimmed, onSelect, cut, palette, arriving, tints, stopLabels }}
        />
      ))}
      {pallets.length > 0 && (
        <Pallets
          key={pallets.length}
          boxes={pallets}
          shown={shownOf(pallets, onBoard)}
          {...{ cut, palette, onSelect, arriving }}
        />
      )}
      {chosen.length > 0 && <Outline boxes={chosen} colour={palette.primary} cut={cut} />}
      {/* What carries the selected unit: thinner, so the two never read as one selection. */}
      {support.length > 0 && <Outline boxes={support} colour={palette.primary} cut={cut} faint />}
      {/* Where the unit lands and what comes next appear once it has landed: during the motion
          they would look alike. The step's unit is drawn in ink, apart from every stop colour. */}
      <Landed id={current?.id ?? ""} delayMs={arriving?.motionMs ?? 0}>
        {current !== null && (
          <Outline boxes={[current]} colour={palette["scene-focus"]} cut={cut} />
        )}
        {ghost !== null && <Ghost box={ghost} colour={palette.primary} cut={cut} />}
      </Landed>
    </>
  );
}

// The units on board are the first ones of every group: the plan loads in this order.
function shownOf(boxes: readonly PlacedBox[], onBoard: ReadonlySet<string>): number {
  const first = boxes.findIndex((box) => !onBoard.has(box.id));
  return first < 0 ? boxes.length : first;
}

// Draws the first `shown` instances only; the others keep their places for the next steps.
function useShown(mesh: RefObject<InstancedMesh | null>, shown: number): void {
  const invalidate = useThree((state) => state.invalidate);
  useLayoutEffect(() => {
    showFirst(mesh.current, shown);
    invalidate();
  }, [mesh, shown, invalidate]);
}

function showFirst(mesh: InstancedMesh | null, count: number): void {
  if (mesh !== null) {
    mesh.count = count;
  }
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
  shown: number;
  look: Look;
  round: boolean;
  labels: Texture;
  stops: readonly number[];
}

// Further than this the pointer has turned the view and not pressed a unit.
const MOVED_PX = 4;

// Pressing a unit selects it; what is cut away cannot be pressed.
function usePointer(
  boxes: readonly PlacedBox[],
  cut: readonly Plane[] | null,
  onSelect: (unitId: string) => void,
) {
  return {
    // Before React Three Fiber keeps only the nearest hit of every unit: that one may be on its
    // part beyond the section, and the visible cut face behind it would be lost.
    raycast(this: InstancedMesh, raycaster: Raycaster, hits: Intersection[]) {
      const found: Intersection[] = [];
      InstancedMesh.prototype.raycast.call(this, raycaster, found);
      hits.push(
        ...found.filter(
          (hit) => cut === null || cut.every((plane) => plane.distanceToPoint(hit.point) >= 0),
        ),
      );
    },
    onClick: (event: ThreeEvent<MouseEvent>) => {
      const box = event.instanceId === undefined ? undefined : boxes[event.instanceId];
      if (box === undefined || event.delta > MOVED_PX) {
        return;
      }
      event.stopPropagation();
      onSelect(box.id);
    },
  };
}

function Units(props: UnitsProps) {
  const { look, round, boxes, labels, stops, dimmed = null, onSelect, cut, palette } = props;
  const { tints = null, stopLabels = true } = props;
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
  useShown(mesh, props.shown);
  useArrival(mesh, boxes, props.arriving ?? null, bodyMatrix);
  useLayoutEffect(() => {
    const tags = boxes.flatMap((box) => [
      box.stop === null || !stopLabels ? -1 : stops.indexOf(box.stop),
      dimmed?.has(box.id) === true ? 1 : 0,
      box.form.axis === 2 ? 1 : 0,
    ]);
    geometry.setAttribute(TAG, new InstancedBufferAttribute(new Float32Array(tags), 3));
  }, [geometry, boxes, stops, dimmed, stopLabels]);
  useLayoutEffect(() => {
    const colour = new Color();
    const values = boxes.flatMap((box) => {
      const token = tints?.get(box.id);
      if (token === undefined) {
        return [0, 0, 0, 0];
      }
      colour.set(palette[token]);
      return [colour.r, colour.g, colour.b, TINT_STRENGTH];
    });
    geometry.setAttribute(TINT, new InstancedBufferAttribute(new Float32Array(values), 4));
  }, [geometry, boxes, tints, palette]);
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

function moveOne(mesh: InstancedMesh | null, index: number, matrix: Matrix4): void {
  if (mesh === null) {
    return;
  }
  mesh.setMatrixAt(index, matrix);
  mesh.instanceMatrix.needsUpdate = true;
}

function place(mesh: InstancedMesh | null, matrices: readonly Matrix4[]): void {
  if (mesh === null) {
    return;
  }
  matrices.forEach((matrix, i) => {
    mesh.setMatrixAt(i, matrix);
  });
  mesh.instanceMatrix.needsUpdate = true;
  // three.js bounds only the first `count` instances. A step shows fewer units than are placed;
  // bounds of only those would let the camera cull units that come later, so bound them all.
  const shown = mesh.count;
  mesh.count = matrices.length;
  mesh.computeBoundingSphere();
  mesh.computeBoundingBox();
  mesh.count = shown;
}

const QUARTER_TURN = new Matrix4().makeRotationZ(Math.PI / 2);

function palletMatrix({ origin, size, form }: PlacedBox): Matrix4 {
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
}

function Pallets({
  boxes,
  shown,
  cut,
  palette,
  onSelect,
  arriving,
}: Omit<LoadModelProps, "highlight" | "dimmed"> & { shown: number }) {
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
        clippingPlanes: cut === null ? [] : [...cut],
        clipShadows: true,
      }),
    [palette, cut],
  );
  useLayoutEffect(() => {
    place(mesh.current, boxes.map(palletMatrix));
  }, [boxes]);
  useShown(mesh, shown);
  useArrival(mesh, boxes, arriving ?? null, palletMatrix);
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

/**
 * Thick lines around boxes: strong where they are in sight, faint behind others and beyond the
 * section, so that a selected unit never seems to be missing; one faint line for a ghost.
 *
 * @param props - The boxes, their colour, the section planes and whether the line is faint.
 * @returns The lines.
 */
export function Outline({
  boxes,
  colour,
  cut,
  faint = false,
}: {
  boxes: readonly Pick<PlacedBox, "origin" | "size">[];
  colour: string;
  cut: readonly Plane[] | null;
  faint?: boolean;
}) {
  const geometry = useDisposable(
    () =>
      new LineSegmentsGeometry().setPositions(
        edgePoints(boxes.map((box) => bodyOf(box.origin, box.size, 0))),
      ),
    [boxes],
  );
  // The materials outlive the boxes: a step changes the lines' positions only. A material that
  // is disposed may take its compiled shader with it, and compiling one again costs a tablet a
  // large part of a second (NF-03, ADR-0044).
  const materials = useMemo(() => {
    const clippingPlanes = cut === null ? [] : [...cut];
    const material = (options: ConstructorParameters<typeof LineMaterial>[0]) =>
      new LineMaterial({ color: colour, ...options });
    if (faint) {
      return [material({ linewidth: 1.5, transparent: true, opacity: 0.7, clippingPlanes })];
    }
    return [
      material({ linewidth: 1.5, transparent: true, opacity: 0.25, depthTest: false }),
      material({ linewidth: 3, polygonOffset: true, polygonOffsetFactor: -2, clippingPlanes }),
    ];
  }, [colour, cut, faint]);
  useEffect(
    () => () => {
      for (const material of materials) {
        material.dispose();
      }
    },
    [materials],
  );
  const lines = useMemo(
    () =>
      materials.map((material) => {
        const line = new LineSegments2(geometry, material);
        line.raycast = () => undefined;
        return line;
      }),
    [geometry, materials],
  );
  return lines.map((line, i) => <primitive key={i} object={line} name="outline" />);
}

// The soft shadow map is the dearest part of a frame: while a unit moves, its shadow follows on
// every fourth frame only, and exactly once it has landed (NF-03, dock mode on a tablet).
const SHADOW_EVERY_FRAMES = 4;

// The arriving unit moves from behind the doors into its place (SI-02). Its last frame is exactly
// the plan's place: the motion only adds a shift that ends at zero.
function useArrival(
  mesh: RefObject<InstancedMesh | null>,
  boxes: readonly PlacedBox[],
  arriving: Arrival | null,
  matrixOf: (box: PlacedBox) => Matrix4,
): void {
  const get = useThree((state) => state.get);
  const start = useRef<number | null>(null);
  const frames = useRef(0);
  const index = arriving === null ? -1 : boxes.findIndex((box) => box.id === arriving.id);
  const shifted = (t: number) => {
    const box = boxes[index];
    if (box === undefined || arriving === null) {
      return;
    }
    const matrix = matrixOf(box);
    const shift = arrivalShift(t, box.origin[0], arriving.entryCm);
    matrix.setPosition(new Vector3().setFromMatrixPosition(matrix).add(new Vector3(...shift)));
    moveOne(mesh.current, index, matrix);
    const { gl, invalidate } = get();
    frames.current += 1;
    if (t <= 0 || t >= 1 || frames.current % SHADOW_EVERY_FRAMES === 0) {
      gl.shadowMap.needsUpdate = true;
    }
    invalidate();
  };
  useLayoutEffect(() => {
    if (index < 0 || arriving === null || arriving.motionMs <= 0) {
      start.current = null;
      return;
    }
    start.current = performance.now();
    shifted(0);
    const moving = start;
    // An arrival that ends early (paused and resumed, reduced motion turned on) puts the unit
    // exactly in its place: it must never stay where the motion left it.
    return () => {
      if (moving.current !== null) {
        moving.current = null;
        shifted(1);
      }
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- a new arrival starts the motion
  }, [arriving, index, boxes]);
  useFrame(() => {
    if (start.current === null || arriving === null) {
      return;
    }
    const t = (performance.now() - start.current) / arriving.motionMs;
    if (t >= 1) {
      start.current = null;
    }
    shifted(t);
  });
}

// The next step's unit: a faint box with its outline, where it is going to stand.
function Ghost({
  box,
  colour,
  cut,
}: {
  box: PlacedBox;
  colour: string;
  cut: readonly Plane[] | null;
}) {
  const body = bodyOf(box.origin, box.size, 0);
  const material = useDisposable(
    () =>
      new MeshBasicMaterial({
        color: colour,
        transparent: true,
        opacity: 0.14,
        depthWrite: false,
        clippingPlanes: cut === null ? [] : [...cut],
      }),
    [colour, cut],
  );
  const geometry = useDisposable(unitBox, []);
  return (
    <>
      <mesh
        name="ghost"
        geometry={geometry}
        material={material}
        position={body.center}
        scale={body.size}
        raycast={() => undefined}
      />
      <Outline boxes={[box]} colour={colour} cut={cut} faint />
    </>
  );
}

// Its content appears after the given time for every new step `id`, and the picture is drawn
// again then. It stays mounted, only hidden: its materials and shaders are kept (NF-03).
function Landed({ id, delayMs, children }: { id: string; delayMs: number; children: ReactNode }) {
  const [shown, setShown] = useState(delayMs <= 0);
  const [step, setStep] = useState(id);
  // A new step hides it again (adjusted while rendering, as React advises).
  if (step !== id) {
    setStep(id);
    setShown(delayMs <= 0);
  }
  const invalidate = useThree((state) => state.invalidate);
  useEffect(() => {
    if (delayMs <= 0) {
      return;
    }
    const timer = window.setTimeout(() => {
      setShown(true);
      invalidate();
    }, delayMs);
    return () => {
      window.clearTimeout(timer);
    };
  }, [id, delayMs, invalidate]);
  return <group visible={shown}>{children}</group>;
}
