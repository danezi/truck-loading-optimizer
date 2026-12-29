---
status: accepted
date: 2026-12-28
---

# 0061 Side and top loading: roof openings as a separate model and a hard loading-access rule shared by engine and validator

> Amended by [ADR-0067](0067-openings-in-use.md): the openings in use are declared per plan
> and per stop, the rear only by default.

## Context and Problem Statement

Plan step P2.35 implements ST-05: loading "par l'arrière, par le côté (bâché coulissant) ou par
le haut selon le véhicule". ST-05 (S) gives no quantified rule; the hard rule behind it is ST-03
(M), "ordre de pose réalisable": a loading order that can actually be carried out. FL-02 covers
side openings; roof openings are a project extension.

The vehicle model already has rear, left and right openings (`Opening`, `Wall`), and the
delivery-order (LI-04) and accessibility (AD-04) rules already use rear and side corridors to
take units *out*. Three gaps remain:

- A roof opening (sliding roof of a curtainsider, open-top container) cannot be described: an
  `Opening` lies on a wall with one offset along it; a roof opening is a rectangle with two.
- Nothing checks that a unit can be brought *in* at its `loading_rank` along a way that no unit
  loaded before it blocks. The door check (`DOOR`) compares sizes only and ignores the wall.
- The loading steps do not say which opening a unit goes through.

The questions are: how a roof opening is modelled without breaking stored vehicles, whether the
access rule is hard or soft, which openings count, how the engine follows the rule, and where the
opening of a step is recorded.

## Decision Drivers

- Safety first (CLAUDE.md 2.1): a plan that cannot be loaded as instructed is not valid; code
  that does not know a new opening type must stay conservative.
- Independent validation (ADR-0004): engine and validator implement the corridors separately
  from one written definition (`docs/algorithms.md`); the validator never imports the engine.
- Pure, deterministic packages (ADR-0005); additive public interface changes (ADR-0052).
- Explainability (OP-06): a unit left out for lack of access gets a precise reason.
- Smallest change an S requirement allows; the rest is deferred explicitly.

## Considered Options

Roof opening model:

- **M1.** A new `Wall.TOP` on `Opening`, with an extra offset field and `width_cm` /
  `height_cm` reinterpreted as the rectangle's sides.
- **M2.** A separate `RoofOpening` model in a new `Vehicle.roof_openings` list.

Nature of the loading-access rule:

- **A1.** Hard constraint: a new error code, and the engine refuses positions without a way in.
- **A2.** Warning only.
- **A3.** Not checked (the door size check only).

Which openings count:

- **U1.** Every opening of the vehicle, as a documented assumption; an "openings in use" input
  comes later.
- **U2.** A new input per plan or per stop, defaulting to the rear only (side and roof only when
  declared).

How the engine follows the opening used:

- **E1.** A candidate check (no position without a free way in at its rank) plus one ordering
  preference across the width.
- **E2.** A sequencing pass after construction that reorders ranks into a feasible order.

Where the opening of a step is recorded:

- **I1.** Derived by the validator from the checked plan; the API adds it to each step.
- **I2.** Claimed by the engine in a new `Placement.opening` field.

### Pros and cons of the rejected options

- **M1.** Good, because one list holds all openings. Bad, because every consumer that does not
  branch on the wall (the engine's `fits_a_door`, the validator's `_check_doors`, the rental door
  check, the 3D scene) would read `height_cm` of a roof opening as a door height and silently
  allow or forbid the wrong units. With M2 a consumer that does not know roof openings ignores
  them, which is conservative.
- **A2.** Bad, because an unrealisable sequence forces the loader to improvise (move units, push
  items over others); ST-03 is a must and the "no floating unit" rule of the same requirement is
  already hard.
- **A3.** Bad, because a plan could load a crate through a side opening that earlier units close,
  or ignore the only opening a unit passes.
- **U2.** Good, because it is the conservative default (a curtain often cannot be opened at a
  dock). Bad, because it is a new input on every plan request and in the web app, it changes the
  meaning of the existing scenarios that declare side openings (`multi-stop.json`), and the
  default is an owner decision. U1 is safe enough meanwhile because the steps name the opening
  each unit needs (section 5): a loader sees "left side" before loading and can refuse the plan.
- **E2.** Good, because it can repair orders the builder gets wrong. Bad, because it changes the
  rank logic of every builder, the fill pass and the recompute (RP-01) at once, and a reordering
  must also keep the support order (ST-03) and the delivery order (LI-04).
- **I2.** Bad, because it adds an engine claim the validator must re-check anyway (ADR-0004) and
  changes the stored plan schema; the validator already knows which corridors are free.

