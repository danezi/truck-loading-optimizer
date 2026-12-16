// 3D scene of the mock-ups: one truck or van and the real placements of a plan, drawn in one of
// three styles. Plan frame (cm): x from the front wall to the doors, y from the left wall, z up.
import * as THREE from "three";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import { RoundedBoxGeometry } from "three/examples/jsm/geometries/RoundedBoxGeometry.js";
import { LineMaterial } from "three/examples/jsm/lines/LineMaterial.js";
import { LineSegments2 } from "three/examples/jsm/lines/LineSegments2.js";
import { LineSegmentsGeometry } from "three/examples/jsm/lines/LineSegmentsGeometry.js";
import { EffectComposer } from "three/examples/jsm/postprocessing/EffectComposer.js";
import { GTAOPass } from "three/examples/jsm/postprocessing/GTAOPass.js";
import { OutputPass } from "three/examples/jsm/postprocessing/OutputPass.js";
import { RenderPass } from "three/examples/jsm/postprocessing/RenderPass.js";
import { SMAAPass } from "three/examples/jsm/postprocessing/SMAAPass.js";

/** Plan point (cm) to a three.js vector: z is up in the plan, y is up in three.js. */
const at = (x, y, z) => new THREE.Vector3(x, z, -y);

function canvasTexture(size, draw, repeat) {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = size;
  draw(canvas.getContext("2d"), size);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 8;
  if (repeat) {
    texture.wrapS = texture.wrapT = THREE.RepeatWrapping;
    texture.repeat.set(...repeat);
  }
  return texture;
}

// Deterministic noise: the same picture on every run.
function random(seed) {
  let a = seed;
  return () => {
    a = (a * 1664525 + 1013904223) % 4294967296;
    return a / 4294967296;
  };
}

function speckle(c, s, seed, count, alpha) {
  const r = random(seed);
  for (let i = 0; i < count; i += 1) {
    c.fillStyle = r() > 0.5 ? `rgba(255,255,255,${alpha})` : `rgba(60,35,10,${alpha})`;
    c.fillRect(r() * s, r() * s, 1 + r() * 26, 1 + r());
  }
}

const textures = {
  carton: (seed) =>
    canvasTexture(512, (c, s) => {
      c.fillStyle = ["#c99d6c", "#c4966a", "#cfa576"][seed % 3];
      c.fillRect(0, 0, s, s);
      speckle(c, s, seed + 3, 2600, 0.05);
      c.fillStyle = "rgba(232,208,166,.85)";
      c.fillRect(s * 0.44, 0, s * 0.12, s);
      c.fillStyle = "rgba(90,55,20,.28)";
      c.fillRect(s * 0.498, 0, 3, s);
    }),
  wood: () =>
    canvasTexture(512, (c, s) => {
      const r = random(9);
      for (let i = 0; i < 6; i += 1) {
        const h = s / 6;
        c.fillStyle = ["#d8b27c", "#cfa66d", "#dcb987"][i % 3];
        c.fillRect(0, i * h, s, h);
        for (let k = 0; k < 26; k += 1) {
          c.fillStyle = `rgba(110,70,25,${0.03 + r() * 0.09})`;
          c.fillRect(0, i * h + r() * h, s, 1 + r() * 2);
        }
        c.fillStyle = "rgba(60,35,10,.5)";
        c.fillRect(0, i * h, s, 4);
      }
      c.fillStyle = "#c39757";
      c.fillRect(0, 0, s * 0.12, s);
      c.fillRect(s * 0.88, 0, s * 0.12, s);
      c.fillStyle = "rgba(60,35,10,.35)";
      c.fillRect(s * 0.12, 0, 4, s);
      c.fillRect(s * 0.88, 0, 4, s);
    }),
  floor: () =>
    canvasTexture(
      512,
      (c, s) => {
        c.fillStyle = "#7d6650";
        c.fillRect(0, 0, s, s);
        speckle(c, s, 5, 5000, 0.06);
      },
      [4, 1.4],
    ),
  hatch: (ink, paper, angle, gap) =>
    canvasTexture(256, (c, s) => {
      c.fillStyle = paper;
      c.fillRect(0, 0, s, s);
      c.strokeStyle = ink;
      c.lineWidth = 3;
      if (gap === 0) return;
      for (let i = -s; i < s * 2; i += gap) {
        c.beginPath();
        if (angle === "dot") {
          for (let j = 0; j < s; j += gap) {
            c.moveTo(i + 3, j);
            c.arc(i, j, 3, 0, 7);
          }
          c.stroke();
        } else {
          c.moveTo(i, 0);
          c.lineTo(i + (angle === "up" ? -s : s), s);
          c.stroke();
        }
      }
    }),
};

