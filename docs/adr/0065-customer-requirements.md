---
status: accepted
date: 2026-12-29
---

# 0065 Customer requirements: loading direction and accessibility as hard rules checked independently by engine and validator, declared value for reporting only

> Amended by [ADR-0067](0067-openings-in-use.md): the openings in use are declared per plan
> and per stop, the rear only by default.

## Context and Problem Statement

Plan step P2.39 implements MA-08 (C): "declared value and customer requirements (loading
direction, accessibility)". A line of a load list already carries `value` (CA-04), the declared
value of one unit, used by the value objective. Three things were missing:

- a way to state a loading direction: a marked face toward a side of the vehicle (labels or
  barcodes to the rear, the operating side of a machine), or an own axis along the direction
  of travel (long goods; panes on edge, whose plane should lie along the braking forces:
  industry practice from secondary sources, not verified against a standard). A travel axis
  alone does not keep a pane on edge: that needs the article's own orientation rules (MA-04,
  `this_side_up`). `H` is never a face or travel axis: an article whose long axis is its
  height cannot be required along the direction of travel (rejected at the boundary);
- a way to require that units stay reachable during the trip without moving other units
  (inspection, customs, sampling);
- the currency of the declared values and value figures for the plan (total, loaded, by stop).

The questions are: are the requirements hard or soft rules, how engine and validator read a
direction without sharing code (ADR-0004), what happens to a line that can be dismantled
(LI-05), and what role the declared value may play.

## Decision Drivers

- Safety first (CLAUDE.md 2.1): a requirement the customer set by contract must not be traded
  for fill rate; when in doubt, refuse.
- Independent validation (ADR-0004), pure and deterministic packages (ADR-0005).
- Explainability (OP-06): a unit left out for a requirement gets its own reason.
- Additive public changes (ADR-0052): stored lists and plans stay valid.
- A money figure must never change a safety check: the declared value is not physics.
- Decision support, not certification (AR-07): no legal claim about carrier liability.

## Considered Options

Nature of the direction and accessibility rules:

- **H1.** Hard constraints: new violation codes in `HARD_CONSTRAINT_CODES` and unplaced reasons.
- **H2.** Soft rules, like the position wishes (SA-07): a preference in the objective.

Use of the declared value:

- **V1.** Reporting only (plus the existing CA-04 objective): totals, loaded value, by stop.
- **V2.** Value-based placement: theft-sensitive units away from the doors, an insured-value
  cap per vehicle.

### Pros and cons of the rejected options

- **H2.** Good, because the engine could load more when a direction costs space. Bad, because a
  plan that turns the labels away or lays a pane across the direction of travel breaks the
  customer contract and, for panes, the securing assumption; a soft rule fails silently.
- **V2.** Good, because high values are a real theft and insurance concern. Bad, because it
  needs inputs nobody states yet (theft risk, insurer cap), and an insured-value cap is a
  commercial limit, not a load-safety rule. Deferred, see section 6.

## Decision Outcome

Chosen option: "H1. hard constraints" with "V1. reporting only", because a customer
requirement is part of the order and safety first forbids silently dropping it, while the
declared value has no physical meaning and must never move a safety check.

### 1. Domain (`tlo_domain.load_list`, `tlo_domain.plan`)

- `Face` (`+L`, `-L`, `+W`, `-W`): a vertical face in the article's own frame (ADR-0009). Top
  and bottom stay with the orientation rules (MA-04).
- `Toward` (`rear`, `front`, `left`, `right`): `rear` is +x, `front` -x, `left` -y, `right` +y
  (CLAUDE.md §8).
- `TravelAxis` (`L`, `W`): the own axis that lies along x, either way round.
- `Facing(face, toward)` and `CustomerRequirements(facing, travel_axis, accessible)`, all
  optional. Consistency: a face toward `rear` or `front` must be on the travel axis, a face
  toward `left` or `right` must not. `directed` is true when a facing or a travel axis is set.
- `LoadLine.customer_requirements` and `ExpandedUnit.customer_requirements`, default `None`.
- A line with a loading direction is never dismantled: its parts have their own axes.
  `LoadList.expand` raises `LoadListExpansionError` when asked to; dismantled parts of a line
  without a direction keep only `accessible`.
- `LoadList.currency`: ISO 4217 code (`^[A-Z]{3}$`), optional. `value` is unchanged: the value
  of one assembled unit; a dismantled part carries none.
- `UnplacedReason.LOADING_DIRECTION` (MA-08, MA-04), `UnplacedReason.CUSTOMER_ACCESS` (MA-08);
  `ViolationCode.LOADING_DIRECTION` (MA-08, MA-04) and `ViolationCode.CUSTOMER_ACCESS` (MA-08),
  both in `HARD_CONSTRAINT_CODES`.

### 2. Shared written definitions (`docs/algorithms.md`)

**Direction.** For a placement with rotation matrix R (placed = R · own), the own axis of a
face `±A` lies along the placed axis j where R[j][A] is not zero; its outward normal points the
sign of R[j][A] times the face sign. The face meets `toward` when (j, sign) is (x, +) for rear,
(x, -) for front, (y, -) for left, (y, +) for right. A travel axis A is met when R[0][A] is not
zero.

**Accessible.** The AD-04 predicate of ADR-0016 as amended by ADR-0061: nothing above the unit
and at least one way out to a rear or side opening holding no other unit and no set bulkhead;
the roof never counts. Unloading only removes units, so a unit accessible at departure stays
accessible for the trip.

### 3. Engine (`tlo_engine`)

- `geometry.meets_direction` reads the rotation string with its own code;
  `allowed_rotations(article, data, wanted)` keeps only the rotations meeting it, keeping the
  exact signed rotation (first in canonical order) for each placed size.
