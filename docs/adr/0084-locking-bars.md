---
status: accepted
date: 2027-01-02
---

# 0084 Locking bars: the plan lists one bar per flush rear face above the void threshold on a vehicle with rails, the validator derives the set, the rail band and the force on its own, and no bar capacity is claimed

## Context and Problem Statement

AR-06 asks the system to recommend anti-slip mats, edge protectors and locking bars. AR-03 asks
it to flag every void above a configurable threshold and to propose airbags, wedges or bars.
ADR-0082 created the plan's securing equipment list with anti-slip mats, ADR-0083 added edge
protectors. Locking bars are the last kind (plan step P2.94).

Today a locking bar exists only as a void hint (`HintKind.LOCKING_BAR`, ADR-0017, ADR-0069
section 4): `tlo_validator.securing._hint` proposes "a locking bar in the rails" for a void to
the rear wall or to a bulkhead face when the vehicle declares `has_rails` **or**
`locking_bar_count > 0`. Four problems:

- **Nothing is listed or checked.** The crew reads a hint per void, not a list of bars with
  their place. A plan edited or imported without the measure looks the same.
- **Voids between units get no bar.** A row with a 60 cm void behind it towards the next row
  gets "wooden bracing" or "repositioning", although a bar in the rails is the usual measure in
  a box body with rails.
- **The height is never checked.** The vehicle declares that it has rails, not where they are
  (`Equipment` has no rail heights). A bar in a rail above a low row, or below the centre of
  gravity of a tall unit that tips, does not block it. Proposing it without the height is an
  assumption (CLAUDE.md principle 5).
- **A bar count without rails is read as a bar.** A bar that does not lock into rails is a
  clamping bar, held by friction against the walls: a different and weaker measure.

No rule set of the project gives the blocking capacity (BC) of a locking bar or of a rail.
Manufacturers rate bars individually on their label; EN 12195-1 and EN 12642 are not available
to the project (R1).

**How does the plan list the locking bars it recommends, so that the crew knows where and at
which height to set each, the validator can fail a plan that leaves one out, and no bar is
credited with a capacity nobody stated?**

This ADR is decided on the owner's standing instruction of 2026-12-29 ("always the best
option"), taking the conservative option at each point. The domain-expert agent reviewed the
rule before this ADR was written; its eleven findings are built in (sections 3 to 8), including
one deliberate deviation from the plan step text (section 3, "held").

## Decision Drivers

- **Safety first (principle 1).** A bar gives no blocking credit to any check. It never
  replaces a wall, a strap or a blocking chain, and no text says the row is "held" or
  "secured".
- **No silent fallbacks (principle 5).** Rail heights are declared or flagged as unknown, never
  guessed. A missing rule-set value is named.
- **Independent validation (ADR-0004).** The validator derives the bars, their rail band and
  their force from its own geometry. It reads from the plan only which units each listed bar
  bears on and for which load state.
- **No false failures between the two implementations.** Coverage is checked per unit, not per
  grouping, so that a different but valid grouping is never an error.
- **Explainability (principle 4).** Each bar names its units, its height band, the force it
  must take and the requirement IDs.
- **Determinism and bytes (principle 3).** Plans on vehicles without rails keep their bytes
  (`mode_off_hashes.json`; no golden scenario and no seeded instance declares rails).
- **Decision support (principle 8).** The bar's rating and the rail are checked by a trained
  person (AR-07).
- **One reviewable pull request.** The rule is split into plan steps (section 10).

## Considered Options

Listing:

- **A. Hint only.** Keep the void hint, fix its trigger, list nothing.
- **B. One item per unit.** Each unit with a void behind it gets its own bar item.
- **C. One item per bar, naming the units whose flush rear faces it bears on; geometry derived
  (chosen).**
- **D. One item per bar with its geometry stored** (x, rail height, force) in the plan.

Rail heights:

- **R1. A default rail height** when the vehicle says `has_rails`.
- **R2. An optional list of declared rail heights; without it, a conditional bar with its
  height band and a data flag (chosen).**
- **R3. No bar without declared heights.**

### Pros and cons of the options

- **A.** Rejected. It does not meet AR-06 or the deliverable of P2.94 (engine listing and an
  independent check).
