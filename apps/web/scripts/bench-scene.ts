/**
 * Speed of the 3D scene with many units (NF-03, plan step P1.39): `pnpm bench:scene [units]`.
 *
 * Opens the production build in Chromium with the computer's own graphics card, turns the view
 * without pause and reports the time between two frames. The frame limit of the screen is off, so
 * the figure shows how much room is left and not just "60". Not part of CI: machines there have no
 * graphics card.
 */
import { chromium } from "@playwright/test";
import { preview } from "vite";

import { openPlan, PLAN, serve } from "../e2e/server.ts";
import type { PlanAnswer } from "../src/features/plan/model.ts";
import { fullTrailer } from "../src/test/full-trailer.ts";

const PORT = 4174;
const TURN_MS = 6000;
const SCREENS = {
  "laptop 1440x900": { viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 },
  "laptop 1440x900, 2x": { viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 },
  "tablet 1180x820, 2x": { viewport: { width: 1180, height: 820 }, deviceScaleFactor: 2 },
};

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
