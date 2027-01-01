---
status: accepted
date: 2027-01-01
---

# 0080 Placement for top-over straps: a centred strap slot as a fallback candidate in the lashing mode; row blocks rejected

## Context and Problem Statement

ADR-0079 lets top-over straps hold a column against sideways tipping when the lashing mode is
on. P2.87 implemented the engine side: the hold lets a sideways-only column of strappable units
stand anywhere (`Hold._candidate_column`, `_board_column`, `strap_credit`). Once a run is built,
`tlo_engine.strapping.assign_straps` looks for straps, and a column that no strap set holds is
banned in the next round.

The engine still chooses positions by the extreme points, which are corners against the walls
and against other units. In practice:

- **A column at a wall has uneven legs.** The leg on the wall side drops almost vertically and
  the other leg is flat. The push of rule 5a (`T x |cos(alpha_left) - cos(alpha_right)|`) then
  uses up the restoring moment. Both the engine and the validator (`tlo_validator.strapping`,
  `block_credit`) refuse the credit.
- **Neighbours of the same height flatten the legs.** The strap path runs over the neighbour,
  so the column's top edge is no longer a vertex of the hull (the strap is lifted), or its leg
  is below 30 degrees.
- **The clamp force is large.** It is `2 x max(strap_pretension_max_n, STF)`, about 1 020 kg per
  strap. It exceeds the declared load-on-top capacity of many units (rule 14).
- **The result.** The 1 000-unit benchmark places 272 units with the mode on and 272 with it
  off. The credit almost never applies, and the rounds fall back to the rule of the mode off.

**Where should the engine place a unit so that top-over straps can actually hold it, without
relaxing any rule of ADR-0079, and without changing anything when the mode is off?**

This ADR was accepted on the owner's standing instruction of 2026-12-29 ("always the best
option"), taking the conservative option at each point. It can be reversed. The domain-expert
agent reviewed the options, and its verdict is built in.

## Decision Drivers

- **Safety first (principle 1).** No rule of ADR-0079 is relaxed: rules 1, 4, 5a, 8, 9, 13, 14
  and 15, and `nothing_on_top`. The validator keeps the final say (ADR-0004).
- **Blocking before lashing.** Form-fit securing (blocking against walls and units) comes
  before force-fit securing (friction lashing), as in VDI 2700 and the European Best Practice
  Guidelines. A unit a rigid wall already holds is never moved away to be strapped.
- **Determinism (principle 3).** Same input, same seed, same bytes. With the mode off, plans are
  byte-identical to before.
- **Performance (OP-01).** The number of extra candidates per unit has a fixed bound.
- **Explainability (principle 4).** When the credit is refused, the plan says why.
- **Small PRs (CLAUDE.md section 6.1).** One reviewable PR that can meet all the acceptance
  criteria of P2.89.

## Considered Options

- **A. A centred strap slot as a fallback candidate in the lashing mode (chosen).** The engine
  offers a strappable unit that every ordinary position refuses for sideways tipping a floor
  position centred on the midpoint of an anchor pair. Nothing may rise above the strap's leg
  lines in its swept range, so both legs reach their anchors evenly and steeply.
- **B. Row blocks.** Units side by side across the width are strapped as one section: one strap
  path over the whole row, with the clamp at the path's corners, and the row credited as one
  block.
- **C. A mix.** A, plus B for rows where A finds no slot.

### Pros and cons of the options

- **A.**
  - Good, because the validator does not change. The engine's existing, stricter strap
    assignment still decides, and every listed strap is judged independently.
  - Good, because it makes the P2.87 relaxed rule narrower: a sideways-only column may stand
    only in a slot, never at a wall.
  - Good, because it is a fallback. Units that stand or are blocked keep their positions, so the
    effect on fill rate is local.
  - Bad, because a slot leaves the width beside the unit free above the leg lines, which
    costs floor space. This is accepted because the unit would otherwise stay unplaced.
  - Bad, because columns of two stacked units rarely form. The floor unit stands on its own and
    goes to an ordinary position first, so its top unit finds no slot under it. See the
    reach limits.
- **B.** Rejected as unsafe by the domain review:
  - A straight strap presses only at the outer top corners of a row. The inner units get no
    vertical force.
  - A row tips in parallelogram mode. The lever arm is the outer unit's own width, not the row
    width. Crediting the row width overstates the hold 2 to 3 times.
  - The inner units get no clamp, so nothing holds them along the length.
  - ADR-0079 already rejected treating stacks as one block (option b, no citable source).
  - B would also need a new validator rule and a new safety rule, in at least two PRs.
  - It may be reopened only for units declared as **bound together** (banded or wrapped into
    one unit) and treated as one unit. That needs a new ADR.