## Decision Outcome

Chosen option: "M2. separate RoofOpening model" with "A1. hard loading-access rule", "U1. every
opening counts, as a documented assumption", "E1. candidate check and ordering preference" and
"I1. opening derived by the validator", because it keeps every existing consumer conservative,
makes an unrealisable loading order an error as ST-03 requires, and changes neither the plan
schema, the plan request nor the rank logic.

### 1. Roof opening (`tlo_domain.vehicle`)

| Field | Type | Meaning |
| --- | --- | --- |
| `offset_x_cm` | non-negative cm, default 0 | front edge, from the headboard |
| `offset_y_cm` | non-negative cm, default 0 | left edge, from the left wall |
| `length_cm` | positive cm | extent along x |
| `width_cm` | positive cm | extent along y |

- `Vehicle.roof_openings: tuple[RoofOpening, ...] = ()`, at most 4. The default keeps every
  stored vehicle and JSON document valid.
- `Vehicle._consistent` refuses a roof opening outside the interior footprint:
  `offset_x_cm + length_cm <= length` and `offset_y_cm + width_cm <= width`.
- `Vehicle.openings` keeps `min_length=1`: open-top containers and curtainsiders have rear doors.
- `Wall` stays `REAR`, `LEFT`, `RIGHT`; its docstring points to `roof_openings` for top loading.
- Data guidance in the `Opening` docstring and the vehicle documentation: a side opening is a
  clear span between fixed posts; a curtainsider with a fixed middle post has two side openings.
- No height limit: a unit lowered from above is limited by the interior height, which the bounds
  check enforces. Crane and hook clearance above the vehicle are out of scope.
- Door passage (`DOOR`, engine `fits_a_door`) through a roof opening:
  `min(sx, sy) <= min(length_cm, width_cm)` and `max(sx, sy) <= max(length_cm, width_cm)`,
  tolerance as today.

### 2. Ways in and out: one shared corridor definition (`docs/algorithms.md`)

For a placed box `[x0, x1] x [y0, y1] x [z0, z1]` with placed size `(sx, sy, sz)` in a body of
`L x W x H`:

| Way | Exists when, for some opening `o` | Corridor box |
| --- | --- | --- |
| `rear` | `o` on the rear wall, `sz <= o.height_cm` and `min(sx, sy) <= o.width_cm` | `[x1, L] x [y0, y1] x [zr, z1]` |
| `left` | `o` on the left wall, `[x0, x1]` within `o`'s span along x, `[z0, z1]` within sill to top | `[x0, x1] x [0, y0] x [z0, z1]` |
| `right` | as `left`, on the right wall | `[x0, x1] x [y1, W] x [z0, z1]` |
| `top` | a roof opening containing the footprint `[x0, x1] x [y0, y1]` | `[x0, x1] x [y0, y1] x [z1, H]` |

- `zr = 0` for units handled with equipment: shape kinds `pallet`, `ibc`, `machine`,
  `roll_cage` and big bags, and every other unit heavier than twice `manual_handling_max_kg`
  (more than a team of two lifts), or heavier than 15 kg when the rule set has no reference
  (DM-03): the same set ADR-0060 excludes from manual handling. The forklift's mast and forks
  need the full height under the unit when it drives in from the rear, and the raised mast and
  load pass under the door frame: such a unit has a rear way only when its top is at most the
  top of the rear opening. `zr = z0` for a unit carried by hand. Each package classifies on its
  own; the validator's `check_cargo` takes the rule set for it (without one, the 15 kg bound).
  (Amended after the domain and code reviews, 2026-12-28.)
- All comparisons with the validator's tolerance as today; a unit blocks a corridor when it
  shares a volume with it (strict overlap on all three axes).
- A way is free for a set of units when no unit of the set is above the unit (shared definition
  "a above b") and none blocks the corridor. As today, the side and top corridors span the unit's
  own footprint: the lifting truck or crane outside the body is not modelled.
- Ways in and ways out use the same corridors; only the set differs: units of lower
  `loading_rank` for the way in, units of later stops for LI-04, all other units for AD-04.
- The `top` way never counts for AD-04: a unit kept accessible must be reachable in an incident
  without a crane. It counts for LI-04 and for the way in.
- Stricter than today for the ways out: the rear way now requires passing the rear opening and,
  for equipment-handled units, a corridor down to the floor. LI-04 and AD-04 can only refuse more.

### 3. Loading-access rule (hard, ST-03, ST-05)

