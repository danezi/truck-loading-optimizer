---
status: accepted
date: 2027-01-01
---

# 0081 Placement tolerance for top-over straps: credit a strap set only if it holds the column shifted by plus or minus a rule-set tolerance across, in the engine and in the validator

## Context and Problem Statement

ADR-0080 places a unit that top-over straps must hold in a **strap slot**, centred in y on the
midpoint of an anchor pair and exact to 0.1 cm. The engine (`tlo_engine.strapping._column_straps`)
and the validator (`tlo_validator.strapping.strap_paths`, `block_credit`) then judge the straps
at that exact position. The count margins of both (`ANGLE_MARGIN_DEG`, `_COUNT_MARGIN`, the half
tolerances) are rounding margins only.

A crew does not place a crate to 0.1 cm. It places it to a few centimetres. Placed 5 cm off
centre towards a wall, the legs of the reference crate (80 cm wide, 200 cm high, W 248, floor
anchors at y 0 and 248) differ by about 2 degrees. The uneven-leg push of ADR-0079 rule 5a then
cuts the hold by about 10 %. A strap set credited at the exact slot can therefore fail at a
position the crew really reaches. Today the user guides only tell the crew to place the unit
"exactly where the plan shows it". ADR-0080 (More Information) left this open for plan step
P2.91.

**How do the engine and the validator make sure that a credited strap set still holds the
column when the crew places it a little off the planned position, without relaxing any rule of
ADR-0079 or ADR-0080, and without changing anything when the mode is off?**

This ADR is decided on the owner's standing instruction of 2026-12-29 ("always the best
option"), taking the conservative option at each point. The domain-expert agent proposed the
value and the rule, and its verdict is built in.

## Decision Drivers

- **Safety first (principle 1).** The credit must hold at every position the crew is told it may
  use. No rule of ADR-0079 or ADR-0080 is relaxed.
- **Independent validation (ADR-0004).** The validator applies the tolerance in its own code. It
  never imports the engine and never reads an engine-written value to decide.
- **No silent fallbacks (principle 5).** A missing tolerance is a gap that is named, never read
  as zero.
- **Determinism (principle 3).** Same input, same seed, same bytes. With the mode off, plans are
  byte-identical to before (`mode_off_hashes.json`).
- **Explainability (principle 4).** A refusal caused by the tolerance says so.
- **Performance (OP-01).** A bounded number of extra evaluations per strap.
- **Small PRs (CLAUDE.md section 6.1).** One reviewable PR that meets the acceptance criteria of
  P2.91. UI and PDF texts go to their own step if they are large.

## Considered Options

- **A. Worst case over a rigid shift of plus or minus t across (chosen).** The credited column
  is moved rigidly in y by s in {-t, 0, +t}. Legs, push, bearing and touched units are computed
  at each s. The credit keeps the worst case: the flattest leg, the largest push, the union of
  the touched units. The same is done along x with the swept range. Engine and validator each
  implement it.
- **B. Engine only.** The engine evaluates the worst case; the validator keeps judging the exact
  position.
- **C. A flat derating.** No geometry: the count is multiplied by a factor (for example 1.1) or
  the STF is derated.
- **D. Dense sampling.** As A, but s sampled every 1 cm across [-t, +t].
- **E. Instruction only.** No change to the checks; the step card tells the crew to place the
  unit within a mark.

### Pros and cons of the options

- **A.**
  - Good, because it checks what the crew really does: the geometry at the ends of the range
    it is allowed to use.
  - Good, because it meets the acceptance criterion of P2.91 directly, in both packages.
  - Good, because three evaluations suffice (see "Why the ends suffice" in section 3).
  - Bad, because it needs one more rule-set value with no number in a standard (R1).
  - Bad, because slots need a little more room: a neighbour must stay t away across.
- **B.** Rejected. The validator has the final say. It would credit a plan the engine itself
  considers unsafe at ±t, and the acceptance criterion asks for both packages.
- **C.** Rejected. A factor does not see a leg crossing the 30-degree limit or the push of rule
  5a, which are the actual failure modes. It also has no citable source.
