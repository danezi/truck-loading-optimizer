---
status: accepted
date: 2026-12-29
---

# 0063 Air-flow clearances: declared or flagged conservative default gaps on reefers, a hard rule derived independently by engine and validator

## Context and Problem Statement

Plan step P2.37 implements TE-03 (S): in a refrigerated vehicle the load must leave free space
under the ceiling, in front of the refrigeration unit and along the walls, and must not block
the return air (specification, section on temperature-controlled transport; source GCCA
Refrigerated Transportation Best Practices Guide v3.0, not opened: the values below are
secondary-source values, risk R1).

Today the only way to keep such space free is a manual forbidden `AIRFLOW_CLEARANCE` zone on
the vehicle (FL-07). Nobody draws these zones, the catalogue has none, and a reefer without them
is planned with goods up to the ceiling and against the headboard: the cold air cannot circulate
and the load warms up. The questions are:

- how a vehicle describes its air-flow gaps, and what applies when it does not;
- whether a blocked gap is an error or a warning;
- how engine and validator derive the gaps without sharing rule code (ADR-0004);
- what the gaps change for load securing, axle loads and fill rate.

## Decision Drivers

- Safety first (CLAUDE.md 2.1): goods that block the air flow risk the cold chain (food safety,
  pharmaceuticals). When in doubt, keep a gap.
- No silent fallbacks (CLAUDE.md 2.5, DM-02): a default is flagged as estimated in every plan
  that uses it.
- Independent validation (ADR-0004) and pure, deterministic packages (ADR-0005).
- Additive public changes only (ADR-0052): stored vehicles and plans stay valid.
- Smallest change an S requirement allows; the rest is deferred explicitly.

## Considered Options

- **O1. Explicit data only, warning otherwise.** The vehicle may declare gaps; an intrusion
  gives a warning, a missing declaration gives nothing.
- **O2. Manual `AIRFLOW_CLEARANCE` zones only** (status quo).
- **O3. Flagged conservative defaults.** A reefer may declare its gaps; without them the rule
  set's defaults apply and are flagged as estimated; an intrusion is a hard error.

### Pros and cons of the rejected options

- **O1.** Good, because it never refuses a load on assumed data. Bad, because a plan that
  blocks the air flow still passes with a warning only: the unsafe direction. A missing
  declaration (the usual case) gives no protection at all.
- **O2.** Good, because nothing changes. Bad, because nobody draws the zones, there are no
  defaults, and a drawn zone cannot tell the user that it came from a cooling rule rather than
  from a wheel arch or a door.

## Decision Outcome

Chosen option: "O3. Flagged conservative defaults", because it protects every reefer plan by
default, makes every assumption visible as estimated data, and lets the user state the real
gaps (or 0) of a body.

### 1. Domain (`tlo_domain.vehicle`)

`AirflowClearances`: `ceiling_cm`, `front_cm`, `rear_cm`, `walls_cm`, each a finite length of
at least 0 cm or `None`. An explicit 0 removes that gap; a gap left out (`None`) takes the
rule-set default (none for the walls), flagged like a body without any declaration. `Vehicle.airflow: AirflowClearances | None =
None`; the default keeps every stored vehicle and JSON document valid.

**Cooled body.** TE-03 applies to every temperature-controlled body, not one enum value: a body
is *cooled* when its `body_type` is `reefer`, or it has body temperature limits, a
multi-temperature layout (ADR-0062) or a temperature-compartment zone (a reefer container, for
example). Engine, validator and domain each implement this definition with their own code.

Model validation: only a cooled vehicle may declare `airflow` (validation error otherwise); `ceiling_cm < height`, `front_cm + rear_cm < length`, `2 * walls_cm < width`
(interior dimensions), so a usable box always remains.

### 2. Rule set (`tlo_domain.rules.AirflowDefaults`)

New rule-set section `airflow`:

