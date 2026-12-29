---
status: accepted
date: 2026-12-29
---

# 0066 Dismountable objects: taken apart only when the assembled form can never be loaded, every part or none

## Context and Problem Statement

Plan step P2.40 implements LI-05: "objects that can be dismantled (bed, wardrobe, table)". A
line can already declare its dismantled form (`LoadLine.dismantled_parts`), `LoadList.expand`
expands it into the parts `line/n/p/m`, and `fill` (RP-03) proposes the dismantled form of an
item as a minimal change. The engine never decided on its own to take an object apart, and
nothing stopped a plan from loading only some parts of an object.

The questions are: when the engine may take an object apart, what happens when only some parts
fit, and how the validator sees a partly loaded object without engine code (ADR-0004).

## Decision Drivers

- Safety first (CLAUDE.md 2.1): a part must never lift a hard rule the object has (DM-03), and
  the payload must not be understated.
- Dismantling is customer work with a risk of damage: never a way to gain fill rate.
- A partly loaded object misleads: a bed without its frame is not a bed.
- Independent validation (ADR-0004), pure and deterministic packages (ADR-0005).
- Explainability (OP-06): each dismantled line and each left-out part gets its reason.
- Additive public changes (ADR-0052).

## Considered Options

When to take an object apart:

- **D1.** Only when the assembled form fails the static fit and every part passes it.
- **D2.** Also when space runs out (the assembled form would fit an empty vehicle).

A partly loaded object:

- **P1.** The engine enforces all or none by rebuilding without the incomplete object's parts.
- **P2.** A warning only.
- **P3.** Remove the placed parts from the finished plan.

Scope:

- **S1.** Off by default in `build_plan`, on in the API's single-vehicle planner.
- **S2.** On everywhere.

### Pros and cons of the rejected options

- **D2.** Good, because more objects travel. Bad, because it asks the customer for work and
  risks damage to gain space; it stays the RP-03 minimal-change proposal in `fill.py`.
- **P2.** Good, because simple. Bad, because the engine would knowingly return a misleading
  plan. Kept as the validator's check (see section 3).
- **P3.** Good, because one build. Bad, because removing a part can leave goods above it
  unsupported: it breaks the support invariants.
- **S2.** Good, because one behaviour. Bad, because the fleet split (`fleet.py`) and rental
  (`rental.py`) map units by their assembled ids; deferred until they handle parts.

## Decision Outcome

Chosen option: "D1" with "P1" and "S1", because the engine takes an object apart only when there
is no other way to load it, never ships an incomplete object, and the modules that cannot yet
handle parts keep their behaviour.

### 1. When a line is taken apart (`tlo_engine.construct.dismantling_needed`)

A line is taken apart when all hold:

- it has a dismantled form and no loading direction (MA-08, ADR-0065);
- its assembled form fails `geometry.static_fit`: larger than the cargo space in every allowed
  rotation, or no rotation inside passes an opening, wall or roof (ADR-0061);
- every part passes `static_fit`;
- the parts are not lighter than the object beyond max(1 kg, 2 %), the tolerance of the SA-05
  data-quality check;
- every part is as strict as the object (`_as_strict`, DM-03): the same dangerous goods when
  the object has any, a temperature range inside the object's, a superset of its content
  categories and content flags, a fragility not lower (unknown counts as high), and every
  effective handling restriction of the object except "this way up" when the object declares
  it for its shape (`orientation.this_side_up`): a bed frame is upright only assembled. "This
  way up" from a handling override or derived from the contents (liquids, for example) stays
  and every part must keep it.

The dangerous-goods rule is deliberately conservative: an object with dangerous goods (an
e-bike with its battery) is taken apart only when every part carries the same entries, even
though in reality the battery travels in one part. The customer can declare the parts
separately as their own lines. Stacking limits and packaging strength belong to each part:
the parts are checked by the normal rules as goods of their own.

The parts may weigh more than the object; they are never accepted lighter, because the
payload and axle loads would be understated (SA-05). The data-quality message says so.

Otherwise the object stays assembled and is left out as too large. The fit is static: it does
not depend on what else is on board.

### 2. Engine (`tlo_engine`)

- `build_plan(..., dismantle: bool = False)`. When on, the plan records the lines in
  `LoadPlan.dismantled_lines`, and `dismantling_notices` adds one `dismantling_needed` warning
  per line with the reason.
- All or none: an object `line/n` with only some parts placed makes the engine build the plan
  again without all that object's parts; each part is unplaced with the reason of the first
  missing part and the detail "object X incomplete: part Y not loaded (reason); all its parts
  are left out (LI-05)". Parts are never pulled from under other goods. Each round leaves out
  at least one object, so the loop ends. All or none is how the engine reads "loads the parts
  together".
