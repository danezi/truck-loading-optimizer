import { CameraControls, Environment, Lightformer } from "@react-three/drei";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { EffectComposer, N8AO, ToneMapping } from "@react-three/postprocessing";
import { ToneMappingMode } from "postprocessing";
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { NeutralToneMapping, Object3D, Plane, Vector3, VSMShadowMap } from "three";

import type { Volume } from "../fill";
import type { PlacedBox, Vector } from "../model";
import { strapsAt, type StrapStep } from "../straps";
import { FIELD_OF_VIEW, placeFor, type SceneView } from "./camera";
import { CentreOfGravity } from "./CentreOfGravity";
import { LoadModel, type Highlight } from "./LoadModel";
import type { Light, Palette, SceneToken } from "./palette";
import { FRAMES_MEASURED, nextQuality, type Quality } from "./quality";
import { poolTexture, spotTexture } from "./textures";
import { useDisposable } from "./useDisposable";
import { Straps } from "./Straps";
import { Volumes } from "./Volumes";
import { VehicleModel, type WallMode } from "./VehicleModel";
import { boundsOf, type VehicleParts } from "./vehicle-parts";

const TO_FRONT = new Vector3(-1, 0, 0);
const TO_DOORS = new Vector3(1, 0, 0);

/** No straps: one array, so that the memo below keeps its value. */
const NO_STRAPS: readonly StrapStep[] = [];

/** Something the toolbar asks the camera to do. */
export type CameraMove =
  | { kind: "view"; view: SceneView }
  | { kind: "zoom"; by: number }
  | { kind: "turn"; by: number }
  // Frames a part of the cargo space from the overview's direction (cinematic playback, SI-02).
  | { kind: "frame"; min: Vector; max: Vector };

/** Props of {@link SceneContent}. */
export interface SceneContentProps {
  /** The vehicle. */
  drawing: VehicleParts;
  /** The placed units. */
  boxes: readonly PlacedBox[];
  /** The selected units and what carries them, outlined, or `null` (CF-02). */
  highlight?: Highlight | null;
  /** Units drawn faded, or `null` (CF-03). */
  dimmed?: ReadonlySet<string> | null;
  /** Called with the unit the user points at. */
  onSelect: (unitId: string) => void;
  /** How the walls are shown. */
  walls: WallMode;
  /** Distance of the section from the front wall (cm), or `null` for no section. */
  sectionCm: number | null;
  /** Start of a slice along the length (cm): what lies before it is cut away too (CF-03). */
  sliceFromCm?: number | null;
  /** Colours of the theme. */
  palette: Palette;
  /** Index of the playback step shown: units after it are not loaded yet; `null` for all. */
  stepIndex?: number | null;
  /** Whether the step's unit moves into place (SI-02). */
  entering?: boolean;
  /** How long that takes (ms); 0 when the user prefers reduced motion. */
  motionMs?: number;
  /** Centre of gravity of the load on board (cm), or `null` to hide it (SI-05). */
  centre?: Vector | null;
  /** Colour of every unit in a colour mode, or `null` for the natural look (SI-04). */
  tints?: ReadonlyMap<string, SceneToken> | null;
  /** Whether the stop numbers are drawn on the goods. */
  stopLabels?: boolean;
  /** Free spaces and places for one more item, or `null` (CF-04, RP-01). */
  volumes?: readonly Volume[] | null;
  /** The plan's top-over straps; each is drawn from the step it is applied after (ADR-0079). */
  straps?: readonly StrapStep[];
}

/**
 * Vehicle and load. The group turns the vehicle frame of the plan (z up) into that of three.js
 * (y up), so that everything inside uses the plan's own coordinates.
 *
 * @param props - What to show.
 * @returns The group.
 */
