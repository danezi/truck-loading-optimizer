// Renders the mock-ups to docs/design/*.webp: `pnpm design` in apps/web, or
// `pnpm design drawing-planner` for some of them. Needs Chromium from Playwright.
import { mkdir, writeFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";

import { chromium } from "@playwright/test";
import { createServer } from "vite";

const PORT = 6012;
const SIZES = {
  planner: [1440, 900],
  "planner-dark": [1440, 900],
  step: [1440, 900],
  control: [1440, 900],
  tablet: [1180, 820],
  mobile: [1740, 900],
  mix: [1180, 820],
};
const here = fileURLToPath(new URL(".", import.meta.url));
const out = fileURLToPath(new URL("../../../docs/design/", import.meta.url));
const repository = fileURLToPath(new URL("../../..", import.meta.url));
const wanted = process.argv.slice(2);

const server = await createServer({
  root: here,
  configFile: false,
  logLevel: "error",
  server: { host: "127.0.0.1", port: PORT, strictPort: true, fs: { allow: [repository] } },
});
await server.listen();
const browser = await chromium.launch({ args: ["--enable-gpu", "--ignore-gpu-blocklist"] });
try {
  await mkdir(out, { recursive: true });
  for (const direction of ["drawing", "dock", "studio"]) {
    for (const [name, [width, height]] of Object.entries(SIZES)) {
      const file = `${direction}-${name}`;
      // The recommended mix exists only in the look of Studio.
      if (name === "mix" && direction !== "studio") continue;
      if (wanted.length && !wanted.some((prefix) => file.startsWith(prefix))) continue;
      const page = await browser.newPage({ viewport: { width, height }, deviceScaleFactor: 2 });
      page.on("pageerror", (error) => console.error(`${file}: ${error.stack}`));
      const [screen, theme = "light"] = name.split("-");
      const address = `http://127.0.0.1:${PORT}/?direction=${direction}&screen=${screen}&theme=${theme}`;
      await page.goto(address);
      await page.waitForSelector("html[data-ready]", { timeout: 300_000, state: "attached" });
      const png = await page.screenshot();
      // Chromium encodes the WebP itself, so no image library is needed.
      const webp = await page.evaluate(async (data) => {
        const image = new Image();
        image.src = `data:image/png;base64,${data}`;
        await image.decode();
        const canvas = document.createElement("canvas");
        canvas.width = image.width;
        canvas.height = image.height;
        canvas.getContext("2d").drawImage(image, 0, 0);
        return canvas.toDataURL("image/webp", 0.88).split(",")[1];
      }, png.toString("base64"));
      const bytes = Buffer.from(webp, "base64");
      await writeFile(`${out}${file}.webp`, bytes);
      console.log(`${file}.webp ${Math.round(bytes.length / 1024)} kB`);
      await page.close();
    }
  }
} finally {
  await browser.close();
  await server.close();
}
