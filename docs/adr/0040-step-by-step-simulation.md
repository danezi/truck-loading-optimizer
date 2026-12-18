---
status: accepted
date: 2026-12-18
---

# 0040 Step-by-step simulation with instructions from the server

## Context and Problem Statement

Plan step P1.40 turns the 3D picture (ADR-0039) into a loading guide. The user plays, pauses and
steps through the loading order (SI-02). Each unit moves in through the doors, and a ghost shows
where the next one goes. Each step says where the unit goes, how it is turned, what it rests on and
how it is secured (SI-03).

Position and orientation are in the plan. "Rests on" and "how it is secured" are judgements, and the
PDF document (ADR-0032) already makes them. The question is where the screen gets them.

## Decision Drivers

- The web app never judges safety itself (CLAUDE.md 2.2). There must not be a third copy of the
  support rule that can drift from the PDF.
- A refused or outdated plan is never a loading instruction (AR-07).
- If a check could not run, the screen must not say "nothing found" (DM-03).
- Space and the arrow keys must work without stealing keys from fields and controls (WCAG 2.1.4).

## Considered Options

- Work out support and securing in the web app from placements and findings.
- Send the finished sentences from the server.
- Send structured steps from the server, and let the web app only translate them.

## Decision Outcome

Chosen option: "structured steps from the server".

### Plan answer

- `GET /v1/plans/{id}` and the compute answer carry `instructions`.
- It is `null` for a refused plan, including an outdated one, the same rule that blocks the PDF.
- Otherwise it holds:
  - one `StepOut` per placed unit, in loading order;
  - `voids_checked`;
  - `max_gap_cm` from the rule set.
- A step gives:
  - `on_floor`, and `support`: the ranks of the units below it. `tlo_api.instructions.support_ranks`
    is the PDF's own rule, which the PDF now imports.
  - `estimated`: from the articles' own data sources and the plan's flags
    (`estimated_units`, shared with the PDF), so it does not depend on the engine reporting it.
  - `hints`: the validator's securing hints (AR-03, RP-04).
  - `later_hints`.
  - `findings`: indices into `validation`.
- A void between two units exists only once both are loaded. Its hint is therefore placed on the
  later of the two steps, seen from that unit. The earlier step points to it.
- A void finding that a hint already states is not listed again (the PDF's `hint_key`).
- Findings that name no unit are shown with every step, e.g. "tipping cannot be checked".

### Instruction card

`StepCard` translates the data. It never says "secured" or "safe".

- When a step has neither hints nor findings, it says "No void larger than *max gap* was found next
  to this unit in the completed load. This does not mean the unit is secured." It says this only if
  the void check ran.
- It always states:
  - that lashing straps are not computed yet (AR-05, EN 12195-1);
  - that warnings refer to the completed load;
  - the full AR-07 notice, including "not a certification".
- The step's unit is outlined in ink (`--scene-focus`), apart from every stop colour. The
  outline and the ghost of the next unit appear once the unit has landed.
- If a motion is cut short (paused and resumed, reduced motion turned on), the unit is put exactly
  in its place.
- It shows the article's handling flags: this side up, nothing on top, fragility (unknown is said),
  and the UN number.
- On a wide screen the card stands in the inspector. If the inspector is closed, it lies over the
  picture. On a narrow screen it stands below the controls.

### Playback

- `playback.ts` is a pure reducer, shared by the buttons, the keys, the timeline and the command
  palette. Stepping by hand pauses. Playing from the end starts again. The last step stays on
  screen.
- The playback state lives in the plan page, so that the 3D view and the inspector show the same
  step.
- Space toggles play and pause, and the arrow keys step. Both work anywhere on the page, except:
  - in fields and dialogs;
  - with a modifier key;
  - Space on buttons and links;
  - the arrow keys on sliders, lists, menus and tabs.

### Motion

- `arrivalShift` moves the unit from 80 cm behind the doors, 8 cm above its place. It then lowers it
  and ends exactly at the plan's position (tested).
- The screen says once that the movement is an illustration, not a handling or forklift path.
- With reduced motion, units appear in place and the camera jumps.

### Camera

- **Cinematic** (default): frames each step's part of the cargo space from the overview direction.
- **Expert**: the camera stays where the user puts it. Turning the picture by hand switches to
  expert.

### Consequences

- Good: the PDF and the screen say the same about support and voids. The web app holds no safety
  rule.
- Good: a missing check, a refused plan or an estimate is said, not hidden.
- Bad: the plan answer grows by about 200 bytes per unit. This is acceptable next to the plan
  itself.
- Bad: the steps are shown only in the 3D view. The drawing (no WebGL) shows the whole load, and the
  PDF remains the step list there.