export function SceneContent(props: SceneContentProps) {
  const { drawing, boxes, onSelect, walls, sectionCm, palette } = props;
  const { stepIndex = null, entering = false, motionMs = 0, sliceFromCm = null } = props;
  const { centre = null, tints = null, stopLabels = true, highlight = null, dimmed = null } = props;
  const { volumes = null, straps = NO_STRAPS } = props;
  // The same planes for all sections: moving them changes no material, so nothing is compiled
  // again. The x axis is the same in both frames.
  const [end] = useState(() => new Plane(TO_FRONT, 0));
  const [start] = useState(() => new Plane(TO_DOORS, 0));
  useLayoutEffect(() => {
    end.set(TO_FRONT, sectionCm ?? 0);
    start.set(TO_DOORS, -(sliceFromCm ?? 0));
  }, [end, start, sectionCm, sliceFromCm]);
  const ending = sectionCm !== null;
  const starting = sliceFromCm !== null;
  const cut = useMemo(() => {
    const planes = [...(ending ? [end] : []), ...(starting ? [start] : [])];
    return planes.length === 0 ? null : planes;
  }, [end, start, ending, starting]);
  const applied = useMemo(() => strapsAt(straps, stepIndex), [straps, stepIndex]);
  const shown = useMemo(
    () => (stepIndex === null ? boxes : boxes.slice(0, stepIndex + 1)),
    [boxes, stepIndex],
  );
  const current = stepIndex === null ? null : (boxes[stepIndex] ?? null);
  const ghost = stepIndex === null ? null : (boxes[stepIndex + 1] ?? null);
  const entryCm = useMemo(() => cargoOf(drawing, boundsOf(drawing)).max[0], [drawing]);
  const id = entering && motionMs > 0 ? current?.id : undefined;
  const arriving = useMemo(
    () => (id === undefined ? null : { id, motionMs, entryCm }),
    [id, motionMs, entryCm],
  );
  return (
    <group name="vehicle-frame" rotation={[-Math.PI / 2, 0, 0]}>
      <VehicleModel {...{ drawing, walls, cut, sectionCm, sliceFromCm, palette }} />
      <LoadModel
        boxes={shown}
        all={boxes}
        {...{ highlight, dimmed, onSelect, cut, palette, arriving, current, ghost }}
        {...{ tints, stopLabels }}
      />
      {centre !== null && <CentreOfGravity at={centre} palette={palette} />}
      {volumes !== null && volumes.length > 0 && (
        <Volumes volumes={volumes} palette={palette} cut={cut} />
      )}
      {applied.length > 0 && <Straps straps={applied} palette={palette} cut={cut} />}
    </group>
  );
}

/** Props of {@link Studio}. */
export interface StudioProps extends SceneContentProps {
  /** Strength of the light. */
  light: Light;
  /** The last wish of the toolbar; every new object is carried out once. */
  move: CameraMove;
  /** Whether the camera jumps instead of gliding. */
  reducedMotion: boolean;
  /** Called when the user has left the ready-made view. */
  onFree: () => void;
  /** Called when the first picture is complete. */
  onReady: () => void;
  /** Called when the graphics card gives up. */
  onLost: () => void;
  /** More content, e.g. a measurement. */
  children?: ReactNode;
}

/**
 * The 3D picture (SI-01): the vehicle and its load in a studio (ADR-0036). A frame is drawn only
 * when something has changed, so a plan left open costs no battery.
 *
 * @param props - What to show and how.
 * @returns The canvas; give it a parent with a size.
 */
export function Studio(props: StudioProps) {
  const { drawing, boxes, walls, sectionCm, palette, light, move } = props;
  const { reducedMotion, onFree, onReady, onLost, children } = props;
  const [quality, setQuality] = useState<Quality>(2);
  const bounds = useMemo(() => boundsOf(drawing), [drawing]);
  return (
    <Canvas
      // Read by the benchmark.
      data-quality={quality}
      frameloop="demand"
      shadows={quality > 0 ? { type: VSMShadowMap } : false}
      dpr={quality === 0 ? 1 : [1, 2]}
      camera={{ fov: FIELD_OF_VIEW, near: 20, far: 20_000 }}
      gl={{ alpha: true, antialias: true, toneMapping: NeutralToneMapping }}
      onCreated={({ gl }) => {
        gl.localClippingEnabled = true;
      }}
    >
      <SceneContent {...props} />
      <Lights light={light} bounds={bounds} shadows={quality > 0} />
      <Ground drawing={drawing} bounds={bounds} light={light} palette={palette} />
      <Camera
        {...{ bounds, drawing, move, reducedMotion, quality, onFree }}
        onQuality={setQuality}
        motionStep={props.entering === true ? (props.stepIndex ?? null) : null}
        motionMs={props.motionMs ?? 0}
      />
      {quality === 2 && (
        <EffectComposer multisampling={4} enableNormalPass={false}>
          <N8AO aoRadius={45} distanceFalloff={0.6} intensity={2.2} halfRes quality="medium" />
          <ToneMapping mode={ToneMappingMode.NEUTRAL} />
        </EffectComposer>
      )}
      <StillShadows
        about={[
          drawing,
          boxes,
          walls,
          sectionCm,
          props.sliceFromCm,
          palette,
          quality,
          props.stepIndex,
        ]}
      />
      <Loss onLost={onLost} />
      <Ready onReady={onReady} />
      {children}
    </Canvas>
  );
}

interface Bounds {
  min: Vector;
  max: Vector;
}

