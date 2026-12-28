---
status: accepted
date: 2026-12-28
---

# 0059 Floor load and forklift point load: per-unit floor pressure as a hard constraint, the forklift axle load as a warning, missing ratings flagged

## Context and Problem Statement

Plan step P2.33 implements ST-02 (floor load) with the vehicle data of FL-05: the floor rating
`Floor.max_load_kg_per_m2` and the forklift rating `Floor.max_forklift_axle_load_kg`. Both fields
exist in the domain model and are optional; until now no package checks them. The load on each
unit comes from the load paths of EM-03 (ADR-0014). DM-03 requires missing data to be flagged,
never replaced by a default.

The hard-constraint table of specification section 6.2 does not list the floor load. A floor
overloaded by a heavy pallet can break during transport, so the question is not whether to check
it but how: which contact area, which load, averaged or not, and what to do with the forklift
rating when neither the plan nor the article says which equipment enters the cargo space.

## Decision Drivers

- Safety first (CLAUDE.md section 2): when in doubt, the conservative reading.
- Independent validation (ADR-0004): engine and validator compute the floor load each on their
  own; the engine must never accept what the validator rejects.
- No silent fallback (DM-03): an unknown rating is reported, never guessed.
- Explainability: each refusal and warning names the unit, the figure, the rating and ST-02.
- Pure packages and fixed constants (ADR-0005); units kg, cm, N internally.

## Considered Options

Floor pressure:

- **A.** Per-unit pressure: column mass over the unit's own contact area, against the rating.
- **B.** Cell averaging: the floor cut into cells (for example 1 m x 1 m), the load of each cell
  averaged and compared with the rating.
- **C.** A warning only, like the forklift load.

Forklift point load:

- **F1.** A warning from an estimated front-axle load for floor-standing pallets and IBCs.
- **F2.** A hard error from the same estimate.
- **F3.** No check until the equipment is an input.

### Pros and cons of the rejected options

- **B.** Good, because closer to how some floors are rated over an area. Bad, because averaging
  can only dilute a concentrated load: a heavy pallet on a small base passes if its neighbours
  are light. The per-unit pressure of A bounds every window average from above (a property test
  shows it), so A is never less safe than B.
- **C.** Good, because the specification does not list the rule. Bad, because a broken floor is
  a safety failure of the same kind as an overloaded zone (FL-07), which is already a hard rule.
- **F2.** Bad, because neither plan nor article says which equipment enters the cargo space; most
  loading is done at a dock with a pallet truck or from the side, so an error would refuse valid
  plans on an assumption.
- **F3.** Bad, because a known risk (a laden forklift on a weak floor) would go unmentioned.

## Decision Outcome

Chosen option: "A. per-unit pressure" as a hard constraint and "F1. forklift warning", because A
bounds every averaged reading, and F1 tells the user about a real risk without refusing plans on
an assumption about the equipment.

### 1. Floor pressure (hard constraint, `FLOOR_LOAD`)

- For every unit standing on the floor: `p = m_column / A_contact`, with `m_column` the unit's own
  mass (upper end of its mass range) plus the static load resting on it from the load paths of
  EM-03 (ADR-0014). The check is `p <= Floor.max_load_kg_per_m2`.
- Contact area `A_contact`:
  - boxes, bags, long goods, crates, containers, IBCs: the full footprint;
  - pallets: the pallet base (`bearing_base`), not the overhanging load footprint. This is the
    usual reading of a kg/m² rating. The EPAL bottom deck touches only about 43 % of the base
    (secondary source), so this is not the strictest possible reading; it is documented as such;
  - standing cylinders: `pi * d² / 4`;
  - lying cylinders, machines, roll cages: the footprint, a lower bound of the real pressure,
    with an `estimated_data` warning "concentrated contact, floor point load not verified".
- No dynamic factor: the floor rating is a rating for the transport payload.
- Tolerance: the validator flags `p > q * (1 + 1e-9)`; the engine refuses `p > q * (1 - 1e-9)`.
  The engine is therefore slightly stricter and never places what the validator rejects.
- Engine: when a unit is placed, the headroom of each floor unit is checked with a conservative
  bound: the full mass of the new unit goes to every floor unit beneath its footprint that it
  rests on through the load path. A refused unit is reported with `UnplacedReason.FLOOR_LOAD`.
- Validator: its own propagation of the load paths (N-version, ADR-0004), no engine import.
- This extends the hard-constraint table of specification section 6.2, which does not list the
  floor load: a conservative choice, with the same reasoning as zone loads (FL-07), flagged to
  the owner.

