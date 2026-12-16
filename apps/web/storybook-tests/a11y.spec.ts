import { AxeBuilder } from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

import { openStory, STORY_IDS, THEMES } from "./stories.ts";

test("the Storybook build has stories", () => {
  expect(STORY_IDS.length).toBeGreaterThan(30);
  expect(STORY_IDS).toContain("components-layers-and-panels--dialog-open");
  expect(STORY_IDS).toContain("components-layers-and-panels--tooltip-open");
});

// Contrast axe cannot measure but tokens.test.ts computes: text on the gradient, and the stop
// numbers in the drawings.
function computedElsewhere(node: { html: string; any: { data?: unknown }[] }): boolean {
  if (node.html.startsWith("<text")) {
    return true;
  }
  const data = node.any[0]?.data;
  return (
    typeof data === "object" &&
    data !== null &&
    "messageKey" in data &&
    data.messageKey === "bgGradient"
  );
}

for (const theme of THEMES) {
  for (const id of STORY_IDS) {
    test(`[ER-04] ${id} has no accessibility violation (${theme})`, async ({ page }) => {
      await openStory(page, id, theme);
      // Stricter than the acceptance criterion (zero serious): no WCAG 2.2 A/AA violation at
      // all, and no text whose contrast axe could not measure.
      const { violations, incomplete } = await new AxeBuilder({ page })
        .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
        .analyze();
      const unmeasured = incomplete
        .filter((rule) => rule.id === "color-contrast")
        .map((rule) => ({ ...rule, nodes: rule.nodes.filter((node) => !computedElsewhere(node)) }))
        .filter((rule) => rule.nodes.length > 0);
      const problems = [...violations, ...unmeasured];
      expect(
        problems.map(
          (r) => `${r.impact ?? "?"} ${r.id}: ${r.nodes.map((n) => n.html).join(" | ")}`,
        ),
      ).toEqual([]);
    });
  }
}
