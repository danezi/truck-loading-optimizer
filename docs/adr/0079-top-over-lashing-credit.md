---
status: accepted
date: 2026-12-31
---

# 0079 Top-over lashing credit: an opt-in mode in the load list, straps listed in the plan, sideways tipping only, the validator judges

## Context and Problem Statement

Since the stack tipping fix (ADR-0017 amendment of 2026-12-31, PR 111), a stack must either
stand by itself or be blocked up to its centre of gravity by rigid walls and held units. The
validator reports every other stack as a `tipping` error (`securing.py`, `_check_tipping` and
`_check_stack`), and the engine refuses it (`hold.py`, `_tipping`). As a result, stacks on
curtainsiders, on open bodies and in rows with a gap at a wall stay unplaced, even though
top-over straps would hold them sideways. The 1 000-unit benchmark fell from about 600 to about
136 placed units.

P2.29 (ADR-0078) added an indicative top-over strap count per floor stack. The validator shows
it as a `lashing` warning. The engine has the same formulas in `tlo_engine/lashing.py` but does
not use them. ADR-0017 and ADR-0078 both leave a "secured by lashing" mode to a decision of its
own.

**When may a plan count on straps instead of blocking, and how does the validator learn this
while still judging the plan independently?**

This ADR was accepted on the owner's standing instruction of 2026-12-29 ("always the best
option"), taking the conservative option at each point. It can be reversed. The domain-expert
agent reviewed the draft, and its findings are built in.

## Decision Drivers

- **Safety first (principle 1).** Tipping is a hard constraint (§6.2). A strap counts only where
  the formulas, the geometry and the equipment show that it holds.
- **No silent assumption (principle 5).** Straps need equipment and a trained person. The user
  must declare both; the plan never assumes them.
- **Independent validation (ADR-0004).** The validator gets everything it needs from the plan
  and computes its own counts.
- **Explainability (principle 4).** The plan states which strap goes where and after which
  loading step. When a credit is refused, the validator says why.
- **Decision support (principle 8, AR-07).** A required strap is a condition of the plan, to be
  checked by a trained person. It is never a certification.
- **Determinism (principle 3)** and **small PRs (CLAUDE.md §6.1).**

## Considered Options

**Mode and interface**

1. **Opt-in mode in the load list, with the straps listed in the plan (chosen).**
2. Opt-in mode, with the validator deriving the straps itself (the plan lists none).
3. The mode as an engine parameter in `Provenance.parameters`.
4. Lashing credit always on.

**Required straps as findings**

- A. **A new warning code `lashing_required`, which is never hidden. A plan whose straps do not
  cover the need keeps its `tipping` error (chosen).**
- B. Reuse `lashing`, with "required" in the text.
- C. A third severity, "condition".

**Bridging units** (the lower units under a bridging unit checked as one block)

- a. **Keep today's rule: a bridging unit counts in full in each stack below it (chosen for
  now).**
- b. Check touching bridged stacks as one block about their outermost edge.
- c. Share the bridging mass between the supports by statics.

### Pros and cons of the rejected options

- **2. No strap list.** Good, because the interface stays small. Bad, because the screens and
  the PDF would have to parse findings to show "strap here". The engine's count would not be
  cross-checked at run time, and a plan edited by hand could not say where its straps are.
- **3. Engine parameter.** Bad, because the mode is the user's commitment about equipment, which
  is an input. An engine setting that the validator trusts would break ADR-0004.
- **4. Always on.** Bad, because a private user in a rental van without straps would get a plan
  that tips. The plan would rely on equipment that nobody declared.
- **B.** Bad, because "required" would not be machine-readable, and a hint would look the same
  as a condition of validity.
- **C.** Bad, because every consumer of `Severity` would change for a single case.
- **b. One block.** Good, because touching stacks lean on each other. Bad, because the domain
  review found no citable source for treating a free-standing bridged group as one block, and a
  bridge holds its stacks together by friction only. It is rejected for now. It can be reopened
  by a new ADR once a source is found.
