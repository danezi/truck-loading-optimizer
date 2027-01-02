# Domain model

The domain model lives in `packages/domain` (Pydantic models). It is the only code shared by the
engine and the validator. This page lists the main entities of the specification (§10.2); the
models are implemented step by step in Phase 1 and documented here as they land.

## Units and conventions

| Quantity | Internal unit | Notes |
| --- | --- | --- |
| Length | cm (float) | Converted from mm, m or inches only at the boundary |
| Mass | kg | |
| Force | N | Securing forces, packaging strength |
| Position | (x, y, z) in cm | x from the headboard toward the doors, y from the left wall, z from the floor |

Variable names carry the unit when it is ambiguous, e.g. `height_cm`, `max_payload_kg`.
Missing or estimated values are never silently replaced: they are flagged as such.

### Conversion at the boundary (`tlo_domain.units`)

Values from users, files and integrations are converted once, when they enter or leave the
system. The units are defined exactly; the factors are stored as the nearest double:

| Quantity | Accepted units | Factor to the internal unit |
| --- | --- | --- |
| Length | `mm`, `cm`, `m`, `in`, `ft` | 0.1, 1, 100, 2.54, 30.48 cm |
| Mass | `g`, `kg`, `t`, `lb` | 0.001, 1, 1000, 0.453 592 37 kg |
| Force | `N`, `daN`, `kN`, `kgf`, `lbf` | 1, 10, 1000, 9.806 65, 4.448 221 615 260 5 N |

`daN` is the unit of lashing capacity (LC) and standard tension force (STF) in EN 12195-1.
NaN, infinities, booleans and strings are rejected with `UnitConversionError`, and so is a
result that would overflow. Property tests check that every conversion round-trips within a
relative error of 10⁻¹².

## Core value types (`tlo_domain`)

All domain models derive from `DomainModel`: immutable and closed (unknown fields are
rejected). Numbers, flags and text are strict: `"12"` or `true` is never read as a number, `1`
or `"yes"` never as `true`, bytes never as text; integers are accepted for floats. Enumerations
accept their value (`"van"`) and sequences accept lists, as JSON, YAML and CSV deliver them.
Sets and one-shot iterators are rejected, so the order of every sequence and the serialised
output stay reproducible. A test walks every domain model and fails on a scalar field without
strict validation ([ADR-0008](adr/0008-vehicle-model.md)).

| Type | Fields | Notes |
| --- | --- | --- |
| `Point3` | `x_cm`, `y_cm`, `z_cm` | Finite, within ±10 km: positions and offsets |
| `Dimensions` | `length_cm`, `width_cm`, `height_cm` | Greater than 0, at most 10 km; `volume_cm3`, `footprint_cm2` |
| `Box` | `origin: Point3`, `size: Dimensions` | Axis-aligned; `origin` is the front, left, bottom corner; `max_corner_cm`, `center_cm` (tuples), `volume_cm3` |
| `Orientation` | `LWH`, `WLH`, `LHW`, `HLW`, `WHL`, `HWL` | Which original dimension lies along x, y and z |

`rotate(dimensions, orientation)` gives the placed size of an item. `distinct_orientations`
lists the orientations that give *different* placed sizes, in the canonical order above: one for
a cube, three for a square base, six otherwise. Its optional `allowed` argument receives the
orientations permitted by the loading rules.

The domain package holds value types only, **never rule logic** (ADR-0004). Checks such as "no
overlap", "inside the body" or "this side up" are written twice, independently, in the engine
and in the validator.

## Vehicles (`tlo_domain.vehicle`, FL-01 to FL-07)

A `Vehicle` is one load carrier: `van`, `rigid_truck`, `semi_trailer`, `drawbar_trailer`,
`centre_axle_trailer`, `container` or `swap_body`. A `Tractor` is the tractor unit of a
semi-trailer combination; the combination is composed per load plan. The design is recorded in
[ADR-0008](adr/0008-vehicle-model.md).

