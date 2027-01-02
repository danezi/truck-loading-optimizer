---
status: accepted
date: 2027-01-02
---

# 0082 Securing equipment list and anti-slip mats: the user confirms mats are on hand, the plan lists each mat it relies on, and the validator credits mat friction to listed floor units only

## Context and Problem Statement

AR-06 asks the system to recommend anti-slip mats, edge protectors and locking bars. AR-05 asks
for the strap count from EN 12195-1 with configurable friction factors. In the lashing mode
(ADR-0079 to ADR-0081) the friction factor under a floor unit drives the friction lashing count
of its column. On a bare floor it is a low table value, for example 0.2 for planed wood on
plywood. With an anti-slip mat under it, it is at least 0.6 by the manufacturers' data
(rule-set value `securing.anti_slip_mat_min_friction`, secondary source, unverified, R1). A mat
can halve the straps a column needs, or let straps hold a column they cannot hold on a bare
floor.

Today a mat exists only as a vehicle floor material (`FloorMaterial.ANTI_SLIP`), meaning the
whole floor. The two packages do not read it the same way:

- the validator (`tlo_validator.securing._mu`) takes the mat value (0.6) outright on such a
  floor, then a declared floor coefficient where lower;
- the engine (`tlo_engine.strapping.StrapSettings.mu`) takes the lowest table value for the
  unit's underside over every floor class, then the minimum with 0.6 and with the declared
  coefficient. It never counts more than a bare floor (ADR-0081 section 9).

Nothing in a plan tells the crew to lay a mat, and nothing lets a load list on an ordinary floor
use mats under chosen units. A plan whose straps hold only with mat friction must say so, unit
by unit, or it is shown as valid while the crew secures it on a bare floor.

**How does a plan recommend the securing equipment it relies on, starting with anti-slip mats,
so that the engine may count mat friction where the user has mats, the validator credits it
only where the plan says a mat lies, and nothing changes for plans without the input?**

Plan step P2.30 covers the equipment list and anti-slip mats only. Edge protectors follow in
plan step P2.93 and locking bars in P2.94, in the same list. This ADR is decided on the owner's
standing instruction of 2026-12-29 ("always the best option"), taking the conservative option
at each point. The domain-expert agent proposed the rule (its option C), and its verdict is
built in.

## Decision Drivers

- **Safety first (principle 1).** Mat friction is never credited without a mat the crew is told
  to lay, under a unit that stands on the floor. No rule of ADR-0078 to ADR-0081 is relaxed.
- **Independent validation (ADR-0004).** The validator decides from the plan's list and its own
  reading of the geometry. It never imports the engine and never reads an engine-written
  reason text or number to decide.
- **No silent fallbacks (principle 5).** The user confirms that mats are on hand. A missing
  rule-set value is named, never read as a default.
- **Explainability (principle 4).** Each mat has a unit, a reason and a requirement ID. A refusal
  that mats would have avoided says so.
- **Determinism (principle 3).** Same input, same seed, same bytes. Plans without the input stay
  byte-identical (`mode_off_hashes.json`).
- **Decision support (principle 8).** The plan never claims the load is secured or compliant, or
  that 0.6 is verified.
- **Extensible.** The list must take edge protectors (P2.93) and locking bars (P2.94) without a
  new format.

## Considered Options

- **A. Floor material only.** The user declares the vehicle floor `anti_slip` for the trip. No
  per-unit list.
- **B. Input without a list.** `securing.anti_slip_mats` is on; the engine and the validator
  count mat friction for every floor unit. The plan says nothing per unit.
- **C. Input and a listed mat per unit (chosen).** The user confirms mats are on hand. The engine
  counts mat friction only for floor units where it helps and lists each in the plan's new
  `equipment` list. The validator credits mat friction only to the listed floor units.
- **D. Advice only.** Mats are recommended where they would help but never counted.

### Pros and cons of the options

- **A.** Rejected. It says the whole floor is covered, which a crew rarely does. It gives no
  required action per unit, so it does not meet AR-06. It stays available for vehicles whose
  floor really is anti-slip (rule 7).
