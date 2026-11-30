import { describe, expect, it } from "vitest";

import { PROJECT_NAME, heading } from "./about";

describe("heading", () => {
  it("joins the project name and the trimmed component", () => {
    expect(heading("  planner ")).toBe(`${PROJECT_NAME} · planner`);
  });

  it("rejects a blank component", () => {
    expect(() => heading("   ")).toThrow(RangeError);
  });
});