| Part | Fields | Requirement |
| --- | --- | --- |
| Identity | `name`, `make`, `model_designation`, `registration`, `kind`, `body_type`, `archived` | FL-01 |
| Cargo space | `interior: Dimensions` (usable length × width × height) | FL-02 |
| Openings | `wall` (`rear`, `left`, `right`), `offset_cm` along the wall, `sill_cm`, `width_cm`, `height_cm`; at least one. A side opening is the clear span between fixed posts: a fixed middle post makes two openings | FL-02 |
| Roof openings | `roof_openings`: `offset_x_cm`, `offset_y_cm`, `length_cm` (along x), `width_cm` (along y); at most four, none by default (sliding roof, open-top container; ADR-0061) | ST-05 |
| Weights | `gross_vehicle_weight_kg`, `tare_kg`, `payload_kg`, `tare_source` (registration, weighed, estimated) | FL-03 |
| Supports | ordered front to back: `kind` (`axle_group`, `kingpin`, `drawbar_coupling`), `x_cm`, `steering`, `driven`, `axle_count`, `axle_spacing_cm`, `air_suspension`, `twin_tyres`, `liftable`, `max_load_kg`, `min_load_kg`, `min_load_fraction`, `tare_load_kg` | FL-03, FL-04 |
| Load sharing | `load_sharing` (vehicle and tractor, at most two): `supports` (two neighbouring axle groups, front first, both with `tare_load_kg`, at most one liftable), `first_share_min`, `first_share_max` (share of the pair on the first group, 0 to 1), `lift_control` (`unknown`, `automatic`, `manual`); the supports must then form exactly two lever points (ADR-0064) | RE-04 |
| Operating masses | fuel, driver, AdBlue: `mass_min_kg`, `mass_max_kg`, `x_cm` | RG-03 |
| Load curve | manufacturer's curve: `x_cm` of the payload's centre of gravity → `max_payload_kg` | RE-03 |
| Geometry | `track_width_cm`, `floor.floor_height_above_ground_cm` (overturning, RE-02) | FL-04 |
| Floor | `max_load_kg_per_m2`, `max_forklift_axle_load_kg`, `material`, `friction_coefficient` (all optional; the ratings are checked since P2.33, ADR-0059) | FL-05, ST-02 |
| Equipment | `lashing_points` (position, `capacity_n`), `has_rails`, `rail_heights_cm` (optional, strictly ascending, at most 20, only with rails; ADR-0084), `locking_bar_count`, `has_double_deck`, `tail_lift_capacity_kg`, `body_certification` (EN 12642 L / XL, ISO 27956, ISO 1496), `certificate_conditions`, declared wall strengths in N | FL-06 |
| Zones | `kind` (wheel arch, refrigeration unit, bulkhead, movable bulkhead, temperature compartment, airflow clearance, door clearance, other), `region: Box`, `forbidden`, or limits `max_load_kg`, `temperature_min_c` / `temperature_max_c` | FL-07 |
| Temperature | `atp_class`, `body_temperature_min_c` / `body_temperature_max_c` | TE-01 |
| Air flow | `airflow` (cooled bodies only: a reefer, or temperature limits, a multi-temperature layout or a temperature compartment): `ceiling_cm`, `front_cm`, `rear_cm`, `walls_cm` gaps kept free for the refrigeration unit's air; a gap left out takes the rule set's `airflow` default (ADR-0063) | TE-03 |
| Multi-temperature | `multi_temperature`: 1 to 3 transverse `bulkheads` (`label`, grid `min_x_cm` / `max_x_cm` / `step_cm`, `thickness_cm`, `rigid`, optional `return_gap_cm` and `mass`: `mass_kg`, `in_tare`, optional `tare_cog_x_cm`) and one `band` more (`label`, `temperature_min_c`, `temperature_max_c`, optional `evaporator` with `label`, `x_cm`, `length_cm`, `drop_cm`, and optional `atp_class`), front to back; the plan records the chosen positions in `bulkhead_positions_cm` (ADR-0062, ADR-0069) | TE-02, TE-03, FL-07 |

