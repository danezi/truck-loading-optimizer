/**
 * How the goods look in the 3D scene (SI-01). Size and place always come from the plan; the look
 * only helps to recognise the goods and follows the packaging of the article.
 */
import type { components } from "../../../api/schema";
import type { Vector } from "../model";

type Article = components["schemas"]["Article"];

/** The surfaces goods can have. */
export const LOOKS = ["carton", "crate", "film", "plastic", "metal", "textile"] as const;

/** A surface. */
export type Look = (typeof LOOKS)[number];

/** Height of a pallet when the article does not say it (cm): EUR pallet, EN 13698-1. */
export const USUAL_PALLET_CM = 14.4;

/** Look and shape of a placed unit. */
export interface GoodsForm {
  /** Its surface. */
  look: Look;
  /** For a cylinder the direction of its axis in the vehicle: 0 = x, 1 = y, 2 = z; else `null`. */
  axis: 0 | 1 | 2 | null;
  /** Height of the pallet under it (cm), 0 without one. */
  palletCm: number;
}

function boxLook({ packaging, contents }: Article): Look {
  switch (packaging.type) {
    case "wooden_crate":
      return "crate";
    case "plastic_container":
      return "plastic";
    case "film":
      return "film";
    case "drum":
      return "metal";
    default: {
      const soft = ["furniture", "textile"];
      return contents.categories.some((category) => soft.includes(category)) ? "textile" : "carton";
    }
  }
}

function lookOf(article: Article): Look {
  switch (article.shape.kind) {
    case "pallet":
      return "film";
    case "bag":
      return "textile";
    case "ibc":
      return "plastic";
    case "machine":
    case "roll_cage":
      return "metal";
    case "long_goods":
      return "crate";
    case "cylinder":
      return article.packaging.type === "drum" ? "metal" : "film";
    case "box":
      return boxLook(article);
  }
}

/**
 * Look and shape of a unit as it stands in the vehicle.
 *
 * @param article - Its article.
 * @param rotation - Its rotation (ADR-0009), e.g. `"-W+L+H"`.
 * @returns Surface, cylinder axis and pallet height.
 */
export function goodsForm(article: Article, rotation: string): GoodsForm {
  const { shape } = article;
  let axis: GoodsForm["axis"] = null;
  if (shape.kind === "cylinder") {
    const side = shape.axis === "vertical" ? "H" : "L";
    axis = rotation.charAt(1) === side ? 0 : rotation.charAt(3) === side ? 1 : 2;
  }
  return {
    look: lookOf(article),
    axis,
    palletCm: shape.kind === "pallet" ? (shape.base_height_cm ?? USUAL_PALLET_CM) : 0,
  };
}

/** One instance of a mesh: its middle and its full size (cm). */
export interface Body {
  /** Middle (cm). */
  center: Vector;
  /** Size along the vehicle, across it and upwards (cm). */
  size: Vector;
}

/** Air left around every unit so that neighbours can be told apart (cm). */
export const GAP_CM = 0.8;

/**
 * The body of a unit without its pallet.
 *
 * @param origin - Corner of the unit nearest to front wall, left wall and floor (cm).
 * @param size - Its size (cm).
 * @param palletCm - Height of its pallet (cm).
 * @returns Where its body is drawn.
 */
export function bodyOf(origin: Vector, size: Vector, palletCm: number): Body {
  const height = size[2] - palletCm;
  return {
    center: [origin[0] + size[0] / 2, origin[1] + size[1] / 2, origin[2] + palletCm + height / 2],
    size: [size[0] - GAP_CM, size[1] - GAP_CM, Math.max(height - GAP_CM / 2, 0.1)],
  };
}
