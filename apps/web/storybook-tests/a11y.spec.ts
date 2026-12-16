import { AxeBuilder } from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

import { openStory, STORY_IDS, THEMES } from "./stories.ts";

test("the Storybook build has stories", () => {
  expect(STORY_IDS.length).toBeGreaterThan(30);
  expect(STORY_IDS).toContain("components-layers-and-panels--dialog-open");
  expect(STORY_IDS).toContain("components-layers-and-panels--tooltip-open");
});

for (const theme of THEMES) {
  for (const id of STORY_IDS) {
    test(`[ER-04] ${id} has no accessibility violation (${theme})`, async ({ page }) => {
      await openStory(page, id, theme);
      // Stricter than the acceptance criterion (zero serious): no WCAG 2.2 A/AA violation at
      // all, and no text whose contrast axe could not measure.
      const { violations, incomplete } = await new AxeBuilder({ page })
        .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
        .analyze();
      const problems = [...violations, ...incomplete.filter((r) => r.id === "color-contrast")];
      expect(
        problems.map(
          (r) => `${r.impact ?? "?"} ${r.id}: ${r.nodes.map((n) => n.html).join(" | ")}`,
        ),
      ).toEqual([]);
    });
  }
}
