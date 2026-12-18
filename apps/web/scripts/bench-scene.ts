/**
 * Speed of the 3D scene with many units (NF-03, plan step P1.39): `pnpm bench:scene [units]`.
 *
 * Opens the production build in Chromium with the computer's own graphics card, turns the view
 * without pause and reports the time between two frames. The frame limit of the screen is off, so
 * the figure shows how much room is left and not just "60". Not part of CI: machines there have no
 * graphics card.
 *
 * Then the dock mode on the reference tablet profile (ADR-0044, P1.44): 1180 x 820 CSS pixels at
 * 2x, touch, the processor slowed down four times (a tablet's processor next to a laptop's), with
 * the motion on and one step every 700 ms. The picture picks its quality on the first steps, as on
 * a real tablet; at the quality it settles on it must keep 30 frames per second on average
 * (NF-03), else the script ends with an error. `DOCK_CPU`, `DOCK_EVERY` (ms) and `DOCK_MOTION=off`
 * change the profile to find where time goes.
 */
import { chromium } from "@playwright/test";
import { preview } from "vite";

import { open, openPlan, PLAN, serve } from "../e2e/server.ts";
import type { PlanAnswer } from "../src/features/plan/model.ts";
import { fullTrailer } from "../src/test/full-trailer.ts";

const PORT = 4174;
const TURN_MS = 6000;
const SCREENS = {
  "laptop 1440x900": { viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 },
  "laptop 1440x900, 2x": { viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 },
  "tablet 1180x820, 2x": { viewport: { width: 1180, height: 820 }, deviceScaleFactor: 2 },
};

const DOCK_TABLET = {
  viewport: { width: 1180, height: 820 },
  deviceScaleFactor: 2,
  hasTouch: true,
};
const DOCK_CPU_SLOWDOWN = Number(process.env.DOCK_CPU ?? 4);
const DOCK_STEP_MS = Number(process.env.DOCK_EVERY ?? 700);
const DOCK_MIN_FPS = 30;

const units = Number(process.argv[2] ?? 500);
const plan = fullTrailer(PLAN as unknown as PlanAnswer, units);

const server = await preview({
  preview: { host: "127.0.0.1", port: PORT, strictPort: true },
});
const browser = await chromium.launch({
  args: [
    "--enable-gpu",
    "--ignore-gpu-blocklist",
    "--disable-frame-rate-limit",
    "--disable-gpu-vsync",
  ],
});
try {
  for (const [name, screen] of Object.entries(SCREENS)) {
    const context = await browser.newContext({
      ...screen,
      baseURL: `http://127.0.0.1:${String(PORT)}`,
      reducedMotion: "reduce",
    });
    const page = await context.newPage();
    await serve(page, { plan });
    await openPlan(page);
    await page.locator("[data-ready=true]").waitFor({ timeout: 60_000 });
    await page.waitForTimeout(1000);
    const result = await page.evaluate(turn, TURN_MS);
    if (name === Object.keys(SCREENS)[0]) {
      console.log(`${String(units)} units, ${result.card}`);
    }
    for (const [quality, times] of Object.entries(result.frames)) {
      console.log(`${name.padEnd(20)} | quality ${quality} | ${summary(times)}`);
    }
    await context.close();
  }
  const context = await browser.newContext({
    ...DOCK_TABLET,
    baseURL: `http://127.0.0.1:${String(PORT)}`,
    reducedMotion: process.env.DOCK_MOTION === "off" ? "reduce" : "no-preference",
  });
  const page = await context.newPage();
  // Slow from the start, like a real tablet: the picture then picks its quality on this speed.
  const cdp = await context.newCDPSession(page);
  await cdp.send("Emulation.setCPUThrottlingRate", { rate: DOCK_CPU_SLOWDOWN });
  await serve(page, { plan });
  await open(page, `/plans/${plan.id}/dock`);
  await page.locator("[data-ready=true]").waitFor({ timeout: 120_000 });
  await page.waitForTimeout(1000);
  const result = await page.evaluate(stepThrough, { duration: TURN_MS * 2, every: DOCK_STEP_MS });
  await context.close();
  const name = `dock, ref. tablet, CPU /${String(DOCK_CPU_SLOWDOWN)}`;
  for (const [quality, times] of Object.entries(result)) {
    console.log(`${name} | quality ${quality} | ${summary(times)}`);
  }
  const fpsOf = (times: readonly number[]) =>
    1000 / (times.reduce((sum, frame) => sum + frame, 0) / times.length);
  // Qualities only go down: the lowest one measured is where the picture settled.
  const settled = Object.keys(result).sort()[0] ?? "?";
  const fps = fpsOf(result[settled] ?? []);
  const overall = fpsOf(Object.values(result).flat());
  const verdict = fps >= DOCK_MIN_FPS ? "met" : "NOT met";
  console.log(
    `NF-03 dock target ${String(DOCK_MIN_FPS)} fps: ${verdict} (${fps.toFixed(0)} fps at quality ` +
      `${settled}, ${overall.toFixed(0)} fps with the first steps)`,
  );
  if (fps < DOCK_MIN_FPS) {
    process.exitCode = 1;
  }
} finally {
  await browser.close();
  await server.close();
}