- **B.** Rejected. A bar spans the width and bears on every flush unit of the row: one item per
  unit lists the same physical bar several times and misleads the count against
  `locking_bar_count`.
- **C.**
  - Good, because one item is one physical bar: the crew list and the count match.
  - Good, because the plan stores nothing the validator could disagree with except the units
    and the load state: the position, the band and the force are derived by both packages.
  - Bad, because the display needs the validator's derivation through the API (as the purpose
    of ADR-0083 section 6 does).
- **D.** Rejected. Stored geometry duplicates what both packages derive and adds fields that
  can disagree; a stored force would read as a rating.
- **R1.** Rejected. An assumed height is a guess (principle 5); rails in box bodies sit at
  various heights and a guessed rail above a low row blocks nothing.
- **R2.** Good, because a vehicle with declared heights gets a concrete rail, and one without
  still gets the measure with its exact condition ("if a rail lies between 15 and 105 cm"),
  flagged. Bad, because it adds a vehicle field.
- **R3.** Rejected. Every existing vehicle with rails would lose the measure the hint gives
  today.

## Decision Outcome

Chosen option: "**C, one item per bar, geometry derived**", with "**R2, optional rail heights
with a conditional bar**" for the rail heights.

### 1. Vehicle data (FL-06)

`tlo_domain.vehicle.Equipment` gains `rail_heights_cm: tuple[PositiveCm, ...] = ()`: the heights
above the floor of the horizontal rails (tracks) that run along both side walls over the whole
load length and take locking bars. Left out of the JSON when empty, so that stored vehicles and
plans keep their bytes.

- Strictly ascending, each at most the interior height, at most 20 entries.
- Accepted only with `has_rails` true ("rail heights without rails" is a validation error).
- Vertical rails (posts with holes at discrete x) cannot be declared here: they fix the bar's
  position along the length. A vehicle that has only those must not declare heights (open
  section 11).

`has_rails` is the trigger (section 3). `locking_bar_count` is how many bars are on board; it is
compared with the bars in use (section 6), it never triggers a bar on its own. A count without
rails means clamping bars, which are not listed (their hold depends on wall friction, no
source): the void keeps its timber bracing or direct lashing hint.

### 2. Plan field

`tlo_domain.plan.EquipmentKind` gains `locking_bar`. `EquipmentItem.unit_ids` names the units
whose rear faces the bar bears on (at most 500), sorted by loading rank without repeats. A bar
takes no `straps` and no `purpose`. No other field in P2.94. P2.95 adds `stop_id` (section 9).

Bookkeeping invariants in `LoadPlan` (the packages decide whether a bar is needed or fits):

- a `locking_bar` item only when the vehicle declares `has_rails`;
- each (kind, unit) at most once: in the full load a unit is behind one bar at most;
- the list stays sorted by (kind, loading rank of the first unit, units), as in ADR-0082 rule 2;
- `MAX_EQUIPMENT` rises from 20 000 to 30 000: at most one mat, one edge protector and one bar
  item per unit, with `MAX_UNITS` = 10 000.

### 3. When a bar is listed (trigger)

Read in one load state: the full load in P2.94, each state after a stop in P2.95 (section 9).
Lengths in cm, `t` the validator's geometric tolerance.

1. **Vehicle.** `has_rails` is true. Otherwise no bar (section 7 gives the fallback).
2. **Candidate unit.** A placed unit with a void towards the doors (rearward, +x) larger than
   `stowage.max_gap_cm` (+ `t`), to the next unit facing it, to the rear wall or to a bulkhead's
   front face, as `find_gaps` measures it. A void at the threshold gets no bar. A lying cylinder
   that rolls along x is no candidate: it gets chocks (ADR-0017).
3. **Held.** The conservative reading of the step's "not already held": a unit counts as held
   rearward only by contact (a unit or a rigid rear wall within `max_gap_cm` whose capacity
   covers the chain, AR-02) or by direct lashing. Both mean that no void above the threshold
   lies behind it, so a candidate is never held. **A top-over strap does not exempt a row**: the
   straps of ADR-0079 are credited against sideways tipping, and a friction lashing count is not
   a rear stop. The acceptance test "row held by a strap" therefore asserts that the bar **is
   still listed**. This deviates from the plan step text; the plan step is reworded in the same
   PR.
