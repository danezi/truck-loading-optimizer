/** The accessibility audit of the end-to-end tests (ER-04, CLAUDE.md §8c, ADR-0047). */
import AxeBuilder from "@axe-core/playwright";
import { expect, type Page } from "@playwright/test";

/** The rules checked: WCAG 2.0, 2.1 and 2.2 at levels A and AA, contrast included. */
export const WCAG_TAGS = ["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"];

/**
 * Audit the page as it is now and fail on any serious or critical finding.
 *
 * Minor and moderate findings are not failures; the acceptance criterion of P1.47 is "zero
 * serious issues". The message lists each rule with the elements it found.
 *
 * @param page - The page in the state to audit.
 * @param where - What is on screen, named in the failure message.
 */
export async function expectNoSeriousIssues(page: Page, where = "page"): Promise<void> {
  const result = await new AxeBuilder({ page }).withTags(WCAG_TAGS).analyze();
  const serious = result.violations.filter((v) => ["serious", "critical"].includes(v.impact ?? ""));
  expect(
    serious.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`),
    `serious accessibility issues on ${where}`,
  ).toEqual([]);
}