function contactShadow(strength) {
  return canvasTexture(256, (c, s) => {
    c.filter = "blur(18px)";
    c.fillStyle = `rgba(10,16,26,${strength})`;
    c.fillRect(s * 0.14, s * 0.22, s * 0.72, s * 0.56);
  });
}

function decal(text, background, ink, font) {
  return canvasTexture(256, (c, s) => {
    if (background) {
      c.fillStyle = background;
      c.fillRect(0, 0, s, s);
    }
    c.fillStyle = ink;
    c.font = font;
    c.textAlign = "center";
    c.textBaseline = "middle";
    c.fillText(text, s / 2, s * 0.54);
  });
}

function edges(mesh, colour, width, size, threshold = 25) {
  const line = new LineSegments2(
    new LineSegmentsGeometry().fromEdgesGeometry(new THREE.EdgesGeometry(mesh.geometry, threshold)),
    new LineMaterial({ color: colour, linewidth: width }),
  );
  line.material.resolution.set(...size);
  mesh.add(line);
  return line;
}

const STYLES = {
  drawing: {
    light: { ink: "#16263f", paper: "#ffffff", stops: ["#f5e7c3", "#d5e3f2", "#e3e7ea"] },
    dark: { ink: "#cfe2fb", paper: "#143558", stops: ["#6a5a30", "#2a5c90", "#1d456d"] },
  },
  dock: {
    light: { ink: "#10181f", ground: "#dfe4e8", stops: ["#ffc400", "#1f6fd0", "#e8622c"] },
    dark: { ink: "#05090c", ground: "#1b242b", stops: ["#ffc400", "#4b95ee", "#f27a45"] },
  },
  studio: {
    light: { ground: "#e9ecf0", stops: ["#c2410c", "#1d5fc4", "#0f766e"] },
    dark: { ground: "#1a1f27", stops: ["#f08a4b", "#62a0f2", "#3fb8a8"] },
  },
};

/** Colour of a stop (1-based) in a style and theme, for the panels. */
export const stopColour = (style, theme, sequence) => STYLES[style][theme].stops[sequence - 1];

/** Colour of a stop number on its stop colour: at least 4.5:1 (WCAG 1.4.3). */
export function digitColour(style, theme, sequence) {
  if (theme === "dark") return "#10151d";
  return style === "studio" || sequence === 2 ? "#ffffff" : "#10181f";
}

function materialFor(style, theme, unit, sequence, stage) {
  const look = STYLES[style][theme];
  const index = Number(unit.id.split("/")[1]);
  if (style === "drawing") {
    const pattern = [
      ["up", 26],
      ["down", 0],
      ["dot", 30],
    ][sequence - 1];
    return new THREE.MeshBasicMaterial({
      map: textures.hatch(
        theme === "light" ? "rgba(22,38,63,.34)" : "rgba(207,226,251,.36)",
        look.stops[sequence - 1],
        pattern[0],
        pattern[1],
      ),
      polygonOffset: true,
      polygonOffsetFactor: 1,
      polygonOffsetUnits: 1,
    });
  }
  if (style === "dock") {
    const quiet = theme === "light" ? "#c3ccd3" : "#46535d";
    return new THREE.MeshLambertMaterial({
      color: stage === "done" ? quiet : look.stops[sequence - 1],
      polygonOffset: true,
      polygonOffsetFactor: 1,
      polygonOffsetUnits: 1,
    });
  }
  if (unit.kind === "pallet") {
    return new THREE.MeshPhysicalMaterial({
      color: unit.name.startsWith("Tiles") ? "#b9b2a8" : "#8fa7ba",
      roughness: 0.38,
      clearcoat: 0.8,
      clearcoatRoughness: 0.25,
    });
  }
  const soft = { Sofa: "#5d7387", Armchair: "#8a5f52", Mattress: "#e6e2da", Chest: "#a9794c" };
  const key = Object.keys(soft).find((name) => unit.name.startsWith(name));
  if (key) return new THREE.MeshStandardMaterial({ color: soft[key], roughness: 0.9 });
  const wooden = unit.packaging === "wooden_crate" || unit.name.startsWith("Desk");
  return new THREE.MeshStandardMaterial({
    map: wooden ? textures.wood() : textures.carton(index),
    roughness: 0.85,
  });
}