4. **Flush face.** The bar stands at the rearmost rear face `x_bar` of a group of candidates.
   Only candidates whose rear face lies within `max_gap_cm` before `x_bar` are in the bar's
   group; a recessed unit further forward keeps its void warning. Groups are formed greedily
   from the rearmost rear face forwards, deterministically (ties by loading rank, then id).
5. **Height band.** With `s` half the bar's section, a bar at rail height `h` bears on a unit
   only if `z_low + s <= h <= z_top - s`. The rail must also lie at or above the centre of
   gravity `h_G` of **every** unit of the bar, not only of the units that can tip rearward on
   their own (decided during implementation: a conservative simplification of the tipping rule
   of ADR-0017; it needs no tipping computation, so the engine and the validator derive the
   same band, and it only narrows the band of squat units that could not tip anyway). The
   bar's band is the intersection over its units. Units are added to a group from the floor up
   (lowest `z_low`, then highest `z_top`, then rank) while the band stays non-empty and, with
   declared rail heights, still contains a declared rail (so a tall or low neighbour never costs
   the others the rail they share; decided after review); an upper tier above the band is not
   blocked and keeps its void warning. A centre of gravity that is not declared is taken at
   mid-height (DM-03) and the required action says so, with "set the bar at the upper end of
   the band". A group names at most 500 units (the limit of an equipment item); the rest form
   the next group, in the engine and the validator alike. The crew texts (step card, dock card,
   rental steps) carry the same flag: "use the highest rail in the band".
6. **Rail.** With declared `rail_heights_cm`, the band must contain a declared rail; the crew is
   told the highest one in the band. Without declared heights the bar is listed conditionally
   ("if a rail lies between `a` and `b` cm above the floor; otherwise timber bracing") and
   flagged as unchecked data (DM-03). A row whose band lies below the lowest declared rail, or
   contains none, gets no bar: chocks for a rolling unit, timber bracing at the rear wall,
   direct lashing at a bulkhead, the size bands of ADR-0017 between units.
7. **Fit.** The bar needs a void at least its section deep, and the full-width slab from
   `x_bar` to `x_bar` plus the section, over the band's heights, must be free of every unit of
   the state, every bulkhead and every forbidden zone (a wheel arch or a door clearance
   interrupts the rail; decided after review). The section is a new optional rule-set value `securing.locking_bar_section_cm`
   (higher is stricter). It is **not** put into `tlo-defaults.json` until it has a source (R1).
   Without it, a bar is listed only where every unit's void exceeds
   `stowage.void_dunnage_bag_max_cm`, and `s` is taken as half that value (conservative: a
   narrower band). Without either value no bar is listed and the void message names the missing
   values.

### 4. Force the bar must take (AR-02 applied to the bar, no capacity)

The bar is the end of a contact chain, like a wall in `tlo_validator.securing._wall_loads`. Its
load is the bar's units, every unit whose rearward contact chain ends at one of them, and
every unit resting on those (the closure of `_face_load`):

`F_req = g x sum(m_high) x max(0, c_rear - mu x f_mu x c_z)`

with `c_rear = accelerations.rearward_g`; friction counts only when the floor's declared
coefficient, `f_mu` and `c_z` are all known (`_friction`). Shown in daN.

- **No capacity is claimed.** There is no sourced `locking_bar_capacity_n`; none is added. The
  text reads: "at least one bar; the rated blocking capacity (BC) on the labels of the bars set
  here must add up to at least F daN; check the rail's rating". Never "held".
- **Missing coefficient:** "the force cannot be sized: the rule set lacks
  accelerations.rearward_g (DM-03)". The bar is still listed.
- The force gives no credit to any other check. Tipping, wall forces and voids are judged as
  without the bar.

### 5. Engine

A new pure module `tlo_engine.bars` derives the bars from the final placements with the rules of
section 3, written independently of the validator (ADR-0004). It is called for every plan
(not only in the lashing mode) by the construction, by a recompute and by a fill. A fill
recomputes the bars from the new geometry instead of keeping them: a new unit can fill a void
or stand in a bar's slab. The mats and edge protectors are kept as in ADR-0082 and ADR-0083.
The bars are merged into the equipment list in its sort order.

