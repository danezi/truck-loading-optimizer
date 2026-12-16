---
status: accepted
date: 2026-12-16
---

# 0037 Application shell: plan workspace, commands and the server's key figures

## Context and Problem Statement

Plan step P1.37 builds the frame of every screen (ER-01, ER-04): top bar with key figures, load list,
view and inspector, command palette, shortcuts, and the states loading, empty, error and offline.
Three questions needed a decision: where the key figures come from, whether the parts of the shell
need new libraries, and how screens look on small devices.

## Decision Drivers

- The app must never show a load figure the validator did not judge (CLAUDE.md 2.1, 2.2).
- Full keyboard operation and 44 px targets, also in the parts a library would bring.
- Few dependencies: the bundle must stay small before the 3D scene arrives.

## Considered Options

- Axle loads computed in the browser, or answered by the API.
- `cmdk` and `react-resizable-panels`, or own components.
- One layout that shrinks, or tabs on narrow screens.

## Decision Outcome

Chosen option: "figures from the API, own components, tabs on narrow screens".

- **Key figures.** The plan answer of the API (`PlanOut`) has a new field `figures`: units loaded
  and listed, mass, payload, share of the cargo space used, and the highest load of every axle
  group, kingpin and coupling with its limit. The axle figures come from
  `tlo_validator.axles.support_loads`, which uses the loads and limits of the overload check itself:
  a figure above its limit always goes with a refused plan (property test). An unknown legal limit
  is `null` and shown as "Limit unknown", never replaced by the manufacturer's. The browser adds up
  masses per stop and nothing else.
- **Units listed** include the pieces of lines that were never planned because data is missing. The
  plan list, the plan screen and the PDF count them the same way, so a gap never looks like a full
  load.
- **What the figures do not say.** They describe the full vehicle, and the top bar says so. Overloads after a stop, and axles
  with too little load, are in the findings, as before.
- **Gauges** go on past the limit mark to 125 %, so an overload never looks like a full bar.
  Percentages of a limit are rounded up: 100.01 % never reads "100 %".
- **Commands.** The shell keeps one list of commands for the palette (Ctrl+K, Cmd+K) and the
  shortcuts; a page adds its own while it is open. Every shortcut needs Ctrl or Cmd, because single
  letters clash with speech input (WCAG 2.1.4).
- **Own components.** The palette is a combobox with a list in a Radix dialog, the panel grip a
  WAI-ARIA window splitter of 44 by 88 px. Both are small and tested. The grip sits over the edge of
  the view; the rest of the edge stays free for turning the 3D scene.
- **Layout.** From 1024 by 560 px, list, view and inspector stand side by side; widths and open
  panels are remembered in the browser. Below that the three parts are tabs, also at 200 % zoom.
- **The view** shows the load to scale from the side and from above until the 3D scene (P1.39)
  takes its place. It stays as the view for devices without 3D graphics.
- **Refused plans.** The message leads to the findings. When a fresh check no longer gives the
  stored status, the answer says so (`outdated`) and the screen asks to compute the plan again: a
  refusal always has a reason.
- **States.** Errors are sorted by what the user can do: sign in, no such plan, no connection, server
  error. Only the last two offer a retry. Plans that were loaded stay on screen only without a
  connection, with a note; after any other error they are taken off, because they may be deleted or
  no longer allowed to be read. The app waits three minutes at most for the check of a large plan.
- **Messages of the check** have a translated title per kind of finding. The precise text of the
  validator stays English and is marked as such (`lang="en"`).
- **Pictures.** Playwright compares pictures of the screens on Linux only, because fonts are drawn
  differently on each system.

### Consequences

- Good, because the top bar, the PDF and the validator agree: they use the same loads, limits and counts.
- Good, because the bundle grows by own code only.
- Bad, because the palette and the grip are ours to maintain.
- Bad, because nobody can sign in yet: the sign-in screen comes with the first forms in P1.38. Until
  then the screens are seen in Storybook ("Screens") and in the tests.
- Bad, because the precise messages of the validator are not translated.

## More Information

Spec ER-01, ER-04, RE-02, CF-06. Related: ADR-0034, ADR-0035, ADR-0036.
