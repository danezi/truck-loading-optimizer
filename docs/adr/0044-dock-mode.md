---
status: accepted
date: 2026-12-18
---

# 0044 Dock mode for the loading bay tablet

## Context and Problem Statement

Plan step P1.44 brings the loading steps to the loading bay. A loader holds a tablet at arm's
length or fixes it next to the doors, often wearing gloves, in sunlight or in a dark dock
(ER-01). They need one step at a time: where the unit goes, how it is turned, what it rests on
and how its voids are secured (SI-03), with the picture showing the place (SI-02). The 3D view
must stay smooth with 500 units on a standard tablet: at least 30 frames per second (NF-03).

The workspace of the plan screen (ADR-0036) has panels, a toolbar and many small controls. That
is right at a desk, and wrong at the dock.

## Decision Drivers

- Targets of at least 56 px for gloves (CLAUDE.md 8c), contrast WCAG 2.2 AA in both themes, text
  readable at arm's length.
- The same step texts as the workspace: one source, no second wording of a safety statement.
- The decision-support notice stays on screen (AR-07).
- 30 frames per second on a tablet. No real tablet is in the CI; the measure must be repeatable
  on a developer's computer.

## Considered Options

1. A screen of its own, `/plans/{id}/dock`, with the step card in a large size, the picture and
   two large buttons; nothing else.
2. A "dock" layout switch inside the workspace that hides panels and enlarges controls.
3. A separate app for the dock.

## Decision Outcome

Chosen option: "1. A screen of its own", because it can be simple without making the workspace
more complex, and a supervisor can open it on the tablet from a link.

- **Screen.** Header with "Leave" (56 px) and the plan's name and status; the step card in its
  `dock` size (30 px name, 24 px position, 18 px text, never the muted colour); the 3D picture,
  following the step's unit and outlining it and what it rests on; "Previous" and "Next" of 64 px
  across the full width; "Item n of N"; the notice. Landscape puts the card beside the picture,
  portrait above it. The dock starts at the first step, steps by hand only (no autoplay; the
  arrow keys work, Space does nothing), and ends with "All N items are loaded" and the reminder
  that a trained person checks the securing. A refused plan has no steps and says so. Without
  3D graphics the drawing shows the units on board. The screen asks the browser to keep the
  display awake (Screen Wake Lock); where that is not possible nothing else changes.
- **Entry.** A "Dock mode" button next to the plan's status, and a command in the palette.
- **Reference tablet profile (benchmark).** 1180 × 820 CSS pixels at double density with touch,
  the processor slowed down four times from the start (Chrome DevTools throttling), the
  computer's own graphics, motion on, one step every 700 ms with the plan of 500 units. The
  picture picks its quality on the first steps, as on a real tablet; at the quality it settles on
  it must reach 30 frames per second on average. `pnpm bench:scene` measures it and fails below.
  It is not run in CI: CI machines have no graphics card.
- **Scene changes found by the profile.** A step used to mount the goods meshes again (new
  buffers) and to dispose of outline and ghost materials; the compiled shaders went with them and
  were compiled again on the next frame (about 30 s of 36 s in a profile of eight steps). Now the
  meshes hold every unit of the plan and draw the first ones on board (`InstancedMesh.count`), the
  outline materials outlive their boxes, and the outline of the step's unit is hidden during the
  motion instead of unmounted. The scene's automatic quality was measured only while the view was
  turned; it is now also measured while a unit moves into place, since the dock never turns the
  view.

### Consequences

- Good, because the loader sees one large instruction and two large buttons, with the same
  texts as at the desk.
- Good, because stepping is cheaper everywhere, the workspace included.
- Bad, because the reference profile is an emulation. A measurement on a real loading-bay tablet
  is still open for the Phase 1 gate.
- Bad, because on a slow tablet the picture drops ambient occlusion after the first step, as it
  does on a slow laptop when turned. Since quality is now measured while a unit moves into
  place, the workspace's playback on a slow machine may drop it too.
- Bad, because each new step still has one long frame (about 73 ms on the reference profile),
  when the camera starts to move and the shadow is drawn again.
- Neutral: the dock has no colour modes, sections or free spaces; the workspace keeps them.

### Confirmation

- `apps/web/src/features/plan/dock.test.tsx`: the first step, large type without muted text,
  64 px buttons, stepping by button and key, the end and its way back, the step in the address,
  a refused plan, the entry and the wake lock.
- `apps/web/e2e/dock.spec.ts`: on the tablet viewport with touch, in light and dark: every
  control at least 56 px, no serious axe finding (WCAG 2.2 A and AA, contrast included), taps
  and keys step; the end of the load passes the audit too.
- `apps/web/e2e/visual.spec.ts`: dock in landscape and portrait, light and dark.
- `scene.test.tsx`: a step changes the number of units drawn, not the meshes or materials, and the
  bounds cover the units a step does not show yet.
- `pnpm bench:scene`: [3D scene benchmark](../reports/3d-scene-benchmark.md).

## More Information

- Specification ER-01, NF-03, SI-02, SI-03; CLAUDE.md 8c (tablet dock mode).
- ADR-0036 workspace, ADR-0039 3D scene, ADR-0040 loading steps.