- **C.** Rejected, because it carries every risk of B.

## Decision Outcome

Chosen option: "**A, a centred strap slot as a fallback candidate in the lashing mode**". B and
C are rejected.

### 1. When a strap slot is tried

A strap slot is tried only if all of the following hold:

1. The lashing mode is active for the run. That is, `lashing_possible` is true and the hold
   has `strap_credit` set. With the mode off no slot code runs (section 6).
2. The unit is strappable (`Hold.may_be_strapped`, the engine's stricter rule 8, which already
   excludes roll cages), and no earlier lashing round has banned it.
3. **Every ordinary candidate refused the unit, and at least one refused it for `tipping`.** The
   slot candidates are appended after the sorted ordinary candidates in `_place`, never mixed
   with them. A unit that a rigid wall (for example an EN 12642 XL side wall) or a neighbour
   already blocks is accepted at an ordinary position and never reaches a slot.
4. The unit tips **sideways only** in the rotation tried. A rotation in which it would tip
   forward or rearward gets no slot, because forward and rearward tipping are never credited
   (rule 1).

The void warning of AR-03 and RP-04 stays as it is: the validator still reports the free width
beside a slot.

### 2. Where the slot is

For each allowed rotation (size `l x w x h`) and each candidate front position `x`:

1. **Front positions.** The distinct x values of the floor extreme points (z = 0) and the usable
   front `usable_low[0]`, in ascending order. At most the first `SLOT_X_LIMIT = 16` are used.
2. **Anchor pairs.** A pair is a left and a right declared lashing point with
   `capacity_n >= strap_lc_n` (rule-set value, rule 9), at most half `strap_anchor_offset_cm`
   apart along x. This is the same pairing and the same half tolerance as `_column_straps`.
   Both points must lie within `[x + margin, x + l - margin]`, where the margin is
   `strap_edge_margin_cm` plus half the tolerance (rule 4). At least `n_min` pairs must fit:
   - `n_min` is `max(min_top_over_lashings, 1)`;
   - for a unit longer than `two_strap_block_length_cm`, `n_min` is at least
     `min_straps_per_unblocked_block`, with a pair on each side of the unit's centre of gravity.
3. **Centring on the anchor pair actually used.** The engine takes the pair whose x is nearest
   the unit's centre along its length (ties: lower x, then the left anchor's rank in the order
   x, y, index). The slot is centred on
   the **midpoint of that pair's anchors in y**, not on the vehicle centreline:
   `y = (y_left + y_right) / 2 - w / 2`. The value is rounded to 0.1 cm **towards the vehicle
   centreline**.
   - No fixed tolerance for off-centre positions is set.
   - When the pairs in the swept range have different midpoints, or the anchors have different
     heights, the legs differ. The engine's rule-5a check in `assign_straps` then decides. It
     uses the largest push of any candidate pair, which is conservative.
4. **Leg angle pre-check.** The candidate alone is checked first. Both legs, from its top
   corners `(y, h)` and `(y + w, h)` to that pair's anchors, must be at least
   `min_top_over_angle_deg` plus the engine's angle margin. The angle is capped at
   `max_vertical_angle_deg` for the count (rule 3), as today. This is no new refusal.
5. **Clamp pre-check (rules 13 and 14).** The check is
   `(mass above + n_min x clamp_n / g) x f_dyn <= declared load-on-top capacity` (with the
   engine's capacity margin), and the carton-strength model where it applies, as in
   `Hold.clamp_fits`. On the floor the mass above is zero. A unit that fails gets no slot
   candidate. The check also applies when a unit is added on top of a slot column: every unit
   of the column must still take `n_min` clamp forces. The real count is checked again after
   the run by `assign_straps` and the lashing rounds, as today.
6. The slot candidate then goes through `Hold.reason` like any candidate. Every rule of the
   hold applies unchanged: overlap, support, axles, stops, zones, openings, reach,
   compatibility and the relaxed tipping rule of section 3.

### 3. The relaxed tipping rule applies in slots only

P2.87 lets a sideways-only column stand anywhere in the lashing mode. From now on it may stand
**only when its floor unit sits in a slot**. The hold records a unit as a slot unit when it is
placed from a slot candidate, and rebuilds this record in `restore`.

- `Hold._candidate_column` and `Hold._board_column` require the column's floor unit to be a
  slot unit, or the candidate itself to be placed as one.
- Everywhere else the rule of the mode off applies.

This rule is stricter than P2.87. A unit on top of a slot column uses its ordinary extreme
point on the column's top. It is accepted only if the column stays a column (rule 4, unchanged)
and the clamp pre-check of section 2 holds.

### 4. Reserved space above the leg lines

A slot reserves the space **above its leg lines** over its swept range. The swept range is the
x range of the column's floor unit, because rule 4 puts every strap's swept range inside it.
The leg line on each side runs from the column's current top corner to the anchor of the
centring pair on that side.

Another unit may overlap that x range only if all of the following hold:

- it belongs to the column's stop group (rule 11: one stop per strap; units without a stop
  form a group of their own);
