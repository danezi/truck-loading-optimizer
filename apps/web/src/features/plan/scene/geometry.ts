/** Shapes of the scene as three.js geometries, in the vehicle frame (cm). */
import {
  BoxGeometry,
  BufferGeometry,
  CylinderGeometry,
  ExtrudeGeometry,
  Float32BufferAttribute,
  Shape,
} from "three";
import { mergeGeometries } from "three/addons/utils/BufferGeometryUtils.js";

import type { Vector } from "../model";
import type { Body } from "./goods";
import type { Cab, Panel } from "./vehicle-parts";

/**
 * A box of size 1 around the origin. Its texture coordinates follow {@link goodsTexture}: the long
 * sides use the left half, the ends and the top the right half, and the texture's up is up.
 *
 * @returns The geometry.
 */
export function unitBox(): BufferGeometry {
  const box = new BoxGeometry(1, 1, 1);
  const position = box.getAttribute("position");
  const normal = box.getAttribute("normal");
  const uv = box.getAttribute("uv");
  for (let i = 0; i < position.count; i += 1) {
    const [x, y, z] = [position.getX(i) + 0.5, position.getY(i) + 0.5, position.getZ(i) + 0.5];
    if (Math.abs(normal.getY(i)) > 0.5) {
      uv.setXY(i, x / 2, z);
    } else {
      uv.setXY(i, 0.5 + y / 2, Math.abs(normal.getZ(i)) > 0.5 ? x : z);
    }
  }
  return box;
}

/**
 * A cylinder of diameter and length 1 around the origin, its axis along z.
 *
 * @returns The geometry.
 */
export function unitCylinder(): BufferGeometry {
  const cylinder = new CylinderGeometry(0.5, 0.5, 1, 40).rotateX(Math.PI / 2);
  const uv = cylinder.getAttribute("uv");
  for (let i = 0; i < uv.count; i += 1) {
    uv.setX(i, uv.getX(i) / 2);
  }
  return cylinder;
}

/**
 * A box between two corners.
 *
 * @param min - Lowest corner (cm).
 * @param max - Highest corner (cm).
 * @returns The geometry.
 */
export function boxBetween(min: Vector, max: Vector): BufferGeometry {
  return new BoxGeometry(max[0] - min[0], max[1] - min[1], max[2] - min[2]).translate(
    (min[0] + max[0]) / 2,
    (min[1] + max[1]) / 2,
    (min[2] + max[2]) / 2,
  );
}

/**
 * Several shapes as one, so that they are drawn at once.
 *
 * @param shapes - The shapes; they are disposed.
 * @returns One geometry, empty for no shapes.
 */
export function merged(shapes: BufferGeometry[]): BufferGeometry {
  if (shapes.length === 0) {
    return new BufferGeometry();
  }
  const result = mergeGeometries(shapes);
  for (const shape of shapes) {
    shape.dispose();
  }
  return result;
}

/**
 * A wooden pallet of size 1 around the origin: boards along x, nine blocks (EN 13698-1, simplified).
 *
 * @returns The geometry.
 */
export function unitPallet(): BufferGeometry {
  const shapes: BufferGeometry[] = [];
  // Five boards on top; three rows of blocks with a board under each.
  for (const y of [-0.5, -0.29, -0.0905, 0.12, 0.319]) {
    shapes.push(boxBetween([-0.5, y, 0.35], [0.5, y + 0.181, 0.5]));
  }
  for (const y of [-0.5, -0.0905, 0.319]) {
    shapes.push(boxBetween([-0.5, y, -0.5], [0.5, y + 0.181, -0.35]));
    for (const x of [-0.5, -0.06, 0.38]) {
      shapes.push(boxBetween([x, y, -0.35], [x + 0.12, y + 0.181, 0.35]));
    }
  }
  return merged(shapes);
}

// Corners of a panel so that its front looks out of the cargo space.
function panelCorners({ wall, min, max }: Panel): { corners: Vector[]; normal: Vector } {
  const [x0, y0, z0] = min;
  const [x1, y1, z1] = max;
  switch (wall) {
    case "left":
      return {
        normal: [0, -1, 0],
        corners: [[x0, y0, z0], [x1, y0, z0], [x1, y0, z1], [x0, y0, z1]],
      }; // prettier-ignore
    case "right":
      return {
        normal: [0, 1, 0],
        corners: [[x1, y0, z0], [x0, y0, z0], [x0, y0, z1], [x1, y0, z1]],
      }; // prettier-ignore
    case "front":
      return {
        normal: [-1, 0, 0],
        corners: [[x0, y1, z0], [x0, y0, z0], [x0, y0, z1], [x0, y1, z1]],
      }; // prettier-ignore
    case "rear":
      return {
        normal: [1, 0, 0],
        corners: [[x0, y0, z0], [x0, y1, z0], [x0, y1, z1], [x0, y0, z1]],
      }; // prettier-ignore
    case "roof":
      return {
        normal: [0, 0, 1],
        corners: [[x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0]],
      }; // prettier-ignore
  }
}