- Validator (`tlo_validator.cargo`): `_check_loading_access` reports
  `ViolationCode.LOADING_ACCESS`, severity error, for each unit with no free way in against the
  units of lower `loading_rank`. Message: "{unit} cannot be loaded at step {rank}: every way in
  ({ways}) is blocked by {ids} placed earlier, or no opening in use lets it pass (ST-03, ST-05)".
  Units that pass no opening at all are left to `DOOR` (no double report).
- Validator public helper `ways_in(plan) -> Mapping[str, tuple[str, ...]]`: per unit, its free
  ways in at its rank, in the fixed order `rear`, `left`, `right`, `top`. Used by the check and by
  the API.
- `LOADING_ACCESS` joins `HARD_CONSTRAINT_CODES`, requirements `("ST-03", "ST-05")`.
- Assumption U1, stated in `docs/algorithms.md` and the user guide: every opening of the vehicle
  can be used at loading and at every stop.

### 4. Engine (`tlo_engine`)

- `Hold._corridors` implements section 2 on its own (rear passage, `zr`, roof corridor, no roof
  for AD-04); `fits_a_door` accepts roof openings. `can_take_out`, `has_way_in` and the
  delivery-order check inherit them.
- `Hold` refuses a candidate without a free way in against the units already placed (its rank is
  the next one): `UnplacedReason.NO_WAY_IN`, requirements `("ST-03", "ST-05")`. The check runs
  after the physical checks (zones, temperature, support and stacking, floor, tipping) and
  before the delivery order, so that a spot that is full or cannot be stacked keeps its reason
  (OP-06) and the costly scan runs only for otherwise feasible spots; the x-index limits it.
- The fill pass (`fill.py`) reports `NO_WAY_IN` instead of `NO_SPACE` for the same case.
- Engine blocking is at least as strict as the validator's (tolerance not larger), so a plan the
  engine returns never gets `LOADING_ACCESS`.
- Ordering preference: with a rear opening the order stays front to back, as today. The extreme
  points also start at the front edge of each side and roof opening, so that a unit can sit
  within the opening's span. Each cross-section is filled from the left wall as today: with both
  sides open the middle units then come in from the right, and with only a right side opening
  (the kerb side of a continental side-door van) the far side is loaded first. A vehicle that
  opens only on the left would fill along that wall only; filling it from the right wall is
  deferred with the sequencing pass (section 8).

### 5. Steps (`services/api`, I1)

- `StepOut.ways_in: list[Literal["rear", "left", "right", "top"]]`, from the validator's
  `ways_in`. Added in this step: it makes assumption U1 visible and lets the golden scenario be
  tested end to end.

### 6. Catalogue and scenarios

- `catalog.to_vehicle` stays unchanged: the catalogue has no side or roof opening data, and side
  openings are not guessed from the body type (DM-03). Curtainsider entries keep their rear door
  only, which is conservative.
- New golden scenario `tests/scenarios/curtainsider-side.json`: a curtainsider semi-trailer
  1360 x 248 x 270 cm with its kingpin and tridem, rear portal closed (no rear opening), left and
  right openings over the full length; 33 EPAL pallets 120 x 80 cm. Expected: 33 loaded, no
  error, every `ways_in` is `left` or `right`, both sides used.
- Unit tests (not golden): crates 262 cm high in a curtainsider with a 255 cm rear door pass only
  through the side; an open-top container with a roof opening takes a unit lowered from above.

### 7. Public interface

| Code or field | Kind | Requirements |
| --- | --- | --- |
| `RoofOpening`, `Vehicle.roof_openings` | domain model, default `()` | ST-05 |
| `ViolationCode.LOADING_ACCESS` | hard error | ST-03, ST-05 |
| `UnplacedReason.NO_WAY_IN` | unplaced reason | ST-03, ST-05 |
| `tlo_validator.cargo.ways_in` | validator function | ST-05 |
| `StepOut.ways_in` | API field | ST-05, SI-03 |

The OpenAPI enums, the web schema (Zod) and the fr, de and en texts of the new code and reason
are added. The change is additive (ADR-0052).

### 8. In scope and deferred

In scope (P2.35):

- `RoofOpening` and `Vehicle.roof_openings`, door passage through a roof opening.
- The shared corridor definition of section 2, in engine and validator.
- `LOADING_ACCESS` (validator), `NO_WAY_IN` (engine), the cross-section ordering preference.
- `ways_in` in the validator and in `StepOut`.
- Golden scenario `curtainsider-side.json`, unit and property tests, docs and translations.

Deferred to later plan steps (each needs its own step and, where it changes an interface, an
ADR):

- **Openings in use** as an input per plan or per stop (option U2), with its default; an owner
  decision because it changes existing scenarios.
