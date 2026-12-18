/**
 * The material of the goods: one for all units of a surface, so that hundreds of them are a single
 * draw call (NF-03). On top of three.js' standard material the shader draws, sharp at any distance,
 *
 * - the edges of every unit and a small bevel that catches the light,
 * - the number of its stop on its colour on every visible face,
 * - the colour of a colour mode over the surface (SI-04),
 * - units that are not selected in quiet grey,
 * - the cut face where the section plane goes through a unit.
 *
 * Sizes in the shader are cm in the frame of the unit.
 */
import {
  Color,
  DoubleSide,
  FrontSide,
  MeshStandardMaterial,
  type Plane,
  type Texture,
} from "three";

import type { Look } from "./goods";
import type { Palette } from "./palette";

/** Name of the instance attribute: cell of the stop number (-1 for none), quiet (1), standing (1). */
export const TAG = "aTag";

/** Name of the instance attribute: colour of the colour mode (linear RGB) and its strength. */
export const TINT = "aTint";

/** How much of the surface a colour mode covers: a little texture keeps the goods recognisable. */
export const TINT_STRENGTH = 0.7;

const SURFACE: Readonly<Record<Look, { roughness: number; metalness: number }>> = {
  carton: { roughness: 0.88, metalness: 0 },
  crate: { roughness: 0.85, metalness: 0 },
  film: { roughness: 0.34, metalness: 0 },
  plastic: { roughness: 0.5, metalness: 0 },
  metal: { roughness: 0.4, metalness: 0.55 },
  textile: { roughness: 1, metalness: 0 },
};

const VERTEX_HEAD = /* glsl */ `
attribute vec3 ${TAG};
attribute vec4 ${TINT};
varying vec3 vTag;
varying vec4 vTint;
varying vec3 vAt;
varying vec3 vHalf;
varying vec3 vFace;
`;

const VERTEX = /* glsl */ `
#include <begin_vertex>
vHalf = 0.5 * vec3(
  length(instanceMatrix[0].xyz), length(instanceMatrix[1].xyz), length(instanceMatrix[2].xyz));
vAt = position * 2.0 * vHalf;
vFace = normal;
vTag = ${TAG};
vTint = ${TINT};
`;

const FRAGMENT_HEAD = /* glsl */ `
uniform sampler2D uLabels;
uniform float uGrid;
uniform vec3 uEdge;
uniform vec3 uQuiet;
uniform vec3 uCut;
uniform mat3 normalMatrix;
varying vec3 vTag;
varying vec4 vTint;
varying vec3 vAt;
varying vec3 vHalf;
varying vec3 vFace;

// The face under this pixel as seen from outside: x to the right, y up, from its middle.
struct Face {
  vec2 at;      // this point (cm)
  vec2 half_;   // half its size (cm)
  vec2 corner;  // where the number goes: -1 or 1 per direction
  float label;  // 1 if it carries a number
  float edge;   // distance to the nearest edge (cm)
};

Face faceHere() {
  Face f;
  vec3 a = abs(vFace);
  f.label = 1.0;
#ifdef ROUND
  if (a.z > 0.5) {
    f.at = vec2(vFace.z > 0.0 ? vAt.x : -vAt.x, vAt.y);
    f.half_ = vHalf.xy;
    f.corner = vec2(0.0);
    f.edge = vHalf.x - length(vAt.xy);
  } else {
    // A standing cylinder shows its number in four directions, a lying one on its ends only.
    float quarter = 1.5707963;
    float angle = atan(vAt.y, vAt.x);
    float middle = (floor(angle / quarter) + 0.5) * quarter;
    f.at = vec2((angle - middle) * vHalf.x, vAt.z);
    f.half_ = vec2(vHalf.x * 0.7, vHalf.z);
    f.corner = vec2(0.0, 1.0);
    f.label = vTag.z;
    f.edge = vHalf.z - abs(vAt.z);
  }
#else
  if (a.z > 0.5) {
    f.at = vAt.xy;
    f.half_ = vHalf.xy;
    f.corner = vec2(1.0, -1.0);
    f.label = step(0.0, vFace.z);
  } else if (a.y > 0.5) {
    f.at = vec2(vFace.y < 0.0 ? vAt.x : -vAt.x, vAt.z);
    f.half_ = vHalf.xz;
    f.corner = vec2(vFace.y < 0.0 ? 1.0 : -1.0, 1.0);
  } else {
    f.at = vec2(vFace.x > 0.0 ? vAt.y : -vAt.y, vAt.z);
    f.half_ = vHalf.yz;
    f.corner = vec2(vFace.x > 0.0 ? -1.0 : 1.0, 1.0);
  }
  vec2 left_ = f.half_ - abs(f.at);
  f.edge = min(left_.x, left_.y);
#endif
  return f;
}

// Colour of the number and how much of it covers this pixel.
vec4 labelHere(Face f) {
  float side = clamp(min(f.half_.x, f.half_.y) * 1.1, 4.0, 26.0);
  float margin = min(3.0, side * 0.15);
  vec2 middle = f.corner * (f.half_ - margin - side * 0.5);
  vec2 uv = (f.at - middle) / side + 0.5;
  vec2 inside = step(vec2(0.0), uv) * step(uv, vec2(1.0));
  float cell = max(vTag.x, 0.0);
  vec2 place = vec2(mod(cell, uGrid), uGrid - 1.0 - floor(cell / uGrid));
  vec4 colour = texture2D(uLabels, (place + clamp(uv, 0.03, 0.97)) / uGrid);
  return vec4(colour.rgb, inside.x * inside.y * step(0.0, vTag.x) * f.label);
}
`;