- it lies within the anchors in y (rule 9);
- both its top corners lie **below the leg line by more than `2 x TOLERANCE_CM`**, the
  engine's lenient touch band. It is then never touched by the strap and takes no clamp force.

The hold checks this in both orders:

- when the slot unit is placed, against the units already on board;
- when a later candidate overlaps a slot's range, in `Hold.reason`. The refusal reason is
  `zone`, like the strap zones of stored plans.

A unit added on top of the column only makes the leg lines steeper, so a neighbour below the old
line stays below the new one. The check therefore never has to be repeated.

**Mirrored neighbours.** The domain review allows neighbours that rise above the leg lines if
they mirror each other so that the legs stay even. Such neighbours are never credited, but they
take the clamp force. The engine does **not** generate them in this step, which is stricter.
The validator already judges any geometry: touched units take the clamp, and only the credited
block is credited.

**Extreme points.** When a slot unit is placed, `_Points` also adds the floor point
`(x1, usable_low[1], 0)`, and the right point `(x1, usable_high[1], 0)` when right points are
on, so that loading continues at the walls behind the slot. This happens only in the lashing
mode.

### 5. Straps, rounds and the validator

- **`assign_straps` does not change.** The only columns it sees standing are now slot columns.
  It still chooses and spreads the strap pairs, applies rule 5a with the largest push of any
  candidate pair, computes the friction and tipping counts, applies the practical limit and
  checks the clamp on every touched unit.
- **The lashing rounds do not change.** A slot column that fails in `assign_straps` bans its
  units. In the next round they get no slot candidate and no relaxed rule. After four rounds,
  or when no new unit is banned, the plan is built with the rule of the mode off.
- **The validator does not change (ADR-0004).** It reads the listed straps and computes its own
  path, legs, push, counts and clamp. The engine is stricter in each of the following:
  - no neighbour on the hull;
  - the clamp pre-check;
  - half tolerances;
  - the count margin.

  Every plan with straps therefore either passes the validator, or shows that the engine has a
  bug. The 1 000-instance property test catches such a bug.

### 6. Mode off, determinism, performance

- **Mode off.** Every new branch is gated by `strap_credit is not None`, which requires
  `lashing_possible`. With the mode off, `_place`, `_Points` and `Hold.reason` take exactly
  today's paths. Plans are byte-identical, and a fixture checks this (see Confirmation).
- **Determinism.** No randomness is added. The front positions, anchor pairs and rotations are
  iterated in sorted order with explicit tie-breaks, and y is rounded in a fixed direction.
- **Bound (OP-01).** A refused, strappable unit that tips sideways gets at most
  `SLOT_X_LIMIT x rotations` extra candidates, that is at most 16 x 6 = 96 calls to
  `Hold.reason`. The pre-checks filter most of them without calling `Hold.reason`.
  `_build_class` already reuses the refusal of an identical unit (ADR-0050), so a run of
  identical refused units pays once. Units accepted at an ordinary position cost nothing extra.

### 7. What is reported when the credit is refused

- **Unplaced units.**
  - The reason code stays `tipping`.
  - When the unit got no slot, its detail ends with "strap slot: <why>". The reasons are:
    - "no pair of lashing points of at least the strap LC within its length";
    - "its lashing points are closer together across than it is wide" (added in
      implementation);
    - "fewer than N anchor pairs fit within its length";
    - "no anchor pair on each side of its centre of gravity" (added in implementation);
    - "too little room between its top and the roof for a strap" (added in implementation: a
      cheap pre-check of ADR-0079 rule 10);
    - "its legs would be flatter than 30 degrees" (the rule-set angle);
    - "its straps' clamp force exceeds what it takes on top";
    - "the space above the leg lines is taken";
    - "it would also tip forward or rearward";
    - "every slot position is refused by the other rules (...)", with the counts of the
      hold's reasons, when slot candidates existed but the hold refused each one (added in
      implementation, so that no refusal goes unexplained).
  - A refusal in a later round keeps the existing "top-over lashing refused: <reason>
    (ADR-0079)" (`strapping.explained`).