Axle positions use the vehicle coordinate system: the steering axle of a van or rigid truck sits
in front of the headboard, so its `x_cm` is negative. The rear overhang follows from the last
axle and the interior length. Limits are the manufacturer's technical limits; legal limits come
from the rule sets, and the rules apply the stricter one. A minimum axle load is the larger of
`min_load_kg` and `min_load_fraction` × the actual total mass of the loaded vehicle (of the
whole combination for a tractor's axles). Operating masses come in addition to `tare_kg`. The
rules never allow more than `min(payload_kg, gross_vehicle_weight_kg − tare_kg − operating
masses)`, and never extrapolate a load curve beyond its first or last point. A zone's `max_load_kg` limits the
total mass of all items pressing on it (footprint overlapping the zone's footprint, at or above
its bottom), each counted in full.

A vehicle is rejected when its data are inconsistent:

- `payload_kg` above `gross_vehicle_weight_kg − tare_kg`, or a tare not below the gross vehicle
  weight;
- body type `container` on another kind of vehicle, or another body type on a container;
- an opening wider or higher than its wall, or a roof opening outside the roof;
- a zone outside the cargo space, a forbidden zone with limits, a reduced zone without one, a
  temperature range on a zone that is not a temperature compartment (or a compartment without
  one), overlapping temperature compartments, or a compartment range outside the body range;
- a multi-temperature layout with a band count other than bulkheads plus one, repeated labels,
  bulkheads not listed front to back, a range off its grid or leaving no room behind it, no
  layout that gives every compartment a length, a band outside the body range, or with
  temperature-compartment or movable-bulkhead zones as well;
- a lashing point off the body or floating in the cargo space: it must be on the floor, the
  headboard or a side wall (side rails may stick out up to 15 cm);
- supports that do not match the kind of vehicle: a van or rigid truck needs at least two axle
  groups, a steering front axle and a driven axle; a drawbar trailer at least two axle groups;
  a semi-trailer one kingpin in front of its axle groups; a centre-axle trailer one drawbar
  coupling in front of its axle groups; a container or swap body no supports; trailers have no
  driven axle; supports out of order, at the same position or with duplicate labels; axle data
  on a kingpin or coupling;
- a minimum or tare load above a support's maximum; known support tares more than
  max(50 kg, 5 %) away from `tare_kg`, or, when only some are known, already above it (smaller
  gaps are reported by the data-quality check);
- a load curve with fewer than two points, positions not strictly increasing or outside the
  cargo space, or values above the payload.

A `Tractor` is rejected when its tare is not below its gross vehicle weight, its gross
combination weight is below its gross vehicle weight, its first axle is not at `x_cm = 0` (its
origin), it lacks a steering or a driven axle, it rests on anything but axle groups, or its fifth
wheel is not between the front and the last axle.

Unknown values (floor data, tare distribution, wall strengths) stay `None`; the rules that need
them report the gap instead of assuming a value. Values from EN 12642, EN 12195-1, ISO standards
and 96/53/EC are taken from secondary sources until the official texts are available.

## Articles and load units (`tlo_domain.article`, MA-01 to MA-07)

An `Article` is one kind of load unit: reference, designation, shape, gross mass (with its
source: declared, measured or estimated), photos, contents, packaging, declared orientations
and stacking limits, underside material, centre of gravity, handling and lashing points, and
dangerous-goods data.

| Shape (`kind`) | Bounding box | Orientations the geometry admits |
| --- | --- | --- |
| `box` (carton, crate, container, furniture) | the box | all six |
| `pallet` (EUR 120 × 80, industrial 120 × 100, half 80 × 60, custom) | pallet with load; the base carries the load | upright only |
| `cylinder`, axis `vertical` | diameter × diameter × length | upright only |
| `cylinder`, axis `longitudinal` / `transverse` / `horizontal` | length × diameter × diameter | axis along x / along y / any horizontal |
| `cylinder`, axis `any` | length × diameter × diameter | all six |
| `long_goods` (tubes, profiles, panels) | the box, length the longest side | length never vertical |
| `bag`, `ibc`, `machine`, `roll_cage` | the box | upright only |

**Missing data are never optimistic (DM-03).** Content categories, fragility, moisture
sensitivity, packaging type (`unknown`), stacking flags and the underside material default to
"not declared"; the rules then apply the conservative assumption and flag it.

- **Contents:** one or more categories (glass, liquid, food, animal feed, chemical…), fragility,
  odour and soiling flags, and a temperature range that may be one-sided.
- **Packaging:** type, flute, measured BCT in N, ECT in N/cm and board thickness. Values that
  only a unit mistake can produce are rejected (ECT above 500 N/cm, thickness above 2 cm or
  outside the plausible range of its flute), and the flute must match the wall type.
- **Orientation:** `this_side_up` and an optional list of allowed orientations, which must not
  contradict each other. An undeclared carton may be laid on its side; its measured BCT then no
  longer applies and the strength rule uses `k_lying` × the smaller of the class-default
  estimate on the placed base and the upright BCT (ADR-0013).
- **Stacking:** `may_rest_on_others`, `nothing_on_top`, `max_levels` (load units of any kind
  above it, plus one) and `max_load_on_top_kg`. "Non gerbable" sets both restrictions.
- **Points:** the centre of gravity and the handling and lashing points are measured from the
  bounding box corner in the item's own frame and must lie inside the bounding box.
- **Dangerous goods:** UN number (four digits) and class are required. Classes 1, 2 and 7 never
  carry a packing group; for the other classes it is optional here because some entries (e.g.
  lithium batteries, UN 3480) have none. The per-UN check against ADR table A comes with plan
  step P2.08; until then a missing packing group counts as the most severe case. Danger
  labels (the primary label must belong to the class), classification code, tunnel code,
  physical state, quantities, limited and excepted quantities are recorded too.

Values from ADR, FEFCO and EPAL documents come from secondary sources until the official texts
are available.

**Rotations of placed items.** The six orientations are axis permutations: they fix the placed
size, not the physical pose. Each permutation matches four rotations (differing by half turns),
so a placement records one of the 24 rotations (`Rotation`, e.g. `+L+W+H`, `-W+L+H`), which
fixes where the centre of gravity and the handling and lashing points end up and whether the
item is upright, upside down or lying. "This way up" and upright-only shapes require an upright
rotation. The design is recorded in [ADR-0009](adr/0009-placement-rotations.md).

## Load lists (`tlo_domain.load_list`, LI-01, LI-04, LI-05, MA-08, SA-06, SA-07, ST-05)

A `LoadList` has a name, optional stops, at least one line, an optional `currency` of the
declared values (ISO 4217 code such as `EUR`, MA-08) and optional `loading_openings`.

- **Stop:** identifier, `sequence` in delivery order (1 is unloaded first, so it is loaded last),
  an optional name and optional `openings`. Identifiers and sequence numbers are unique.
- **Openings in use (ST-05, ADR-0067):** `loading_openings` and `Stop.openings` name the sides
  (`OpeningSide`: `rear`, `left`, `right`, `top` for the roof) that can be opened at loading and
  at that stop. At least one side, each once, stored in that fixed order. Undeclared (`null`)
  means the rear only: `sides_at_loading()` and `sides_at_stop(id)` give the set in use.
- **Fork reach from the side (ST-03, ADR-0068):** optional `fork_side_reach_cm`
  (`0 < value <= 400`): how far from a side wall the forklift at loading sets a unit down.
  Undeclared, 120 cm is assumed and the plan carries a `reach_assumed` warning.
- **Top-over lashing mode (AR-05, ADR-0079):** optional `securing` (`SecuringOptions`):
  `top_over_lashing` (default off) lets a stack that would tip sideways be held by top-over
  straps listed in the plan; the user turns it on only after confirming suitable straps, edge
  protectors, tension indicators and a trained person. Optional `strap_stf_n` and `strap_lc_n`
  describe the user's straps (N); they count only where lower than the rule set, and the STF
  may not exceed the LC.
- **Line (LI-01):** identifier, article, quantity (1 to 10 000), stop, free group such as a
  customer or a room (LI-04), priority (`mandatory`, `desired`, `optional`; SA-06; default
  `mandatory`), position wishes (on the floor, on top, near the doors, left or right side;
  SA-07; contradicting wishes are rejected), remarks, an optional `value` of one unit (the
  client's own currency, at least 0, finite; only the engine's value objective uses it, CA-04)
  and, for objects that can be taken apart, the parts of the dismantled form (LI-05). An
  assembled unit carries the line's value; a dismantled part carries none.
- **Customer requirements (MA-08, ADR-0065):** `customer_requirements` of a line, hard rules
  for every unit of it. `facing` turns a face (`+L`, `-L`, `+W`, `-W`) toward the `rear`,
  `front`, `left` or `right` of the vehicle (labels to scan, the operating side of a machine);
  `travel_axis` (`L` or `W`) lays an own axis along the direction of travel, either way round;
  `accessible` keeps the units reachable during the trip (nothing on top, a free way out to a
  rear or side opening). A face toward the rear or front must lie on the travel axis, a face
  toward a side must not. A line with a loading direction is never dismantled; the parts of a
  dismantled line keep only `accessible`.
- **Declared value:** `value` and `currency` are reporting only (MA-08): they never change a
  safety check. The API's plan figures give the total, the value loaded complete (a dismantled
  object counts only with all its parts) and the value per stop.