### 2. Forklift point load (warning, `FORKLIFT_FLOOR_LOAD`)

- For every pallet and IBC on board (a stacked one is brought in by the same forklift), an
  estimated laden front-axle load
  `F = a + b * m_high` with `a = 2000 kg` and `b = 1.5`. These are engineering estimates to
  verify against VDI 2198 type sheets (secondary source); the constants live in the validator
  and are documented there. The ISO 1496-1 container floor test (front axle 7260 kg) is a
  secondary source to verify. The estimate describes a 2.5 t truck: a unit above 2500 kg is
  outside its basis and always gets the warning, asking for the truck's type sheet.
- When `F > Floor.max_forklift_axle_load_kg`, a warning: "do not drive a forklift into the cargo
  space with this load; load from the dock with a pallet truck or from the side".
- Later, once the equipment entering the cargo space is an input (ST-05, plan step P2.35), a
  declared load above the rating can become a hard error, with an ADR of its own.

### 3. Missing data (DM-03)

- `max_load_kg_per_m2` is `None` and a unit stands on the floor: one plan warning
  `FLOOR_NOT_CHECKED` carrying the highest unit pressure and its unit, to compare with the body
  plate.
- `max_forklift_axle_load_kg` is `None` and a pallet or IBC stands on the floor: one warning
  `FORKLIFT_FLOOR_LOAD` with "rating unknown".
- Never a default value, never an error.

### 4. Public interface (`tlo_domain.plan`)

| Code | Severity | Requirements |
| --- | --- | --- |
| `ViolationCode.FLOOR_LOAD` | error (hard) | ST-02, FL-05 |
| `ViolationCode.FLOOR_NOT_CHECKED` | warning | ST-02, FL-05, DM-03 |
| `ViolationCode.FORKLIFT_FLOOR_LOAD` | warning | ST-02, FL-05 |
| `UnplacedReason.FLOOR_LOAD` | unplaced reason | ST-02, FL-05 |

The OpenAPI enums, the web schema and the fr, de and en texts get the new codes. No new input
field. The change is additive (ADR-0052).

### Consequences

- Good, because a concentrated heavy load can no longer pass on a weak floor, and the per-unit
  check is never less safe than any averaged reading.
- Good, because missing ratings are visible instead of silently passing.
- Good, because the forklift risk is named without refusing plans on an assumed equipment.
- Bad, because the proportional load split of ADR-0014 under-loads the support under an eccentric
  load; the floor check inherits this known limitation.
- Bad, because the pallet base area is not the strictest reading (deck boards cover about 43 %),
  and lying cylinders, machines and roll cages are checked with a lower bound only (flagged).
- Bad, because the forklift constants are estimates until verified against type sheets.
- Bad, because a standing steel drum rests on its chime ring and a mesh box pallet on four feet:
  the disc and the base are not the strictest readings either.
- Neutral: the free-space report (CF-04) caps a floor space's admissible load at the rating times
  its floor area (an item smaller than the space has a lower limit, checked when placed), and the
  validator checks that cap. The engine names `floor_load` as the reason when a unit is too
  heavy for the floor in every rotation, even if raised positions were refused for other rules.
- Neutral: the validator propagates the loads again for the floor check (a second pass after the
  crush check); the cost is small next to the search, and it keeps the modules independent.
- Neutral: the engine's conservative bound may refuse a few placements the validator would
  accept.

### Confirmation

- Validator and engine unit tests with markers ST-02 and FL-05: a pallet just under and just over
  the rating, a stack whose column mass exceeds it, each contact-area kind, the tolerance band.
- Property tests (Hypothesis): no engine plan has a `FLOOR_LOAD` error from the validator; the
  per-unit pressure bounds every window average of the floor load.
- Missing-data tests (DM-03): one `FLOOR_NOT_CHECKED` and one "rating unknown" warning, no error.
- Forklift warning tests at, below and above the estimated axle load.
- Golden scenarios unchanged where the floor rating is not reached; OpenAPI and web schema tests
  include the new codes; fr, de and en texts present.

## More Information

Requirements ST-02, FL-05, EM-03, DM-03. Builds on ADR-0004, ADR-0005, ADR-0008, ADR-0014 and
ADR-0052. Plan step P2.33. Secondary sources to verify: EPAL deck contact share, VDI 2198 type
sheets, ISO 1496-1 floor test. Extension of the hard-constraint table of specification section
6.2 flagged to the owner. Decision support, not certification (AR-07).