- **D.** Rejected. It costs up to ten times more and finds nothing the ends do not find
  (section 3).
- **E.** Rejected as the only measure, because it cannot be checked. It is kept as guidance on
  top of A (section 6).

## Decision Outcome

Chosen option: "**A, worst case over a rigid shift of plus or minus t across**". B, C, D and E
(as the only measure) are rejected.

### 1. New rule-set value

`lashing.placement_tolerance_cm` in `tlo_domain.rules.LashingFactors`:

- direction **higher is stricter** (`_H`), bounds 0 to 30 cm, `fixed` policy (a client override
  may only raise it);
- in `tlo-defaults.json`:
  - `value: 5.0`;
  - `source: "Project assumption: a crew places a unit within 5 cm of the position the step card
    gives as a measured distance from the wall; no number in EN 12195-1, VDI 2700, the European
    Best Practice Guidelines (2014) or the CTU Code (2014) (ADR-0081, R1); verify"`;
  - `verified: false`.
- The rule set keeps its version (`2026.1`), as when the other lashing values were added
  (ADR-0078, ADR-0079). A plan records the rule set by id and version only, so mode-off plans
  keep their bytes. A stored mode-on plan recomputed with this engine may get other straps;
  the engine version in its provenance tells the two apart (OP-05), and the mode is limited to
  pilot builds and servers (ADR-0079 section 4).

**Missing value.**

- **Engine.** `strap_settings` returns `None` when it is missing, like any other value of the
  mode. `lashing_possible` is then false, and the run uses the rule of the mode off.
- **Validator.** `strap_values` adds `lashing.placement_tolerance_cm` to its named values, so the
  sideways `tipping` error reads "the rule set lacks lashing.placement_tolerance_cm".

### 2. What moves, and what stays fixed

For each listed strap, the **credited column** is the floor stack of its `credited_to` unit:
that unit and every unit resting on it, in each package's own reading of the stack.

- **It shifts rigidly** in y by s in {-t, 0, +t}. Every unit of the column moves by the same s.
- **Fixed:** the anchors, the vehicle, and every other unit, including units of other columns
  the strap crosses.