- Reproducibility (ADR-0005): only the first round runs on the clock. Later rounds replay the
  number of starts and iterations the first round used, with the bulkhead layout it chose and
  no time budget, so the result does not depend on the machine's speed. The plan's provenance
  records `dismantle_rounds` when more than one round ran.
- The `dismantling_needed` notice of an object left out entirely says that none of its parts
  is loaded in this plan.
- `recompute`: lines added since the previous plan that need it are taken apart with a notice;
  previously dismantled lines stay apart only while `dismantle_safe` still holds (the user may
  have edited the parts or removed the dismantled form); notices of lines no longer dismantled
  are dropped.
- `fill` (RP-03): the dismantled form is proposed only when `dismantle_safe` holds. A plan
  whose objects were taken apart because they need it can still get the larger-vehicle
  proposal; candidates are compared object by object (`line/n`), because the same object has
  other unit ids assembled and in parts. No larger vehicle is proposed when a line was taken
  apart only for space (the RP-03 proposal).
  Recompute keeps the user's placements and does not enforce all or none; the validator warns.

### 3. Validator (`tlo_validator.objects.check_objects`)

- `ViolationCode.PARTIAL_OBJECT` (LI-05), a warning, not in `HARD_CONSTRAINT_CODES`: a
  partly loaded object is no safety violation, but the customer must not believe it complete.
- Read from the plan's `dismantled_lines` and the unit ids alone, no engine code (ADR-0004);
  one warning per object, naming the parts left behind. Wired into the API check and the
  golden runner.
- `ViolationCode.DISMANTLED_PARTS` (LI-05, DM-03, SA-05), an error in `HARD_CONSTRAINT_CODES`:
  a dismantled line whose parts weigh less than the object beyond the tolerance, or a part
  that drops dangerous goods, a temperature range, content tags, moisture sensitivity,
  fragility or a handling restriction of the object. The validator implements these
  comparisons on its own.

### 4. API

`Planner.build` (`services/api/src/tlo_api/planning.py`) calls `build_plan` with
`dismantle=True`. The fleet split and rental keep the assembled form.

| Code or field | Kind | Requirements |
| --- | --- | --- |
| `build_plan(dismantle=...)` | engine parameter, default `False` | LI-05 |
| `ViolationCode.DISMANTLING_NEEDED` (engine notice) | warning | LI-05 |
| `ViolationCode.PARTIAL_OBJECT` | warning | LI-05 |
| `ViolationCode.DISMANTLED_PARTS` | error (hard) | LI-05, DM-03, SA-05 |
| `PlanProvenance` parameter `dismantle_rounds` | integer, only when > 1 | LI-05 |

The fr, de and en texts follow. The change is additive (ADR-0052).

### 5. Deferred

- Compartment lengths from movable bulkheads (ADR-0062): the fit uses the whole cargo space.
- Fleet split and rental do not take objects apart yet (option S2); an object that only fits
  dismantled is left out there as too large. Recorded as a Phase 2 gate risk.
- A vehicle too full for an object that would fit empty still gets the RP-03 proposal only.

### Consequences

- Good, because an object that can never travel assembled is loaded in parts without a manual
  step, with a notice telling the customer to take it apart.
- Good, because a part never drops a safety attribute or understates the payload.
- Good, because no plan from the engine contains an incomplete object, and the validator
  re-checks it on its own.
- Bad, because all or none can leave out parts that would have fit, and the rebuild rounds
  cost computing time.
- Neutral: a recomputed plan may contain a partial object; it carries a `partial_object`
  warning.

### Confirmation

- Engine tests (`packages/engine/tests/test_dismantling.py`, LI-05): an object too long for
  the van or passing no door is taken apart with its notice; one that fits assembled never is;
  parts that would hide a rule or drop a temperature range keep the object whole; all or none;
  nothing taken apart without the flag; a line added on recompute; and a Hypothesis property:
  objects are taken apart only when needed and never split.
- Validator tests (`packages/validator/tests/test_objects.py`, LI-05): a partly loaded object
  is a warning naming the missing parts, whole and absent objects are fine, and a Hypothesis
  property: exactly the partly loaded objects are reported; parts too light or dropping an
  attribute are a `dismantled_parts` error.
- Golden scenario `tests/scenarios/removal-dismantled.json`: a bed and a wardrobe that only
  fit taken apart are loaded with every part.

## More Information

Requirements LI-05, DM-03, SA-05, MA-08, RP-03, OP-06. Builds on ADR-0004, ADR-0005,
ADR-0052, ADR-0061, ADR-0062 and ADR-0065. Plan step P2.40. Decision support, not
certification (AR-07).