// Three large soft boxes around and above, like in a photo studio, and one sun for the shadows.
function Lights({ light, bounds, shadows }: { light: Light; bounds: Bounds; shadows: boolean }) {
  const { min, max } = bounds;
  const middle = useMemo(
    () => new Vector3((min[0] + max[0]) / 2, 60, -(min[1] + max[1]) / 2),
    [min, max],
  );
  const reach = Math.hypot(max[0] - min[0], max[1] - min[1], max[2] - min[2]) / 2 + 60;
  const target = useMemo(() => {
    const object = new Object3D();
    object.position.copy(middle);
    return object;
  }, [middle]);
  return (
    <>
      <primitive object={target} />
      <directionalLight
        // The size of the shadow map cannot change later.
        key={reach}
        position={[middle.x + 300, middle.y + 1500, middle.z + 450]}
        target={target}
        intensity={light.sun}
        castShadow={shadows}
        shadow-mapSize={[2048, 2048]}
        shadow-radius={9}
        shadow-blurSamples={16}
        shadow-bias={-0.0006}
        shadow-normalBias={1.2}
      >
        <orthographicCamera
          attach="shadow-camera"
          args={[-reach, reach, reach, -reach, 100, 2000 + 2 * reach]}
        />
      </directionalLight>
      <Environment resolution={128} frames={1} environmentIntensity={light.sky}>
        <Lightformer
          intensity={1.6}
          position={[0, 6, 0]}
          rotation-x={Math.PI / 2}
          scale={[14, 14, 1]}
        />
        <Lightformer intensity={1.1} position={[0, 1.5, 7]} scale={[14, 5, 1]} />
        <Lightformer
          intensity={0.9}
          position={[7, 2, 0]}
          rotation-y={-Math.PI / 2}
          scale={[12, 5, 1]}
        />
        <Lightformer
          intensity={0.5}
          position={[-7, 2, 0]}
          rotation-y={Math.PI / 2}
          scale={[12, 5, 1]}
        />
        {/* What the ground throws back: without it the roof is black from below. */}
        <Lightformer
          intensity={0.45}
          position={[0, -5, 0]}
          rotation-x={-Math.PI / 2}
          scale={[14, 14, 1]}
        />
        <Lightformer
          intensity={0.5}
          position={[0, 2, -7]}
          rotation-y={Math.PI}
          scale={[14, 5, 1]}
        />
      </Environment>
    </>
  );
}

// The ground is invisible but for the shadows on it: the page's own background shines through.
function Ground({
  drawing,
  bounds: { min, max },
  light,
  palette,
}: {
  drawing: VehicleParts;
  bounds: Bounds;
  light: Light;
  palette: Palette;
}) {
  const spot = useDisposable(() => spotTexture(palette), [palette]);
  const pool = useDisposable(poolTexture, []);
  const [length, width] = [max[0] - min[0], max[1] - min[1]];
  const center = [(min[0] + max[0]) / 2, drawing.ground, -(min[1] + max[1]) / 2] as const;
  return (
    <>
      {light.ground > 0 && (
        <mesh
          rotation-x={-Math.PI / 2}
          position={[center[0], center[1] - 1, center[2]]}
          renderOrder={-1}
        >
          <planeGeometry args={[length * 1.3, width * 3.2]} />
          <meshBasicMaterial
            color={palette["scene-ground"]}
            alphaMap={pool}
            transparent
            opacity={light.ground}
            depthWrite={false}
            toneMapped={false}
          />
        </mesh>
      )}
      <mesh rotation-x={-Math.PI / 2} position={[...center]} receiveShadow>
        <planeGeometry args={[length * 5, length * 5]} />
        <shadowMaterial color={palette["scene-shadow"]} opacity={light.shadow} />
      </mesh>
      <mesh
        rotation-x={-Math.PI / 2}
        position={[center[0], center[1] + 0.6, center[2]]}
        renderOrder={1}
      >
        <planeGeometry args={[length * 1.36, width * 1.9]} />
        <meshBasicMaterial
          map={spot}
          transparent
          opacity={light.shadow * 1.7}
          depthWrite={false}
          toneMapped={false}
        />
      </mesh>
    </>
  );
}

const LOWEST_ANGLE = Math.PI / 2 - 0.02;