- **B.** Rejected. The crew does not learn which units need a mat. The validator would credit
  0.6 to units the crew may leave bare.
- **C.**
  - Good, because every credited mat is a named, checkable action for one unit.
  - Good, because the validator can fail a plan whose straps hold only with a mat that is not
    listed (acceptance criterion of P2.30).
  - Good, because the list carries edge protectors and locking bars later.
  - Bad, because it adds a public plan field and two rule-set values with secondary sources
    (R1).
- **D.** Rejected as the only measure: safe, but it gives no reach, and AR-05 asks for
  configurable friction. An advice line for the input off is a follow-up (rule 9).

## Decision Outcome

Chosen option: "**C, input and a listed mat per unit**". A, B and D (as the only measure) are
rejected.

### 1. Input: `securing.anti_slip_mats`

`tlo_domain.load_list.SecuringOptions` gains `anti_slip_mats: Flag = False`: the user confirms
that anti-slip mats are on hand for this load.

- It is accepted only with `top_over_lashing` true. Outside the lashing mode no check of either
  package uses a friction table (the blocking credit of AR-02 uses the vehicle's declared floor
  coefficient only, `tlo_validator.securing._friction`), so a mat would change nothing. A load
  list with mats and without the mode is a validation error ("anti-slip mats are counted only in
  the top-over lashing mode, ADR-0082"), never a silent no-op.
- The blocking credit of AR-02 does not count mats in P2.30.
- The web form and the API take the input where they take the lashing mode. The server gate of
  P2.90 covers it, since it needs the mode.
- Serialised only when true, so that lashing-mode load lists stored before P2.30 keep their
  bytes.

### 2. Plan field: `equipment`

`tlo_domain.plan.LoadPlan` gains `equipment: tuple[EquipmentItem, ...] = ()`, with

| Field | Type | Meaning |
|---|---|---|
| `kind` | `EquipmentKind` (StrEnum) | `anti_slip_mat` in P2.30 |
| `unit_ids` | `tuple[UnitId, ...]`, at least 1 | the units the item serves |
| `reason` | `Text` | short English reason for the crew; informational |
| `requirement` | `Identifier` | `AR-06` |

- **One item per unit for mats**: `unit_ids` holds the floor unit under whose whole footprint
  the mat lies. A locking bar (P2.94) may later name a row of units in one item.
- **Kinds added with their rules.** `edge_protector` and `locking_bar` are added to the enum in
  P2.93 and P2.94, so no plan can carry a kind that no check reads.
- **Bookkeeping invariants** in `LoadPlan` (like `_check_straps`): items sorted by
  (`kind`, loading rank of the first unit, `unit_ids`); no (kind, unit) pair twice; every unit
  placed; `anti_slip_mat` items only when `securing.anti_slip_mats` is true; at most
  `MAX_EQUIPMENT` items (2 000). Whether a mat is legal (on the floor, needed, fits under the
  roof) is decided by the packages, not here.
- **Serialisation.** The key is left out of the JSON when the tuple is empty. `to_json` is a
  plain `model_dump_json`, so without this every stored plan and every mode-off digest would
  change. The field is optional in the OpenAPI schema and the web's Zod schema.
- `reason` and `requirement` are never read by the validator (like the provenance parameter of
  ADR-0081 section 4).

### 3. Friction factors

`mu` below is the factor under one unit in the lashing count. `f_mu` applies to it as today
(the two formula readings of ADR-0078).

| Unit | Engine and validator |
|---|---|
| Resting on another unit | lowest table value for its underside on any floor class (unchanged). Never mat friction |
| On a bare floor, no listed mat | table value for (underside, floor class); row or column minimum when a class is unknown, flagged as assumed in the validator; then the declared floor coefficient where lower (unchanged) |
| On a declared `anti_slip` floor | `min(mat value, declared coefficient)` (rule 7) |
| On the floor with a listed mat | `min(mat value, declared coefficient)`: the mat replaces the table, a declared coefficient lower than 0.6 still caps it (conservative, open point 2) |

"On the floor" is each package's own reading: the engine's `index == 0` of the column, the
validator's own stack reading (`on_floor`). Mats between layers are out of scope.

### 4. Engine

- `StrapSettings` gains `mat_thickness_cm` (set only when the input is on and both rule-set
  values are present) and `on_mat`, the flag `mu` reads for the floor interface.
- For each column it counts, the engine counts the floor interface with the bare value first.
  It uses the mat only when the input is on, the mat value exceeds the bare value, and the count
  with the mat is lower or the column holds only with it. It then lists one `anti_slip_mat` item
  for the floor unit. An unneeded mat is never listed.
- The reason reads, for example, "anti-slip mat under the whole footprint of L0/1: its straps
  are counted with friction 0.6 instead of 0.2 (AR-06)", numbers from the rule set, formatted
  with fixed precision.
- The mat lifts the column (rule 5). A mat that would not fit is not used, and the column is
  counted bare.
- A missing `securing.anti_slip_mat_min_friction` or `securing.anti_slip_mat_thickness_cm` means
  no mat is ever used. The lashing mode itself still runs.
- Cost (OP-01): one more friction count per column that could use a mat.

### 5. Mat thickness

New rule-set value `securing.anti_slip_mat_thickness_cm` in `tlo-defaults.json`:

- `value: 1.0`, direction higher is stricter, bounds 0 to 3 cm, `fixed` policy;
- `source: "Anti-slip mats for road transport are 3 to 10 mm thick (secondary source:
  manufacturers' data sheets; verify); the upper end is taken (ADR-0082, R1)"`, `verified:
  false`.

Both packages judge a column on a listed mat as lifted rigidly by this thickness in z. The
column is the floor unit and every unit resting on it, as in ADR-0081 section 2. The lift is
checked against the height limits it can break: the load-space height and, for a column a
strap is credited to, the strap top clearance (which lies below the roof). The stored positions
stay at z = 0 for the floor unit. The mat is equipment, not a placed unit. Its mass is not
counted (about 1 kg per m², below the rounding of the axle loads).

Narrowed in the implementation (P2.30), conservatively:

- **Door height:** not affected. The unit passes the door before it is set down on the mat.
- **Strap angles and paths:** computed without the lift. The lift raises the strap's top by at
  most 1 cm over the column: the legs get a fraction of a degree steeper, so the unlifted angle
  is the flatter, smaller credit. The clearance check above takes the lift.
- **Tipping:** unchanged. The tipping lever and the centre of gravity height are measured from
  the unit's own bearing face, which the mat lifts together with the column.
- The geometry check of the validator reads the stored positions; a lifted column above a
  height limit is reported by the `equipment` error alone (rule 6).
- **Where the lift would change anything else, no mat at all** (domain review of P2.30):
  - not in a cooled body (reefer, temperature limits, bands or compartments): the lift would
    enter the air gaps under the roof and the evaporators, and ice makes a mat ineffective;
  - not under a stack another stack's unit also rests on: the lift would take that unit's
    support away, and the support checks read the stored positions;
  - not under a strap credited to another column: that strap's path, clearance and touched units
    were laid out without the lift. The engine refuses such a column; the validator reports an
    `equipment` error.
- The push of uneven legs (ADR-0079 rule 5a) changes by the lift over the distance to the
  anchor, about 1 cm in 100 cm or more: below the angle margin both packages subtract.

Rejected: naming the thickness as a risk only. A 1 cm lift can break a ceiling or strap
clearance that fits exactly, and that is a hard geometric constraint.

### 6. Validator

Written independently of the engine (ADR-0004):

- **Credit.** Mat friction counts for a unit only if the input is on, the unit has an
  `anti_slip_mat` item and it stands on the floor in the validator's own reading. Every other
  unit gets bare friction (rule 3). The strap credit, the tipping and the friction lashing
  checks then run as today. A column whose straps hold only with mat friction on an unlisted
  unit fails with the usual `tipping` or lashing error.
- **Hint on such a failure.** Never for a mat the `equipment` check would refuse (missing
  value, cooled body, shared stack, lift into the clearance). If the count with mat friction
  would pass, the error adds: "an
  anti-slip mat under L0/1 (friction at least 0.6) would let the straps hold it; the plan does
  not list one". When the input is off it adds: "; turn on anti-slip mats in the load list if
  you have them". This is the flag the acceptance criterion of P2.30 asks for.
- **Errors (`equipment`, new `ViolationCode`, severity error):**
  - a listed mat under a unit that does not stand on the floor;
  - a listed mat whose lifted column (rule 5) breaks a height limit: the roof, or the strap
    top clearance when a strap is credited to its floor unit;
  - a listed mat while a rule-set value of rule 5 or `anti_slip_mat_min_friction` is missing,
    naming the missing value;
  - a listed mat in a cooled body, under a stack another stack shares, or under a strap credited
    to another stack (rule 5).
  - An `anti_slip_mat` item while the input is off cannot reach the validator, because the
    `LoadPlan` model refuses it (rule 2).
- **Required action (`anti_slip_required`, new `ViolationCode`, severity warning), one per
  listed mat:** "Valid only with an anti-slip mat at most 1 cm thick under the whole footprint
  of L0/1, in one layer on a swept, dry floor, the unit set down on it, not pushed on. Friction
  0.6 is the manufacturer's minimum, taken from a secondary source and not verified. A mat is
  not effective when wet, oily, icy or worn; it settles under the load: re-tension the straps
  after the first kilometres (AR-06)." An undeclared underside on a mat is flagged as assumed:
  manufacturers rate mats on given pairings (wood, steel). Whether their 0.6 is already the
  EN 12195-1 μ to which `f_mu` applies is open (R1, EN 12195-1 is not available to the project).
- **A listed mat that changes nothing** is not an error: the plan stays valid, and the warning
  stays, because the crew was told to lay it.

### 7. Declared anti-slip floor (closes ADR-0081 section 9)

- The validator keeps its reading on a vehicle floor declared `anti_slip`: the mat value, then
  the declared coefficient where lower. No mat is listed there, since the engine never lists one
  that does not exceed the bare value.
- The engine aligns its reading to the same `min(mat value, declared)`. Before, it took the
  lowest table value over all floor classes first (0.2 or 0.15). The engine's friction is read
  only in the lashing mode (`strapping.py`, through `lashing.py`; verified by search in
  `packages/engine/src`), so mode-off plans keep their bytes. Lashing-mode plans on anti-slip
  floors may need fewer straps. The golden `curtainsider-strap-slot` (8 straps listed before,
  4 after) gets new expected metrics in the same PR, with the reason given.
- When a plan on such a floor lists straps, the validator adds one `anti_slip_required` warning
  for the plan, with no unit: "Valid only with an intact, clean, dry anti-slip floor surface
  under every bearing face (declared by the vehicle; not verified)".

### 8. Display

- **Plan page and PDF:** a section "Securing equipment (required actions)" lists each item with
  its units, in the order of the list. P2.93 and P2.94 add their kinds there.
- **Step card, dock card and rental steps:** on a unit with a mat, before the position:
  "First lay an anti-slip mat under the whole footprint (120 × 80 cm)", plus the conditions of
  the warning in short form. The API gives this structured: `instructions.steps[].equipment`, a
  list of kinds, empty by default.
- **Texts:** en, de and fr. The validator's warning text stays English in the French and German
  PDFs after a translated first sentence, as for `lashing_required` (ADR-0081 section 10).
- **Never** "secured", "compliant" or "verified". The AR-07 notice stays.
- The `ui-designer` review and the visual regression screenshots are updated.

### 9. Follow-ups

- **P2.93 Edge protectors** and **P2.94 Locking bars**: new kinds in the same list, each with
  its engine listing and an independent validator check.
- **Advice with the input off:** an info line such as "anti-slip mats would lower the strap
  count to N", computed by the validator. Never counted. Left out of P2.30 to keep the PR small;
  the hint of rule 6 covers the failing case.
- **Mats in the blocking credit (AR-02)** and **mats between layers**: not in P2.30.

### Consequences

- **Good:**
  - AR-06 is met for mats with a checkable, per-unit required action. The validator cannot be
    made to credit a mat the crew was not told to lay.
  - The engine and the validator read an anti-slip floor the same way (ADR-0081 section 9).
  - The list is ready for edge protectors and locking bars.
- **Bad:**
  - Two more unverified values (friction already present, thickness new; R1).
  - A public plan field and API field. The serialisation must leave out the empty list.
  - Lashing-mode plans on anti-slip floors change (fewer straps). They are limited to pilot
    builds and servers (ADR-0079 section 4).
- **Neutral:**
  - Mode-off plans and plans without the input keep their bytes. The rule set keeps its version
    (as in ADR-0081 section 1).

### Confirmation

Tests marked `req("AR-06")` and `req("AR-05")`:

**Domain.** The input is refused without the lashing mode. The list's invariants hold (sorted,
no repeats, placed units, mats only with the input). An empty list and a false input are absent
from the JSON. A plan round-trips byte for byte.