| Value | Default | Policy | Direction |
| --- | --- | --- | --- |
| `ceiling_cm` | 22.5 | fixed | stricter = higher |
| `front_cm` | 10 | fixed | stricter = higher |
| `rear_cm` | 10 | fixed | stricter = higher |

All three are `verified: false`, with secondary sources: USDA Agriculture Handbook 669
"Protecting perishable foods during transport by truck", refrigeration unit makers' loading
guidance, and the GCCA guide (verify). The side walls have no default gap: reefer trailers
usually have ribbed or ducted walls that keep the air channel free; the warning of section 3
states this assumption.

### 3. Effective clearances (shared written definition, `docs/algorithms.md`)

For a vehicle with interior `L x W x H`:

- a cooled body uses each declared value; each gap it leaves out takes the rule-set default
  (walls 0), and the validator gives one `ESTIMATED_DATA` warning naming the defaults used:
  "air-flow clearances not declared" (or "partly declared"): "rule-set defaults used (...);
  side walls assumed ribbed, no wall gap (TE-03)";
- a declared value smaller than the rule-set default gets one `ESTIMATED_DATA` warning, so a
  body set to 0 is visible in every report: "declared ceiling air gap 0 cm is below the default
  22.5 cm: check the body, or that the unit is off (TE-03)";
- a default the rule set lacks counts as no gap and gets one `ESTIMATED_DATA` warning
  "air-flow clearances not checked: the rule set gives no ... gap (TE-03)";
- a body that is not cooled: no clearance, no warning.

Each non-zero gap is a full-length or full-width slab: ceiling `z in [H - c, H]`; front
`x in [0, f]`; rear `x in [L - r, L]`; walls `y in [0, w]` and `y in [W - w, W]`. Each slab is
clipped to the body: a default larger than a small body fills it and nothing is loaded
(conservative). A default the rule set lacks counts as no gap and is named in the warning.

The policy is `fixed`: a customer rule set may only enlarge a default gap. A vehicle that needs
smaller gaps declares its own values, which are part of the plan and visible to the reviewer.

Engine and validator each implement this definition with their own code (ADR-0004), as for the
compartments of ADR-0062.

### 4. Validator (`tlo_validator.airflow.check_airflow(plan, rules)`)

New hard `ViolationCode.AIRFLOW`, severity error, in `HARD_CONSTRAINT_CODES`, requirement
`("TE-03",)`. One violation per clearance that at least one unit intrudes into by more than the
geometry tolerance (1e-4 cm); `unit_ids` lists all intruding units, the message names the clearance, its
size in cm and at most 5 unit labels. The API runs it with the other checks.

Why an own code and not `ZONE`: the user must tell a derived cooling gap from a drawn forbidden
zone, and the explanation (OP-06) differs ("leave 22.5 cm under the ceiling for the cold air"
versus "this space is blocked by the wheel arch"). Manual `AIRFLOW_CLEARANCE` zones keep giving
`ZONE`.

### 5. Engine (`tlo_engine.airflow`)

- Derives the clearances and appends them as forbidden `AIRFLOW_CLEARANCE` zones to the hold's
  effective vehicle (never to `plan.vehicle`, which stays the vehicle given). A candidate that
  intrudes is refused with the existing `UnplacedReason.ZONE`. No new reason; a unit that is
  too tall for the height left under the ceiling gap is therefore reported as `zone`.
- The extreme points start at the usable corner (behind the front gap, beside the wall gap);
  wall layouts are fitted in the usable box; the free-space analysis treats the clearances as
  obstacles, and the validator's free-space check does the same when it gets the rule set
  (`check_free_spaces(plan, report, rules)`; the rule set is required). A space reaches a door
  through an air gap: touching a full-height gap that spans the whole rear or side wall counts
  as touching that wall (the loader reaches through empty space), so fill, recompute and the
  free-space report keep working in a reefer.
- Movable bulkheads may cross a clearance (ADR-0062, `_CROSSABLE`); goods may not.
- With a multi-temperature layout, the ceiling, wall and rear gaps apply in every compartment
  (they are full-length slabs); the front gap applies only at the headboard. Return-air gaps of
  remote evaporators per compartment are deferred to P2.75.
