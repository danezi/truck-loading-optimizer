---
status: accepted
date: 2026-12-18
---

# 0043 Free spaces, gaps to secure and one more item in the plan screen

## Context and Problem Statement

Plan step P1.43 shows what is still free in a finished load and how to use it:

- the free spaces as translucent volumes with their dimensions and the load they can take (CF-04);
- the spaces ranked by size and by reach from the doors (CF-05);
- one more item at a ranked place, without moving what is loaded (RP-01), for pieces left out of
  the plan or one more of an article on board (RP-02);
- the gaps that compromise stability, with the securing material proposed for them (RP-04).

The engine already finds the spaces (ADR-0022) and the places for one more item (ADR-0023), and
the API already offers the suggestion and add routes (ADR-0030). The validator names the voids
above the allowed gap with a measure (AR-03), and the steps carry them (ADR-0040). Two questions
remain. How do the spaces reach the screen? What does the screen show of a figure the
validator does not re-derive, the admissible load of a space?

## Decision Drivers

- Nothing the user reads is the browser's own physics (ADR-0037); a figure that reads like a
  promise is confirmed by the independent validator (ADR-0004, ADR-0042).
- The plan read must stay as cheap as it is: it already checks the plan in full.
- Adding an item must never change a stored plan or move a loaded unit (RP-01).
- Colour never carries meaning alone, and the picture is described for screen readers.

## Considered Options

1. A route `GET /plans/{id}/free-spaces` asked for when the free-space view opens, confirmed by
   `check_free_spaces`, with the admissible loads as the optimizer's estimate.
2. The spaces in every plan read (`PlanOut`), with their loads.
3. The validator derives the admissible loads too, and only confirmed loads are shown.

## Decision Outcome

Chosen option: "1. A route asked for when the view opens", because the plan read stays as it is
and every space is still confirmed by the validator. Option 3 would add a second load-path and
axle search to the validator for a figure that decides nothing: the item a user adds is checked
in full anyway. It stays possible later.

- **Free spaces.** `GET /v1/plans/{id}/free-spaces` (read right, worker pool like a plan read)
  checks the plan again, runs the free-space analysis with the admissible loads, and answers
  only when `check_free_spaces` confirms the report: at most 30 usable spaces, ranked by
  reach (passes from an opening) and then by volume, with their box, floor, supported share,
  admissible load and load area. A refused or changed plan, or a report the validator does not
  confirm, answers 409; the second is logged as an error.
- **Admissible load.** Shown as "up to X kg, estimate" (rounded down, also in pounds), "nothing
  may go here" for 0, and "load unknown" without axle data. The load holds on the space's load
  area only: on top of stacks of several heights that is one top face, so when the area is
  smaller than the floor of the space the text names it ("up to X kg on an area of L × W") and
  the picture draws it inside the space. The estimate assumes an item resting on the whole
  area. Spaces that may take a load are listed first; the others are listed apart as "volume
  only". The panel says that every item added is checked against all rules of the plan and
  that its load securing must still be checked by a trained person. By default the picture
  shows the best-ranked space that may take a load.
- **Gaps (RP-04).** The panel lists the validator's void hints of every step: the step and unit,
  the size of the void, what bounds it and the measure (dunnage bag or wedges, bracing, locking
  bar, timber beam, chocks, direct lashing). Without a rule set that gives the allowed gap, it
  says that voids were not checked and never "no gap".
- **One more item.** The user picks one more piece of a line on board (a new line of quantity 1,
  under a new id) or a unit the plan left out. The server's suggestions are checked with the
  item by the validator before they are offered (ADR-0030); the chosen place glows as a ghost.
  "Load it here" asks `POST /plans/{id}/items`, which computes the place again and checks
  that the item sits where it was suggested and that nothing else moved; if not, it answers 409
  and stores nothing. It then validates the result and stores it as a new plan. The screen moves
  to the new plan, says that it is new and links back to the unchanged one; a plan the validator
  refuses with the item is not opened, the panel says so. Only planners and administrators see this part. A new article that is not in the plan is
  added through the load list (recompute, CA-07).
- **Picture.** Free spaces glow in their own colour (`--scene-space`), a place in the accent
  colour; each carries a label (its size, or "Place n" and the item). While a place is
  previewed it is the only glow. The description of the picture says which space or place
  glows. Maximal spaces overlap, so one space is shown at a time.

### Consequences

- Good, because every space on screen is confirmed by the validator, and every added item ends
  in a plan the validator checked.
- Good, because the stored plan never changes: adding an item makes a new plan.
- Bad, because the admissible loads are the optimizer's figures only. They are labelled as an
  estimate and never decide anything; they assume an item resting on the whole load area. An
  open point for the Phase 1 gate.
- Neutral: the drawing shown without WebGL does not draw the spaces; the list gives them.

### Confirmation

- `services/api/tests/test_control.py`: the answered spaces are the report's usable spaces in
  rank order; none for a refused plan or an unconfirmed report.
- `services/api/tests/test_plans.py`: the route answers ranked spaces to readers and hides the
  plan from other tenants; a refused plan answers 409; an added item moves no loaded unit, and
  an engine whose result moves a unit or misplaces the item gets 409 with nothing stored.
- `services/api/tests/test_figures.py`: the web fixture of the fill flow is what the engine and
  validator answer, valid, with every earlier placement unchanged.
- `apps/web/src/features/plan/fill.test.tsx` and `e2e/fill.spec.ts`: spaces, gaps, places,
  load areas, preview, the new plan and a refused result, end to end.

## More Information

- Specification §3.8 and §3.9 (CF-04, CF-05, RP-01, RP-02, RP-04), AR-03.
- ADR-0022 free-space analysis, ADR-0023 fill suggestions, ADR-0030 plan API, ADR-0042 control
  view.