function makeUnit(style, theme, unit, sequence, stage, size) {
  const group = new THREE.Group();
  const [length, width, height] = unit.size_cm;
  const look = STYLES[style][theme];
  const shrink = style === "studio" ? 1.2 : 0.4;
  const base = unit.kind === "pallet" ? 14.4 : 0;
  const soft = /Sofa|Armchair|Mattress/.test(unit.name);
  const geometry = (l, h, w, radius) =>
    style === "studio"
      ? new RoundedBoxGeometry(l - shrink, h - shrink, w - shrink, 3, radius)
      : new THREE.BoxGeometry(l - shrink, h - shrink, w - shrink);
  const body = new THREE.Mesh(
    geometry(length, height - base, width, soft ? 9 : base ? 2.5 : 0.8),
    materialFor(style, theme, unit, sequence, stage),
  );
  body.position.y = base / 2;
  body.castShadow = body.receiveShadow = true;
  group.add(body);
  if (base) {
    const wood =
      style === "studio"
        ? new THREE.MeshStandardMaterial({ color: "#c79b62", roughness: 0.9 })
        : body.material.clone();
    if (style !== "studio") wood.color?.multiplyScalar(0.75);
    const deck = new THREE.Mesh(new THREE.BoxGeometry(length - 1, 3, width - 1), wood);
    deck.position.y = -height / 2 + 12.5;
    group.add(deck);
    for (const dx of [-0.42, 0, 0.42]) {
      for (const dy of [-0.41, 0, 0.41]) {
        const block = new THREE.Mesh(
          new THREE.BoxGeometry(length * 0.14, 10.5, width * 0.16),
          wood,
        );
        block.position.set(dx * length, -height / 2 + 5.4, dy * width);
        block.castShadow = true;
        group.add(block);
      }
    }
    if (style !== "studio") edges(deck, look.ink, style === "dock" ? 2 : 1, size);
  }
  if (style === "drawing") edges(body, look.ink, stage === "current" ? 2.4 : 1.1, size);
  if (style === "dock") edges(body, look.ink, stage === "current" ? 4 : 2, size);
  // The stop is written on the goods, so colour never carries it alone.
  const label =
    style === "dock"
      ? decal(
          String(sequence),
          null,
          digitColour(style, theme, sequence),
          "700 210px 'Barlow Semi Condensed'",
        )
      : style === "studio" && unit.stop
        ? decal(
            String(sequence),
            look.stops[sequence - 1],
            digitColour(style, theme, sequence),
            "600 170px 'Inter Variable'",
          )
        : null;
  if (label && unit.stop) {
    const side = style === "dock" ? Math.min(height - base, length) * 0.62 : 24;
    const place = (w, h) =>
      new THREE.Mesh(
        new THREE.PlaneGeometry(w, h),
        new THREE.MeshBasicMaterial({
          map: label,
          transparent: true,
          opacity: style === "dock" && stage === "done" ? 0.45 : 1,
          polygonOffset: true,
          polygonOffsetFactor: -2,
          polygonOffsetUnits: -2,
        }),
      );
    const left = place(side, side);
    const offset = style === "dock" ? 0 : length / 2 - 15;
    const up = style === "dock" ? base / 2 : height / 2 - 15;
    left.position.set(offset, up, width / 2 + 0.2);
    const rear = place(side, side);
    rear.rotation.y = Math.PI / 2;
    rear.position.set(length / 2 + 0.2, up, style === "dock" ? 0 : width / 2 - 15);
    group.add(left);
    // A large figure on the hidden half of a pallet would be cut by the goods behind it.
    if (style !== "dock" || !base || stage === "current") group.add(rear);
  }
  return group;
}