- **Fork entry direction** (ST-03): filter rear and side ways by the placed fork-entry faces of
  pallets and IBCs (`ForkEntry`, `tlo_domain.article`).
- **Side reach**: an optional `side_reach_cm` of the forklift and a warning
  `side_reach_not_checked` when an equipment-handled unit uses a side way without it.
- **Loading mode** (dock or ground level) that ADR-0060 deferred to ST-05, for the ergonomic
  hand height.
- **Forklift floor-load warning** (ADR-0059) for units loaded from the side, where no forklift
  drives into the body.
- **UI**: step-card text ("load through the left side"), a 3D arrow, roof openings in the vehicle
  form and the 3D scene (`ui-designer` review).
- **Catalogue**: side and roof opening fields for curtainsider and open-top entries.
- **Reachability and rental check**: roof openings in the free-space reachability (CF-05) and the
  rental door check (LO-04).
- **Sequencing pass** (option E2) if the ordering preference leaves units out, and filling a
  vehicle that opens only on the left from the right wall. In the rental comparison fixture a
  private move now leaves more boxes in the larger van (the extreme points put some units near
  the doors before the space in front of them is full). In the golden scenario `multi-stop` one
  more 150 kg box (two instead of one) stays behind: above twice the manual reference it is
  moved with equipment, and the forklift needs its rear way free down to the floor. The other
  golden metrics and the golden document text are unchanged.
- Golden scenario for an open-top container loaded by crane (optional).

### Consequences

- Good, because every plan now has a loading sequence in which each unit has a straight way in
  through an opening, for rear, side and top loading alike.
- Known limits: for units carried by hand the way in is a straight corridor at the unit's own
  height; the loader's reach and standing space are not modelled (a box may be planned deep
  inside over a full lower layer), and neither is a sideways shift or a lift over low units,
  which costs fill only. The rear way of a narrow door accepts a small sideways move. The side
  reach of forks (about 120 cm) is not checked, and a top way out at a stop assumes lifting gear
  there. A reach model and the sequencing pass are planned together (section 8).
- Good, because code that does not know roof openings ignores them, which only refuses more.
- Good, because each step names its way in without trusting the engine, which makes the "all
  openings count" assumption visible to the loader.
- Bad, because the assumption may name an opening that cannot be used on site until the
  "openings in use" input exists.
- Bad, because the rear-passage and floor-to-unit conditions make LI-04 and AD-04 stricter; a
  golden scenario that changes must be explained, never re-baselined blindly.
- Bad, because the way-in check costs a corridor scan per candidate (watch OP-01, OP-02).
- Neutral: CF-05 and the rental check ignore roof openings for now, which under-reports what an
  open-top vehicle can take (conservative).

### Confirmation

- Domain tests: roof opening inside and outside the footprint; old JSON without
  `roof_openings` still valid.
- Validator and engine unit tests with markers ST-03 and ST-05: each way free and blocked, the
  rear-passage condition, `zr = 0` for a pallet and `zr = z0` for a carton, the roof way ignored
  for AD-04, a unit passing no opening (only `DOOR`).
- Property tests (Hypothesis) over random opening sets (rear only, left only, right only, both
  sides, rear plus roof):
  - every plan the engine returns passes the validator without `LOADING_ACCESS`;
  - monotone: a unit of a later rank never creates an error for a unit of an earlier rank;
  - removing an opening never turns an error into a pass;
  - mirroring a plan in y and swapping left and right openings gives the same errors;
  - a front-to-back, bottom-up order always loads through a rear door (and a unit loaded
    behind an earlier one gives `LOADING_ACCESS`, a unit test);
  - same seed, same plan.
- Golden scenario `curtainsider-side.json` as in section 6; existing scenarios keep their loaded
  counts and stay free of errors, or the change is explained in the PR.
- OpenAPI and web schema tests include the new code, reason and fields; fr, de and en texts
  present.

## More Information

Requirements ST-05, ST-03, FL-02, LI-04, AD-04, SI-03. Builds on ADR-0004, ADR-0005, ADR-0016,
ADR-0018, ADR-0023, ADR-0052, ADR-0059 and ADR-0060. Plan step P2.35. Reviewed with the
domain expert (2026-12-28). Roof openings are a project extension of FL-02. Decision support,
not certification (AR-07).

Amended by ADR-0068 (2026-12-29): a unit carried by hand no longer needs the straight rear
corridor; it needs a free lane within reach and a sideways shift of at most 25 cm. From the
side, forks reach `fork_side_reach_cm` (120 cm undeclared) and a loader the reach of ADR-0068.
