---
status: accepted
date: 2026-12-28
---

# 0060 Ergonomic placing height: a soft rule with fixed mass bands, tunable site-wide thresholds and no worker data

## Context and Problem Statement

Plan step P2.34 implements ST-04: the maximum height at which a unit may be placed by hand,
depending on its mass, with thresholds set by the customer and the occupational physician
("hauteur maximale de pose manuelle selon le poids, seuils fixés par le client et la médecine du
travail"). Specification section 6.2 lists "Hauteur de pose ergonomique" among the soft
constraints. No package checks it yet and the rule set (ADR-0008) has no field for it.

The questions are: is the rule hard or soft, how are the thresholds described (a free list of
(mass, height) pairs or fixed bands), does the product ship default values, which height is
measured, and how the rule stays free of personal data about the workers who load.

## Decision Drivers

- Specification section 6.2 classes the rule as soft; safety of the load itself is not affected.
- Health and safety of the people loading: the rule must be visible, not silently skipped.
- No silent fallback (DM-03): a missing threshold is reported.
- Privacy by design (CLAUDE.md section 2, GDPR, EU AI Act Annex III, IA-02): no worker profiles,
  no record of who loaded what.
- Independent validation (ADR-0004), pure packages and deterministic engine (ADR-0005).
- Simple, comparable rule sets that the strictest-wins merge (ADR-0008) can combine.

## Considered Options

Nature of the rule:

- **R1.** Soft rule: a validator warning, a secondary engine criterion.
- **R2.** Hard constraint: the engine refuses positions above the limit.
- **R3.** Not checked.

Shape of the thresholds:

- **T1.** Fixed mass bands (<= 5, <= 10, <= 15, <= 25 kg), one height limit per band.
- **T2.** A free list of (mass, height) pairs per rule set.

Default values:

- **D1.** Defaults shipped in TLO-DEFAULTS, flagged as unverified.
- **D2.** No defaults: the rule is only checked when the customer sets values.

### Pros and cons of the rejected options

- **R2.** Good, because a high heavy unit could never be planned. Bad, because the specification
  classes the rule as soft, and a hard limit would leave units unplaced in loads where handling
  aids (step, platform, team lift) are used; it would also block the van use case of private
  users for a rule meant for workplace thresholds.
- **R3.** Bad, because a known health risk would go unmentioned, against ST-04.
- **T2.** Good, because any curve can be expressed. Bad, because two free lists cannot be merged
  field by field with the strictest-wins rule of ADR-0008, the lists need extra validation
  (sorted, non-overlapping, monotonic), and the UI must edit a table instead of four numbers.
  Fixed bands match the usual guidance tables (UK HSE L23) closely enough.
- **D2.** Good, because no possibly wrong figure is shipped. Bad, because most users would never
  set values and the rule would be inactive by default; the unverified defaults are flagged
  instead.

## Decision Outcome

Chosen option: "R1. soft rule" with "T1. fixed mass bands" and "D1. flagged defaults", because the
specification classes the rule as soft, fixed bands merge cleanly with the strictest-wins rule,
and flagged defaults make the risk visible from the first plan without claiming a verified value.

### 1. Measured height and mass

- Hand height `H = z_bottom + 0.5 * placed_height` in cm, measured from the cargo floor: the
  worker stands in the cargo space or on a dock level with it. This is the vertical location of
  the hands in NIOSH 1991 and ISO 11228-1 (secondary source).
- Loading from the ground (adding `Floor.floor_height_above_ground_cm`) is deferred to ST-05,
  plan step P2.35, once the loading mode is an input.
- Mass: the high end of the unit's mass range (conservative).
- Bands, inclusive at the top: `<= 5`, `<= 10`, `<= 15`, `<= 25 kg` (25 kg is the default
  `manual_handling_max_kg`). Both the validator and the engine count a height only when
  `H > limit * (1 + 1e-9)`.

### 2. Scope

- Applies to boxes, bags (not big bags), cylinders and long goods whose high mass is at most
  `manual_handling_max_kg`.
- Never applies to pallets, IBCs, roll cages, machines or big bags: they are handled with
  equipment.
- A manually handled type above `manual_handling_max_kg` gets an `ERGONOMIC_HEIGHT` warning "above
  the manual handling reference mass: move it with handling aids or equipment, or as a team
  lift, and place it low", whatever its height. The engine counts its excess against the
  heaviest band's limit.
- Above twice `manual_handling_max_kg` (more than a team of two can lift; project assumption)
  a unit of a manual kind is moved with equipment like a pallet: no warning, no excess. Without
  this cut a 260 kg crate would get the team-lift warning on every plan.
- Warnings are grouped per band: one warning per band listing all unit ids, with `measured` the
  highest `H` and `limit` the band limit, in cm.

### 3. Settings (`RuleSet.ergonomics`, `ErgonomicLimits`)

| Field | Default | Bounds | Source |
| --- | --- | --- | --- |
| `manual_handling_max_kg` | 25 kg | (0, 50] kg | ISO 11228-1, EN 1005-2, UK HSE L23 guide figure |
| `max_hand_height_up_to_5kg_cm` | 175 cm | (0, 175] cm | NIOSH 1991, V <= 175 cm |
| `max_hand_height_5_10kg_cm` | 150 cm | (0, 175] cm | HSE L23, shoulder height |
| `max_hand_height_10_15kg_cm` | 130 cm | (0, 175] cm | HSE L23, shoulder height |
| `max_hand_height_15_25kg_cm` | 110 cm | (0, 175] cm | HSE L23, elbow height |

- Stricter direction LOWER, policy FIXED like every other threshold: a customer or site rule
  set (versioned and sourced) sets them, and a plan override may only make them stricter
  (ADR-0008). Within one override, lower the heavier bands too, or the order check refuses it.
- Within one set, heights must not increase with mass; the strictest merge takes the per-field
  minimum, which keeps this order.
- Defaults live in TLO-DEFAULTS as a project assumption, `verified=false`, "secondary source; set
  by the client and the occupational physician". The HSE figures are those for men; the
  NIOSH recommended weight limit of 23 kg and about two thirds of the HSE figures (16 kg) for
  a mixed workforce are named as stricter alternatives, for the owner to choose.
- Without `manual_handling_max_kg`, the bands up to 15 kg are still checked; the heavier units
  are not, since the last band ends at that mass.
- When a manually handled unit is placed and the combined rule set lacks a needed value, one
  `ERGONOMICS_NOT_CHECKED` warning per plan (DM-03), never a default and never an error.

### 4. Engine

- The last tie-break of the plan score of the improvement search (ADR-0021), after the loaded
  count, the objective, the low and centred centre of gravity, the loading length and the
  group spread: the lower ergonomic excess `sum(m * max(0, H - limit))` in kg·cm wins. It acts
  only when the search runs and rarely decides alone: the mass-weighted low centre of gravity
  already pushes heavy units down. Ties keep the existing deterministic order.
- The engine never refuses a position for ergonomics; `ERGONOMIC_HEIGHT` is never an unplaced
  reason.
- Validator: its own band lookup and height computation (N-version, ADR-0004), no engine import.

### 5. Privacy

- Thresholds belong to a customer or site rule set, never to a person.
- No worker attributes (sex, age, body height, medical restrictions) and no record of who loaded
  which unit (GDPR, EU AI Act Annex III, IA-02).
- An individual restriction is handled by the site with a stricter site-wide rule set.

### 6. Public interface (`tlo_domain.plan`, `tlo_domain.rules`)

| Code or field | Severity | Requirements |
| --- | --- | --- |
| `ViolationCode.ERGONOMIC_HEIGHT` | warning | ST-04 |
| `ViolationCode.ERGONOMICS_NOT_CHECKED` | warning | ST-04, DM-03 |
| `RuleSet.ergonomics` (`ErgonomicLimits`) | settings section | ST-04 |

The OpenAPI enums, the web schema and the fr, de and en texts get the new codes and fields. The
change is additive (ADR-0052).

### Consequences

- Good, because heavy units placed high by hand are named in every plan, with the band and the
  height.
- Good, because thresholds are tunable per customer and site and merge with the strictest-wins
  rule, without any personal data.
- Good, because the search breaks its last ties toward lower positions for heavy manual units,
  at no cost to the fill rate; the low centre of gravity criterion does most of that work.
- Bad, because the defaults may be wrong for a given workforce; they are flagged as unverified.
- Bad, because high layers of carton loads produce warnings on most plans (grouped per band to
  keep them readable).
- Bad, because the hand height from the cargo floor understates the effort when loading from the
  ground, until ST-05 adds the loading mode.
- Neutral: fixed bands cannot express an arbitrary curve; a finer table would need a new ADR.

### Confirmation

- Validator and engine unit tests with marker ST-04: each band just under and just over its limit,
  the tolerance band, excluded types (pallet, IBC, roll cage, machine, big bag), a manual type
  above `manual_handling_max_kg`, grouping per band.
- Rule-set tests: bounds, monotonic heights within a set, strictest merge keeps the order.
- Missing-data test (DM-03): one `ERGONOMICS_NOT_CHECKED` warning, no error.
- Property tests (Hypothesis): with the criterion the search never loads fewer units than the
  constructive run and its plan stays valid; same seed, same plan; the engine's excess and the
  validator's warnings name the same units.
- Golden scenarios: loaded counts unchanged; OpenAPI and web schema tests include the new codes;
  fr, de and en texts present.

## More Information

Requirements ST-04, DM-03, IA-02. Builds on ADR-0004, ADR-0005, ADR-0008 and ADR-0052. Plan step
P2.34; loading from the ground deferred to ST-05 (P2.35). Secondary sources to verify: NIOSH 1991
lifting equation, ISO 11228-1, UK HSE L23 guide figures. Decision support, not certification
(AR-07): thresholds are set by the client and the occupational physician.

Amended by ADR-0068 (2026-12-29): a unit carried by hand above the manual handling reference
is carried by a team of two, which needs a lane of at least 120 cm and never holds the unit at
reach.
