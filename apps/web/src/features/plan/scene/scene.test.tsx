import { create } from "@react-three/test-renderer";
import { act } from "react";
import { InstancedMesh, Matrix4, Texture, Vector3, type Mesh } from "three";
import { describe, expect, it, vi } from "vitest";

import { fullTrailer } from "../../../test/full-trailer";
import { PLAN } from "../../../test/plans";
import { planView, type PlanAnswer, type Vector } from "../model";
import { placeFor, VIEWS, FIELD_OF_VIEW } from "./camera";
import { edgePoints, panelGeometry, unitPallet } from "./geometry";
import { bodyOf, goodsForm } from "./goods";
import { SCENE_TOKENS, stopToken, type Palette } from "./palette";
import { FRAMES_MEASURED, nextQuality } from "./quality";
import { SceneContent, type SceneContentProps } from "./Studio";
import {
  axlePositions,
  boundsOf,
  cutWall,
  hasUnknownSpacing,
  USUAL_AXLE_SPACING_CM,
  vehicleParts,
} from "./vehicle-parts";

// jsdom cannot draw: what the surfaces look like is checked in pictures (e2e/visual.spec.ts).
vi.mock("./textures", () => {
  const texture = () => new Texture();
  return {
    goodsTexture: texture,
    labelTexture: texture,
    floorTexture: texture,
    spotTexture: texture,
  };
});

type Vehicle = PlanAnswer["plan"]["vehicle"];
type Support = Vehicle["supports"][number];
type Tractor = NonNullable<PlanAnswer["plan"]["tractor"]>;

const TRUCK = PLAN.plan.vehicle;
const GREY = "gray";
const PALETTE = Object.fromEntries(SCENE_TOKENS.map((token) => [token, GREY])) as Palette;

const sure = <T,>(value: T | undefined): T => {
  if (value === undefined) {
    throw new Error("the fixture changed");
  }
  return value;
};
const support = (change: Partial<Support>): Support => ({ ...sure(TRUCK.supports[0]), ...change });
const TRAILER: Vehicle = {
  ...TRUCK,
  kind: "semi_trailer",
  interior: { length_cm: 1360, width_cm: 248, height_cm: 270 },
  supports: [
    support({ kind: "kingpin", label: "kingpin", x_cm: 120 }),
    support({ label: "tridem", x_cm: 890, axle_count: 3, axle_spacing_cm: 140 }),
  ],
};
const TRACTOR = {
  fifth_wheel_x_cm: 310,
  supports: [support({ label: "steering", x_cm: 0 }), support({ label: "drive", x_cm: 370 })],
} as Tractor;

const props = (
  answer: PlanAnswer,
  tractor: Tractor | null = null,
  more: Partial<SceneContentProps> = {},
): SceneContentProps => ({
  drawing: vehicleParts(answer.plan.vehicle, tractor),
  boxes: planView(answer).boxes,
  selected: null,
  onSelect: () => undefined,
  walls: "open",
  sectionCm: null,
  palette: PALETTE,
  ...more,
});
const inVehicle = (vehicle: Vehicle): PlanAnswer => ({
  ...PLAN,
  plan: { ...PLAN.plan, vehicle },
});

type Renderer = Awaited<ReturnType<typeof create>>;
const meshes = (renderer: Renderer, name: string) =>
  renderer.scene
    .findAll((node) => node.props.name === name || node.instance.name === name)
    .map((node) => node.instance as unknown as Mesh);

// Places of the instances of a mesh, in the vehicle frame (cm), rounded to a tenth of a millimetre.
function places(mesh: Mesh | undefined): Vector[] {
  if (!(mesh instanceof InstancedMesh)) {
    throw new Error("not instanced");
  }
  const matrix = new Matrix4();
  return Array.from({ length: mesh.count }, (_, i) => {
    mesh.getMatrixAt(i, matrix);
    const { x, y, z } = new Vector3().setFromMatrixPosition(matrix);
    return [x, y, z].map((value) => Math.round(value * 100) / 100) as unknown as Vector;
  });
}
const lengthwise = (mesh: Mesh | undefined) => [...new Set(places(mesh).map(([x]) => x))];