function Camera({
  bounds,
  drawing,
  move,
  reducedMotion,
  quality,
  onFree,
  onQuality,
  motionStep,
  motionMs,
}: {
  bounds: Bounds;
  drawing: VehicleParts;
  move: CameraMove;
  reducedMotion: boolean;
  quality: Quality;
  onFree: () => void;
  onQuality: (quality: Quality) => void;
  motionStep: number | null;
  motionMs: number;
}) {
  const controls = useRef<CameraControls>(null);
  const size = useThree((state) => state.size);
  const aspect = size.width / Math.max(size.height, 1);
  // The ready-made view in use, with the part it frames; none once the user has turned the picture.
  const view = useRef<{ view: SceneView; box: Bounds | null } | null>(null);
  const done = useRef<CameraMove | null>(null);
  const turning = useRef(false);
  const resting = useRef(true);
  const frames = useRef<number[]>([]);
  // A unit moving into place draws frame after frame too: the dock mode never turns the view,
  // so its quality is measured on the steps (NF-03, ADR-0044).
  const movingUntil = useRef(0);
  useEffect(() => {
    if (motionStep !== null && motionMs > 0) {
      movingUntil.current = performance.now() + motionMs;
      resting.current = true;
    }
  }, [motionStep, motionMs]);

  useLayoutEffect(() => {
    const camera = controls.current;
    if (camera === null) {
      return;
    }
    const first = done.current === null;
    const asked = done.current !== move;
    done.current = move;
    const smooth = asked && !first && !reducedMotion;
    if (asked && move.kind === "zoom") {
      view.current = null;
      void camera.dollyTo(camera.distance / move.by, smooth);
    } else if (asked && move.kind === "turn") {
      view.current = null;
      void camera.rotate(move.by, 0, smooth);
    } else {
      if (asked && move.kind === "view") {
        view.current = { view: move.view, box: null };
      } else if (asked && move.kind === "frame") {
        view.current = { view: "overview", box: { min: move.min, max: move.max } };
      }
      if (view.current === null) {
        return; // a new window size: what the user has set stays
      }
      // From the doors only the cargo space counts, not the cab behind it.
      const box =
        view.current.box ?? (view.current.view === "doors" ? cargoOf(drawing, bounds) : bounds);
      const place = placeFor(view.current.view, box, aspect);
      const [x, y, z] = place.target;
      camera.maxDistance = place.distance * 2.5;
      camera.normalizeRotations();
      void camera.rotateTo(place.azimuth, place.polar, smooth);
      void camera.dollyTo(place.distance, smooth);
      void camera.moveTo(x, z, -y, smooth);
    }
  }, [move, aspect, bounds, drawing, reducedMotion]);

  useFrame((_, delta) => {
    if (!turning.current && performance.now() >= movingUntil.current) {
      return;
    }
    if (resting.current) {
      resting.current = false; // this one counts the time nothing was drawn
      return;
    }
    frames.current.push(delta);
    const next = nextQuality(quality, frames.current);
    if (next !== quality || frames.current.length === FRAMES_MEASURED) {
      frames.current = [];
    }
    if (next !== quality) {
      onQuality(next);
    }
  });

  return (
    <CameraControls
      ref={controls}
      makeDefault
      minDistance={120}
      maxPolarAngle={LOWEST_ANGLE}
      smoothTime={0.28}
      draggingSmoothTime={0.08}
      onControlStart={() => {
        turning.current = true;
        resting.current = true;
        frames.current = [];
      }}
      // Not at the start: a click on a unit turns nothing.
      onControl={() => {
        if (view.current !== null) {
          view.current = null;
          onFree();
        }
      }}
      onControlEnd={() => {
        turning.current = false;
      }}
    />
  );
}

function cargoOf(drawing: VehicleParts, { max }: Bounds): Bounds {
  const floor = drawing.parts.find((part) => part.finish === "floor");
  return { min: [0, 0, drawing.ground], max: floor ? [floor.max[0], floor.max[1], max[2]] : max };
}

// The graphics card can take the picture away at any time. Leaving the 3D view ends it on purpose:
// nobody listens any more by then.
function Loss({ onLost }: { onLost: () => void }) {
  const canvas = useThree((state) => state.gl.domElement);
  useEffect(() => {
    canvas.addEventListener("webglcontextlost", onLost);
    return () => {
      canvas.removeEventListener("webglcontextlost", onLost);
    };
  }, [canvas, onLost]);
  return null;
}

// Turning the view moves no shadow: they are drawn again only when the scene itself has changed,
// which saves a large part of every frame (NF-03).
function StillShadows({ about }: { about: readonly unknown[] }) {
  const get = useThree((state) => state.get);
  useLayoutEffect(() => {
    const { gl, invalidate } = get();
    gl.shadowMap.autoUpdate = false;
    gl.shadowMap.needsUpdate = true;
    invalidate();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- a list of what throws the shadows
  }, [get, ...about]);
  return null;
}

// The first frames come before light and textures are there; the picture counts from the third.
function Ready({ onReady }: { onReady: () => void }) {
  const left = useRef(3);
  const invalidate = useThree((state) => state.invalidate);
  useFrame(() => {
    if (left.current > 0) {
      left.current -= 1;
      invalidate();
      if (left.current === 0) {
        onReady();
      }
    }
  });
  return null;
}