- **c. Statics.** Bad, because the shares are statically indeterminate with more than two
  supports and change under dynamic loads. The result would not be conservative.

## Decision Outcome

Chosen option: "**1, the opt-in mode with the straps listed in the plan**", with "**A,
`lashing_required`**" for the findings and "**a, keep the bridging rule**" for bridging units.

### 1. Mode and interface

1. **Opt-in, off by default.** A new field `LoadList.securing: SecuringOptions` holds
   `top_over_lashing: bool = False`, following the precedent of `loading_openings` (ADR-0067).
   It also holds two optional declared values, `strap_stf_n` and `strap_lc_n`:
   - Engine and validator take a declared value only where it is lower than the rule-set value.
     A lower STF gives more straps.
   - The anchor check (rule 9) and the clamp force (rule 13) never use a declared value.
   - A declared STF may not exceed the declared LC (domain check).
   - A declared lower STF also raises the indicative count of ADR-0078 when the mode is off.

   The UI enables the mode only after the user confirms all of the following: straps of the
   stated STF and LC, edge protectors and tension indicators are on hand, and a trained person
   applies the straps.

   With the mode off, the results do not change: engine and validator findings and the golden
   scenario metrics stay the same. Serialised plans gain two fields, an empty `straps` list and
   `valid_only_with_straps: false`.
2. **The plan lists the straps.** A new field `LoadPlan.straps: tuple[Strap, ...]` (at most 500
   straps), sorted by `x_cm`, then by `credited_to`, then by `left_anchor`. Each `Strap` has these fields:
   - `left_anchor` and `right_anchor`: indexes into `vehicle.equipment.lashing_points`. **The
     anchors define the strap.**
   - `x_cm`: derived, the mean of the two anchors' x.
   - `credited_to`: the floor unit whose stack the strap counts for. A strap counts for one
     stack only (ADR-0078).
   - `after_rank`: the loading step after which the strap is applied.
3. **Domain bookkeeping only (no rule logic).** The domain checks the following:
   - straps require the mode;
   - the anchor indexes exist, and no anchor is used twice;
   - the left anchor's y is less than the right anchor's y, and the two anchors lie on
     opposite halves of the width;
   - `x_cm` equals the mean of the anchors' x;
   - `credited_to` names a placed unit;
   - `after_rank` is a valid rank.

   A derived plan flag, `valid_only_with_straps` (true when `straps` is not empty), tells the
   API, the screens and the PDF to state "valid only with the listed straps".

### 2. When a strap is credited

A **block** is a unit together with everything resting on it: a floor stack, a single unit on
the floor, or a sub-stack. Its sideways tipping is credited only if every rule holds, each
checked by the validator with its own code.

1. **Sideways only.** Forward and rearward tipping are never credited (ADR-0078 point 3). They
   keep today's rules.
2. **Strap path.** The strap path is the upper convex hull in (y, z) of three things:
   - the cross-sections of every unit within the strap's swept x range (rule 4);
   - the left anchor;
   - the right anchor.

   A block is credited only if both of its top edges across are vertices of the hull. This
   means the strap bears on the block.
3. **Angle per leg.** For each leg, alpha is the angle of the hull segment that leaves the
   block's top edge outwards. Take the smaller of the two legs and cap it at
   `max_vertical_angle_deg` (ADR-0078 point 5).
   - If alpha <= 0 (the anchor is above the edge), there is no credit.
   - If alpha is below `min_top_over_angle_deg`, there is no credit.
4. **Swept range.** The x range between the two anchors, widened on both sides by
   `strap_edge_margin_cm`, must lie inside the length of **every** unit of the block, so that
   each strap presses the whole block down. A block in which a unit also rests on another
   floor stack gets no credit (section 7).