const FRAGMENT_COLOUR = /* glsl */ `
#include <map_fragment>
Face face = faceHere();
vec4 label = labelHere(face);
{
  float soft = max(fwidth(face.edge), 0.001);
  float line = 1.0 - smoothstep(0.35, 0.35 + soft * 1.4, face.edge);
  diffuseColor.rgb = mix(diffuseColor.rgb, vTint.rgb, vTint.a);
  // Flat colours merge neighbours: their edges are drawn darker.
  diffuseColor.rgb = mix(diffuseColor.rgb, uEdge, line * (vTint.a > 0.0 ? 0.8 : 0.55));
  diffuseColor.rgb = mix(diffuseColor.rgb, uQuiet, vTag.y * 0.85);
  label.a *= 1.0 - 0.85 * vTag.y;
  diffuseColor.rgb *= 1.0 - label.a;
}
`;

const FRAGMENT_NORMAL = /* glsl */ `
#include <normal_fragment_begin>
#ifndef ROUND
if (gl_FrontFacing) {
  vec3 near = (1.0 - smoothstep(0.0, 1.5, vHalf - abs(vAt))) * sign(vAt) * (1.0 - abs(vFace));
  float seen = clamp(1.5 / max(fwidth(face.edge), 0.001), 0.0, 1.0);
  normal = normalize(normalMatrix * normalize(vFace + near * 0.8 * seen));
}
#endif
`;

// Numbers keep their colour in any light, so that they match the load list.
const FRAGMENT_GLOW = /* glsl */ `
#include <emissivemap_fragment>
totalEmissiveRadiance += label.rgb * label.a;
`;

// Looking into a cut unit shows its inner sides: one flat colour makes them a cut face.
const FRAGMENT_CUT = /* glsl */ `
if (!gl_FrontFacing) {
  outgoingLight = uCut;
}
#include <opaque_fragment>
`;

/** What {@link goodsMaterial} needs. */
export interface GoodsMaterialOptions {
  /** The surface. */
  look: Look;
  /** Whether the units are cylinders. */
  round: boolean;
  /** Surface texture. */
  map: Texture | null;
  /** Texture with the stop numbers. */
  labels: Texture | null;
  /** Cells along one side of that texture. */
  grid: number;
  /** Colours of the theme. */
  palette: Palette;
  /** Section: everything on the far side of any of these planes is cut away; `null` shows all. */
  cut: readonly Plane[] | null;
}

/**
 * Create the material for all units of one surface.
 *
 * @param options - Surface, textures, colours and section plane.
 * @returns The material; dispose it when it is no longer used.
 */
export function goodsMaterial(options: GoodsMaterialOptions): MeshStandardMaterial {
  const { look, round, map, labels, grid, palette, cut } = options;
  const material = new MeshStandardMaterial({
    map,
    ...SURFACE[look],
    side: cut === null ? FrontSide : DoubleSide,
    clippingPlanes: cut === null ? [] : [...cut],
    clipShadows: true,
  });
  material.defines = {
    ...material.defines,
    ...(round ? { ROUND: "" } : {}),
  };
  material.onBeforeCompile = (shader) => {
    shader.uniforms.uLabels = { value: labels };
    shader.uniforms.uGrid = { value: grid };
    shader.uniforms.uEdge = { value: new Color(palette["scene-grain"]) };
    shader.uniforms.uQuiet = { value: new Color(palette["scene-quiet"]) };
    shader.uniforms.uCut = { value: new Color(palette["scene-cut"]) };
    shader.vertexShader =
      VERTEX_HEAD + shader.vertexShader.replace("#include <begin_vertex>", VERTEX);
    shader.fragmentShader =
      FRAGMENT_HEAD +
      shader.fragmentShader
        .replace("#include <map_fragment>", FRAGMENT_COLOUR)
        .replace("#include <normal_fragment_begin>", FRAGMENT_NORMAL)
        .replace("#include <emissivemap_fragment>", FRAGMENT_GLOW)
        .replace("#include <opaque_fragment>", FRAGMENT_CUT);
  };
  // The same shader for every surface: the browser compiles it once.
  material.customProgramCacheKey = () => `goods-${String(round)}`;
  return material;
}