- The engine is at least as strict as the validator, so an engine plan never gets `AIRFLOW`.

### 6. Consequences for other rules

- **Stacking height** drops by the ceiling gap; the fill rate falls. Fill rate still uses the
  full interior volume as its denominator (stated in `docs/algorithms.md` and the user guide),
  so reefer and dry plans stay comparable.
- **Load securing**: with a front gap above 0 the load does not touch the headboard. The rule
  set's `max_headboard_gap_cm` is 0, so the existing securing rule already gives no headboard
  blocking credit; the securing hint proposes direct lashing or a blocking bar. With a wall gap
  above 0 there is no side-wall blocking credit.
- **Axle loads**: the centre of gravity shifts rearwards; the existing axle check (RE-01) covers
  it.

### 7. Security (T17)

At most five more forbidden slabs per vehicle (ceiling, front, rear and one per side wall;
three with the defaults, which have no wall gap), a constant cost per candidate test.

### 8. Public interface

| Code or field | Kind | Requirements |
| --- | --- | --- |
| `AirflowClearances`, `Vehicle.airflow` | domain model, default `None` | TE-03 |
| `AirflowDefaults`, rule-set section `airflow` | rule-set data, optional | TE-03, DM-02 |
| `ViolationCode.AIRFLOW` | hard error | TE-03 |
| `tlo_validator.airflow.check_airflow` | validator function | TE-03 |

The API vehicle model carries `airflow` through the embedded domain model. OpenAPI, the web
schema (Zod) and the fr, de and en texts of the new code are updated. The change is additive
(ADR-0052).

### 9. Deferred

- A warning for flat floors with cartons directly on them (return air under the load needs
  pallets or a channelled floor).
- Use of a reefer with its unit off (dry transport): users set the gaps to 0 explicitly, and
  the report warns that they are below the defaults.
- Per-compartment evaporators and return-air gaps (P2.75).
- The web vehicle form for the new fields and the gaps in the 3D scene (`ui-designer` review).

### Consequences

- Good, because every reefer plan keeps the air channels free by default, and every default is
  flagged as estimated data.
- Good, because the user sees a dedicated, explained error instead of a generic zone clash.
- Good, because vehicles that are not cooled keep their results and bytes.
- Bad, because a stored plan of a cooled body built before P2.37 may now be refused with
  `airflow` when it is read again: the safe direction, stated in the changelog.
- Bad, because reefer plans load less (lower stacking height, gaps at headboard and doors), and
  defaults from secondary sources may be stricter than a given body needs until its gaps are
  declared.
- Neutral: the axle and securing effects are covered by existing rules.

### Confirmation

- Domain tests: `airflow` only on a reefer, bounds (finite, at least 0, fits the interior), old
  vehicle JSON valid; rule-set section optional and sourced.
- Validator tests with marker TE-03: boundary tests per gap (a unit touching a clearance passes,
  0.01 cm more fails); declared 0 removes the gap; warning for defaults, warning when the rule
  set lacks the values, none for other bodies.
- Securing tests: no headboard credit with a front gap, no side-wall credit with a wall gap.
- Property tests (Hypothesis) in engine and validator: every engine plan on a reefer passes
  `check_airflow`; every box top is at most `H - ceiling_cm`; same seed, same plan.
- The golden scenarios keep their expected metrics: the two-compartment reefer scenario of
  ADR-0062 already loads one pallet high, and its units still all fit with the gaps kept.

## More Information

Requirements TE-03, FL-07, DM-02, RE-01, OP-06. Builds on ADR-0004, ADR-0005, ADR-0052 and
ADR-0062. Plan step P2.37. Reviewed by the domain expert. Values from secondary sources,
unverified (risk R1): about 22.5 cm (9 in) under the ceiling, about 10 cm (4 in) at the front
and the rear doors, ribbed or ducted side walls on reefer trailers. Decision support, not
certification (AR-07).
