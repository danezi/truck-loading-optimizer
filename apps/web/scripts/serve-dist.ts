/**
 * Serves the production build as the production web server must (ER-04, NF-02, ADR-0047).
 *
 * Lighthouse CI measures the app through this server (`lighthouserc.json`): compressed text,
 * long-lived caching of the content-named assets, and the security headers of the threat model
 * (T29, T31) from `web-headers.ts`. A missing file is a 404; only a screen's address gets the
 * page. It is the reference for the deployment step, not the production server itself: it serves
 * GET and HEAD alike and does not weigh `q` values in `Accept-Encoding`.
 *
 * The API is not there: `GET /api/health` answers that the server is up, and any other `/api`
 * path answers 503, so the app shows its signed-out screens without errors in the console.
 *
 * Usage: `node scripts/serve-dist.ts [port]` after `pnpm build` (default port 4174).
 */
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { createServer, type ServerResponse } from "node:http";
import { extname, join, normalize, sep } from "node:path";
import { promisify } from "node:util";
import { brotliCompress, gzip } from "node:zlib";

import { cacheControl, isPagePath, securityHeaders } from "./web-headers.ts";

const DIST = join(import.meta.dirname, "..", "dist");
const PORT = Number(process.argv[2] ?? "4174");

if (!existsSync(join(DIST, "index.html"))) {
  console.error(`No build in ${DIST}: run pnpm build first.`);
  process.exit(1);
}

const TYPES: Record<string, string> = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".json": "application/json",
  ".webmanifest": "application/manifest+json",
  ".png": "image/png",
  ".svg": "image/svg+xml",
  ".woff2": "font/woff2",
};
const TEXT = /^(text\/|application\/(json|manifest\+json)|image\/svg)/;

// Read once: the same Buffer each time, so its compressed forms are kept too. Only files that
// exist are kept, so unknown addresses do not fill the memory.
const files = new Map<string, Buffer>();

function file(path: string): Buffer | null {
  // The URL parser has already resolved "..", "%2e%2e" and backslashes; this guard stops anything
  // that would still leave the build folder.
  const full = normalize(join(DIST, path));
  if (!full.startsWith(DIST + sep)) {
    return null;
  }
  const known = files.get(full);
  if (known !== undefined) {
    return known;
  }
  // Read at once, without checking first: a check and a later read could see different files.
  let body: Buffer;
  try {
    body = readFileSync(full);
  } catch {
    // Not there, or a folder: the caller answers 404 or the page.
    return null;
  }
  files.set(full, body);
  return body;
}

// Compressed once per content and encoding before the first request, as a production server serves
// precompressed files: the measurement is of the app, not of compressing a megabyte on every
// request. The build does not change while the server runs.
const compressed = new Map<Buffer, Record<"br" | "gzip", Buffer>>();
const brotli = promisify(brotliCompress);
const gzipped = promisify(gzip);

function send(
  response: ServerResponse,
  path: string,
  status: number,
  body: Buffer,
  type: string,
  accepts: string,
  headers: Record<string, string> = {},
): void {
  let payload = body;
  const extra: Record<string, string> = { ...headers };
  if (TEXT.test(type)) {
    extra.Vary = "Accept-Encoding";
    const forms = compressed.get(body);
    if (forms !== undefined && accepts.includes("br")) {
      payload = forms.br;
      extra["Content-Encoding"] = "br";
    } else if (forms !== undefined && accepts.includes("gzip")) {
      payload = forms.gzip;
      extra["Content-Encoding"] = "gzip";
    }
  }
  response.writeHead(status, { ...securityHeaders(path), "Content-Type": type, ...extra });
  response.end(payload);
}

/**
 * Compresses every text file of the build before the server says it is ready, so the first
 * request is as fast as the next ones (Lighthouse loads each file once). The files are compressed
 * side by side on Node's worker threads; the small answers made per request (health, 503) are
 * sent as they are.
 */
async function warm(): Promise<void> {
  const work: Promise<void>[] = [];
  for (const entry of readdirSync(DIST, { recursive: true, withFileTypes: true })) {
    const type = TYPES[extname(entry.name)] ?? "";
    if (!entry.isFile() || !TEXT.test(type)) {
      continue;
    }
    const path =
      "/" +
      join(entry.parentPath, entry.name)
        .slice(DIST.length + 1)
        .split(sep)
        .join("/");
    const body = file(path);
    if (body !== null) {
      work.push(
        Promise.all([brotli(body), gzipped(body, { level: 9 })]).then(([br, gz]) => {
          compressed.set(body, { br, gzip: gz });
        }),
      );
    }
  }
  await Promise.all(work);
}

await warm();

createServer((request, response) => {
  const url = new URL(request.url ?? "/", "http://localhost");
  const accepts = request.headers["accept-encoding"] ?? "";
  if (url.pathname === "/api/health") {
    const body = { status: "ok", version: "lighthouse", components: [] };
    const answer = Buffer.from(JSON.stringify(body));
    send(response, url.pathname, 200, answer, TYPES[".json"] ?? "", accepts, {
      "Cache-Control": "no-store",
    });
    return;
  }
  if (url.pathname === "/api" || url.pathname.startsWith("/api/")) {
    send(response, url.pathname, 503, Buffer.from("{}"), TYPES[".json"] ?? "", accepts, {
      "Cache-Control": "no-store",
    });
    return;
  }
  const found = file(url.pathname);
  if (found === null && !isPagePath(url.pathname)) {
    send(response, url.pathname, 404, Buffer.from("Not found"), "text/plain; charset=utf-8", "", {
      "Cache-Control": "no-store",
    });
    return;
  }
  // Any other address is a screen of the app: index.html, as the production server's fallback.
  const path = found === null ? "/index.html" : url.pathname;
  const body = found ?? file("/index.html") ?? Buffer.from("");
  send(response, path, 200, body, TYPES[extname(path)] ?? "application/octet-stream", accepts, {
    "Cache-Control": cacheControl(path),
  });
}).listen(PORT, "127.0.0.1", () => {
  console.log(`Serving ${DIST} on http://127.0.0.1:${String(PORT)}`);
});
