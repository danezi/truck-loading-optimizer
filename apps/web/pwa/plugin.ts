/**
 * Builds the service worker (NF-04, ADR-0046).
 *
 * The worker is a second entry of the build, written as `sw.js` at the root (its scope is the
 * whole app). Once every file is written, the plugin reads them back, and the SHA-256 digest of
 * each, and a version made of them all, replace two placeholders in `sw.js`. Read from the disk,
 * the digests are those of the bytes the web server sends. The same sources give the same
 * `sw.js`, and any change of a file gives a new one, which the browser installs.
 */
import { createHash } from "node:crypto";
import { readdirSync, readFileSync, writeFileSync } from "node:fs";
import { join, relative, resolve, sep } from "node:path";

import type { Plugin } from "vite";

/** Where the worker's source is, relative to the app. */
const SOURCE = "src/pwa/service-worker.ts";
/** Its name in the build: at the root, so that its scope is the whole app. */
export const WORKER_FILE = "sw.js";
/** The plugin's name, for builds that leave it out (Storybook). */
export const WORKER_PLUGIN = "tlo-service-worker";

const PLACEHOLDERS = ["__TLO_FILES__", "__TLO_VERSION__"] as const;

function filesIn(dir: string): string[] {
  return readdirSync(dir, { recursive: true, withFileTypes: true })
    .filter((entry) => entry.isFile())
    .map((entry) => relative(dir, join(entry.parentPath, entry.name)).split(sep).join("/"));
}

const sha256 = (content: string | Uint8Array) => createHash("sha256").update(content).digest("hex");

/**
 * The app's files to cache, with their digests, and the version they make together.
 *
 * @param files - Path in the build (without a leading slash) and content of every file.
 * @returns Paths with a leading slash, sorted, each with its SHA-256 (hex); and a 16-digit hex
 *   version that changes with any path or content.
 * @throws {Error} If a file would sit under `/api`, where the service worker never answers.
 */
export function shellOf(files: ReadonlyMap<string, string | Uint8Array>): {
  files: Record<string, string>;
  version: string;
} {
  const paths = [...files.keys()]
    // Source maps only help a developer: never cached.
    .filter((path) => path !== WORKER_FILE && !path.endsWith(".map"))
    .sort();
  const shell: Record<string, string> = {};
  for (const path of paths) {
    if (path === "api" || path.toLowerCase().startsWith("api/")) {
      throw new Error(`${path}: the app's files must not be under /api`);
    }
    shell[`/${path}`] = sha256(files.get(path) ?? "");
  }
  return { files: shell, version: sha256(JSON.stringify(shell)).slice(0, 16) };
}

/**
 * Put the file list and the version into the worker's code.
 *
 * @param code - The bundled worker with its placeholders.
 * @param shell - What {@link shellOf} returns.
 * @returns The worker's code.
 * @throws {Error} If a placeholder is missing (a change of the worker broke the build).
 */
export function fillIn(code: string, shell: ReturnType<typeof shellOf>): string {
  for (const placeholder of PLACEHOLDERS) {
    if (!code.includes(placeholder)) {
      throw new Error(`${WORKER_FILE} lacks ${placeholder}`);
    }
  }
  // Functions, not strings: a "$" in a file name must not be read as a replacement pattern.
  return code
    .replaceAll("__TLO_FILES__", () => JSON.stringify(shell.files))
    .replaceAll("__TLO_VERSION__", () => JSON.stringify(shell.version));
}

/**
 * The Vite plugin: only in a production build; development runs without a service worker.
 *
 * @param root - The app's folder (where `public/` and `src/` are).
 * @returns The plugin.
 */
export function serviceWorker(root: string): Plugin {
  return {
    name: WORKER_PLUGIN,
    apply: "build",
    buildStart() {
      this.emitFile({ type: "chunk", id: join(root, SOURCE), fileName: WORKER_FILE });
    },
    generateBundle(_options, bundle) {
      const worker = bundle[WORKER_FILE];
      if (worker?.type !== "chunk") {
        this.error(`${WORKER_FILE} is missing from the build`);
      }
      // The worker is registered as a classic script: it must not import anything.
      const imported = [...worker.imports, ...worker.dynamicImports];
      if (imported.length > 0) {
        this.error(`${WORKER_FILE} imports ${imported.join(", ")}: it must stand alone`);
      }
    },
    // After every file is on the disk, public/ included: the digests are of what is served.
    writeBundle(options) {
      const outDir = resolve(root, options.dir ?? "dist");
      const files = new Map<string, Uint8Array>();
      for (const path of filesIn(outDir)) {
        files.set(path, readFileSync(join(outDir, path)));
      }
      const workerPath = join(outDir, WORKER_FILE);
      try {
        const code = fillIn(readFileSync(workerPath, "utf8"), shellOf(files));
        writeFileSync(workerPath, code, "utf8");
      } catch (error) {
        this.error(error instanceof Error ? error.message : String(error));
      }
    },
  };
}
