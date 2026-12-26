import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

type Assertion = [string, { minScore: number; aggregationMethod: string }];

interface Config {
  ci: {
    collect: { url: string[]; numberOfRuns: number; settings: { preset?: string } };
    assert: { assertions: Record<string, Assertion> };
    upload: { target: string };
  };
}

const read = (name: string) =>
  JSON.parse(readFileSync(join(import.meta.dirname, "..", name), "utf-8")) as Config;

// The Lighthouse gate is the evidence for the screen speed of NF-02 (ADR-0047): its thresholds
// may only rise, and its reports never leave the machine.
describe("[NF-02] Lighthouse CI gate", () => {
  const desktop = read("lighthouserc.json").ci;
  const phone = read("lighthouserc.mobile.json").ci;

  it("fails the build below 90 / 95 / 95 on the desktop profile", () => {
    expect(desktop.collect.settings.preset).toBe("desktop");
    expect(desktop.collect.numberOfRuns).toBeGreaterThanOrEqual(5);
    const { assertions } = desktop.assert;
    expect(assertions["categories:performance"]).toEqual([
      "error",
      { minScore: 0.9, aggregationMethod: "median-run" },
    ]);
    expect(assertions["categories:accessibility"]?.[0]).toBe("error");
    expect(assertions["categories:accessibility"]?.[1].minScore).toBeGreaterThanOrEqual(0.95);
    expect(assertions["categories:best-practices"]?.[0]).toBe("error");
    expect(assertions["categories:best-practices"]?.[1].minScore).toBeGreaterThanOrEqual(0.95);
  });

  it("fails the build below 90 / 95 / 95 on the phone profile too (P1.50, ADR-0049)", () => {
    expect(phone.collect.settings.preset).toBeUndefined();
    expect(phone.collect.numberOfRuns).toBeGreaterThanOrEqual(3);
    const { assertions } = phone.assert;
    expect(assertions["categories:performance"]).toEqual([
      "error",
      { minScore: 0.9, aggregationMethod: "median-run" },
    ]);
    expect(assertions["categories:accessibility"]?.[1].minScore).toBeGreaterThanOrEqual(0.95);
    expect(assertions["categories:best-practices"]?.[1].minScore).toBeGreaterThanOrEqual(0.95);
  });

  it("measures the same pages on the local server and uploads nothing", () => {
    expect(phone.collect.url).toEqual(desktop.collect.url);
    for (const url of desktop.collect.url) {
      expect(new URL(url).hostname).toBe("127.0.0.1");
    }
    expect(desktop.upload.target).toBe("filesystem");
    expect(phone.upload.target).toBe("filesystem");
  });
});
