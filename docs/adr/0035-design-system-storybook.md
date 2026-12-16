---
status: accepted
date: 2026-12-16
---

# 0035 Design system: token-only colours, Radix components and axe on every story

## Context and Problem Statement

Plan step P1.35 builds the base components of the web app, in light and dark, documented in
Storybook. Two acceptance criteria need an automatic check: no hard-coded colour in components,
and zero serious axe issues on every story in both themes (ER-01, ER-04). CLAUDE.md 8c fixes the
stack: Tailwind, shadcn/ui on Radix, Storybook. Open are the enforcement and a few component
choices.

## Decision Drivers

- A rule that is not checked by CI does not hold over 15 more UI steps.
- The app runs on phones and on loading-bay tablets used with gloves.
- Few dependencies, and none that runs code at install time.

## Considered Options

- **Colour rule:** a small ESLint rule of our own; regular expressions in `no-restricted-syntax`;
  stylelint (checks CSS files, not class names in TSX).
- **axe in CI:** Playwright with `@axe-core/playwright` over the static Storybook; the Storybook
  Vitest addon (browser mode).
- **Select:** native `<select>`; Radix Select.

## Decision Outcome

Chosen option: "an own ESLint rule, Playwright with axe over the static Storybook, Radix
components with a native select".

- **Colours.** `tlo/no-raw-colour` (`apps/web/eslint-rules/`) reports hex values, colour
  functions, Tailwind palette classes, literal values of colour properties (also in conditions and
  as three.js numbers) and named colours in shorthands. Tailwind's own colours, radii and shadows
  are also removed from the theme, so `bg-red-500` would have no effect even without the rule. A unit test computes the WCAG contrast of the token pairs from
  `tokens.css`: 4.5:1 for text, 3:1 for control borders and the focus ring, which axe does not
  check.
- **axe.** `pnpm storybook:test` builds Storybook and checks every story of `index.json` in both
  themes. It is stricter than the criterion: any WCAG 2.2 A or AA violation fails, and so does
  text whose contrast axe cannot measure. The same run measures every control: the touch target
  is at least 44 px (ER-01). A story that
  does not render fails too, and a unit test fails when a component has no story.
- **Components** live in `src/components/ui/`, take texts as props (translations stay in the
  pages) and follow the shadcn/ui pattern on the `radix-ui` package. The row of a
  checkbox, radio or switch is its label, so all 44 px react; dock-mode buttons are 56 px.
- **Progress** is for running tasks only. A payload or axle load over 100 % must not look like a
  full bar; those screens get their own gauge with a visible limit.
- **Select** is the native element: phones and tablets open their own large picker.
- **Motion** uses CSS with the duration tokens, which are zero when the device asks for reduced
  motion. Framer Motion is added when a screen needs it.

### Consequences

- Good, because both acceptance criteria are checked on every pull request (`make check-web`).
- Good, because new stories are checked without touching the test.
- Bad, because axe finds only part of all accessibility problems; keyboard and screen-reader
  behaviour still needs tests per screen (P1.37) and manual checks.
- Bad, because the options of a native select can hardly be styled; searchable lists (articles,
  vehicles) need another component later.
- Bad, because Storybook adds development dependencies. Telemetry is off in the scripts and the
  configuration, and the install script
  of esbuild stays blocked (`allowBuilds` in `pnpm-workspace.yaml`).

## More Information

Spec ER-01, ER-04; CLAUDE.md 8c. Related: ADR-0034 (web app foundation), P1.36 (visual
directions, which may change token values but not their names), P1.37 (application shell).