The reason reads, for example, "locking bar behind L0/1 and L0/2 at 480 cm from the headboard,
in a rail between 15 and 95 cm: a 60 cm void towards the doors (AR-06, AR-03)". Cost (OP-01):
one pass over the rearward voids per state, with the grid of `_facing_lists`.

Vehicles without rails get no bar item, so mode-off plans keep their bytes.

### 6. Validator

A new module `tlo_validator.bars`, called from `check_securing`. It reuses the chain, gap and
slab helpers of `tlo_validator.securing`; `check_securing` imports it inside the function to
avoid an import cycle.

- **Derivation.** `required_locking_bars(plan, rules)` returns the validator's bars per load
  state: units, `x_bar`, band, declared rails in the band, force, and the spreader-board flag.
  The API reads it for the display (section 8).
- **Missing bar (`equipment` error).** A unit in a derived bar is named by no listed
  `locking_bar` item: "no locking bar listed behind L0/1: a 60 cm void towards the doors on a
  vehicle with rails (AR-06, AR-03)". Coverage is per unit: any valid listed bar naming it
  covers it, whatever the grouping.
- **Invalid listed bar (`equipment` error).** A listed bar whose units are not flush (rear
  faces more than `max_gap_cm` apart), have no common band, have no declared rail in it, lack
  the void the section needs, or whose slab holds a unit; or a listed bar while the section
  fallback values are missing (named).
- **Not errors:** a valid bar on a unit the validator does not require (for example, one
  further forward than needed). The listed reason is never read.
- **Required action (`locking_bar_required`, new `ViolationCode`, severity warning, AR-06,
  AR-03 and AR-07), one per listed bar:** "Set a locking bar in the side-wall rails at
  95 cm (the highest rail between 15 and 95 cm), against the rear faces of L0/1 and L0/2, after
  step 7: inserted fully at both ends and locked, with no play. It must take 412 daN: the rated
  blocking capacity (BC) on the labels of the bars set here must add up to at least that; check
  the rail's rating. No capacity is claimed by this plan. [Cartons: put a spreader board
  between the bar and the rear faces.] Re-check after the first kilometres (AR-06, AR-03,
  AR-07)." With undeclared heights the rail clause reads "in a rail between 15 and 95 cm, if
  there is one (rail heights not declared, DM-03); otherwise timber bracing".
- **Spreader board.** Required in the text when a unit of the bar has the packaging purpose of
  ADR-0083 rule 3 (cartons, film, no, unknown or other packaging, or medium, high or undeclared
  fragility), and for a cylinder (no purpose: a line load on a curved face).
- **Texts.** The band is printed rounded inwards (to 0.1 cm when whole cm would invert it) and
  the force rounded up; a message names at most five units and counts the rest, or counts them
  all when long identifiers would exceed the 1000 characters of a finding. The force is the
  total for the position: "together, the bars set here must take F daN … if one bar is rated
  lower, set more bars in other rails at this position or lash the row directly".
- **Bars on board (warning, `locking_bar_required`, no unit).** When the bar positions in use
  exceed `locking_bar_count`: "the plan sets locking bars at N positions; the vehicle declares
  M: bring at least N - M more". With a count of 0: "no locking bars declared on board: bring at
  least N, one per position". Counted per position: a position whose force exceeds one bar's
  rating needs more. Never an error: the count is equipment data, not geometry.
- The `void` warnings stay for every void. The message of a void covered by a listed bar points
  to it; every other void keeps its fallback (section 7). The bar is a measure for the void,
  not a reason to drop the warning.
- `locking_bar_required` joins `REQUIRED_ACTION_CODES`: the screens and the PDF never hide it.

### 7. The void hint (`securing._hint`, ADR-0017 and ADR-0069 section 4 amended)

- `HintKind.LOCKING_BAR` is given only for a rearward void whose unit is in a bar the validator
  derives. `locking_bar_count` alone no longer gives it.