- **No clipping.** The shifted column is not stopped by walls or neighbours. The check is
  geometric only and may place the shifted column where it would overlap; that is conservative,
  because an overlap can only lift the strap or steepen a leg in the model, never grant a credit
  the real geometry refuses. A shifted column that leaves the anchors across (rule 9, "left
  anchor y < crossed unit y < right anchor y") gets no credit.
- **Along x** the column shifts by ±t too. This is checked through the swept range, not by
  recomputing the path (a shift along x does not change the (y, z) cross-section).
- **Stacked units** move with the column only. A unit placed off centre on the unit under it is
  not modelled (section 7).

### 3. The credit at the worst case

For each strap and each s, each package computes its own path (upper convex hull of the anchors
and the crossed units' top corners, with the column shifted). Then:

| Quantity | Kept value |
|---|---|
| Strap bears on the top unit (both top corners on the hull) | required at **every** s |
| Leg angle alpha | **minimum** over s of the smaller leg |
| Uneven-leg push (rule 5a) | **maximum** over s of `abs(cos a_left - cos a_right)` |
| Touched units (clamp force, rules 13 and 14, `strap_placement` for `nothing_on_top`) | **union** over s |
| Crossed units outside the anchors | no credit if it happens at **any** s |

The tipping lever `w` and the rise `H` of rule 5 do not change under a rigid shift, so the
restoring term `sin(alpha) - push x H / w` uses the kept alpha and push unchanged.

**Along x (rule 4, rule 6).**

- The swept range must lie within every unit of the column with the tolerance added:
  - engine: anchors within `[max low_x + margin + t, min high_x - margin - t]`;
  - validator: `x_low - t >= max low_x` and `x_high + t <= min high_x` (with its own contact
    tolerance, as today).
- Straddling the centre of gravity (long blocks): engine `min(xs) < cx - t` and
  `max(xs) > cx + t`; validator `any(x < cx - t)` and `any(x > cx + t)`, for every mass case.
- The check that every unit of the stack lies under the stack's count of straps (ADR-0079 rule
  6, last point) uses the same x margin.

**Why the ends suffice.** With the column staying strictly within the anchors across (required
above):

- the left leg's angle is the minimum over the outward hull points of
  `atan((h - z_p) / (y_left + s - y_p))`, each term falling with s, so the left leg falls with s
  and the right leg rises with s. The smaller leg is lowest at an end of [-t, +t];
- `cos a_left - cos a_right` rises with s, so its absolute value is largest at an end;
- for a fixed neighbour on the left, the hull height above it is the maximum of chord heights
  that fall or stay constant with s, so the set of s where it is touched is a half-line. The
  union over [-t, +t] is its value at an end. The same holds mirrored on the right;
- "the corner lies on the hull" is, for each chord, a monotone condition in s, so the set of s
  where it holds is an interval: holding at both ends means holding in between.

The vertical-leg special case (an anchor within the contact tolerance below a top corner, 90
degrees) can only occur when a corner reaches an anchor's y, which the "within the anchors"
requirement allows only at the boundary (the engine compares strictly, the validator within its
contact tolerance); there the vertical leg is the steeper one, so the smaller leg still comes
from the other side and the argument holds. Evaluating s = 0 as well costs little and guards
against a flaw in this argument. Tests check it by sampling (Confirmation).

### 4. Engine

`tlo_engine.strapping._column_straps`:

- a candidate pair is usable only if `_usable` and `_legs` pass at every s and the smaller leg
  is at least `min_top_over_angle_deg + ANGLE_MARGIN_DEG` at every s;
- `flattest` is the minimum and `push` the maximum over the candidate pairs **and** over s;
- each `_Path` keeps the union of its touched units over s, so `_clamp_failures` loads every
  unit the strap may touch;
- the x window and the straddle test take t as in section 3;
- `StrapSettings` gains `tolerance_cm`, read by `strap_settings` with the other values.

`tlo_engine.slots` (so that slot candidates do not produce columns `assign_straps` then refuses,
which would cost a lashing round each):

- `_slot` uses the x window with t and the straddle test with t. It requires both runs (slot
  face to anchor across) larger than t, so the unit stays within the anchors when placed t
  towards one. Its leg pre-check takes each leg with the unit t **away** from its anchor (run
  plus t), where that leg is flattest;
- `StrapSlot` gains the tolerance. `StrapSlot.blocks` is true when the box blocks the slot
  shifted by **any** of -t, 0, +t (the existing geometry of ADR-0080 section 4, applied three
  times). A neighbour therefore must stay more than t away across from the slot unit (otherwise
  it is "partly over the slot unit" for one shift) and below the lower envelope of the leg lines
  at the three shifts. This holds in both orders (`Hold.slot_space_taken` when the slot unit is
  placed, `Hold.reason` with the reason `zone` for later candidates), as today;
- `listed_slots` builds slots of stored plans with the tolerance too;
- a unit that would leave its lashing points when placed t towards one gets its own stage, "it
  would stand outside its lashing points";
- the reasons of the stages the tolerance tightens (no pair, too few pairs, no straddle,
  outside the lashing points, legs, space taken) end with "(checked with the unit up to 5 cm
  off its planned position, placement tolerance)", the number from the rule set.

**Refusals after a run.** A column the straps hold at its planned position but not within the
tolerance (the check is run again with t = 0 only when it fails) is refused in `assign_straps`
with "its straps would hold it only if placed exactly; a placement error of up to 5 cm across
or along could make them fail (<the reason with the tolerance>; placement tolerance)". The
lashing rounds apply unchanged: its units are banned and the next round, at worst the mode-off
rule, places them. The reason reaches the unplaced detail through
`strapping.explained`.

**Provenance.** With the mode on (when `lashing_rounds` is written), the plan gets an
informational parameter `lashing_placement_tolerance_cm` with the value used (for example
`"5"`). It is never read on recomputation, and the validator never reads it. With the mode off
it is absent, so the bytes are unchanged. It gives the step card and the PDF a structured value
(section 6).

### 5. Validator

Written independently of the engine (ADR-0004):

- `StrapValues` gains `placement_tolerance_cm`, a required field like the other values (no
  default that could mean 0);