function quads(list: readonly { corners: readonly Vector[]; normal: Vector }[]): BufferGeometry {
  const geometry = new BufferGeometry();
  geometry.setAttribute(
    "position",
    new Float32BufferAttribute(
      list.flatMap(({ corners }) => corners.flat()),
      3,
    ),
  );
  geometry.setAttribute(
    "normal",
    new Float32BufferAttribute(
      list.flatMap(({ normal }) => [...normal, ...normal, ...normal, ...normal]),
      3,
    ),
  );
  geometry.setIndex(list.flatMap((_, i) => [0, 1, 2, 0, 2, 3].map((corner) => i * 4 + corner)));
  return geometry;
}

/**
 * Walls, roof and doors as flat pieces that look outwards. Drawn from behind only, every side
 * between the viewer and the load is open.
 *
 * @param panels - The pieces.
 * @returns The geometry.
 */
export function panelGeometry(panels: readonly Panel[]): BufferGeometry {
  return quads(panels.map(panelCorners));
}

/**
 * The frames of the doors as thin strips on the wall.
 *
 * @param panels - The pieces of the walls.
 * @returns Pairs of points for line segments (cm).
 */
export function doorLines(panels: readonly Panel[]): BufferGeometry {
  const points = panels
    .filter((panel) => panel.door)
    .flatMap((panel) => {
      const { corners } = panelCorners(panel);
      return corners.flatMap((corner, i) => [...corner, ...(corners[(i + 1) % 4] ?? corner)]);
    });
  const geometry = new BufferGeometry();
  geometry.setAttribute("position", new Float32BufferAttribute(points, 3));
  return geometry;
}

/**
 * The body of the cab: its outline over the whole width, with soft edges.
 *
 * @param cab - The cab.
 * @returns The geometry.
 */
export function cabGeometry(cab: Cab): BufferGeometry {
  const bevel = 4;
  const shape = new Shape();
  cab.outline.forEach(([x, z], i) => {
    if (i === 0) {
      shape.moveTo(x, z);
    } else {
      shape.lineTo(x, z);
    }
  });
  const [left, right] = cab.y;
  return new ExtrudeGeometry(shape, {
    depth: right - left - 2 * bevel,
    bevelSize: 2,
    bevelThickness: bevel,
    bevelSegments: 3,
  })
    .rotateX(Math.PI / 2) // the depth now runs from right to left
    .translate(0, right - bevel, 0);
}

/**
 * The windows of the cab.
 *
 * @param cab - The cab.
 * @returns The geometry; draw it from both sides.
 */
export function windowGeometry(cab: Cab): BufferGeometry {
  const geometry = quads(
    cab.windows.map((corners) => ({ corners, normal: [0, 0, 1] satisfies Vector })),
  );
  geometry.computeVertexNormals();
  return geometry;
}

// The twelve edges of a box as pairs of corners; bit 0 is x, bit 1 y, bit 2 z.
const EDGES = [0, 1, 2, 3, 4, 5, 6, 7].flatMap((corner) =>
  [1, 2, 4].filter((bit) => (corner & bit) === 0).map((bit) => [corner, corner | bit] as const),
);

/**
 * The edges of boxes.
 *
 * @param bodies - The boxes.
 * @returns Coordinates of the ends of all edges, one after the other (cm).
 */
export function edgePoints(bodies: readonly Body[]): number[] {
  return bodies.flatMap(({ center, size }) =>
    EDGES.flat().flatMap((corner) =>
      center.map((middle, axis) => {
        const half = (size[axis] ?? 0) / 2;
        return (corner >> axis) & 1 ? middle + half : middle - half;
      }),
    ),
  );
}

/**
 * Where a section cuts floor, walls and roof.
 *
 * @param panels - The walls.
 * @param x - Distance of the section from the front wall (cm).
 * @returns Line segments.
 */
export function sectionLines(panels: readonly Panel[], x: number): BufferGeometry {
  const along = panels.filter(({ min, max }) => min[0] < x && x < max[0]);
  // The floor has no panel: it ends where the other walls do.
  const width = Math.max(0, ...panels.map(({ max }) => max[1]));
  const points = [
    [x, 0, 0],
    [x, width, 0],
    ...along.flatMap(({ min, max }) => [
      [x, min[1], min[2]],
      [x, max[1], max[2]],
    ]),
  ];
  const geometry = new BufferGeometry();
  geometry.setAttribute("position", new Float32BufferAttribute(points.flat(), 3));
  return geometry;
}