- Rear wall void without a bar: `TIMBER_BRACING` (or `LASH_DIRECTLY` when the rear is not
  rigid). Bulkhead front face without a bar: `LASH_DIRECTLY`. Between units: the size bands.
  "As listed in the securing equipment" is said only for a rearward void of a unit that a
  valid listed bar names (never for a forward void to a bulkhead's back face).
  On a vehicle with rails the message adds why no bar is proposed: "below the lowest rail",
  "no rail in its height band", "no room for the bar", "too small for a bar", or the missing
  values. Without rails nothing is added: no bar is ever possible there, and the same reason
  on every void would only hide the measure (decided during implementation).
- The bulkhead's back face (a forward void) and the headboard are out of scope (follow-up,
  section 10): their hints stay as today, with `has_rails` alone as the bar condition.

### 8. Display

- **API.** `instructions.locking_bars`: one entry per listed bar in the list's order, from the
  validator's derivation: number, `after_step` (the highest loading rank of its units), unit
  `unit_ids` and their `steps`, `x_cm`, band (`low_cm`, `high_cm`), `rail_cm` (the highest
  declared rail in the band, or `None` with heights undeclared), `force_n` (or `None` when it
  cannot be sized), `spreader_board` and `problem` (why the validator cannot use the listed bar;
  such a plan is refused, so only a read without a rule set shows it).
  `instructions.steps[].locking_bars` gives the numbers set after that step. The mats stay in
  `steps[].equipment`; the bars are not repeated there.
- **Terminology.** German "Sperrbalken" (a bar locked into the rails), never "Sperrstange",
  which in practice also names the telescopic clamping bar held by wall friction that
  section 1 excludes; French "barre de blocage" (the specification's "barre d'arrimage").
- **Rental steps:** in plain words, at the bar's own step only: the position, the rail height
  (or the band with "if there is no rail there, do not drive"), a flat board where one is
  needed, and "together, the bars here must be rated for at least N kg: check the label"
  (N = F / g, rounded up). The `locking_bar_required` finding is not repeated at the bar's
  earlier units.
- **Step card, dock card, rental steps:** after the step, "Set locking bar N at 95 cm behind
  steps 6 and 7", with the conditions in short form (inserted and locked, spreader board, the
  force in daN, rating to check).
- **Plan page and PDF:** the "Securing equipment (required actions)" section lists each bar:
  units, height or band, position from the headboard, after which step, force in daN. The band
  is printed rounded inwards and the force rounded up, so the text never grants more than the
  check allowed. The PDF step note of the bar's last unit says "then set locking bar N".
- **Texts:** en, de and fr. The validator's message stays English in the French and German PDFs
  after a translated first sentence, as for the other required actions (ADR-0081 section 10).
  Never "held", "secured" or "compliant". The AR-07 notice stays.
- The `ui-designer` review and the visual regression screenshots are updated.

### 9. After each stop (plan step P2.95, decided here)

- **Load states.** The full load, then the load left after each stop, as `tlo_validator.axles`
  builds them (RE-01); the engine builds its own. Units without a stop stay on board.
- **Listed bars.** In each state after a stop the rules of section 3 run on the remaining
  units. A bar is listed for that state only when it is **new or changed** against the state
  before (another `x_bar`, band or unit set), which covers the new rear face of the remaining
  load and any void opened inside it.
- **Plan field.** `EquipmentItem.stop_id: Identifier | None`, left out of the JSON when `None`
  (set during loading), only on bars; it names a stop of the load list, and every unit of the
  item remains after that stop. The uniqueness key of bars becomes (kind, stop, unit), the sort
  key (kind, stop sequence with loading first, loading rank, units), so existing lists keep
  their order. If a plan would exceed `MAX_EQUIPMENT`, the engine raises a typed error; it never
  drops a bar silently.
- **Crew text.** "After unloading at stop S: set a locking bar ...", and for every bar: "a bar
  taken out to unload goes back in its place before driving on".
- **Voids after a stop.** The new or changed rearward voids of each state are `void` warnings
  tagged "after stop S" for every vehicle, with the fallback of section 7 where no bar is
  listed. They are findings only, not step hints. Golden expected metrics with stops are
  updated in that PR, with the reason.
- **Bars on board.** The peak of section 6 is taken over all states.

Decided during implementation (P2.95):

