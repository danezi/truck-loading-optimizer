import { describe, expect, it } from "vitest";

import {
  cacheControl,
  isPagePath,
  PAGE_POLICY,
  securityHeaders,
  WORKER_POLICY,
} from "./web-headers.ts";

// The production headers' reference (T29, T31, ADR-0047): a weaker policy fails here, not only
// in a later audit.
describe("[SE-01] headers of the web server", () => {
  const directives = Object.fromEntries(
    PAGE_POLICY.split("; ").map((part) => {
      const [name = "", ...values] = part.split(" ");
      return [name, values];
    }),
  );

  it("allows the app's own origin only, no inline script, no eval", () => {
    expect(PAGE_POLICY).not.toMatch(/unsafe-inline|unsafe-eval|\*/);
    expect(directives["default-src"]).toEqual(["'self'"]);
    expect(directives["script-src"]).toEqual(["'self'"]);
    expect(directives["style-src"]).toEqual(["'self'"]);
    expect(directives["connect-src"]).toEqual(["'self'"]);
    expect(directives["worker-src"]).toEqual(["'self'"]);
    expect(directives["manifest-src"]).toEqual(["'self'"]);
    expect(directives["object-src"]).toEqual(["'none'"]);
    expect(directives["base-uri"]).toEqual(["'none'"]);
    expect(directives["frame-ancestors"]).toEqual(["'none'"]);
  });

  it("sends the worker its own policy and every answer the same protective headers", () => {
    expect(securityHeaders("/sw.js")["Content-Security-Policy"]).toBe(WORKER_POLICY);
    expect(securityHeaders("/index.html")["Content-Security-Policy"]).toBe(PAGE_POLICY);
    for (const path of ["/", "/sw.js", "/assets/index-x.js"]) {
      expect(securityHeaders(path)).toMatchObject({
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "Cross-Origin-Opener-Policy": "same-origin",
      });
    }
  });

  it("caches only the content-named files, so a new version reaches the device at once", () => {
    expect(cacheControl("/assets/index-BT9H2tje.js")).toBe("public, max-age=31536000, immutable");
    expect(cacheControl("/index.html")).toBe("no-cache");
    expect(cacheControl("/sw.js")).toBe("no-cache");
    expect(cacheControl("/manifest.webmanifest")).toBe("no-cache");
  });

  it("answers the page only for screens, never for a missing file", () => {
    expect(isPagePath("/")).toBe(true);
    expect(isPagePath("/plans/42/dock")).toBe(true);
    expect(isPagePath("/assets/FleetPage-old.js")).toBe(false);
    expect(isPagePath("/assets/fonts")).toBe(false);
    expect(isPagePath("/sw2.js")).toBe(false);
    expect(isPagePath("/favicon.ico")).toBe(false);
    expect(isPagePath("/api/v1/plans")).toBe(false);
  });
});