**Engine.**

- A column that needs 4 straps bare and 2 with a mat gets 2 and one mat item.
- A column whose count is the same either way gets no mat.
- With the input off, no item is listed.
- On a declared anti-slip floor, no item is listed and the engine counts 0.6.
- A column that fits bare but not lifted by 1 cm is counted bare.
- With either rule-set value missing, no mat is used.

**Validator.**

- The reference crate credited with a listed mat passes with an `anti_slip_required` warning.
- With the item removed, the plan fails with `tipping` and the mat hint.
- A mat under a stacked unit gives an `equipment` error.
- A lifted column above the strap top clearance gives an `equipment` error.
- A missing value is named.
- The plan-level warning appears on a declared anti-slip floor.

**Property tests** (Hypothesis, random columns on railed vehicles, input on or off):

- The validator never credits mat friction to an unlisted unit. Its count with the plan's list
  equals its count with bare friction for every unlisted unit.
- Removing the listed mats of a plan that needs them makes it invalid, with the mat hint
  (acceptance criterion; example test on the crates of the golden scenario). Not asserted for
  every random plan: the engine's bare count is stricter than the validator's, so a plan may still
  hold without a mat in the validator's reading.
- With the input off, the engine lists no mat.
- A unit resting on another unit never gets mat friction in either package.
- With the mode on and mats on, 300 random instances of the construction gate have zero
  validator errors and a warning for every mat (they are light and rarely need a mat); 60 random
  heavy-crate instances rely on mats, pass, and are refused with the mat hint once their mats
  are removed.