- **Plans with straps.** With the mode on, the provenance gets a `lashing_slots` parameter with
  the number of slot columns in the final plan. It is informational and is not read on
  recomputation. With the mode off it is absent, so the bytes are unchanged.
- **Validator.** Unchanged. A listed strap that is not credited keeps the `tipping` error with
  the failing rule, and `strap_placement` errors stay as they are.

### 8. Limits on reach, stated openly

- **The friction term in all four directions.** `_stack_count` (and the validator's stack
  count) asks for the friction lashing count at every interface in all four directions, with no
  wall credit. On a bare plywood floor (mu about 0.3 to 0.45) this count usually exceeds the
  practical limit of rule 7. This term, not the placement, is the next limit on reach.
  - The golden scenario therefore uses an anti-slip mat floor with mu >= 0.6.
    Corrected in [ADR-0081](0081-strap-placement-tolerance.md) section 9: the engine's stack
    count still reads about 0.2 on that floor, so the golden sits at the practical limit.
  - A later ADR may drop the term in a direction that blocking fully holds. It is not changed
    here.
- **Stacked columns.** Columns of two or more units form only on a floor unit that itself
  needed a slot. Placing columns first, from the expected levels, is left to a later step.
- **Rows.** Rows are not strapped as one block (option B rejected).

### 9. Benchmark

The benchmark reports both modes.

- With the mode off, the figures are unchanged.
- With the mode on:
  - there are zero validator errors;
  - the placed count must not fall below the P2.87 baseline of 272;
  - the number of credited straps and slot columns is recorded as the new baseline;
  - the units left out are reported by reason, as in ADR-0079 section 8.

If the placed count falls below 272, the step stops and the cause is reported; it is not hidden.

### Consequences

- **Good:**
  - Top-over straps can hold units that tip sideways in the middle of the body, with even,
    steep legs. The validator credits them unchanged.
  - The relaxed rule of P2.87 becomes narrower, so fewer lashing rounds are wasted on columns at
    walls.
  - The validator, the domain and the public interface stay the same. The only addition is an
    informational provenance parameter in mode-on plans.
- **Bad:**
  - A slot leaves the width beside the unit free above the leg lines, which costs floor space.
  - Bare floors, stacked columns and rows stay out of reach (section 8).
- **Neutral:**
  - The mode is still limited to pilot builds and servers (ADR-0079 section 4, P2.88, P2.90).

### Confirmation

**Engine reference tests** (`packages/engine/tests/test_strap_slots.py`, marked `req("AR-04")`
and `req("AR-05")`). Each case is listed with what it checks:

| Case | What it checks |
|---|---|
| Golden geometry | W 248, unit 80 wide and 200 high, floor anchors at y 0 and 248: centred, legs 67.2 degrees, credited by the engine and by the validator. |
| Off-centre | 10 cm and 30 cm off the pair's midpoint: rule 5a decides (the count never falls, and 30 cm is refused). |
| Asymmetric rail anchors | y -15 and W: the slot is centred on the pair's midpoint, not on W / 2. |
| Angle boundary | alpha 29.9 degrees gives no slot; 30.1 degrees gives a slot. |
| Tall neighbour | A unit 150 cm high in the swept range is refused in both orders (`zone`, or no slot). |
| Low neighbour | Below the leg line, same stop: accepted and not touched. |
| Other stop | A neighbour of another stop in the swept range is refused. |
| XL wall | A unit an EN 12642 XL wall already blocks is never moved to a slot. |
| Clamp boundary | At the load-on-top limit a slot is offered; 1 kg below it, none is. |
| Forward tipping | A unit that also tips forward gets no slot. |
| Fallback only | A unit accepted at an ordinary position never gets a slot; the order of candidates is checked. |
| Relaxed rule narrowed | A sideways-only column at a wall is refused in the lashing mode (it was accepted in P2.87). |
| Explained | Each "strap slot: ..." reason appears in the unplaced detail. |

