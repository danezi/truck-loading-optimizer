import { createHash } from "node:crypto";

import { describe, expect, it } from "vitest";

import { fillIn, shellOf } from "./plugin.ts";

const sha256 = (text: string) => createHash("sha256").update(text).digest("hex");

describe("[NF-04] the files the service worker caches", () => {
  const files = new Map<string, string>([
    ["index.html", "<html>"],
    ["assets/index-abc.js", "code"],
    ["assets/index-abc.js.map", "map"],
    ["sw.js", "worker"],
  ]);

  it("lists the app's files with their digests, without the worker and source maps", () => {
    expect(shellOf(files).files).toEqual({
      "/assets/index-abc.js": sha256("code"),
      "/index.html": sha256("<html>"),
    });
  });

  it("gives the same version for the same files, in any order, and another for any change", () => {
    const { version } = shellOf(files);
    expect(version).toMatch(/^[0-9a-f]{16}$/);
    expect(shellOf(new Map([...files].reverse())).version).toBe(version);
    expect(shellOf(new Map([...files, ["index.html", "<html lang>"]])).version).not.toBe(version);
    // A source map is not cached, so it does not make a new version either.
    expect(shellOf(new Map([...files, ["assets/index-abc.js.map", "other"]])).version).toBe(
      version,
    );
  });

  it("refuses a file under /api, where the worker never answers", () => {
    expect(() => shellOf(new Map([["api/v1/plans", "x"]]))).toThrow(/must not be under \/api/);
    expect(() => shellOf(new Map([["API/x", "x"]]))).toThrow(/must not be under \/api/);
  });

  it("fills in the worker, also with a $ in a file name, and fails without a placeholder", () => {
    const shell = shellOf(new Map([["a$&b.js", "x"]]));
    const code = fillIn("const f = __TLO_FILES__; const v = __TLO_VERSION__;", shell);
    expect(code).toBe(
      `const f = ${JSON.stringify(shell.files)}; const v = ${JSON.stringify(shell.version)};`,
    );
    expect(code).toContain('"/a$&b.js"');
    expect(() => fillIn("const v = __TLO_VERSION__;", shell)).toThrow(/lacks __TLO_FILES__/);
  });
});