describe("[SI-01] 3D vehicle", () => {
  it("has its wheels where the data put the axles", async () => {
    const renderer = await create(<SceneContent {...props(PLAN)} />);
    const axles = TRUCK.supports.map((axle) => axle.x_cm);
    for (const part of ["tyres", "rims"]) {
      const [mesh] = meshes(renderer, part);
      expect(lengthwise(mesh)).toEqual(axles);
      // One wheel on each side of every axle, at the same distance from the middle.
      for (const x of axles) {
        const sides = places(mesh).filter((place) => place[0] === x);
        expect(sides).toHaveLength(2);
        const sum = sides.reduce((total, [, y]) => total + y, 0);
        expect(sum).toBeCloseTo(TRUCK.interior.width_cm, 1);
      }
    }
  });

  it("draws every axle of a group, and the tractor under the kingpin", async () => {
    const renderer = await create(<SceneContent {...props(inVehicle(TRAILER), TRACTOR)} />);
    const [tyres] = meshes(renderer, "tyres");
    // Kingpin 120, fifth wheel 310 behind the tractor's front axle: that axle is at -190.
    expect(lengthwise(tyres)).toEqual([-190, 180, 750, 890, 1030]);
    expect(meshes(renderer, "cab")).toHaveLength(1);
  });

  it("stands on the ground with every wheel, whatever the height of its floor", () => {
    for (const height of [null, 40, 120]) {
      const floor = { ...TRUCK.floor, floor_height_above_ground_cm: height };
      const { wheels, ground } = vehicleParts({ ...TRUCK, floor }, null);
      for (const { center, radius } of wheels) {
        expect(center[2] - radius).toBeCloseTo(ground);
        expect(center[2] + radius).toBeLessThan(0);
      }
    }
  });

  it("uses the known track width and says when an axle distance is assumed", () => {
    const { wheels } = vehicleParts({ ...TRUCK, track_width_cm: 200 }, null);
    expect(new Set(wheels.map(({ center }) => center[1]))).toEqual(new Set([22.5, 222.5]));
    const group = support({ x_cm: 500, axle_count: 2, axle_spacing_cm: null });
    expect(axlePositions(group)).toEqual([
      500 - USUAL_AXLE_SPACING_CM / 2,
      500 + USUAL_AXLE_SPACING_CM / 2,
    ]);
    expect(hasUnknownSpacing({ ...TRUCK, supports: [group] }, null)).toBe(true);
    expect(hasUnknownSpacing(TRAILER, TRACTOR)).toBe(false);
  });

  it.each([
    "van",
    "rigid_truck",
    "semi_trailer",
    "drawbar_trailer",
    "centre_axle_trailer",
    "swap_body",
    "container",
  ] as const)("draws a %s without a part inside the cargo space", (kind) => {
    const { interior } = TRUCK;
    const drawing = vehicleParts({ ...TRUCK, kind }, null);
    const size = [interior.length_cm, interior.width_cm, interior.height_cm];
    const inside = drawing.parts.filter(({ min, max }) =>
      size.every((limit, axis) => sure(min[axis]) < limit - 1e-6 && sure(max[axis]) > 1e-6),
    );
    expect(inside).toEqual([]);
    const bounds = boundsOf(drawing);
    expect(bounds.min[2]).toBe(drawing.ground);
    expect(bounds.max[0]).toBeGreaterThanOrEqual(interior.length_cm);
  });

  it("[FL-07] shows what the load may not touch", () => {
    const region = {
      origin: { x_cm: 300, y_cm: 0, z_cm: 0 },
      size: { length_cm: 80, width_cm: 20, height_cm: 25 },
    };
    const zone = { region, forbidden: true } as Vehicle["zones"][number];
    const zones = [zone, { ...zone, forbidden: false }];
    const { parts } = vehicleParts({ ...TRUCK, zones }, null);
    expect(parts.filter((part) => part.finish === "zone")).toEqual([
      { finish: "zone", min: [300, 0, 0], max: [380, 20, 25] },
    ]);
  });

  it("cuts a wall around its doors without a gap", () => {
    const pieces = cutWall({ u: [0, 100], v: [0, 50] }, [{ u: [20, 60], v: [0, 40] }]);
    const area = (door: boolean) =>
      pieces
        .filter((piece) => piece.door === door)
        .reduce((sum, { u, v }) => sum + (u[1] - u[0]) * (v[1] - v[0]), 0);
    expect(area(true)).toBe(40 * 40);
    expect(area(false)).toBe(100 * 50 - 40 * 40);
  });

  it("opens, shows through or hides its walls", async () => {
    const renderer = await create(<SceneContent {...props(PLAN)} />);
    expect(meshes(renderer, "walls")[0]?.material).toMatchObject({ transparent: false });
    await renderer.update(<SceneContent {...props(PLAN, null, { walls: "glass" })} />);
    expect(meshes(renderer, "walls")[0]?.material).toMatchObject({ transparent: true });
    await renderer.update(<SceneContent {...props(PLAN, null, { walls: "hidden" })} />);
    expect(meshes(renderer, "walls")).toHaveLength(0);
    const { index, attributes } = panelGeometry(vehicleParts(TRUCK, null).panels);
    expect(index ?? attributes.position).toBeDefined();
  });
});

