/**
 * Colours of the 3D scene. They are design tokens like all others (`--scene-*` and `--stop-*` in
 * `styles/tokens.css`); WebGL needs them as sRGB values, so the browser converts them.
 */

/** Names of the tokens the scene uses. */
export const SCENE_TOKENS = [
  "scene-paint",
  "scene-steel",
  "scene-rubber",
  "scene-rim",
  "scene-window",
  "scene-floor",
  "scene-wall",
  "scene-lamp",
  "scene-beam",
  "scene-zone",
  "scene-bulkhead",
  "scene-carton",
  "scene-tape",
  "scene-wood",
  "scene-film",
  "scene-plastic",
  "scene-metal",
  "scene-textile",
  "scene-grain",
  "scene-quiet",
  "scene-cut",
  "scene-glass",
  "scene-ground",
  "scene-shadow",
  "scene-focus",
  "scene-cog",
  "scene-space",
  "scene-strap",
  "stop-1",
  "stop-2",
  "stop-3",
  "stop-4",
  "stop-5",
  "stop-6",
  "stop-none",
  "stop-foreground",
  "heat-1",
  "heat-2",
  "heat-3",
  "heat-4",
  "type-1",
  "type-2",
  "type-3",
  "type-4",
  "type-5",
  "type-6",
  "primary",
] as const;

/** A token of the scene. */
export type SceneToken = (typeof SCENE_TOKENS)[number];

/** CSS colour (`rgb(...)`) of every token. */
export type Palette = Readonly<Record<SceneToken, string>>;

/** How strongly the scene is lit; the dark theme is an evening. */
export interface Light {
  /** Strength of the sun. */
  sun: number;
  /** Strength of the light from all sides. */
  sky: number;
  /** How clearly a pool of light lies on the ground (0 to 1). */
  ground: number;
  /** Darkness of the shadow on the ground (0 to 1). */
  shadow: number;
}

/**
 * The light of a theme.
 *
 * @param dark - Whether the dark theme is on.
 * @returns Its strengths.
 */
export function lightFor(dark: boolean): Light {
  return dark
    ? { sun: 1.6, sky: 0.6, ground: 1, shadow: 0.5 }
    : { sun: 2.1, sky: 0.85, ground: 0, shadow: 0.22 };
}

/**
 * Read the colours of the theme in use.
 *
 * @returns The palette.
 * @throws {Error} If the browser cannot draw on a canvas.
 */
export function readPalette(): Palette {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 1;
  const context = canvas.getContext("2d", { willReadFrequently: true });
  if (context === null) {
    throw new Error("the browser cannot draw on a canvas");
  }
  const styles = getComputedStyle(document.documentElement);
  const entries = SCENE_TOKENS.map((token) => {
    context.clearRect(0, 0, 1, 1);
    context.fillStyle = styles.getPropertyValue(`--${token}`).trim();
    context.fillRect(0, 0, 1, 1);
    const [red = 0, green = 0, blue = 0] = context.getImageData(0, 0, 1, 1).data;
    // eslint-disable-next-line tlo/no-raw-colour -- the token's own value, converted
    return [token, `rgb(${[red, green, blue].join(", ")})`] as const;
  });
  return Object.fromEntries(entries) as Record<SceneToken, string>;
}

/**
 * Cells along one side of the texture with the stop numbers.
 *
 * @param stops - How many stops there are.
 * @returns The smallest square grid with a cell for each.
 */
export function labelGrid(stops: number): number {
  return Math.max(1, Math.ceil(Math.sqrt(stops)));
}

/**
 * The colour token of a stop; like everywhere the colours repeat after six stops.
 *
 * @param stop - Number of the stop, from 1.
 * @returns The token.
 */
export function stopToken(stop: number): SceneToken {
  return `stop-${String(((stop - 1) % 6) + 1)}` as SceneToken;
}
