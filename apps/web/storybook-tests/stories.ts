import { readFileSync } from "node:fs";

import { expect, type Page } from "@playwright/test";

interface StoryIndex {
  entries: Record<string, { id: string; type: "story" | "docs" }>;
}

/** Both themes of the design system. */
export const THEMES = ["light", "dark"] as const;

// The story list of the build: a new story is checked without touching the tests.
const index = JSON.parse(
  readFileSync(new URL("../storybook-static/index.json", import.meta.url), "utf-8"),
) as StoryIndex;

/** Ids of all stories of the Storybook build. */
export const STORY_IDS = Object.values(index.entries)
  .filter((entry) => entry.type === "story")
  .map((entry) => entry.id);

// Stories whose subject is drawn outside the story root: without this, a dialog that no longer
// opens would pass with its trigger alone.
const SUBJECT: Record<string, string> = {
  "components-layers-and-panels--dialog-open": "[role=dialog]",
  "components-layers-and-panels--popover-open": "[role=dialog] [role=checkbox]",
  "components-layers-and-panels--tooltip-open": "[role=tooltip]",
  "components-workspace--command-palette-open": "[role=listbox]",
  // Whole screens: wait for the state itself, not for the frame around it.
  "screens--plan": "[data-ready=true]",
  "screens--plan-drawing": "figure svg",
  "screens--plan-refused": "[role=alert]",
  "screens--plan-incomplete": "figure svg",
  "screens--plan-empty": "main h2",
  "screens--plan-not-found": "main [role=alert]",
  "screens--plan-offline": "main [role=alert]",
  "screens--plans": "main li",
  "screens--plans-empty": "main h2",
  "screens--sign-in": "main form",
  "screens--session-ended": "main form",
  "screens--fleet": "main li",
  "screens--fleet-empty": "main h2",
  "screens--catalogue": "main details[open] table",
  "screens--vehicle-from-catalogue": "main form",
  "screens--vehicle": "main form",
  "screens--vehicle-read-only": "main form",
  "screens--articles": "main li",
  "screens--articles-empty": "main h2",
  "screens--article": "main form",
  "screens--article-with-errors": "main [aria-invalid=true]",
  "screens--lists": "main li",
  "screens--lists-empty": "main h2",
  "screens--list-empty": "main h2",
  "screens--list-with-stops": "main ol",
  "screens--list-findings": "[aria-labelledby=findings-title]",
  "screens--list-line-open": "[role=dialog] form",
  "screens--list-items-open": "[role=dialog] li",
  "screens--list-import-open": "[role=dialog] input[type=file]",
};

/** Open one story and wait until it is rendered in the theme. */
export async function openStory(page: Page, id: string, theme: "light" | "dark"): Promise<void> {
  // a11y.manual stops the accessibility addon from running axe at the same time as the test.
  const globals = `theme:${theme};a11y.manual:!true`;
  await page.goto(`/iframe.html?id=${id}&viewMode=story&globals=${globals}`);
  await expect(page.locator("body.sb-show-main")).toBeAttached();
  // Machines without a graphics card take their time for the 3D picture.
  await expect(page.locator(SUBJECT[id] ?? "#storybook-root > *").first()).toBeAttached({
    timeout: 60_000,
  });
  const html = page.locator("html");
  await (theme === "dark"
    ? expect(html).toHaveClass(/dark/)
    : expect(html).not.toHaveClass(/dark/));
}