- When the list has stops, every line must name one of them; a list without stops has a single
  destination.

`LoadList.expand(dismantle=...)` turns the list into `ExpandedUnit` values: one per item, in list
order, with stable identifiers (`boxes/2` is the second unit of line `boxes`, `bed/1/2/1` the
first copy of part 2 of the first dismantled bed; the object is `bed/1`). The same list always
gives the same units in the same order (OP-05). The engine decides which lines to dismantle and
reports it (LI-05, ADR-0066); an object travels with all its parts or none, and the validator
warns (`partial_object`) when a plan loads it in part;
whether a plan respects the delivery order is a rule of the engine and the validator.

- **Identifiers** of stops and lines are case-sensitive, at most 64 characters, and never
  contain `/`, which separates the parts of a unit identifier.
- **Stop sequences** may have gaps (1, 3, 7), and stops that no line uses are allowed.
- **Caps:** a list holds at most 2 000 lines and 1 000 stops, a dismantled form at most 100
  parts, and a list expands to at most 10 000 units (assembled or dismantled). The engine's
  performance target is 500 items; the caps bound memory and computing time for any input.
- **Remarks** of a line travel with its units to the step card.
- The data-quality check (P1.07) will warn when the parts of a dismantled form weigh much less
  than the assembled object, which would understate payload and axle loads.

## Load plans (`tlo_domain.plan`, CA-06, OP-05, OP-06, QL-03)

A `LoadPlan` holds its inputs (vehicle, optional tractor, load list, dismantled lines), its
results and its provenance, so that an archived plan can be recomputed and re-checked
identically (QL-03).