- **Coverage per state.** The validator does not compare "new or changed" sets between the
  engine and itself. In every state, each unit of a derived bar must be named by a valid bar
  **in place**: one listed for that state, or one listed for an earlier state whose units are
  all still on board. Taking units out never narrows a valid bar's void, band or slab (a void
  only grows, the slab only empties, band and flush faces depend on the bar's own units), so a
  bar in place stays valid without being read again. A bar listed for a stop is read on the load
  left then. A bar listed for a stop after which no load state follows (no unit is unloaded
  there) is an `equipment` error.
- **Replacement.** A bar stops being in place when one of its units is unloaded, or when a bar
  listed for a later state takes its position: the same `x_bar` within the geometric tolerance,
  an overlapping band and a unit set that contains the old one (position and band follow from
  the units). The engine keys its carried bars the same way, so a bar is listed again only when
  it is new or changed.
- **Plan checks.** `LoadPlan` rejects `stop_id` on mats and edge protectors, a stop that is not
  in the load list and a unit unloaded at or before that stop. The equipment check now runs
  after the load list is expanded, so it can read each unit's stop.
- **Fate of each bar.** Read per bar, not per plan (`LockingBarOut.put_back`, `ended_at`,
  `replaced_by`): a bar still in place when the truck drives on after a stop "goes back in the
  same rail and position, against the rear faces, with no play, before driving on"; a bar whose
  units are unloaded at stop S is "no longer needed after unloading at stop S: stow it secured";
  a bar taken over by a later one says "after unloading at stop S, locking bar N replaces it at
  this position". A plan whose stops unload everything at once gets no such sentence.
- **Voids after a stop.** In every state the voids are measured in all directions (towards the
  doors, the headboard and both walls). A void is new or changed when its unit had no void above
  `max_gap_cm` in that direction in the state before, or its size differs by more than the
  geometric tolerance. The message starts "after stop S:" and adds RE-01; a rearward void names
  the bar of that state or the fallback of section 7.
- **Bounded cost.** Both packages stream the states (one at a time, never all in memory). If the
  units left on board summed over all stop states exceed `MAX_STOP_STATE_UNITS` (200,000), the
  engine lists the loading bars only, and the validator answers with an `equipment` error when
  the vehicle has rails ("split the list") or a `void` warning that the voids after each stop are
  not checked. Neither package skips a check silently.
- **Display.** `LockingBarOut.stop_id` names the stop. A bar after a stop is never a loading
  step: the step cards and the PDF step notes leave it out; the plan page and the PDF equipment
  list say "after unloading at stop S" with the stop's name (else its sequence), and a problem
  line names its stop too. A per-stop "before driving on" block for the crew is plan step P2.98. Rental lists have no stops, so the rental steps never
  meet such a bar.
- **Engine limit.** `tlo_engine.bars.EquipmentLimitError` (a `ValueError`) is raised before a
  list beyond `MAX_EQUIPMENT` is built.
- **Golden scenario.** `box-body-locking-bars-stops` (three stops, rails at 30, 60, 90 and
  120 cm) records bars after stops S1 and S2 and the voids they open. The expected metrics of
  the other scenarios keep their codes: they record codes, not counts, and `void` was already
  present where stops exist.

### 10. Split into plan steps