- `strap_paths` computes, for each strap, the hull at s in {-t, 0, +t} with the stack of its
  `credited_to` unit shifted (the validator's own stack reading: every box resting on it,
  directly or through others). A `StrapPath` keeps the three hulls; `touched` is their union
  and `touched_planned` the units touched at the planned position. `clamp_loads_n` and the
  `strap_placement` check for touched `nothing_on_top` units take the union; a unit touched
  only off position is named as such ("strap 1 presses on L1/1, which takes nothing on top or is
  a lying cylinder, when L0/1 stands up to 5 cm off its position (placement tolerance): …").
  `problem` (rules 9 to 12 and 15) is still judged at the planned position: it is about the
  strap as listed;
- a crossed unit outside the anchors at a shift gives the strap a `shift_problem` ("L0/1 would
  stand outside its lashing points if placed 5 cm further left (placement tolerance)"), which
  spoils its credit only;
- `block_credit` judges the planned position fully first (bearing, legs of at least the
  minimum angle, the restoring term of rule 5a), so a strap that fails where the unit stands
  says so without the tolerance; then the shifted positions, bearing first, then the legs,
  then the push. It takes alpha as the minimum and push as the maximum over s (and over the
  held straps, as today), and applies the x margin of section 3. If the block's top unit is
  not in the strap's shifted stack (the two stack readings disagree), the strap gets no credit
  rather than being judged unmoved;
- the refusal texts name the shift, for example "with L0/1 placed 5 cm further right
  (placement tolerance), strap 3 has uneven legs (57 and 73 degrees): it pushes L0/1 over more
  than it holds it". The count refusals (the block's and the stack's, and a unit under too few
  straps) end with "(counted with the units up to 5 cm off their position, placement
  tolerance)", the straddle refusal with ", more than 5 cm from it (placement tolerance)", and
  "no strap … lies within the block along its length" with ", 5 cm inside its ends (placement
  tolerance)";
- the `lashing_required` warning, printed in the PDF, adds a sentence on the tolerance. In P2.91
  it asked to place every unit exactly where shown; since P2.92 it reads "The check allows for
  the floor unit standing up to 5 cm off its position across and along, units above it placed on
  it as shown; place the units as the loading steps say, exactly where they give no tolerance (placement
  tolerance, project assumption, verify)." (section 10).

The engine stays at least as strict as the validator: both use the same t, and the engine keeps
its extra margins (no neighbour on the hull, half tolerances, count margin, clamp pre-check).

### 6. Step card, PDF and user guides

What the crew needs:

- on the step card of the **floor unit** of a strapped column, the distance from the nearer
  wall with "±5 cm", for example "84 cm from the left wall (±5 cm)"; every corner within the
  tolerance of its marked position, which also bounds a small rotation. An upper unit of the
  column is placed flush on the unit below it (section 7);
- in the PDF strap section, one line: "Placement tolerance used in the check: ±5 cm across and
  along. Place the unit within it; outside it the straps may not hold it (project assumption,
  not from EN 12195-1; verify)";
- the rental steps (LO-06) and the user guides (fr, de, en) say the same in everyday words.

