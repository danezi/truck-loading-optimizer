/**
 * Surfaces drawn by our own code: no downloads and no foreign assets (docs/assets.md). Every
 * drawing is the same on each run.
 */
import { CanvasTexture, RepeatWrapping, SRGBColorSpace } from "three";

import type { Look } from "./goods";
import { LABEL_GRID, stopToken, type Palette } from "./palette";

type Context = CanvasRenderingContext2D;

function texture(width: number, height: number, draw: (context: Context) => void): CanvasTexture {
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const context = canvas.getContext("2d");
  if (context === null) {
    throw new Error("the browser cannot draw on a canvas");
  }
  draw(context);
  const result = new CanvasTexture(canvas);
  result.colorSpace = SRGBColorSpace;
  result.anisotropy = 8;
  return result;
}

// Numbers that look random and are the same on every run.
function sequence(seed: number): () => number {
  let state = seed;
  return () => {
    state = (state * 1664525 + 1013904223) % 4294967296;
    return state / 4294967296;
  };
}

// Fine light and dark fibres over an area.
function fibres(
  context: Context,
  palette: Palette,
  area: { x: number; y: number; width: number; height: number },
  { seed, count, strength }: { seed: number; count: number; strength: number },
): void {
  const next = sequence(seed);
  for (let i = 0; i < count; i += 1) {
    context.globalAlpha = strength * next();
    context.fillStyle = next() > 0.5 ? palette["scene-tape"] : palette["scene-grain"];
    const length = Math.min(2 + next() * 30, area.width);
    const x = area.x + next() * (area.width - length);
    context.fillRect(x, area.y + next() * area.height, length, 1 + next());
  }
  context.globalAlpha = 1;
}

const SIZE = 512;

// Planks across the face, with a batten on both ends.
function planks(context: Context, palette: Palette, left: number, seed: number): void {
  const next = sequence(seed);
  const height = SIZE / 6;
  context.fillStyle = palette["scene-wood"];
  context.fillRect(left, 0, SIZE, SIZE);
  for (let i = 0; i < 6; i += 1) {
    context.globalAlpha = 0.1 * next();
    context.fillStyle = palette["scene-grain"];
    context.fillRect(left, i * height, SIZE, height);
    for (let k = 0; k < 26; k += 1) {
      context.globalAlpha = 0.04 + next() * 0.1;
      context.fillRect(left, (i + next()) * height, SIZE, 1 + next() * 2);
    }
    context.globalAlpha = 0.55;
    context.fillRect(left, i * height, SIZE, 4);
  }
  for (const x of [0, SIZE * 0.88]) {
    context.globalAlpha = 1;
    context.fillStyle = palette["scene-wood"];
    context.fillRect(left + x, 0, SIZE * 0.12, SIZE);
    context.globalAlpha = 0.14;
    context.fillStyle = palette["scene-grain"];
    context.fillRect(left + x, 0, SIZE * 0.12, SIZE);
    context.globalAlpha = 0.4;
    context.fillRect(left + (x === 0 ? SIZE * 0.12 : x), 0, 4, SIZE);
  }
  context.globalAlpha = 1;
}

/**
 * The surface of goods. The left half is for the long sides, the right half for the ends and the
 * top, where a carton has its tape.
 *
 * @param look - The surface.
 * @param palette - Colours of the theme.
 * @returns The texture.
 */
export function goodsTexture(look: Look, palette: Palette): CanvasTexture {
  return texture(SIZE * 2, SIZE, (context) => {
    const all = { x: 0, y: 0, width: SIZE * 2, height: SIZE };
    if (look === "crate") {
      planks(context, palette, 0, 9);
      planks(context, palette, SIZE, 17);
      return;
    }
    context.fillStyle = palette[`scene-${look}`];
    context.fillRect(0, 0, SIZE * 2, SIZE);
    switch (look) {
      case "carton":
        fibres(context, palette, all, { seed: 3, count: 3600, strength: 0.16 });
        context.fillStyle = palette["scene-tape"];
        context.globalAlpha = 0.8;
        context.fillRect(SIZE * 1.44, 0, SIZE * 0.12, SIZE);
        context.fillStyle = palette["scene-grain"];
        context.globalAlpha = 0.35;
        context.fillRect(SIZE * 1.498, 0, 3, SIZE);
        break;
      case "film": {
        // Overlapping rounds of stretch film.
        for (let y = 0; y < SIZE; y += 64) {
          context.globalAlpha = 0.14;
          context.fillStyle = palette["scene-tape"];
          context.fillRect(0, y, SIZE * 2, 26);
        }
        break;
      }
      case "textile":
        fibres(context, palette, all, { seed: 21, count: 9000, strength: 0.2 });
        break;
      case "metal":
        fibres(context, palette, all, { seed: 33, count: 2400, strength: 0.08 });
        break;
      case "plastic":
        break;
    }
    context.globalAlpha = 1;
  });
}

/**
 * The cargo floor: coated plywood.
 *
 * @param palette - Colours of the theme.
 * @returns The texture; it repeats.
 */
export function floorTexture(palette: Palette): CanvasTexture {
  const result = texture(SIZE, SIZE, (context) => {
    context.fillStyle = palette["scene-floor"];
    context.fillRect(0, 0, SIZE, SIZE);
    const area = { x: 0, y: 0, width: SIZE, height: SIZE };
    fibres(context, palette, area, { seed: 5, count: 4200, strength: 0.16 });
  });
  result.wrapS = result.wrapT = RepeatWrapping;
  return result;
}

/**
 * The numbers of the stops, each on its colour, in a grid of {@link LABEL_GRID} by as many cells.
 * The number stands on every unit: colour never says it alone (WCAG 1.4.1).
 *
 * @param stops - The numbers of the tour; cells follow this order.
 * @param palette - Colours of the theme.
 * @returns The texture.
 */
export function labelTexture(stops: readonly number[], palette: Palette): CanvasTexture {
  const cell = 128;
  return texture(cell * LABEL_GRID, cell * LABEL_GRID, (context) => {
    context.textAlign = "center";
    context.textBaseline = "middle";
    for (const [index, stop] of stops.slice(0, LABEL_GRID ** 2).entries()) {
      const x = (index % LABEL_GRID) * cell;
      const y = Math.floor(index / LABEL_GRID) * cell;
      const text = String(stop);
      context.fillStyle = palette[stopToken(stop)];
      context.fillRect(x, y, cell, cell);
      context.fillStyle = palette["stop-foreground"];
      context.font = `600 ${String(text.length > 2 ? 58 : 86)}px "Inter Variable", sans-serif`;
      context.fillText(text, x + cell / 2, y + cell * 0.54);
    }
  });
}

/**
 * A soft dark spot: the shadow right under the vehicle.
 *
 * @param palette - Colours of the theme.
 * @returns The texture, transparent at its rim.
 */
export function spotTexture(palette: Palette): CanvasTexture {
  return texture(256, 128, (context) => {
    context.filter = "blur(14px)";
    context.fillStyle = palette["scene-shadow"];
    context.fillRect(34, 30, 188, 68);
  });
}