- **P2.94 (core, this ADR's first PR):** sections 1 to 8 on the full load. Its acceptance
  criterion "rear gap after each stop" moves to P2.95; "row held by a strap" now asserts that
  the bar is still listed (section 3).
- **P2.95 Locking bars after each stop:** section 9.
- **P2.96 Rail heights in the vehicle editor:** the input for `rail_heights_cm` in the fleet
  form (fr, de, en) and the web's Zod schema. Until then the field comes through the API and
  imports, and vehicles with `has_rails` get conditional bars.
- **Follow-up, not numbered yet:** bars or bracing against a forward void at the headboard and
  at a bulkhead's back face.

### 11. Questions decided on the standing instruction

- **Section value (`securing.locking_bar_section_cm`):** left without a default until a source
  is found (R1, carried to the Phase 2 gate report); the fallback of section 3 rule 7 applies.
- **Vertical rails** (posts with holes at fixed x): not modelled; a follow-up when a vehicle
  needs it.
- **Body types:** the only condition is the declared `has_rails`; no body-type filter is added.
- **Split:** P2.94, P2.95 and P2.96 as in section 10, with P2.94's text and acceptance criteria
  reworded in its start commit.

### Consequences

- **Good:**
  - AR-06 is met for locking bars and AR-03's "bars" get a checkable, listed measure with its
    place, height and force. The validator cannot be made to accept an incomplete bar list.
  - The bar condition no longer counts clamping bars or guesses rail heights.
  - No capacity is claimed: the crew is told the force and checks the rating.
- **Bad:**
  - A vehicle field, a plan kind, a violation code, an API field and a rule-set value without a
    default (R1).
  - The hint changes for vehicles that declare `locking_bar_count > 0` without rails (timber
    bracing instead of a bar) and for bulkhead voids on railed vehicles where no bar fits.
    Tests of those hints are updated.
  - Without a sourced section value, voids up to `void_dunnage_bag_max_cm` (30 cm by default)
    get a dunnage bag rather than a bar, and the band is narrower by that margin.
- **Neutral:**
  - Plans on vehicles without rails keep their bytes. The rule set keeps its version (the new
    value is absent).

### Confirmation

Tests marked `req("AR-06")` and `req("AR-03")`:

**Domain.** `rail_heights_cm` refused without `has_rails`, unsorted, repeated or above the
interior height; absent from the JSON when empty. A `locking_bar` item refused without rails,
with straps or a purpose, or with unsorted units; (kind, unit) once; `MAX_EQUIPMENT` 30 000.
A plan round-trips byte for byte.

**Property tests** (Hypothesis, random rows on railed box bodies, with and without declared
heights), the trigger of the acceptance criterion:

- **No rails:** no `locking_bar` item, whatever the voids and `locking_bar_count`.
- **Gap at the threshold:** a void of exactly `max_gap_cm` gives no bar; just above it, a bar
  (with the section rule satisfied).
- **Row below the rail:** a row whose band lies below the lowest declared rail gets no bar, and
  its void keeps the timber bracing hint (chocks for a lying cylinder).
- **Row held by a strap** (lashing mode, credited straps): the bar is still listed.
- The engine's bars cover the validator's required units in every instance; removing any bar a
  unit needs gives an `equipment` error; a unit put into a bar's slab gives an `equipment`
  error.

**Examples.** A tall unit that tips rearward gets a band starting at its centre of gravity; an
upper tier above the band is left out and keeps its void warning; a recessed unit more than
`max_gap_cm` forward is left out; cartons get the spreader board; a chain of three units in
contact in front of the bar is summed in the force; without `rearward_g` the force "cannot be
sized"; undeclared heights give the conditional text and the DM-03 flag; `locking_bar_count`
0 gives "bring N"; a count below the peak gives the warning; without the section value and
without `void_dunnage_bag_max_cm` no bar is listed and the message names both.

**Bytes.** `test_mode_off_bytes.py` passes with `mode_off_hashes.json` unchanged.

**Review.** The domain-expert agent reviews the implementation against this ADR; the
`ui-designer` agent reviews the display.

## More Information

- [ADR-0004](0004-independent-validator.md) (independent validator),
  [ADR-0017](0017-tipping-blocking-voids.md) (voids and hints, amended by section 7),
  [ADR-0069](0069-cooling-and-bulkhead-mass-per-compartment.md) (bulkhead voids, section 4
  amended by section 7), [ADR-0079](0079-top-over-lashing-credit.md) (straps, not a rear stop),
  [ADR-0082](0082-securing-equipment-and-anti-slip-mats.md) (equipment list),
  [ADR-0083](0083-edge-protectors.md) (packaging purpose reused for the spreader board).
- Requirements: AR-06, AR-03, AR-02, AR-07, FL-06, RE-01 (after each stop), DM-03.
- Sources to verify (R1): European Best Practice Guidelines on Cargo Securing for Road Transport
  (2014), blocking with locking bars and rails; EN 12195-1:2010 (blocking forces); EN 12642
  (body strength). None is available to the project; no value of this ADR comes from them.
- Plan steps P2.94, P2.95, P2.96.