| Part | Content |
| --- | --- |
| `Placement` | unit, minimum corner in the vehicle, `rotation` (one of the 24, ADR-0009), loading rank, the units it rests on, the load it receives in N |
| `UnplacedUnit` | unit and typed reason (`no_space`, `payload`, `axle_load`, `no_allowed_rotation`, `delivery_order`, `incompatible_goods`, …) with an optional detail (CA-06) |
| `Violation` | typed code, severity (`error`, `warning`), message, units concerned, measured value and limit with their unit of measure |
| `Provenance` | engine version, rule set and version, seed, objective and parameters sorted by name (OP-05, QL-03) |
| `Strap` | a top-over strap of the lashing mode: left and right anchor (indexes into the vehicle's lashing points), `x_cm` (the mean of their x), the floor unit whose stack it counts for (`credited_to`) and the loading step after which it goes on (`after_rank`) (AR-05, ADR-0079) |
| `EquipmentItem` | securing equipment the plan relies on, a required action (AR-06): `kind` (`anti_slip_mat`, ADR-0082; `edge_protector`, ADR-0083; `locking_bar`, ADR-0084, only on a vehicle with rails, its units sorted by loading rank), the unit(s) it serves, a `reason` and its requirement; an edge protector also names its `straps` (1-based numbers in the plan's strap list, sorted, no repeats) and its `purpose` (`packaging`: it protects the goods or their packaging; `strap`: it protects the strap from sharp edges). A mat carries neither field, and both are left out of its JSON. A locking bar may name a `stop_id`: it is set after unloading at that stop, on the load left then, and every unit it names is still on board (ADR-0084 section 9); left out of the JSON when set during loading. Items are sorted by kind, stop (loading first), loading rank of the first unit, units |

`load_on_top` (P1.12) reports a mass on top above a declared or defaulted stacking limit
(MA-05, DM-03); `crush` reports a carton above its admissible load (EM-01, EM-03 to EM-05).
`tipping` (an error) reports a unit that can tip and is not blocked (AR-04); the warnings
`blocking_capacity` (a wall that cannot hold the load pressing on it, AR-02) and `void` (a void
or a row of voids that needs a securing measure, AR-03, RP-04) ask for securing, which is
decision support (P1.15, ADR-0017). `lashing` gives an indicative strap count per stack
(ADR-0078). In the lashing mode, `lashing_required` (a warning in `REQUIRED_ACTION_CODES`, never
hidden) says that a stack holds only with its listed straps, and `strap_placement` (an error) a
strap pressing on a unit that takes nothing on top or on a lying cylinder, or a listed strap
that cannot be used as listed (van, weak anchor, several stops, loaded after it, no room to the
roof). A plan with straps has
`valid_only_with_straps` true (derived, serialised, checked when read back) (ADR-0079).

Every plan carries `notice`, the fixed text `DECISION_SUPPORT_NOTICE`: a trained person must
check and approve the plan and its securing before loading; it is not a certification (AR-07,
CLAUDE.md section 2.8). A plan with any other notice is refused, so every serialised plan, API
response and document shows it.
Every reason and every violation code maps to the requirement IDs it traces to
(`REASON_REQUIREMENTS`, `VIOLATION_REQUIREMENTS`); a test checks that each one exists in the
requirements index (OP-06). The placed size is derived from the article and the rotation, never
stored, so the two cannot disagree.

The model checks the bookkeeping only: every expanded unit is placed or unplaced exactly once;
loading ranks run from 1 without gaps; supports name placed units; violations name existing
units; a tractor goes only with a semi-trailer; straps only in the lashing mode, on existing
lashing points used once, the left anchor on the left half of the width and the right one on
the right half, sorted by position; equipment on placed units, once per kind and unit, sorted by kind and
loading rank, mats only with the mats input, an edge protector on one unit and naming only
listed straps. A violation of a hard constraint (§6.2) is
always an error, and every unplaced mandatory unit has an error-level `mandatory_not_loaded`
violation, so `has_errors` is false only for a plan that claims no breach. `supported_by` and
`received_load_n` are the engine's claims: the validator derives supports and loads from the
geometry and reports a unit loaded before its supports (ST-03), so the model accepts such a
plan for the validator to judge. Whether a placement is legal is
decided by the engine and, independently, by the validator. `LoadPlan.to_json()` gives the same
bytes for the same plan every time: no timestamps and no unordered collections.

## Vehicle catalogue (`tlo_domain.catalog`, FL-08, LO-01, LO-09)

`load_default_catalog()` reads the shipped catalogue (ADR-0024): standard models (standard and
mega semi-trailer, 7.5 t rigid truck, 3.5 t van, 20', 40' and 40' high cube containers) and
rental categories. Each `CatalogEntry` lists every `CatalogField` once as a `CatalogValue`, and
the licence category:

| Status | Meaning |
| --- | --- |
| `verified` | confirmed by the manufacturer or a partner |
| `unverified` | cited secondary source with URL and reading date, shown flagged |
| `derived` | computed from other values or a cited rule (the source says how) |
| `user` | entered by the user in an adjusted copy |
| `missing` | no source: no value, never an estimate |

`adjust(entry, changes, new_id=..., name=...)` copies a model with the user's values.
`to_vehicle(entry, accept_unverified=..., supports=...)` builds a vehicle once every required
value is present and the unverified ones are confirmed; axle data come from the actual
vehicle. Today only the containers are complete; the other entries need the user's values.

## Free spaces (`tlo_domain.free_space`, CF-04, CF-05, CF-06)

A `FreeSpaceReport` lists the free spaces of a plan, ranked, and its final indicators
(ADR-0022). Each `FreeSpace` is a maximal empty box with:

| Field | Meaning |
| --- | --- |
| `box` | the empty box (cm) |
| `large_enough` | every size reaches `min_usable_cm` |
| `hops` | boxes passed from an opening; `None` when it cannot be reached |
| `floor` | `floor` or `on_top` of units |
| `supported_fraction` | share of the base on the floor or on load-bearing top faces |
| `admissible_load_kg`, `load_area` | largest mass an item may have, and where it may go (0 and `None` for an unusable space) |
| `rank` | 1 = best: reachable, fewest hops, largest |

The report states the body, loaded, forbidden, free, remaining, unusable, too-small and
inaccessible volumes (cm³), the remaining weight (kg) and whether axle loads were checked. The
model checks ranks, that only large-enough spaces are reachable, and that a load area lies in
its space and goes with a positive load.

## Rule sets (`tlo_domain.rules`, RG-02, AR-01, EM-02)

The numbers the rules use are data, so that they can change without redeployment. A `RuleSet`
has an id, a version (`YYYY.N`), a validity period, a kind (law, standard, practice, project
assumption), a jurisdiction (`EU`, a country, `ANY` for standards and practices, `MULTI` for a
combination) and sections of sourced values:

| Section | Values |
| --- | --- |
| `weights` | maxima per vehicle configuration: articulated 4 or 5–6 axles, rigid 2 or 3 axles, single and drive axle, trailer tandem and tridem **per axle-spacing band**; minimum drive and steering axle shares |
| `accelerations` | forward, rearward, sideways, sideways for tipping (in g), vertical dynamic factor (EM-05) |
| `packaging` | safety factor S and the reduction factors k (humidity, humidity in a reefer, duration, overhang, stacking) |
| `stowage` | minimum support ratio, largest accepted gap, largest gap at the front wall |
| `securing` | friction factor fμ, anti-slip mat friction, vertical acceleration cz |
| `ergonomics` | reference mass for manual handling and the highest hand height per mass band (up to 5, 5–10, 10–15, 15–25 kg); heavier bands never higher, so an override lowering one band must lower the heavier ones too (ST-04, ADR-0060) |
| `airflow` | air gaps a reefer keeps when it declares none: `ceiling_cm`, `front_cm`, `rear_cm`; a larger gap is stricter (TE-03, ADR-0063) |
| `lashing` | friction-lashing safety factors `fs` per direction and `k` (higher `fs` stricter, lower `k` stricter), strap STF and LC (N, lower is stricter), the strap leg angle cap (degrees, lower is stricter), the minimum straps per free stack and the van sideways coefficient (in g; higher is stricter) (AR-05, ADR-0078); for the lashing mode the anchor offset (cm, lower is stricter), the edge margin, the strap pretension for the clamp force, the straps per long block, the length that needs two straps (lower is stricter), the smallest leg angle and the roof clearance (ADR-0079) |
| `friction` | friction factor per underside (planed wood, plastic pallet, steel crate) and floor (plywood, grooved aluminium, steel sheet); lower is stricter (AR-05, ADR-0078) |

Every value carries its source and a `verified` flag. All shipped values come from secondary
sources or are project assumptions, so all are flagged unverified (Phase 0 gate, risk R1).

| Shipped set | Kind | Content |
| --- | --- | --- |
| `EU-96-53` | law | Directive 96/53/EC: 40 t on 5–6 axles, axle limits per spacing band, 25 % on the drive axle |
| `DE` | law | 40 t (44 t intermodal is not modelled yet), 11.5 t drive axle |
| `FR` | law | 44 t national; the 40–44 t limits (12 t drive axle, 27 t tridem) applied at every weight |
| `EN-12195-1` | standard | 0.8 / 0.5 / 0.5 g, 0.6 g for tipping, fμ 0.75, anti-slip mat 0.6, cz 1.0; lashing fs 1.25 / 1.1 / 1.1, k 2.0; friction table (planed wood 0.30 / 0.25 / 0.20, plastic pallet 0.20 / 0.15 / 0.15, steel crate 0.25 / 0.25 / 0.20 on plywood / grooved aluminium / steel sheet) |
| `VDI-2700` | practice | 0.8 / 0.5 / 0.5 g (no tipping value) |
| `FORWARD-1G` | practice | 1.0 g forward |
| `TLO-DEFAULTS` | project | S 2.0, k humidity 0.8 (reefer 0.45), duration 0.6, overhang 0.6, stacking 0.4, lying 0.5; carton defaults ECT 30 / 70 / 110 N/cm and board 0.15 / 0.45 / 1.2 cm; minimum support 0.8, gap 10 cm, front-wall gap 0 cm, vertical factor 1.3, steering axle 20 %, density bands; manual handling up to 25 kg, hand heights 175 / 150 / 130 / 110 cm; straps STF 2500 N, LC 20 000 N, leg angle at most 60 degrees, at least 1 strap per free stack, vans sideways 0.8 g |

**Combining.** `strictest(sets, on=date)` takes, value by value, the most conservative one: the
lowest maximum, the highest minimum, the highest acceleration, the highest safety factor, the
lowest reduction factor and the smallest gap. Ties keep the source of the first set. The
ergonomic bands are then clamped so that a heavier band is never higher than a lighter one. Every set
must be valid on the transport date. A plan combines the crossed countries, the chosen
acceleration set (AR-01) and `TLO-DEFAULTS`; the French 44 t therefore never applies to an
international transport.

**Client parameters (EM-02).** `with_overrides` is applied to the result of `strictest`. It lets
a client tune the packaging factors and the minimum support within safe bounds (S ≥ 1,
0 < k ≤ 1, support ≥ 70 %). Legal weights, accelerations, gaps, securing factors and ergonomic limits may only
become stricter, and only when a selected set defines them: a fixed value enters only through a
versioned, sourced rule set. Overridden values are marked `client override:` and never count as
verified.

**Traceability (QL-03).** A combination gets a short stable id (`STRICTEST-` and a hash) and
lists every set it was made of as `id@version` in `components`. Sets without a common validity
period are refused. Why this resolution lives in the domain package is recorded in
[ADR-0010](adr/0010-rule-set-resolution-in-domain.md).

**Obligations of the rules (P1.12 to P1.15).**

- A value that no selected set defines is a **blocking gap** for the check that needs it.
- Limits that depend on the vehicle apply only to the matching band; a configuration that no
  field covers (e.g. a 7-axle combination) is a blocking gap. The lower of the legal and the
  manufacturer limit always applies.
- In a reefer, or when the vehicle or article temperature is unknown, the humidity factor is
  `min(k_humidity, k_humidity_reefer)`.
- Without `sideways_tipping_g`, the tipping check uses the larger sideways value or reports a
  blocking gap.
- Intermodal 44 t (3-axle tractor, container or swap body) is not modelled yet; the stricter
  40 t applies.

## Data quality (`tlo_domain.data_quality`, SA-05, DM-01, DM-02, DM-03)

The data are checked and completed before the engine runs, so that nothing is guessed silently
and nothing disappears unseen ([ADR-0011](adr/0011-shared-data-preparation.md)).

| Situation | Result |
| --- | --- |
| A draft line without complete dimensions (DM-01) | **blocking** finding; the line is excluded from the list, never placed, and recorded in the plan as an `ExcludedLine` with reason `missing_data`; a mandatory one needs an error-level `mandatory_not_loaded` violation |
| A draft line without weight (DM-02) | estimated as a **band**: low and high density of its content categories (rule set `densities`) × volume; `gross_mass_kg` is the high value and `mass_low_kg` the low one; the article is marked `estimated` |
| No density band for a category, or an estimate above 1 000 t | **blocking**: the weight must be entered |
| Estimated weight or dimensions in a plan | every such unit appears in an `estimated_data` warning (enforced by the plan model) |
| Density outside 10 to 12 000 kg/m³ (SA-05) | warning, e.g. a 2 m³ carton declared at 0.5 kg |
| Unknown fragility (DM-03) | warning; stacking limited to one item on top carrying at most the article's own low mass |
| High fragility | nothing on top, whatever else is declared |
| Dismantled parts lighter than the object by more than max(1 kg, 2 %) | warning; the parts' masses count, so the engine never takes the object apart and the validator refuses a plan that loads it in parts (`dismantled_parts`, ADR-0066) |

Draft lines carry where their values come from (`declared`, `measured`, `estimated`), so that a
value proposed by a photo or an assistant stays marked until the user confirms it.

**Which end of an estimate.** Rules use the high mass for payload, axle overload, crushing of
the items below and securing forces, and the low mass for minimum axle loads and for allowances
that grow with the item's own mass (`Article.mass_band_kg`).

`conservative_stacking(article)` returns the limits to apply with a `defaulted` flag. A
declared limit is kept, stricter ones are never relaxed, unknown fragility never allows
unlimited stacking, and a defaulted load limit is combined with the packaging strength limit by
taking the smaller value. `has_strength_model(article)` tells whether that strength limit
exists: only a box in a corrugated carton or of unknown packaging has one (ADR-0013). A pallet,
bag, cylinder, crate or drum gets its limits from its stacking declarations or the
conservative default; board data declared on it are kept but not used until a unit-load model
exists. The density bands per category are project assumptions in the
`TLO-DEFAULTS` rule set, flagged unverified, to be calibrated on the pilot's data.

## Content categories and compatibility (`tlo_domain.compatibility`, CO-01, CO-02, MA-02)

The contents of an item determine default handling rules (specification §4.3), and pairs of
contents may need to be kept apart. Both are versioned data with sources
(`data/compatibility.json`, `TLO-COMPATIBILITY`), like the rule sets.

The design and its guard against shared bugs are recorded in
[ADR-0012](adr/0012-content-handling-in-domain.md). A plan records the compatibility data it
used (`Provenance.compatibility_id` and `compatibility_version`).

**Tags.** Rules apply to *tags*: the content categories of an article, `unknown_contents` when
none is declared (it could be food, DM-03), the traits `odorous`, `odour_sensitive` and
`soiling`, `liquid` for every IBC, drum or liquid dangerous good whatever its category, and
`dangerous_goods` for every article with ADR data. Deriving a tag can only add restrictions.

**Handling defaults (MA-02).** Each category has defaults from §4.3, e.g. glass: this way up,
nothing on top (or a very limited load), never in the door row, lateral blocking; liquids:
upright, low; electronics: shock- and moisture-sensitive, central zone; heavy loads: floor,
centre, little load on top; textiles: on top. Several categories combine (every restriction
applies; floor beats top). `Article.handling_overrides` can add a rule, or lift one with a
`source`; `effective_handling` returns the lifted defaults with that source, to be shown on
the plan. Restrictions that follow from the article's declarations or from
law cannot be lifted: declared orientation and stacking, a temperature range (TE-01), unknown
or high fragility (limited load on top; high: nothing on top, DM-03), dangerous goods accessible and liquid ones
upright (AD-04).

**Compatibility (CO-01, CO-02).** One rule per unordered pair of tags:

- `relation`: `forbidden`, `separated` (minimum distance in cm, or a partition when allowed) or
  `allowed`; symmetric. Unlisted pairs are allowed; the table lists exceptions.
- `never_above` (a never above b) and `never_below` (b never above a); `never_next_to`
  (symmetric), refused until its distance threshold is defined.

`CompatibilityData.between(a, b)` returns a `PairCheck`: the strictest relation over all tag
pairs, the largest separation distance, whether a partition is allowed for every separated
pair, the above/below/next-to restrictions and the rules that apply with their sources, so that
every rejection can be explained (OP-06). The words "above", "next to" and "separated" are
defined in [Algorithms](algorithms.md#shared-geometric-definitions).

Shipped rules (project assumptions unless §4.3 states them, all flagged in their source):
liquids and chemicals never above sensitive goods; chemicals and liquids never on each other;
chemicals separated 80 cm from food, feed, pharmaceuticals and undeclared contents; odorous
goods separated 50 cm from food, feed, pharmaceuticals, odour-sensitive goods, textiles and
undeclared contents; soiling goods separated 50 cm from food, feed, pharmaceuticals and
undeclared contents, and never above food, feed, pharmaceuticals, textiles, furniture or
electronics;
heavy metal never above fragile, soft, leaking, undeclared or dangerous goods; dangerous goods
of any class separated 80 cm from food, feed, pharmaceuticals and undeclared contents and never
above them. Between chemicals or dangerous goods and food-like goods, a wall of other units
may replace the distance (`separator_units_allowed`, as ADR 7.5.4 (b)); for odours and dirt
only a partition does. Nothing is `forbidden` by default. A dangerous-goods unit without
content categories is identified by its UN number and is not "undeclared contents".

The ADR tables are separate versioned data (`tlo_domain.adr`, `data/adr_mixed_loading.json`):
ADR 7.5.2.1 by label group, 7.5.2.2 by compatibility group of class 1, the exemptions of
7.5.2.4 and the food precautions of 7.5.4, with their edition (ADR 2025) and source. A new ADR
edition is a new data file, checked for symmetry and known notes when it is loaded (AD-01).
A plan with dangerous goods always carries the `adr_review_required` warning: the safety
adviser validates it (AD-05).

## Main entities

```mermaid
erDiagram
    VEHICLE_MODEL ||--o{ VEHICLE : "is instance of"
    SITE ||--o{ VEHICLE : hosts
    ARTICLE ||--o{ MEASUREMENT : "measured by"
    LOAD_LIST }o--o{ ARTICLE : contains
    LOAD_PLAN }o--|| VEHICLE : uses
    LOAD_PLAN }o--|| LOAD_LIST : loads
    LOAD_PLAN ||--o{ PLACEMENT : contains
    LOAD_PLAN }o--|| RULE_SET : "checked against"
    LOAD_PLAN ||--o{ CORRECTION : "corrected by"
```

| Entity | Key attributes |
| --- | --- |
| Site | Address, docks, time zone, default rule sets |
| Vehicle model | Type, usable dimensions, doors, gross vehicle weight, tare, axles, body certification, lashing points, load curve |
| Vehicle | Registration, model, site, availability, deviations from the model |
| Article | Reference, unit type, dimensions, weight, content, packaging, BCT/ECT, orientation, stacking, ADR, temperature range |
| Measurement | Article, source (photo, LiDAR, station), values, confidence, validated by, date |
| Load list (shipment) | Stops; lines with article, quantity, stop, group, priority, position wishes, dismantled form |
| Load plan | Vehicle, shipments, objective, parameters, engine and rule versions, status |
| Placement | Plan, item, position x/y/z, rotation (ADR-0009), loading rank, supports, load received, securing instruction |
| Rule set | Country or customer, version, effective date, content (weights, axles, ADR, compatibilities) |
| Correction | Plan, user, action, reason, date |