function wheel(x, y, radius, material, rim) {
  const group = new THREE.Group();
  const tyre = new THREE.Mesh(new THREE.CylinderGeometry(radius, radius, 28, 40), material);
  const hub = new THREE.Mesh(new THREE.CylinderGeometry(radius * 0.56, radius * 0.5, 29, 32), rim);
  for (const part of [tyre, hub]) {
    part.rotation.x = Math.PI / 2;
    part.castShadow = true;
  }
  group.add(tyre, hub);
  group.position.copy(at(x, y, 0));
  return group;
}

// Side profile of a cab, extruded over the width. Points are (x, height above the deck).
function cab(points, width, material, bevel) {
  const shape = new THREE.Shape();
  points.forEach(([x, z], i) => (i ? shape.lineTo(x, z) : shape.moveTo(x, z)));
  const mesh = new THREE.Mesh(
    new THREE.ExtrudeGeometry(shape, {
      depth: width - 8,
      bevelEnabled: bevel,
      bevelSize: 4,
      bevelThickness: 4,
      bevelSegments: 4,
    }),
    material,
  );
  mesh.position.z = -width + 4;
  mesh.castShadow = mesh.receiveShadow = true;
  return mesh;
}

function makeVehicle(style, theme, plan, options, size) {
  const group = new THREE.Group();
  const look = STYLES[style][theme];
  const dark = theme === "dark";
  const { length_cm: L, width_cm: W, height_cm: H } = plan.vehicle.interior;
  const van = plan.vehicle.kind === "van";
  const flat = (colour, extra = {}) =>
    style === "drawing"
      ? new THREE.MeshBasicMaterial({
          color: look.paper,
          polygonOffset: true,
          polygonOffsetFactor: 1,
          polygonOffsetUnits: 1,
          ...extra,
        })
      : style === "dock"
        ? new THREE.MeshLambertMaterial({
            color: colour,
            polygonOffset: true,
            polygonOffsetFactor: 1,
            polygonOffsetUnits: 1,
            ...extra,
          })
        : new THREE.MeshStandardMaterial({
            color: colour,
            roughness: 0.55,
            metalness: 0.1,
            ...extra,
          });
  const body = flat(
    style === "dock" ? (dark ? "#5d6b76" : "#f7f9fa") : dark ? "#8d98a8" : "#f3f5f7",
  );
  const steel = flat(
    style === "dock" ? "#39444d" : dark ? "#6b7686" : "#4a525c",
    style === "studio" ? { metalness: 0.5 } : {},
  );
  const rubber = flat("#20252a", style === "studio" ? { roughness: 0.95 } : {});
  const rim = flat("#aab3bc", style === "studio" ? { metalness: 0.85, roughness: 0.35 } : {});
  const glass = flat(
    style === "drawing" ? look.paper : "#26323e",
    style === "studio" ? { roughness: 0.08, metalness: 0.4 } : {},
  );
  const outline = (mesh, width = style === "dock" ? 2.2 : 1) => {
    if (style !== "studio") edges(mesh, look.ink, width, size, 30);
    return mesh;
  };
  const box = (x0, x1, y0, y1, z0, z1, material, shadow = true) => {
    const mesh = new THREE.Mesh(new THREE.BoxGeometry(x1 - x0, z1 - z0, y1 - y0), material);
    mesh.position.copy(at((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2));
    mesh.castShadow = shadow;
    mesh.receiveShadow = true;
    group.add(outline(mesh));
    return mesh;
  };
  const deck = van ? 74 : 110;
  const radius = van ? 32 : 50;
  const floor =
    style === "studio"
      ? new THREE.MeshStandardMaterial({ map: textures.floor(), roughness: 0.9 })
      : flat(style === "dock" ? (dark ? "#2d3841" : "#eef1f3") : look.paper);
  box(0, L, 0, W, -10, -0.2, floor);
  box(-4, 0, 0, W, 0, H, body);
  // Right wall and roof frame; the left side is open so the load stays visible.
  const wall = flat(dark ? "#566377" : style === "studio" ? "#b4bec8" : "#dfe5ea", {
    transparent: true,
    opacity: style === "drawing" ? 0.5 : 0.42,
    side: THREE.DoubleSide,
  });
  if (style === "studio") Object.assign(wall, { transparent: false, opacity: 1 });
  const right = new THREE.Mesh(new THREE.PlaneGeometry(L, H), wall);
  right.position.copy(at(L / 2, W + 5.5, H / 2));
  right.receiveShadow = true;
  group.add(right);
  const post = van ? 4 : 6;
  for (const [x0, x1, y0, y1] of [
    [L - post, L, -post, 0],
    [L - post, L, W, W + post],
    [0, post, -post, 0],
    [0, post, W, W + post],
  ])
    box(x0, x1, y0, y1, -10, H, body);
  box(0, L, -post, 0, H, H + post, body);
  box(0, L, W, W + post, H, H + post, body);
  box(L - post, L, 0, W, H, H + post, body);
  if (!van) for (const x of [L / 3, (2 * L) / 3]) box(x - 2, x + 2, W, W + 5, 0, H, body);
  // Chassis, wheels at the true axle positions, cab.
  const supports = plan.vehicle.supports;
  box(van ? -60 : -200, L - 8, W * 0.3, W * 0.36, -deck + radius * 0.9, -10, steel);
  box(van ? -60 : -200, L - 8, W * 0.64, W * 0.7, -deck + radius * 0.9, -10, steel);
  for (const support of supports)
    for (const y of [10, W - 10]) {
      const w = wheel(support.x_cm, y, radius, rubber, rim);
      w.position.y = -deck + radius;
      w.children.forEach((part) => outline(part));
      group.add(w);
    }
  const front = supports[0].x_cm;
  if (van) {
    group.add(
      outline(
        cab(
          [
            [-8, -38],
            [-8, H + 2],
            [-60, H - 2],
            [-128, 88],
            [-205, 62],
            [-222, 30],
            [-222, -30],
            [front - 44, -38],
            [front - 40, -10],
            [front - 18, 8],
            [front + 18, 8],
            [front + 40, -10],
            [front + 44, -38],
          ],
          W,
          body,
          style === "studio",
        ),
      ),
    );
    box(-100, -20, -0.8, 0.2, 80, 140, glass, false);
    box(0, L, -2, 0, -40, -10, body);
    box(L, L + 8, 8, W - 8, -36, -18, steel);
  } else {
    const low = -deck + 42;
    group.add(
      outline(
        cab(
          [
            [-18, low + 30],
            [-18, H * 0.78],
            [-60, H * 0.86],
            [-172, H * 0.8],
            [-204, 96],
            [-212, 60],
            [-212, low - 8],
            [front - 66, low - 8],
            [front - 60, low + 22],
            [front - 38, low + 46],
            [front + 38, low + 46],
            [front + 60, low + 30],
          ],
          W,
          body,
          style === "studio",
        ),
      ),
    );
    box(-168, -84, -1, 0.4, 88, 168, glass, false);
    const shield = new THREE.Mesh(new THREE.PlaneGeometry(W - 34, 84), glass);
    shield.position.copy(at(-193, W / 2, 138));
    shield.rotation.set(0, -Math.PI / 2, 0);
    group.add(shield);
    box(-186, -176, -22, -8, 96, 160, steel);
    for (const [a, b] of [
      [front + 80, supports[1].x_cm - 70],
      [supports[1].x_cm + 68, L - 14],
    ]) {
      box(a, b, 2, 5, -70, -58, steel);
      box(a, b, 2, 5, -46, -34, steel);
    }
    box(L - 4, L + 4, 6, W - 6, -78, -62, steel);
    if (style !== "drawing") {
      const lamp = flat("#b3261e");
      box(L - 2, L + 5, 10, 34, -58, -46, lamp, false);
      box(L - 2, L + 5, W - 34, W - 10, -58, -46, lamp, false);
    }
  }
  return { group, ground: -deck };
}

/**
 * Render a plan into a container.
 *
 * Options: `style`, `theme`, `upTo` (loading rank), `current` (rank), `selected` (unit id),
 * `spaces` (free-space indices), `camera` {from, to, span|fov}, `bare` (goods without the
 * vehicle), `lift` (cm the current item hovers), `plain` (no occlusion pass), `accent`,
 * `spaceColour`, `shiftPx` [x, y] to move the picture beside panels.
 *
 * @returns `project(x, y, z)`: container pixels of a plan point.
 */
export async function render(container, plan, options) {
  const { style, theme } = options;
  const { clientWidth: width, clientHeight: height } = container;
  const size = [width, height];
  const renderer = new THREE.WebGLRenderer({
    antialias: true,
    alpha: true,
    preserveDrawingBuffer: true,
  });
  renderer.setPixelRatio(window.devicePixelRatio);
  renderer.setSize(width, height);
  container.prepend(renderer.domElement);
  const scene = new THREE.Scene();
  const { from, to, span, fov = 30 } = options.camera;
  const aspect = width / height;
  const camera = span
    ? new THREE.OrthographicCamera(
        (-span * aspect) / 2,
        (span * aspect) / 2,
        span / 2,
        -span / 2,
        1,
        9000,
      )
    : new THREE.PerspectiveCamera(fov, aspect, 20, 9000);
  camera.position.copy(at(...from));
  camera.lookAt(at(...to));
  const [sx, sy] = options.shiftPx ?? [0, 0];
  camera.setViewOffset(width, height, -sx, -sy, width, height);

  const { group: vehicle, ground } = makeVehicle(style, theme, plan, options, size);
  if (!options.bare) scene.add(vehicle);
  const sequence = Object.fromEntries(plan.stops.map((s) => [s.id, s.sequence]));
  for (const unit of plan.units) {
    if (unit.rank > (options.upTo ?? Infinity)) continue;
    const stage = options.current ? (unit.rank === options.current ? "current" : "done") : "all";
    const mesh = makeUnit(style, theme, unit, sequence[unit.stop] ?? 2, stage, size);
    const [x, y, z] = unit.position_cm;
    const [l, w, h] = unit.size_cm;
    mesh.position.copy(at(x + l / 2, y + w / 2, z + h / 2));
    if (stage === "current" && options.lift) {
      const [dx, dy, dz] = options.lift;
      mesh.position.add(at(dx, dy, dz));
      const target = new THREE.Mesh(
        new THREE.BoxGeometry(l - 1, h - 1, w - 1),
        new THREE.MeshBasicMaterial({
          color: options.accent,
          transparent: true,
          opacity: 0.22,
          depthWrite: false,
        }),
      );
      target.position.copy(at(x + l / 2, y + w / 2, z + h / 2));
      edges(target, options.accent, style === "drawing" ? 2 : 3.5, size);
      scene.add(target);
    }
    if (unit.id === options.selected || (stage === "current" && style !== "studio")) {
      const halo = new THREE.Mesh(
        new THREE.BoxGeometry(l + 1, h + 1, w + 1),
        new THREE.MeshBasicMaterial({ visible: false }),
      );
      halo.position.copy(mesh.position);
      const line = edges(halo, options.accent, style === "dock" ? 6 : 3, size);
      halo.remove(line);
      line.position.copy(halo.position);
      line.renderOrder = 5;
      scene.add(line);
    }
    scene.add(mesh);
  }
  for (const index of options.spaces ?? []) {
    const { origin: o, size: s } = plan.free_spaces[index].box;
    const space = new THREE.Mesh(
      new THREE.BoxGeometry(s.length_cm - 3, s.height_cm - 3, s.width_cm - 3),
      new THREE.MeshBasicMaterial({
        color: options.spaceColour,
        transparent: true,
        opacity: theme === "dark" ? 0.06 : 0.05,
        depthWrite: false,
        side: THREE.DoubleSide,
      }),
    );
    space.position.copy(
      at(o.x_cm + s.length_cm / 2, o.y_cm + s.width_cm / 2, o.z_cm + s.height_cm / 2),
    );
    edges(space, options.spaceColour, 2, size);
    // The floor carries the colour; a filled volume would tint the goods behind it.
    const plate = new THREE.Mesh(
      new THREE.PlaneGeometry(s.length_cm - 3, s.width_cm - 3),
      new THREE.MeshBasicMaterial({ color: options.spaceColour, transparent: true, opacity: 0.45 }),
    );
    plate.rotation.x = -Math.PI / 2;
    plate.position.y = -s.height_cm / 2 + 2;
    space.add(plate);
    scene.add(space);
  }

  const sun = new THREE.DirectionalLight("#ffffff", style === "studio" ? 2.1 : 2.2);
  sun.position.copy(at(900, -700, 1300));
  sun.target.position.copy(at(300, 120, 0));
  sun.castShadow = style !== "drawing";
  sun.shadow.mapSize.setScalar(options.plain ? 1024 : 4096);
  sun.shadow.radius = style === "studio" ? 9 : 2;
  sun.shadow.blurSamples = 24;
  sun.shadow.bias = -0.0006;
  sun.shadow.normalBias = 1.2;
  Object.assign(sun.shadow.camera, {
    left: -900,
    right: 900,
    top: 900,
    bottom: -900,
    near: 100,
    far: 4000,
  });
  scene.add(sun, sun.target);
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.VSMShadowMap;
  if (style === "studio") {
    const environment = new THREE.PMREMGenerator(renderer).fromScene(new RoomEnvironment(), 0.04);
    scene.environment = environment.texture;
    scene.environmentIntensity = theme === "dark" ? 0.35 : 0.75;
    sun.intensity = theme === "dark" ? 1.5 : 1.9;
    renderer.toneMapping = THREE.NeutralToneMapping;
    renderer.toneMappingExposure = theme === "dark" ? 0.95 : 0.92;
  } else {
    scene.add(new THREE.HemisphereLight("#ffffff", "#b9c2c9", theme === "dark" ? 1.5 : 2));
  }
  if (style === "dock" && plan.vehicle.kind !== "van") {
    // Painted lines of the loading bay.
    const paint = new THREE.MeshBasicMaterial({ color: theme === "dark" ? "#8a7420" : "#f2c230" });
    for (const y of [-95, plan.vehicle.interior.width_cm + 95]) {
      const stripe = new THREE.Mesh(new THREE.PlaneGeometry(3200, 13), paint);
      stripe.rotation.x = -Math.PI / 2;
      stripe.position.copy(at(170, y, 0));
      stripe.position.y = ground + 0.3;
      scene.add(stripe);
    }
  }
  if (style !== "drawing" && !options.bare) {
    const floor = new THREE.Mesh(
      new THREE.PlaneGeometry(9000, 9000),
      new THREE.ShadowMaterial({
        opacity: theme === "dark" ? 0.5 : style === "dock" ? 0.22 : 0.26,
      }),
    );
    floor.rotation.x = -Math.PI / 2;
    floor.position.y = ground;
    floor.receiveShadow = true;
    scene.add(floor);
  }
  if (style === "studio" && !options.bare) {
    // Soft contact shadow under the vehicle: grounds it without baked lighting.
    const blob = new THREE.Mesh(
      new THREE.PlaneGeometry(1180, 420),
      new THREE.MeshBasicMaterial({
        map: contactShadow(theme === "dark" ? 0.75 : 0.5),
        transparent: true,
        depthWrite: false,
      }),
    );
    blob.rotation.x = -Math.PI / 2;
    blob.position.copy(
      at(plan.vehicle.interior.length_cm / 2 - 100, plan.vehicle.interior.width_cm / 2, 0),
    );
    blob.position.y = ground + 0.6;
    if (plan.vehicle.kind === "van") blob.scale.set(0.66, 0.74, 1);
    scene.add(blob);
  }
  if (style === "studio") {
    const composer = new EffectComposer(
      renderer,
      new THREE.WebGLRenderTarget(width * devicePixelRatio, height * devicePixelRatio, {
        type: THREE.HalfFloatType,
        samples: 4,
      }),
    );
    composer.addPass(new RenderPass(scene, camera));
    const occlusion = new GTAOPass(scene, camera, width, height);
    occlusion.updateGtaoMaterial({
      radius: 30,
      distanceExponent: 1.4,
      thickness: 20,
      scale: 1.1,
      samples: 24,
    });
    occlusion.blendIntensity = 0.85;
    if (!options.plain) composer.addPass(occlusion);
    composer.addPass(new OutputPass());
    composer.addPass(new SMAAPass());
    composer.render();
  } else {
    renderer.render(scene, camera);
  }
  return (x, y, z) => {
    const p = at(x, y, z).project(camera);
    return [((p.x + 1) / 2) * width, ((1 - p.y) / 2) * height];
  };
}

/** Render a plan at a fixed size and return the picture as a data URL (timeline thumbnails). */
export async function snapshot(plan, options, width, height) {
  const holder = document.createElement("div");
  holder.style.cssText = `position:absolute;left:-9999px;width:${width}px;height:${height}px`;
  document.body.append(holder);
  await render(holder, plan, { ...options, plain: true });
  const canvas = holder.querySelector("canvas");
  const url = canvas.toDataURL("image/png");
  canvas.getContext("webgl2").getExtension("WEBGL_lose_context").loseContext();
  holder.remove();
  return url;
}