**Golden.** A new scenario `curtainsider-anti-slip-mats` (crates on plywood, mats on) with its
expected straps and mats. `curtainsider-strap-slot` is re-recorded (rule 7).

**Bytes.** `test_mode_off_bytes.py` passes with `mode_off_hashes.json` unchanged.

**Review.** The domain-expert agent reviews the implementation against this ADR and ADR-0078 to
ADR-0081. The `ui-designer` agent reviews the display.

## More Information

- [ADR-0004](0004-independent-validator.md) (independent validator),
  [ADR-0075](0075-en-12195-1-source.md) (sources of unverified values),
  [ADR-0078](0078-indicative-strap-count.md) (friction table, two formula readings),
  [ADR-0079](0079-top-over-lashing-credit.md) (lashing mode),
  [ADR-0081](0081-strap-placement-tolerance.md) (section 9 closed here by rule 7).
- European Best Practice Guidelines on Cargo Securing for Road Transport (2014), on friction
  mats; EN 12195-1:2010, Annex B (friction factors); specification section 5.3 (anti-slip mats,
  mu >= 0.6, secondary source).
- Specification section 6.2 (AR-05, AR-06, AR-07), LO-06, OP-01, OP-05.
- Plan step P2.30; follow-ups P2.93 (edge protectors) and P2.94 (locking bars).