This touches three locales, the web step card, the dock card, the rental flow, the PDF texts
(three languages) and the visual regression screenshots, and needs the `ui-designer` review.
It is **split out into plan step P2.92** ("Show the strap placement tolerance on the step card
and in the PDF", depends on P2.91, requirements AR-04, AR-05, AR-07, LO-06). P2.91
only provides the structured value (the provenance parameter of section 4) and the validator
texts. Until P2.92 is done, the existing instruction to place the unit exactly where the plan
shows it stays, which is stricter than the tolerance. P2.92 must be done before the mode leaves
the pilot builds (ADR-0079 section 4).

### 7. Limits, stated openly

- **Neighbours are fixed.** A neighbour placed off its own position is not modelled. Its
  clearance from the slot (more than t across, below the leg lines at every shift) gives some
  margin, but a neighbour moved towards the slot is not the same as the slot moved towards it.
  In particular two strapped columns side by side may each stand t off towards the other, 2t
  in all, while each is checked against the other fixed: their gap can close to contact, so a
  leg of one may rest on the other.
- **Along the length, other straps.** A strapped column moved along x may enter the swept range
  of another column's strap (lift it or take its clamp force). Only the column's own straps
  are checked with the shift along x.
- **Stacked units.** An upper unit placed off centre on the lower one (a relative offset inside
  the column) is not modelled, so the ±t of section 6 is shown for the floor unit only.
  Reducing the tipping lever by t for blocks above the floor unit was considered. It is left out in both packages: such columns rarely form (ADR-0080 section
  8), leaving it out in both keeps the validator no stricter than the engine, and the existing
  overhang and support checks still judge the planned positions. A later step may add it if
  the benchmark shows stacked slot columns.
- **Rotation.** A unit turned a few degrees is not modelled as such; "every corner within ±t"
  (section 6) keeps the shift at each strap within ±t.
- These limits are open risks for the Phase 2 gate. A later step may widen the swept range by t
  for units of other credited columns and require 2t between two slot columns, in both
  packages.
- **The value itself** is a project assumption (R1).

### 8. Stored plans, mode off, determinism, performance

- **Stored plans.** Every listed strap is judged with the tolerance, whether it came from a slot
  or from a P2.87 plan. A recomputation recomputes the straps; a column that no longer holds
  falls back as in section 4, with the reason naming the tolerance. The validator may now report
  a `tipping` error on a stored plan it credited before. This is intended: such a plan is not
  shown as valid. The mode is limited to pilot builds and servers, so no released plan is
  affected.
- **Mode off.** No new code runs: `strap_settings` is only read in the mode, and the provenance
  parameter is only written with it. The rule set's version is unchanged, so `rule_set_version`
  keeps its bytes. `test_mode_off_bytes.py` must pass unchanged.
- **Determinism.** No randomness. The shifts are evaluated in the fixed order -t, 0, +t.
- **Bound (OP-01).** Each candidate pair costs three hulls instead of one in
  `_column_straps` and in `strap_paths`; each slot space check costs three `blocks` calls
  instead of one. The benchmark records the run time of both modes.

### 9. Correction to ADR-0080 section 8 (no behaviour change)

ADR-0080 section 8 says the golden scenario uses an anti-slip mat floor with mu >= 0.6, which
reads as if the friction term of the engine's stack count were then out of the way. It is not.
`tlo_engine.strapping.StrapSettings.mu` takes, on an anti-slip floor, the lowest table value for
the unit's underside over **all** floor classes (0.2 for planed wood, 0.15 for plastic) and only
then the minimum with the mat's 0.6. The engine therefore counts with about 0.2, while the
validator counts with 0.6. That is why the golden `curtainsider-strap-slot` lists 4 straps where
the validator needs 2. The engine is stricter, so this is safe. It limits reach, and a later step
may align the engine's reading on anti-slip floors (it needs the domain expert's review). This
ADR changes nothing about it.

### 10. As implemented in P2.92 (public interface)

The loading instructions of the API (`GET /plans/{id}`, `instructions.steps[]`) gain an optional
field `strap_placement` per step, `null` outside a strapped column:

| Field | Meaning |
|---|---|
| `column_step` | loading step of the column's floor unit (the unit the straps are credited to) |
| `floor` | whether this step is that floor unit; an upper unit is placed on the unit below as shown, measured from it |
| `below_steps` | the steps the unit rests on directly (empty for the floor unit), named on an upper unit's card |
| `wall`, `distance_cm` | the floor unit's nearer side wall and its distance from it (cm) |
| `tolerance_cm` | the tolerance the check allowed for (cm), or `null`: place exactly |
| `exact_reason` | `across`, `along`, `near` or `unknown` when `tolerance_cm` is `null` |

The server (`tlo_api.instructions.strap_placements`) gives the tolerance only where nothing the
check held fixed can come near enough for the column's move to matter. This narrows the limits
of section 7 for the crew; it changes neither package's check, and it does not close the
rotation limit or a crew that misplaces a unit outside every margin. Let
`reach = max(2t, t + 2.5 cm)` (2.5 cm: half a 50 mm strap):