**Validator guard** (`packages/validator/tests/`). A row of three units under one strap: the
inner unit is touched and takes the clamp but is not credited, and the row is not credited as a
block (a guard against option B).

**Property tests.**

- Off-centre never lowers the required count (engine and validator).
- With the mode off, plans are byte-identical. A fixture holds the SHA-256 of the serialised
  plans of every mode-off golden scenario and of 200 seeded random instances. It is recorded
  from the unchanged engine in the first commit of the step.
- With the mode on, 1 000 random instances, including curtainsiders with random rail points
  and anti-slip floors, have zero validator errors (`GATE_INSTANCES`).
- For every credited stack, the engine's count is at least the validator's.

**Golden scenario.** The new scenario `curtainsider-strap-slot` uses a curtainsider over 12 t,
an anti-slip floor (mu >= 0.6), and floor or rail anchors every 20 cm of 20 kN. It carries units
80 cm wide and 200 cm high that do not tip lengthwise, plus low pallets. Its expected metrics
list at least one strap, and the validator has zero errors and gives a `lashing_required`
warning. The existing golden scenarios are unchanged, including `curtainsider-lashing`, which
keeps `straps: 0` unless its metrics are deliberately re-baselined in the same PR with the
reason.

**Review.** The domain-expert agent reviews the implementation against this ADR and ADR-0079.

## More Information

Implementation notes (P2.89):

- **Recomputation.** A recomputation keeps the units of a stored plan where they still hold.
  The floor unit of every column a listed strap is credited to goes back into its slot; the
  slot is rebuilt from the plan (the unit's box, the listed strap nearest its centre along its
  length as the centring pair, the clamp force of every strap listed for it). A recomputation
  places new units without slot candidates.
- **Clamp on top.** A unit put on a slot column that would leave a unit of the column unable to
  take the clamp force is refused with the reason `packaging_strength`.
- **Slot record.** A unit is a slot unit only when it is placed from a slot candidate, or
  restored into a saved state where it stood in its slot; an ordinary placement at the same spot
  is not (its reserved space was never checked).
- **Stop on the column.** A unit on the slot unit must have the slot's stop too (rule 11).
- **Refusals reused.** An identical unit reuses the refusal of the unit before it only when both
  have the same ban status of the lashing rounds.
- **Placement tolerance (domain review, open).** A slot is exact to 0.1 cm and the engine's
  count margins are rounding margins only. Placed 5 cm off towards a wall, the legs of the
  reference crate differ by about 2 degrees and the hold falls by about 10 %. The user guides
  tell the crew to place such a unit exactly where the plan shows it. Plan step P2.91 evaluates
  the legs and counts at the slot position plus and minus a placement tolerance (a secondary
  value) and keeps the worst case, before the mode leaves the pilot: decided in
  [ADR-0081](0081-strap-placement-tolerance.md), which also corrects section 8 on the anti-slip
  floor.
- **Confirmation, as implemented.** The off-centre property is tested on the engine's count
  (the validator's count is not exposed; the 1 000-instance gate shows the validator credits
  every listed strap set, so it never needs more straps than listed). The text "every slot
  position is refused by the other rules" has no test of its own: building that case needs a
  slot the hold refuses while no other front accepts the unit. The other reasons are tested.
- **XL walls.** No separate XL case is tested: a unit any wall or neighbour holds is accepted at
  an ordinary position and never reaches a slot, which the "fallback only" test covers.

- [ADR-0004](0004-independent-validator.md) (independent validator),
  [ADR-0017](0017-tipping-blocking-voids.md) (tipping and blocking),
  [ADR-0050](0050-engine-speed-load-path-graph.md) (reuse of refusals),
  [ADR-0078](0078-indicative-strap-count.md) (strap count),
  [ADR-0079](0079-top-over-lashing-credit.md) (lashing credit; its rules stay as they are).
- European Best Practice Guidelines on Cargo Securing for Road Transport (2014), on top-over
  lashing and the effect of the angle; IMO/ILO/UNECE CTU Code (2014), Annex 7. Both are
  secondary to EN 12195-1:2010 (R1).
- Specification section 6.2 (AR-03, AR-04, AR-05), RP-04, OP-01.
- Plan step P2.89. Possible later steps, not planned by this ADR:
  - mirrored neighbours under a strap;
  - columns placed first from the expected levels;
  - dropping the friction term where blocking fully holds a direction (needs an ADR);
  - bound units strapped as one (needs an ADR).