describe("[SI-01] goods in the 3D scene", () => {
  it("draws every unit where the plan puts it", async () => {
    const { boxes } = planView(PLAN);
    const renderer = await create(<SceneContent {...props(PLAN)} />);
    const drawn = meshes(renderer, "goods").flatMap(places);
    const expected = boxes.map(({ origin, size, form }) =>
      bodyOf(origin, size, form.palletCm).center.map((value) => Math.round(value * 100) / 100),
    );
    expect(drawn).toHaveLength(boxes.length);
    expect(drawn.map(String).sort()).toEqual(expected.map(String).sort());
    expect(meshes(renderer, "pallets").flatMap(places)).toHaveLength(
      boxes.filter((box) => box.form.palletCm > 0).length,
    );
  });

  it("keeps every unit in its place when a section or a theme changes the surfaces", async () => {
    const renderer = await create(<SceneContent {...props(PLAN)} />);
    const before = meshes(renderer, "goods").flatMap(places);
    const palette = { ...PALETTE, "scene-carton": "white" };
    const changed = props(PLAN, null, { sectionCm: 300, palette });
    await renderer.update(<SceneContent {...changed} />);
    const after = meshes(renderer, "goods");
    expect(after.flatMap(places)).toEqual(before);
    for (const { material } of [...after, ...meshes(renderer, "walls")]) {
      expect(material).toHaveProperty("clippingPlanes.0.constant", 300);
    }
  });

  it("[NF-03] needs no more draw calls for 500 units than for 50", async () => {
    const drawCalls = async (count: number) => {
      const answer = fullTrailer(PLAN, count);
      const renderer = await create(<SceneContent {...props(answer)} />);
      const goods = meshes(renderer, "goods");
      expect(goods.flatMap(places)).toHaveLength(count);
      return goods.length + meshes(renderer, "pallets").length;
    };
    const few = await drawCalls(50);
    expect(await drawCalls(500)).toBe(few);
    expect(few).toBeLessThan(13);
  });

  it("selects the line of the unit under the pointer, but nothing that is cut away", async () => {
    const onSelect = vi.fn();
    const first = sure(planView(PLAN).boxes.find((box) => box.form.look === "carton"));
    const renderer = await create(<SceneContent {...props(PLAN, null, { onSelect })} />);
    const click = async (point: Vector3, delta = 0) => {
      const goods = renderer.scene.findAll((node) => node.instance.name === "goods");
      await renderer.fireEvent(sure(goods[0]), "click", { instanceId: 0, delta, point });
    };
    await click(new Vector3(10, 10, 10));
    expect(onSelect).toHaveBeenCalledWith(first.lineId);
    onSelect.mockClear();
    await click(new Vector3(10, 10, 10), 40); // the end of turning the view
    await renderer.update(<SceneContent {...props(PLAN, null, { onSelect, sectionCm: 100 })} />);
    await click(new Vector3(200, 10, 10));
    expect(onSelect).not.toHaveBeenCalled();
  });

  it("outlines the chosen line", async () => {
    const renderer = await create(
      <SceneContent {...props(PLAN, null, { selected: "KE-110", sectionCm: 600 })} />,
    );
    expect(meshes(renderer, "outline")).toHaveLength(2);
    expect(edgePoints([{ center: [0, 0, 0], size: [2, 2, 2] }])).toHaveLength(12 * 2 * 3);
    await act(() => renderer.unmount());
  });

  it("follows packaging and shape of the article", () => {
    const article = sure(PLAN.plan.load_list.lines[0]).article;
    expect(goodsForm(article, "+L+W+H")).toEqual({ look: "film", axis: null, palletCm: 14.4 });
    const drum = {
      ...article,
      packaging: { ...article.packaging, type: "drum" },
      shape: { kind: "cylinder", diameter_cm: 60, length_cm: 90, axis: "vertical" },
    } as typeof article;
    expect(goodsForm(drum, "+L+W+H")).toEqual({ look: "metal", axis: 2, palletCm: 0 });
    expect(goodsForm(drum, "+H+W+L").axis).toBe(0);
    expect(goodsForm(drum, "+L+H+W").axis).toBe(1);
    unitPallet().computeBoundingBox();
  });
});