- `construct` reports `LOADING_DIRECTION` when the shape and the shipper allow rotations but
  none gives the required direction. `Hold` also refuses a given rotation that misses it (a
  recompute keeps the rotation the user chose).
- `Hold` treats a customer-accessible unit like an AD-04 accessible unit: capacity on top 0,
  nothing above, a free way out; the reason is `CUSTOMER_ACCESS` (`INCOMPATIBLE_GOODS` when the
  unit is also dangerous goods).
- `fill` never proposes the dismantled form of a directed line; `recompute` drops a directed
  line from the dismantled set.

### 4. Validator (`tlo_validator.cargo`)

- `_check_direction` reads the recorded rotation's matrix (never the canonical rotation, never
  engine code) and reports `LOADING_DIRECTION` naming the rotation and the failed part.
- `_check_accessible` checks AD-04 and MA-08 units with the same predicate. A unit that is both
  dangerous goods and customer-accessible is reported once, under `DANGEROUS_GOODS`, citing
  "AD-04, MA-08"; otherwise under `CUSTOMER_ACCESS`.

### 5. API and web

- `tlo_api.figures.ValueFigures` (`currency`, `total`, `loaded`, `by_stop`) and `StopValue`,
  exposed as `PlanFigures.values`, null when no line declares a value. `total` is every
  object of the list; `loaded` counts an object only when it is loaded complete: a partly
  loaded dismantled object counts 0. `by_stop` lists every stop with a valued line (0 when
  nothing of it is loaded) in the stop sequence, units without a stop last.
- The web list editor keeps `currency` when a list is edited. No form fields for the
  requirements yet: they come through the API only; the CSV/Excel import has no columns for
  them, the value or the currency.

| Code or field | Kind | Requirements |
| --- | --- | --- |
| `Face`, `Toward`, `TravelAxis`, `Facing`, `CustomerRequirements` | domain models | MA-08 |
| `LoadLine.customer_requirements`, `ExpandedUnit.customer_requirements` | domain fields, default `None` | MA-08 |
| `LoadList.currency` | domain field, default `None` | MA-08, CA-04 |
| `UnplacedReason.LOADING_DIRECTION`, `UnplacedReason.CUSTOMER_ACCESS` | unplaced reasons | MA-08, MA-04 |
| `ViolationCode.LOADING_DIRECTION`, `ViolationCode.CUSTOMER_ACCESS` | hard errors | MA-08, MA-04 |
| `PlanFigures.values` (`ValueFigures`, `StopValue`) | API field | MA-08, CA-04 |

The OpenAPI document, the generated web types and the fr, de and en texts follow. The change
is additive (ADR-0052).

### 6. Deferred

- **Value-based placement** (option V2): theft-sensitive placement away from the doors and an
  insured-value cap per vehicle, with their inputs.
- **Liability context**: CMR articles 23, 24 and 26 (limit of compensation, declared value,
  special interest in delivery) are background only. The product reports declared values and
  makes no statement on liability; a trained person must verify it (AR-07).
- **UI**: form fields for facing, travel axis, accessibility and currency (`ui-designer`
  review).
- **`Handling.avoid_door_row`** (`tlo_domain.article`, set for glass in the compatibility
  data) is still read by neither engine nor validator: a known gap, to be planned as its own
  step with the domain expert.

### Consequences

- Good, because a customer's direction or access requirement either holds in the plan or the
  unit is left out with a precise reason; the validator re-checks both on its own.
- Good, because accessibility reuses the AD-04 predicate, so the engine and validator have one
  definition per package for both rules and no double report.
- Good, because the declared value cannot influence any safety check; the value figures are
  computed in the API from the checked plan.
- Bad, because a direction can leave units out that a free rotation would load, and accessible
  units take no load on top and keep a corridor free, which costs fill rate.
- Bad, because a directed line cannot be dismantled, even where its parts would fit.
- Neutral: until the UI fields and import columns exist the requirements are reachable only
  through the API.
- Neutral: "accessible at departure stays accessible for the trip" holds because tours only
  deliver; pickups would need the check per stop state.
- Neutral: when the customer's direction leaves no rotation that fits, the engine reports
  `loading_direction`; when the directed rotations exist but are too large or pass no door,
  the reason stays `does_not_fit_vehicle` or `does_not_fit_door` and its detail names MA-08.

### Confirmation

- Domain tests (MA-08): the facing and travel-axis consistency rule, `directed`, the currency
  pattern, `expand` refusing to dismantle a directed line and parts keeping only `accessible`.
- Engine tests (`packages/engine/tests/test_customer_requirements.py`): engine and validator
  read every rotation alike; labels to the rear give the exact signed rotation; a travel axis
  fixes the footprint; a direction no allowed orientation gives is reported; an accessible
  unit keeps nothing on top and a free way out.
- Property test (Hypothesis): no engine plan breaks a customer requirement in the validator.
- Validator tests (`packages/validator/tests/test_requirements.py`, MA-08, AD-04): signed
  rotations for a face, a travel axis either way, a half turn swapping rear and front, the
  message, an accessible unit at the doors and blocked behind another unit, never under a load,
  a dangerous and customer-accessible unit reported once.
- API tests (`services/api/tests/test_declared_value.py`): total, loaded, per stop and
  currency; a partly loaded dismantled object counts 0.

## More Information

Requirements MA-08, MA-04, CA-04, AD-04, LI-05, OP-06. Builds on ADR-0004, ADR-0005, ADR-0009,
ADR-0016, ADR-0052 and ADR-0061. Plan step P2.39. CMR articles cited for context only,
unverified. Decision support, not certification (AR-07).
