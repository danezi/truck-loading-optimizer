import { describe, expect, it } from "vitest";

import indexCss from "./index.css?raw";
import tokensCss from "./tokens.css?raw";

type Tokens = Record<string, string>;

function block(selector: string): Tokens {
  const start = tokensCss.indexOf(`\n${selector} {`);
  const body = tokensCss.slice(start, tokensCss.indexOf("\n}", start));
  return Object.fromEntries(
    [...body.matchAll(/--([\w-]+):\s*([^;]+);/g)].map((m) => [m[1] ?? "", m[2] ?? ""]),
  );
}

// Relative luminance (WCAG 2.2) of an OKLCH colour, with the OKLab matrices of CSS Color 4.
// Out-of-gamut channels are clipped, as a browser on an sRGB screen roughly does.
function luminance(value: string): number {
  const m = /^oklch\(([\d.]+) ([\d.]+) ([\d.]+)\)$/.exec(value);
  if (m === null) {
    throw new Error(`not an opaque oklch() colour: ${value}`);
  }
  const [lightness, chroma, hue] = [Number(m[1]), Number(m[2]), (Number(m[3]) * Math.PI) / 180];
  const a = chroma * Math.cos(hue);
  const b = chroma * Math.sin(hue);
  const l = (lightness + 0.3963377774 * a + 0.2158037573 * b) ** 3;
  const n = (lightness - 0.1055613458 * a - 0.0638541728 * b) ** 3;
  const s = (lightness - 0.0894841775 * a - 1.291485548 * b) ** 3;
  const clip = (x: number) => Math.min(1, Math.max(0, x));
  const red = clip(4.0767416621 * l - 3.3077115913 * n + 0.2309699292 * s);
  const green = clip(-1.2684380046 * l + 2.6097574011 * n - 0.3413193965 * s);
  const blue = clip(-0.0041960863 * l - 0.7034186147 * n + 1.707614701 * s);
  return 0.2126 * red + 0.7152 * green + 0.0722 * blue;
}

function contrast(tokens: Tokens, one: string, other: string): number {
  const [a, b] = [one, other].map((name) => luminance(tokens[name] ?? `missing ${name}`));
  const [high, low] = [Math.max(a ?? 0, b ?? 0), Math.min(a ?? 0, b ?? 0)];
  return (high + 0.05) / (low + 0.05);
}

const TEXT_ON = ["background", "surface"];
// The ends of the gradient behind the panels: axe cannot measure text on it.
const GRADIENT = ["backdrop-top", "backdrop-bottom"];
const TEXT = ["foreground", "muted-foreground", "warning", "danger", "success", "info", "primary"];
const STOPS = ["stop-1", "stop-2", "stop-3", "stop-4", "stop-5", "stop-6", "stop-none"];
const FILLS = ["primary", "warning", "danger", "success", "info", "accent", "surface"];

describe.each([
  ["light", ":root"],
  ["dark", ".dark"],
])("[ER-04] contrast of the %s theme", (_, selector) => {
  const tokens = block(selector);

  it.each(TEXT.flatMap((text) => TEXT_ON.map((on) => [text, on] as const)))(
    "%s text on %s reaches 4.5:1",
    (text, on) => {
      expect(contrast(tokens, text, on)).toBeGreaterThanOrEqual(4.5);
    },
  );

  it.each(FILLS)("text on a %s fill reaches 4.5:1", (fill) => {
    expect(contrast(tokens, `${fill}-foreground`, fill)).toBeGreaterThanOrEqual(4.5);
  });

  it.each(GRADIENT)(
    "plain and secondary text, the focus ring and the notice's icon on %s",
    (on) => {
      // Other text colours belong on panels: they are too pale for the upper end.
      expect(contrast(tokens, "foreground", on)).toBeGreaterThanOrEqual(4.5);
      expect(contrast(tokens, "muted-foreground", on)).toBeGreaterThanOrEqual(4.5);
      expect(contrast(tokens, "ring", on)).toBeGreaterThanOrEqual(3);
      expect(contrast(tokens, "warning", on)).toBeGreaterThanOrEqual(3);
    },
  );

  it.each(STOPS)("the number on %s reaches 4.5:1, its unit stands out from the floor", (stop) => {
    expect(contrast(tokens, "stop-foreground", stop)).toBeGreaterThanOrEqual(4.5);
    expect(contrast(tokens, stop, "surface")).toBeGreaterThanOrEqual(3);
  });

  it("orders the heat scale by lightness, so that it reads without hue (SI-04)", () => {
    const lightness = ["heat-1", "heat-2", "heat-3", "heat-4"].map((name) =>
      Number(/^oklch\(([\d.]+)/.exec(tokens[name] ?? "")?.[1]),
    );
    lightness.slice(1).forEach((value, i) => {
      expect(value).toBeLessThanOrEqual((lightness[i] ?? 0) - 0.08);
    });
  });

  it("keeps the hover fill, secondary text on muted, control borders and focus ring readable", () => {
    expect(contrast(tokens, "primary-foreground", "primary-hover")).toBeGreaterThanOrEqual(4.5);
    expect(contrast(tokens, "danger-foreground", "danger-hover")).toBeGreaterThanOrEqual(4.5);
    expect(contrast(tokens, "muted-foreground", "muted")).toBeGreaterThanOrEqual(4.5);
    for (const on of TEXT_ON) {
      expect(contrast(tokens, "input", on)).toBeGreaterThanOrEqual(3);
      expect(contrast(tokens, "ring", on)).toBeGreaterThanOrEqual(3);
    }
  });
});

describe("token files", () => {
  it("gives every colour of the light theme a dark value", () => {
    const colours = (tokens: Tokens) =>
      Object.keys(tokens).filter((name) => tokens[name]?.startsWith("oklch("));
    expect(colours(block(".dark"))).toEqual(colours(block(":root")));
  });

  it("maps tokens in index.css without any raw colour", () => {
    expect(indexCss).not.toMatch(
      /#[0-9a-f]{3,8}\b|(?:rgba?|hsla?|hwb|lab|lch|oklch|oklab|color)\(/i,
    );
  });
});