function summary(times: readonly number[]): string {
  const frames = [...times].sort((a, b) => a - b);
  const at = (share: number) => frames[Math.floor(share * (frames.length - 1))] ?? NaN;
  const mean = frames.reduce((sum, frame) => sum + frame, 0) / frames.length;
  return [
    `${(1000 / mean).toFixed(0).padStart(4)} fps on average`,
    `median ${at(0.5).toFixed(1)} ms`,
    `95 % under ${at(0.95).toFixed(1)} ms`,
    `${String(frames.length)} frames`,
  ].join(" | ");
}

// Runs in the page: drags the picture in circles and notes how long every frame took. Reading one
// pixel back makes the browser wait for the graphics card, so frames cannot pile up unseen.
async function turn(duration: number) {
  const canvas = document.querySelector("canvas");
  const gl = canvas?.getContext("webgl2");
  if (canvas === null || !gl) {
    throw new Error("no 3D picture");
  }
  const { left, top, width, height } = canvas.getBoundingClientRect();
  const send = (type: string, angle: number) => {
    const init: PointerEventInit = {
      bubbles: true,
      pointerId: 1,
      pointerType: "mouse",
      button: type === "pointermove" ? -1 : 0,
      buttons: 1,
      clientX: left + width / 2 + Math.sin(angle) * 220,
      clientY: top + height / 2 + Math.cos(angle) * 40,
    };
    (type === "pointerdown" ? canvas : canvas.ownerDocument).dispatchEvent(
      new PointerEvent(type, init),
    );
  };
  const frames: Record<string, number[]> = {};
  const frame = canvas.closest<HTMLElement>("[data-quality]");
  const pixel = new Uint8Array(4);
  send("pointerdown", 0);
  const start = performance.now();
  let last = start;
  while (last - start < duration) {
    await new Promise(requestAnimationFrame);
    gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, pixel);
    const now = performance.now();
    (frames[frame?.dataset.quality ?? "?"] ??= []).push(now - last);
    last = now;
    send("pointermove", (now - start) / 600);
  }
  send("pointerup", 0);
  const info = gl.getExtension("WEBGL_debug_renderer_info");
  return {
    frames,
    card: String(gl.getParameter(info ? info.UNMASKED_RENDERER_WEBGL : gl.RENDERER)),
  };
}

// Runs in the page: presses Next at a steady pace, as a loader does, and notes how long every
// animation tick took while each unit moves into place and the camera follows it. readPixels waits
// for the graphics card; ticks between two motions, if any, count too.
async function stepThrough({ duration, every }: { duration: number; every: number }) {
  const canvas = document.querySelector("canvas");
  const gl = canvas?.getContext("webgl2");
  const next = [...document.querySelectorAll("button")].find((b) => b.textContent === "Next");
  if (canvas === null || !gl || next === undefined) {
    throw new Error("no dock picture or no Next button");
  }
  const frames: Record<string, number[]> = {};
  const frame = canvas.closest<HTMLElement>("[data-quality]");
  const pixel = new Uint8Array(4);
  const start = performance.now();
  let last = start;
  let pressed = start;
  while (last - start < duration) {
    await new Promise(requestAnimationFrame);
    gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, pixel);
    const now = performance.now();
    (frames[frame?.dataset.quality ?? "?"] ??= []).push(now - last);
    last = now;
    if (now - pressed >= every) {
      pressed = now;
      next.click();
    }
  }
  return frames;
}