5. **Tipping inputs per block, from its own tipping edge.**
   - h is the height of the block's centre of gravity.
   - b is the horizontal arm from that centre to the tipping edge.
   - w is the horizontal distance from the leeward support edge to the windward strap contact
     edge, capped at the support width.
   - Each mass is taken at its worst end (ADR-0011). Placed sizes and centres of gravity turn
     with the rotation.
   - If the block's top overhangs its support across, there is no credit.
   - **Uneven legs (5a, added by the implementation review).** A strap whose two legs differ
     pushes the block sideways at its top, towards the flatter leg, with
     `T x |cos(alpha_left) - cos(alpha_right)|` (uncapped angles). The tipping count uses the
     equivalent angle whose sine is `sin(alpha) - push x H / w`, with H the height of the top
     from the block's bottom, in either direction (conservative). If nothing is left, there is
     no credit ("uneven legs"). The stack's sliding count uses the angle whose sine is
     `sin(alpha) - push / (k x f_mu x mu)` sideways. Without this, a stack at one rail would be
     credited with straps that push it over.
6. **Enough straps.**
   - The straps credited to a floor stack must number at least its full ADR-0078 count: sliding
     at every interface, tipping and the minimum.
   - At least `n_T` straps must cross each block, where `n_T` is the ADR-0078 tipping count for
     that block computed with the inputs of rule 5.
   - A block that is not blocked and is longer than `two_strap_block_length_cm` (the length of
     the whole block, not of its top unit) needs at least `min_straps_per_unblocked_block`
     straps, with at least one strap on each side of the centre of gravity's x of **every**
     mass case.
   - Every unit of the stack must lie under at least the stack's count of straps: a strap
     counts for a unit when its swept range lies within the unit's length and it touches the
     unit or a unit resting on it.
   - When one sideways error of a stack is not held, no block of that stack is credited.
7. **Practical limit.** A floor stack may have at most `max(1, floor(length / 50 cm))` straps,
   the "impractical" limit of ADR-0078. Above that there is no credit.
8. **Credited units.** Every unit of the block must:
   - have a box, pallet, IBC, machine or roll-cage shape;
   - not be a lying cylinder or a bag;
   - not have film, unknown or "other" packaging (it may be compressible; the message asks the
     user to declare the packaging);
   - accept a load on top.

   For corrugated cartons, edge protectors are mandatory. The finding then adds "re-tension
   after the first kilometres and after each stop".
9. **Anchors.** Each anchor must:
   - be a declared lashing point with `capacity_n >= strap_lc_n`, the rule-set value, never a
     declared one;
   - lie at most `strap_anchor_offset_cm` from the other anchor along x;
   - satisfy left anchor y < the y of every crossed unit < right anchor y;
   - have z <= the edge it serves.

   Undeclared points give no credit. `has_rails` alone gives no credit, because it states no
   capacity.
   - Curtainsider points on the outer rail are declared as lashing points with y between −15
     and 0 cm, or between the width and the width + 15 cm. `Vehicle._holds_lashing_point`
     already accepts that band (`_LASHING_RAIL_OUTSIDE_CM`).
   - According to EN 12640 (minimum point capacities, secondary source, to verify, R1),
     vehicles of 12 t or less usually have points below 20 kN. They, and vehicles without
     declared points, get no credit.
10. **Roof clearance.** Over the strap's swept range, the hull must stay at least
    `strap_min_top_clearance_cm` below the roof. Otherwise there is no credit, with the message
    "strap cannot be applied".
11. **One stop per strap.** Until securing per stop exists, a strap may cross only units of one
    stop: the units it credits and other units of the same stop. Units without a stop form a
    group of their own. If a strap crosses more than one stop, there is no credit.
12. **Loading order.** Every unit within the strap's swept x range must be loaded at or before
    `after_rank`.

A listed strap that breaks rule 9, 10, 11, 12 or 15 is a **`strap_placement` error**, whether
or not a credit needs it: every listed strap is an instruction the user carries out.

13. **Clamp force.** Each strap presses with `2 x max(strap_pretension_max_n, rule-set STF)`.
    This force:
    - does not depend on k;
    - never comes from a declared value;
    - leaves out the transient rise of the tension towards LC while driving (stated in the
      finding).