- **across**: a unit of another strapped column, along the length within 2t of this column
  (inclusive, so diagonal neighbours count), stands within 2t beside it (both may be t off
  towards each other);
- **along**: the range of a strap credited to another column, as the validator reads it (its
  anchors' x widened by the strap's edge margin; the anchors stay fixed while the column moves
  t), comes within `reach` of the column's length;
- **near**: a unit of no strapped column comes within `reach` of one of the column's own strap
  ranges along the length, wherever it stands across (a strap runs wall to wall, and a unit under
  a leg that is pushed towards the anchor meets the leg sooner than the column moving away),
  or stands within 2t beside the column;
- **unknown**: the rule set lacks the tolerance or a strap value, or the tolerance is 0; no margin
  is ever given that nobody stated (DM-03).

Every bound includes equality: at exactly the bound the gap could close to contact. A column is
the floor unit and every unit resting on it, directly or through others; a unit resting on two
strapped columns keeps the lower step (both are then exact by `across`). The tolerance is read
from the rule set, as the validator reads it; the provenance parameter stays informational.

What the crew sees, under the position and its measuring note (on the dock above the strap
note, so that it is seen before the unit is set down):

- floor unit with a margin: "Strapped stack: its left side 90 cm from the left wall at its front
  and rear end, within ±5 cm across and along", and on the planner and dock cards "Margin:
  project assumption, not verified". Measuring at both ends keeps every strap section within the
  margin for a slightly turned unit (section 6's "every corner"). The side measured is named,
  since the position line measures from the left wall;
- otherwise "exactly here, …, no margin across or along (<reason>)";
- an upper unit: "place it on step N exactly as shown, measured from that unit, not from the
  walls", N being the steps it rests on directly (the check moved it only with the floor unit);
- the margin is shown rounded down in the shown unit (5 cm is "1.9 in", not "2 in"), and the
  rental steps give the wall distance to a millimetre.

The PDF prints the same in each step and, first in the strap list, the tolerance as a project
assumption, not a value of EN 12195-1, not verified. In the French and German PDFs the
`lashing_required` warning starts with its counts in the document's language, followed by the
validator's English text in full (the other validator warnings stay English, a known limit).

### Consequences

- **Good:**
  - A credited strap set holds at every position within ±t that the crew is told it may use,
    in both packages.
  - The tolerance is explicit, sourced, marked unverified, and may only be raised by a client.
- **Bad:**
  - Slots need more room: neighbours stay more than t away across, and some units near the
    limits lose their slot or their credit.
  - One more unverified value (R1).
  - Stored pilot plans may lose their credit on recomputation and validation.
- **Neutral:**
  - The public plan schema does not change. Mode-on plans get one informational provenance
    parameter. The rule-set schema gains one optional field.

### Confirmation

As implemented (P2.91), every test marked `req("AR-04")` and `req("AR-05")`.

**Engine** (`packages/engine/tests/test_strap_slots.py`, `test_placement_tolerance.py`):

| Case | What it checks |
|---|---|
| Leg boundary with t | The slot unit 84 cm from each anchor gets a slot with legs 0.1 degree above the minimum at a run of 84 + t, none at 0.1 degree below, and none at 0.1 degree above at a run of 84 only (exact position). |
| Neighbour at every shift | `StrapSlot.blocks` refuses a box flush beside the slot unit, a box 3 cm beside it (both allowed without the tolerance), and a box under the leg line at the planned position but above it with the unit t further away; it accepts a box 10 cm beside it under the line. |
| Neighbours in a built plan | Low boxes next to a slot keep more than t clear across; only the crate takes the clamp force. |
| Both orders | With the slot unit placed, a box 3 cm beside it is refused (`zone`) and one 10 cm beside it accepted; with the box placed first, the slot is refused (space taken). |
| Slot reasons | The reasons of the tightened stages end with the tolerance note. |
| Exact position only | A crate 25 cm off the centreline gets 3 straps with t = 0 and none with t = 5, refused with "its straps would hold it only if placed exactly; a placement error of up to 5 cm …". |
| Fragile top off position | A box that takes nothing on top, reached by the strap only with the crate 5 cm off, gets no strap from the engine (with t = 0 it does). |
| Recompute | A recomputed mode-on plan records `lashing_placement_tolerance_cm` "5". |
| Missing value | A rule set without `lashing.placement_tolerance_cm` gives `lashing_possible` false. |
| Provenance | Mode-on plans carry `lashing_placement_tolerance_cm` "5"; mode-off plans do not. |

**Validator** (`packages/validator/tests/test_straps.py`):

- the default value is 5 cm, unverified, and cites this ADR;
- a missing value is named in every sideways `tipping` error;
- the reference crate (200 x 60 x 200 cm, 300 kg) stays credited with 3 straps required at
  t = 0, 5 and 10, and its `lashing_required` warning names the tolerance;
- x margin: on a crate at x 251..451, the strap at x 260 (swept from 255) counts with t = 0
  and not with t = 5; the straddle refusal then names the tolerance;
- union of touched units: a 133 cm box at y 60..70 beside the crate is touched only with the
  crate 5 cm further right, and takes the clamp force of the 3 straps;
- a position credited with t = 0 but refused with t = 5 names the placement tolerance, and 30 cm
  right of centre the refusal names the shifted position ("with L0/1 placed 5 cm further right
  (placement tolerance), strap 3 has uneven legs …");
- a strap whose legs fail where the crate stands (raised anchor, 29 degrees) is refused without
  blaming the tolerance (the planned position is judged first);
- a crate inside the rails where it stands but outside them 5 cm further left gets the "would
  stand outside its lashing points" refusal;
- a box that takes nothing on top, touched only off position, is a `strap_placement` error
  naming the tolerance;
- the value is bounded to 30 cm.

**Property tests.**

- **Acceptance criterion of P2.91** (`test_a_credited_strap_set_holds_the_unit_off_position_by_the_tolerance`):
  120 random crates (width, height, mass, position across and along) on a railed flatbed, most
  with a low neighbour on the left at a gap of 0 to 10 cm (2t) and 20 to 190 cm high. Every
  strap set the engine lists (at least 20 of them) is credited by the validator with t = 5, and
  the same straps still hold the crate moved by -5, -2.5, 0, +2.5 and +5 cm across and along,
  validated at the moved position with t = 0; every unit touched at a moved position across is
  in the t = 5 union of touched units. The interior shifts check the "ends suffice" argument.
  Only the crate's findings are asserted (a tall narrow neighbour may tip on its own).
- Monotone in t (validator): a credit at t in [0.5, 12] implies a credit at every smaller t.
- With the mode on, the 1 000 random instances of `GATE_INSTANCES` have zero validator errors.
- With the mode off, `mode_off_hashes.json` matches unchanged (11 scenarios, 200 instances).

Not done as separate tests: an engine-side monotonicity property, a push-only boundary (the
"exact position only" case fails through the push and the count), and the combined refusal
where the flattest leg and the largest push come from different shifts (it is kept as a guard).

**Benchmark.** Both modes. With the mode off the figures are unchanged. With the mode on, zero
validator errors, and the placed count, credited straps and slot columns are recorded against
the P2.89 baseline; a fall is reported with its cause, never hidden.

**Review.** The domain-expert agent reviews the implementation against this ADR, ADR-0079 and
ADR-0080.

## More Information

- [ADR-0004](0004-independent-validator.md) (independent validator),
  [ADR-0075](0075-en-12195-1-source.md) (sources of unverified values),
  [ADR-0079](0079-top-over-lashing-credit.md) (lashing credit; its rules stay as they are),
  [ADR-0080](0080-centred-strap-slot-placement.md) (strap slots; section 8 corrected here).
- European Best Practice Guidelines on Cargo Securing for Road Transport (2014) and
  IMO/ILO/UNECE CTU Code (2014), Annex 7: on top-over lashing and the effect of the angle; no
  placement tolerance is given there. EN 12195-1:2010 gives none either (R1).
- Specification section 6.2 (AR-04, AR-05, AR-07), LO-06, OP-01.
- Plan step P2.91; follow-up P2.92 (sections 6 and 10).
