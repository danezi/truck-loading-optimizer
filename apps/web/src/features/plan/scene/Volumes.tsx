import { Html } from "@react-three/drei";
import { MeshBasicMaterial, type Plane } from "three";

import type { Volume } from "../fill";
import { unitBox } from "./geometry";
import { bodyOf } from "./goods";
import { Outline } from "./LoadModel";
import type { Palette } from "./palette";
import { useDisposable } from "./useDisposable";

/** Props of {@link Volumes}. */
export interface VolumesProps {
  /** The boxes to show. */
  volumes: readonly Volume[];
  /** Colours of the theme. */
  palette: Palette;
  /** Section planes, or `null`. */
  cut: readonly Plane[] | null;
}

/**
 * Empty boxes of the cargo space and places for one more item, as glowing translucent volumes
 * with a crisp outline (CF-04, RP-01). A free space glows in its own colour, a place in the
 * accent colour, like the ghost of the next step; the area of a space that may take its load
 * glows inside it. A volume with a label carries it above its
 * centre, e.g. its dimensions. Nothing here can be picked: the pointer selects the goods behind.
 *
 * @param props - The volumes, the colours and the section.
 * @returns The volumes, in the frame of the plan (z up).
 */
export function Volumes({ volumes, palette, cut }: VolumesProps) {
  return (
    <>
      {volumes.map((volume) => (
        <Glow
          key={volume.key}
          volume={volume}
          colour={volume.kind === "place" ? palette.primary : palette["scene-space"]}
          cut={cut}
        />
      ))}
    </>
  );
}

// A place is about to be filled: it shows clearly more solid than an empty space, also on the
// dark scene; the load area sits inside its space and adds to its glow.
const OPACITY: Readonly<Record<Volume["kind"], number>> = { space: 0.16, area: 0.2, place: 0.34 };

function Glow({
  volume,
  colour,
  cut,
}: {
  volume: Volume;
  colour: string;
  cut: readonly Plane[] | null;
}) {
  const body = bodyOf(volume.origin, volume.size, 0);
  const material = useDisposable(
    () =>
      new MeshBasicMaterial({
        color: colour,
        transparent: true,
        opacity: OPACITY[volume.kind],
        depthWrite: false,
        clippingPlanes: cut === null ? [] : [...cut],
      }),
    [colour, cut, volume.kind],
  );
  const geometry = useDisposable(unitBox, []);
  const [x, y, z] = volume.origin;
  const [length, width, height] = volume.size;
  return (
    <group name={`volume-${volume.kind}`}>
      <mesh
        geometry={geometry}
        material={material}
        position={body.center}
        scale={body.size}
        raycast={() => undefined}
      />
      <Outline boxes={[volume]} colour={colour} cut={cut} />
      {volume.label !== null && (
        <Html
          position={[x + length / 2, y + width / 2, z + height]}
          center
          zIndexRange={[20, 0]}
          style={{ pointerEvents: "none" }}
        >
          <span className="rounded-md bg-surface px-2 py-1 text-xs font-medium whitespace-nowrap text-surface-foreground tabular-nums shadow-panel">
            {volume.label}
          </span>
        </Html>
      )}
    </group>
  );
}