describe("[SI-01] views", () => {
  it.each(VIEWS)("the %s view has the whole vehicle in the picture", (view) => {
    const box = boundsOf(vehicleParts(TRAILER, TRACTOR));
    for (const aspect of [0.6, 1.3, 2.4]) {
      const { azimuth, polar, distance, target } = placeFor(view, box, aspect);
      const back = [
        Math.sin(polar) * Math.sin(azimuth),
        -Math.sin(polar) * Math.cos(azimuth),
        Math.cos(polar),
      ];
      const right = new Vector3(Math.cos(azimuth), Math.sin(azimuth), 0);
      const behind = new Vector3(...back);
      const up = new Vector3().crossVectors(behind, right);
      const tall = Math.tan((FIELD_OF_VIEW * Math.PI) / 360);
      for (const x of [box.min[0], box.max[0]]) {
        for (const y of [box.min[1], box.max[1]]) {
          for (const z of [box.min[2], box.max[2]]) {
            const corner = new Vector3(x - target[0], y - target[1], z - target[2]);
            const depth = distance - corner.dot(behind);
            expect(Math.abs(corner.dot(right)) / depth).toBeLessThan(tall * aspect);
            expect(Math.abs(corner.dot(up)) / depth).toBeLessThan(tall);
          }
        }
      }
    }
  });

  it("the numbers of the stops use the colours of the load list", () => {
    expect([1, 6, 7].map(stopToken)).toEqual(["stop-1", "stop-6", "stop-1"]);
  });
});

describe("[NF-03] quality", () => {
  const frames = (seconds: number) => Array.from({ length: FRAMES_MEASURED }, () => seconds);

  it("gives up effects step by step, never the content, when turning is slow", () => {
    expect(nextQuality(2, frames(0.016))).toBe(2);
    expect(nextQuality(2, frames(0.05))).toBe(1);
    expect(nextQuality(1, frames(0.05))).toBe(0);
    expect(nextQuality(0, frames(0.5))).toBe(0);
  });

  it("is not misled by one long frame or by too few", () => {
    expect(nextQuality(2, [3, ...frames(0.016).slice(1)])).toBe(2);
    expect(nextQuality(2, [1, 1])).toBe(2);
    expect(nextQuality(2, [0.05, 0.05, 0.05, 0.05])).toBe(2);
  });

  it("does not let a very slow device wait for many frames", () => {
    expect(nextQuality(2, [0.8, 0.7, 0.9, 0.8])).toBe(1);
  });
});