14. **Who takes the clamp force.** Every unit whose top touches the strap path takes the full
    clamp force of that strap. The force is not shared between units, and the forces of
    several straps add up.
    - The force passes down through each unit's load path. It counts in the crushing,
      load-on-top and floor-pressure checks, on top of the mass load. The crushing and
      load-on-top checks multiply it by the dynamic factor together with the mass load: this
      is stricter than the static clamp and partly covers the tension rise left out in rule 13.
      The floor check takes it without the factor, like the static floor rating.
    - Axle loads do not change, because the force is internal to the vehicle.
    - A strap that touches a `nothing_on_top` unit, a unit that may not be stacked on or a lying
      cylinder is a **`strap_placement` error** (a new hard-constraint code, AR-05 and MA-05)
      naming the strap and the unit.
15. **No vans.** Vehicles of 3.5 t or less, ISO 27956 bodies and vehicles of **unknown gross
    weight** get no credit until VDI 2700 sheet 16 has been checked (ADR-0075 point 3, R1).

### 3. Findings, engine and independence

1. **Validator.**
   - **Credit given.** With the mode on and every rule of section 2 met, the sideways `tipping`
     finding becomes one `lashing_required` warning per credited floor stack. The warning
     gives:
     - the required count against the listed count, and the governing case;
     - the strap positions, the anchors, the angle and the step;
     - "the plan is valid only with these straps; values not verified against EN 12195-1; to be
       checked by a trained person, not a certification (AR-04, AR-05, AR-07)".
   - **Credit refused.** Otherwise the `tipping` error stays, and its message names the rule
     that failed.
   - **Other stacks.** The indicative `lashing` warning stays for stacks that are not
     credited.
   - **Domain additions.** `ViolationCode.LASHING_REQUIRED` with `("AR-04", "AR-05", "AR-07")`,
     and `ViolationCode.STRAP_PLACEMENT` with `("AR-05", "MA-05")`, the latter in
     `HARD_CONSTRAINT_CODES`. A new domain set, `REQUIRED_ACTION_CODES`, holds
     `lashing_required`. The API, the screens and the PDF show these codes as mandatory steps
     and never hide or filter them.
2. **Engine.** The engine credits a strap only with the mode on and under the same rules, in its
   own code. It is stricter where that is cheap:
   - a relative margin before rounding counts up;
   - half tolerances on contacts, offsets and margins.

   **As implemented (P2.87, amendment of 2026-12-31).** Rather than recomputing the straps
   for every candidate, the hold lets a column of strappable units stand when it tips only
   sideways, and the engine assigns the straps once a run is built. A column no strap set holds
   bans its units from that rule, and the plan is built again; after four such rounds, or when
   no new unit is banned, the plan is built with the mode-off rule. The same rounds apply to a
   recomputation; adding a unit to a stored plan never enters the swept range of a listed
   strap. Every plan therefore either lists straps the engine's own, stricter checks accept, or
   is built with the mode-off rule. A floor stack that tips unheld but is no single column,
   or tips forward or rearward, is refused like a failed column, and the hold refuses a unit
   that would make a stack with a block let stand branch. Adding a unit keeps the listed
   straps as they are (only `after_rank` follows its unit) and never loads or takes out a unit
   a strap holds or presses. Refusal reasons are carried into the detail of the units left
   out. The engine excludes roll cages (stricter than rule 8). Per-candidate recomputation was
   rejected as too costly for the memo of refused spots.
   - **Anchors.** They are assigned deterministically: points in ascending x, then y.
   - **Output.** The engine writes the `Strap` records.
   - **Unplaced units.** With the mode off, a unit refused because it tips sideways keeps the
     reason `tipping`. Its detail may say "top-over lashing could hold it (lashing mode)". This
     is a hint only.
3. **Independence (ADR-0004).** The validator never reads the engine's count. It checks the
   listed straps against its own count. The engine's formulas are cross-checked with the
   validator's by the ADR-0078 property test and by the tests listed under Confirmation.

### 4. Deviation from AR-05, stated openly

AR-05 asks for an *indicative* strap count. Here the count becomes a **condition of validity**.
This is acceptable only because of the following conditions:

- every `lashing_required` finding carries the "not verified" flag;
- the plan carries `valid_only_with_straps`;
- **the mode is not offered in a commercial release until the EN 12195-1 values have been
  compared with the standard** (ADR-0075 point 6). Until then it is available in development
  and pilot builds only, behind the same flag. P2.88 enforces this with a build flag that
  hides the mode toggle in release builds.
- *Amendment of 2027-01-01 (P2.88):* the build flag gates the screens only; the API still
  accepts a load list with the mode on from any client. That is acceptable for pilot
  deployments, where every user is known. **Before any release, the API must refuse the mode
  outside pilot deployments** with a server setting (`TLO_LASHING_MODE`, off by default); this is
  an acceptance criterion of P2.90, and the release stop of `CLAUDE.md` §6.1 checks it.

### 5. Guidance text for the strap step (UI and PDF)

"Strap here after step N":

- ratchet on one leg, alternating sides from strap to strap;
- edge protectors on every edge the strap crosses;
- tension to the stated value, and read the tension indicator on the far side;
- no strap across the door area of a unit that is still to be unloaded;
- re-tension after the first kilometres and after each stop.

*Amendment of 2027-01-01 (P2.88), after the domain review of the screens:* the card says
"Once this unit is in: apply straps", before the unit's details, and names for each strap its
distance from the front wall and its two lashing points ("if it cannot go exactly there, the plan
is not valid"). The tension line gives the value itself: the indicator on the **far** side must
show at least the effective STF of the rule set (or the lower declared one), reached by hand
force on the ratchet lever, never with an extension bar; if it does not, the vehicle does not
leave. "Door area" became "keep the door opening clear for units unloaded at an earlier stop".
A strap the check gives no credit is shown as a danger with "do not rely on this strap". The rental
steps (LO-06) say the same in everyday words.

### 6. New rule-set values

All new values are `verified: false`, and each source names a document and section or says
"project assumption" (ADR-0075).

| Field | Value | Stricter | Source |
|---|---|---|---|
| `lashing.strap_anchor_offset_cm` | 10 cm | lower | project assumption |
| `lashing.strap_edge_margin_cm` | 5 cm | higher | project assumption |
| `lashing.strap_pretension_max_n` | 5 000 N | higher | project assumption (never below STF) |
| `lashing.min_straps_per_unblocked_block` | 2 | higher | project assumption, after the European guidelines' practice |
| `lashing.two_strap_block_length_cm` | 100 cm | lower | project assumption |
| `lashing.min_top_over_angle_deg` | 30 degrees | higher | project assumption, after the European guidelines (low angles lose effect) |
| `lashing.strap_min_top_clearance_cm` | 5 cm | higher | project assumption |

The existing `strap_stf_n`, `strap_lc_n`, `max_vertical_angle_deg`, `fs`, `k` and the friction
table stay as defined in ADR-0078.

### 7. Bridging units

The plan step's point is closed as **rejected for now**: no citable source supports checking
bridged stacks as one block. A bridging unit keeps counting in full in each stack below it, both
for tipping and for the strap count. A block in which a unit also rests on another floor stack
gets no top-over credit (rule 4): it is held by friction only.

### 8. Benchmark criterion

The benchmark is accepted when:

- with the mode on, it has zero validator errors;
- the placed count is recorded as a baseline that must not regress;
- the shortfall against the earlier figure of about 600 placed units is reported by reason
  (forward tipping, practical limit, anchors, van, angle, stops, clamp crushing).

This replaces "at least as many units as before the fix", because top-over straps cannot hold
forward tipping.

### Consequences

- **Good:**
  - Stacks on curtainsiders, on open bodies and next to gaps can be loaded on vehicles with
    declared, strong anchors, with every strap listed, placed and explained.
  - The validator still decides alone. An edited or imported plan with missing or misplaced
    straps fails.
  - The guidance and the PDF get structured "strap here" steps.
- **Bad: the public interface changes.** The new fields `LoadList.securing` and
  `LoadPlan.straps`, two new violation codes and a derived flag change OpenAPI, the web types
  and `docs/api.md`. Stored plans stay readable, because the new fields default to empty or
  off.
- **Bad: limited reach.**
  - Forward and rearward tipping get no credit.
  - Vans, vehicles of 12 t or less with light points and vehicles without declared points get no
    credit.
  - The benchmark will likely stay below about 600 placed units.
- **Bad: stricter crushing.** The clamp force makes some stacks fail crushing that today only
  get the indicative warning.
- **Neutral:**
  - The mode stays out of commercial releases until the standard has been compared (R1).
  - The bridging-unit point is closed without change.

### Confirmation

**Reference tests (engine and validator, each with its own code).** Each case is listed with
what it shows:

| Case | What it shows |
|---|---|
| Hull angle | Alpha is taken from the hull segment and capped; with neighbours of different heights, the smaller leg governs. |
| Strap lifted off | A block whose top edge is not a hull vertex is not credited. |
| Raised anchor | Alpha <= 0, or below 30 degrees, gives no credit. |
| Sub-block | `n_T` at an exact integer boundary. |
| Overhang | A top wider than its support gives no credit. |
| Clamp on neighbours | A unit touched by the strap but not credited still takes the full clamp force. |
| Clamp summation | Several straps add up through the load path to the floor. |
| Declared lower STF | More straps; a declared STF never lowers the clamp force and a declared LC never lowers the anchor bar. |
| Edge margin | A swept range that leaves the block gives no credit. |
| Rotation | Placed sizes and centres of gravity turn with the unit. |
| Multi-stop | A strap across two stops gives no credit. |
| Vans | 3.5 t, ISO 27956 and unknown gross weight give no credit. |
| Compressible | Bags, film and unknown packaging give no credit; cartons require edge protectors. |
| Roof clearance | Too little clearance gives "strap cannot be applied". |
| Forbidden contacts | A strap on a `nothing_on_top` unit or a lying cylinder gives a `strap_placement` error. |
| Bookkeeping | Mode off with straps, anchors on the same side, an inconsistent `x_cm`, a reused anchor, an unknown anchor, an unsorted list, a credited unit that is not placed, a bad rank, a wrong flag: each is rejected by the model with its own message. |
| Too few straps | One strap too few gives `tipping`. |
| Forward tipping | Never credited. |
| Uneven legs | A crate at one rail, legs at 88.6 and 47 degrees: no credit (rule 5a). |
| Bridging along x | A unit bridging two floor stacks: no credit for either block. |
| Short top on a long block | Straps under a short top unit away from the block's centre: no credit. |
| Unusable strap listed | A strap loaded under a later unit, or with anchors too far apart: `strap_placement` error even without a credit. |
| Disclaimer first | A long label never cuts the "not a certification" text of `lashing_required`. |
| Missing rule-set value | No credit; the clamp checks give `load_on_top` and `floor_load` errors. |

**Property invariants.**

- Within the practical limit (rule 7) and with straps of the same legs, removing a listed
  strap never turns a sideways tipping error into a credit. Moving a strap may legitimately
  turn an error into a credit (to the other side of the centre of gravity, for example), and
  an extra, flatter strap may cost a credit, since the stack counts at its flattest leg: both
  are conservative. Removing a strap also lowers the clamp force, so it may remove a crushing
  or floor error; that is correct, not a loophole.
- A `strap_placement` error names exactly the touched units that take nothing on top.
- Monotonicity: the required count never falls when c, fs or a mass rises, and never rises when
  mu, STF or the angle rises. A stricter rule-set value never credits more.
- With the mode off, the findings are the same as for a plan without `securing`.
- Engine against validator:
  - on 1 000 random instances with the mode on, including curtainsiders with random rail
    points, every engine plan has zero validator errors;
  - for every credited stack, the engine's count is at least the validator's.

**Golden scenarios and benchmark.**

- The existing golden scenarios are unchanged.
- New scenarios with the mode on: a curtainsider over 12 t with declared outer-rail points, and
  a row with a gap.
- The benchmark reports both modes, by the criterion of section 8.

**Traceability and review.** Tests carry `req("AR-04")`, `req("AR-05")` and `req("AR-07")`. The
domain-expert agent reviewed this design and reviews the implementation.

### Implementation split

- **P2.86, lashing mode in the domain and the validator:** this ADR, `SecuringOptions`,
  `Strap`, the derived flag, the two codes, the rule-set values, the validator rules and their
  tests. The engine does not change.
- **P2.87, lashing credit in the engine** (depends on P2.86): the credit and the strap records,
  the 1 000-instance property test, the mode-on golden scenarios, and the benchmark with the
  criterion of section 8.
- **P2.88, strap steps in the UI and the PDF:**
  - the mode toggle with its confirmation and the declared STF and LC;
  - "strap here" steps after `after_rank` in the step-by-step view and the 3D view;
  - the guidance text of section 5 in fr, de and en;
  - the strap list and the "valid only with the listed straps" line in the PDF.

## More Information

- Placement that lets the straps hold: strap slots,
  [ADR-0080](0080-centred-strap-slot-placement.md) (P2.89). Since then a sideways-only column
  may stand only in a slot.
- [ADR-0004](0004-independent-validator.md) (independent validator),
  [ADR-0011](0011-shared-data-preparation.md) (mass bands),
  [ADR-0017](0017-tipping-blocking-voids.md) (tipping and blocking; amendment of 2026-12-31),
  [ADR-0067](0067-openings-in-use.md) (operating conditions in the load list),
  [ADR-0075](0075-en-12195-1-source.md) (sources, vans, comparison with the standard),
  [ADR-0078](0078-indicative-strap-count.md) (strap count).
- European Best Practice Guidelines on Cargo Securing for Road Transport (2014); IMO/ILO/UNECE
  CTU Code (2014), Annex 7; EN 12640 (lashing points). All three are secondary to EN 12195-1:2010
  or unverified (R1).
- Specification §5.3, §6.2 (AR-04, AR-05, AR-07), FL-06, MA-05.
- Plan steps: P2.86 (this step), P2.87, P2.88 and P2.90 (the split), P2.89 (placement that lets
  straps hold), P2.30 (securing equipment).
- Amended on 2026-12-31 during P2.87: the engine's rounds instead of per-candidate
  recomputation (section 3, point 2).
- Implemented on 2027-01-01 in P2.88: the build flag is `VITE_LASHING_MODE=pilot` (development
  builds always offer the mode); the PDF part of P2.88 moved to P2.90.
- Implemented on 2027-01-01 in P2.90: the server gate of section 4 is `TLO_LASHING_MODE`
  (`off` by default, `pilot` accepts the mode). Without it the API refuses to store a list in
  the mode and to compute or change a plan from one; a test reads every API module and checks
  that every route which plans or stores a list calls the gate. Plans stored while the mode was
  accepted are refused on every read once it is off (shown as refused and outdated, never
  printed, no free spaces), so that turning it off works as a kill switch (threat T46). The PDF
  lists the straps (number, step, lashing points, tension, why one has no credit), draws them in
  the top view, notes them first at their step and prints the guidance of section 5.
- Amended on 2027-01-01 during P2.90, after the domain review: the tension has a ceiling as well
  as a floor. The far-side indicator shows at least the effective STF and at most
  `max(strap_pretension_max_n, STF)` per leg, the value the clamp force of rule 13 assumes;
  beyond it the goods below carry more than the crushing, load-on-top and floor checks proved.
  The PDF also says which straps to use (labelled to EN 12195-2, at least the rule set's LC and
  the STF), that the listed straps do not replace the other securing hints, and the door rule
  as "a unit unloaded before the units the strap holds". The screens show the same ceiling.
- Amended on 2026-12-31 during P2.86, after the domain review of the implementation: rule 5a
  (uneven legs), rule 4 over every unit of the block, rule 6 by the block's length, every mass
  case and every unit of the stack, unusable listed straps as errors, the clamp with the
  dynamic factor (rule 14), and the restated property.
