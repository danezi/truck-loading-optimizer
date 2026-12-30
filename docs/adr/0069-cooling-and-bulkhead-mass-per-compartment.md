---
status: accepted
date: 2026-12-29
---

# 0069 Cooling and bulkhead mass per compartment: an evaporator and an ATP class per band, the bulkhead mass in both axle checks, the bulkhead face as a void and return-air boundary

## Context and Problem Statement

Plan step P2.75 completes the multi-temperature layout of ADR-0062 (TE-02). ADR-0062 left these
gaps, all flagged by one warning on every plan with a layout (sections 3, 6 and 8):

- **Cooling.** Each compartment is cooled by its own evaporator: the host unit at the headboard
  for the front compartment, a remote evaporator under the ceiling for the others. A bulkhead
  position that leaves a compartment without its evaporator, or puts a bulkhead across one,
  breaks the cold chain there. The engine does not know where the evaporators are, and no unit
  is kept away from a bulkhead face where the air returns.
- **Bulkhead mass (RE-01).** A bulkhead weighs about 40 to 100 kg (secondary value,
  unverified). Whether the registered tare includes it, and where it stood when the tare was
  taken, decides whether moving it shifts load between the supports (same gross mass) or adds
  mass. The minimum steering-axle load can be the binding case.
- **ATP class per compartment (TE-01).** A multi-temperature certificate gives a class per
  compartment. Applying the vehicle's single `atp_class` to every band is optimistic for a
  remote-evaporator compartment, which may only reach class A.
- **Voids at a bulkhead face (AR-03, domain review of P2.36).** A bulkhead holds no load, but
  the void check measures through the slab to the next unit or to the rear doors.
- **Air-flow clearances (TE-03, domain review of P2.36).** A bulkhead may cross any
  `AIRFLOW_CLEARANCE` today (`_CROSSABLE`). It should cross only the air layer under the whole
  ceiling and the wall channels, not a return-air gap.

## Decision Drivers

- Safety first (CLAUDE.md 2.1): when data are missing, keep a warning or take the worse case;
  when in doubt, refuse.
- Independent validation (ADR-0004): one written definition in `docs/algorithms.md`, two
  implementations; the engine is at least as strict as the validator.
- Pure, deterministic packages (ADR-0005); additive public changes (ADR-0052): every new field
  is optional, and a vehicle without a layout keeps today's plan bytes and results.
- No silent fallbacks (DM-02): every assumed value is flagged `ESTIMATED_DATA`.
- Reuse: operating masses in the axle checks, the clearances of ADR-0063, the void finder of
  ADR-0017, the bulkhead rules of ADR-0062.
- Smallest change that meets the acceptance criteria of P2.75; the rest deferred explicitly.

## Considered Options

- Evaporators: **E1** one optional evaporator per band, a fixed x-range that compartment `j`
  must contain; **E2** a free list on the vehicle, each compartment cooled by whatever lies in
  it; **E3** evaporators mounted on a bulkhead.
- Bulkhead mass: **M1** internal point masses at the chosen position, and a removed mass at the
  tare position when the tare includes it; **M2** an `OperatingMass` entry; **M3** an envelope
  over every grid position, ignoring the chosen one.
- Voids: **V1** the bulkhead face bounds a void like a wall that holds nothing; **V2** status quo.
- ATP: **A1** an optional class per band, the vehicle class for the host-unit compartment only;
  **A2** a table of certified configurations (position ranges to classes).

### Pros and cons of the rejected options

- **E2.** Good, because more evaporators than compartments can be described. Bad, because a
  multi-temperature controller numbers its evaporators per compartment (common practice,
  unverified): assignment by location could keep the frozen band with the chilled evaporator.
- **E3.** Good, because such bulkheads exist (secondary source, unverified). Bad, because it
  changes the compartment geometry and the bulkhead mass; deferred.
- **M2.** Bad, because an operating mass has a fixed x and cannot be negative: it neither
  follows the chosen position nor removes the share already in the tare, so "moving a bulkhead
  shifts the axle loads without changing the gross mass" cannot be met.
- **M3.** Bad, because the position is in the plan, and an envelope over a 10 m rail is far too
  conservative for the steering axle. It is kept only for an unknown tare position (section 3).
- **V2.** Bad, because the void includes the slab and is measured to the wrong boundary.
- **A2.** Good, because a compartment's class can depend on its size. Bad, because no
  certificate model or source is at hand (risk R1); a flagged assumption replaces it (section 4).

## Decision Outcome

Chosen option: "E1 one evaporator per band", with "M1 internal point masses", "V1 the
bulkhead face bounds a void" and "A1 a class per band", because together they remove each assumption of ADR-0062
where the data exist, keep a flagged warning or the worse case where they do not, and reuse the
existing mechanisms of both packages.

### 1. Domain (`tlo_domain.vehicle`, `tlo_domain.catalog`)

| Model and field | Type | Meaning |
| --- | --- | --- |
| `Evaporator.label` | label | e.g. `host`, `E2` |
| `Evaporator.x_cm` | non-negative cm | front edge along x |
| `Evaporator.length_cm` | non-negative cm | extent along x; 0 only for a host unit in the front wall (`x_cm` = 0) |
| `Evaporator.drop_cm` | non-negative cm, default 0 | depth of the hanging unit below the ceiling |
| `CompartmentBand.evaporator` | `Evaporator \| None = None` | the evaporator that keeps this band |
| `CompartmentBand.atp_class` | label or `None` | this compartment's class on the certificate |
| `BulkheadMass.mass_kg` | positive kg | mass of the bulkhead |
| `BulkheadMass.in_tare` | flag, required | the registered tare and support tares include it |
| `BulkheadMass.tare_cog_x_cm` | cm in `[0, L]` or `None` | x of its centre of mass when the tare was taken; only with `in_tare`; `None` = unknown |
| `MovableBulkhead.mass` | `BulkheadMass \| None = None` | |
| `MovableBulkhead.return_gap_cm` | non-negative cm or `None` | free air gap at each face; `None` = rule-set default |
| `CatalogLayout` | `layout`, `status`, `source`, `note` | a layout with its provenance (LO-09) |
| `CatalogEntry.multi_temperature` | `CatalogLayout \| None = None` | |

Validation at the boundary:

- `tare_cog_x_cm` is `None` when `in_tare` is false; within `[0, L]` (checked on the vehicle).
- `length_cm > 0` whenever `x_cm > 0`; each evaporator inside the body (`x_cm + length_cm <= L`,
  `drop_cm < H`); labels unique; declared evaporators in band order without overlap;
  `evaporator {label}` joins the derived names that no fixed zone may carry.
- `CompartmentBand.atp_class` must match the validator's ATP pattern
  `^(?:[FRC][NR][A-F]|I[NR])$` (spaces removed, upper case), so a typing error is refused at
  the boundary instead of turning into "not recognised" later.
- `MultiTemperatureLayout.foremost()` honours the evaporator bounds of section 2, so the domain
  still guarantees a layout admissible with respect to the ranges and the evaporators (zones
  and air gaps, checked by the rules, can still leave none).
- `to_vehicle` copies a catalogue layout; an `unverified` one needs `accept_unverified=True`.

User guide: if unsure whether the tare includes the bulkhead, declare `in_tare` with an unknown
position, never `false`.

### 2. Cooling and air (shared written definition, `docs/algorithms.md`, TE-02, TE-03)

For positions `x_1 < ... < x_n`, compartment `j` = `[a_j, b_j]` (ADR-0062 section 2), tolerance
`tol`:

- **Containment.** A band's evaporator `[e_j, e_j + l_j]` satisfies `a_j - tol <= e_j` and
  `e_j + l_j <= b_j + tol`. Per bulkhead this is an interval bound, `x_k >= e_(k-1) + l_(k-1)`
  and `x_k + t_k <= e_k`, so the foremost search of ADR-0062 stays complete. A slab can no
  longer cross an evaporator.
- **Evaporator air layer.** Each declared evaporator adds a clearance `evaporator {label}`:
  `[e_j, e_j + l_j] x [0, W] x [H - d_j - c, H]`, with `c` the effective ceiling gap of ADR-0063
  (declared, default, or 0 when the rule set lacks it), clipped to the body. Full width is
  conservative (unverified).
- **Return air at bulkhead faces.** At both faces of each set bulkhead (the throw direction of
  the evaporators is not modelled), a full-cross-section clearance `return air {label} front` =
  `[x_k - g_k, x_k]` and `... rear` = `[x_k + t_k, x_k + t_k + g_k]`, clipped to its
  compartment. `g_k` is `return_gap_cm`, else the larger of the body's rear-door gap of ADR-0063
  and the rule set's `airflow.rear_cm` (10 cm, unverified): a body declared without a rear gap
  must not silently give its bulkheads none (DM-03, domain review of the code). An undeclared gap is named in the cooling warning; a declared gap below
  the default gets the "below the default" warning of ADR-0063. A compartment shorter than its
  gaps holds nothing (conservative).
- **Crossable clearance.** A slab may share a volume with an air-flow clearance only when it is
  a *full ceiling layer* (x over `[0, L]`, y over `[0, W]` within `tol`, top at `H`, bottom
  above the floor) or a *wall channel* (x over `[0, L]`, touching exactly one side wall,
  narrower than half the width). Every other clearance is an obstacle: the derived front and rear gaps, evaporator
  layers, and any local, return-air or partial declared `AIRFLOW_CLEARANCE` zone. The return
  gaps of the bulkheads themselves are derived from the slabs and are not obstacles for slabs.

### 3. Bulkhead mass (shared written definition, RE-01, RE-03)

For bulkhead `k` with mass `m`, thickness `t_k`, set at `x_k`, set centre `s_k = x_k + t_k / 2`:

- **In the tare, known position `r`.** Point mass `m` at `s_k` and `-m` at `r`: a pure moment,
  gross mass unchanged, support loads shifted by the lever rule.
- **In the tare, unknown position.** `m` at `s_k`, `-m` at `p_min = min_x_cm + t_k / 2`, and one
  extra bounded variable `v` in `[0, m]` acting `+v` at `p_min` and `-v` at
  `p_max = max_x_cm + t_k / 2`. The support loads are linear in the tare position, so the
  existing worst-corner evaluation takes the worse extreme for every check; the gross mass stays
  unchanged. A warning names the bulkhead.
- **Not in the tare.** `m` at `s_k`, counted once in the gross mass and the support loads, once
  in the payload check (`PAYLOAD`, the engine's payload budget, bodies without supports too),
  and in the load curve (RE-03) payload and centroid.
- The in-tare pair is not added to the load curve (the curve is about payload; the axle checks
  cover the shift). Both cases are left out of RE-02 (centre-of-gravity height and lateral
  offset): a bulkhead is centred and its height is not modelled.
- The masses act in every travel state (full load and after each stop), in the minimum and
  maximum cases and in every load-sharing configuration (ADR-0064).
- **Loading progress** (`loading_progress`, SI-05, which exists): before the bulkhead's
  `before_step` it is at its tare position (shift 0) or not counted (not in the tare); from that
  step on it is at its set position. A bulkhead set "after loading" appears in no loading step.
- **Presentation.** No negative mass is ever shown. Lists of acting masses show one line
  "bulkhead B1 shift" (in the tare, with the kg moved and from where to where) or "bulkhead B1"
  (not in the tare, with its mass). `LoadState.mass_kg` and its centre of gravity stay those of
  the units.

### 4. Validator (`tlo_validator`)

Hard errors (no new code):

- `BULKHEAD_POSITION`, requirements become `("TE-02", "FL-07", "TE-03")`: from
  `check_bulkheads` when a compartment does not contain its evaporator or a slab crosses a
  declared clearance that is not crossable; from `check_airflow(plan, rules)` when a slab
  crosses a derived front or rear gap (only that function has the rule set).
- `AIRFLOW` (TE-03): a unit in an evaporator layer or a bulkhead return gap.
- `PAYLOAD`, `AXLE_OVERLOAD`, `AXLE_UNDERLOAD`, `LOAD_CURVE` and the gross weights include the
  masses of section 3 in `check_axles`; `load_states`, `support_loads` and `loading_progress`
  show them.
- `TEMPERATURE` (TE-01): a unit in compartment `j` is checked against `bands[j].atp_class`; if
  none, the vehicle's `atp_class` applies **only to compartment 0**, and only when the host
  unit cools it (no remote evaporator declared for band 0, code review). A band
  behind a bulkhead without its own class has no class: its ranged units are checked as without
  a class, and if the band's lower limit is below 0 °C every ranged unit placed there gets
  `TEMPERATURE` "compartment X has no ATP class: a remote evaporator may only reach class A"
  (a unit without a range has no band to keep; the freezing warning of ADR-0062 covers it).

Warnings (`ESTIMATED_DATA`), replacing the single warning of ADR-0062 section 3:

| Warning | Emitted when | Disappears when |
| --- | --- | --- |
| Setting: "set bulkhead B1 at 560 cm before loading step 14" | a layout is chosen | the web app shows it (P2.76) |
| Cooling: "the cooling of compartments X is not verified: evaporator or bulkhead return gap not declared (TE-02, TE-03)" | a band has no `evaporator`, or a bulkhead has no `return_gap_cm` | every band has an evaporator **and** every bulkhead declares `return_gap_cm` |
| Return gap below default (ADR-0063 wording) | a declared `return_gap_cm` is below the default | the value reaches the default |
| Mass: "mass of bulkheads X not declared: its shift is not in the axle loads (RE-01, TE-02)" | a bulkhead has no `mass` | every bulkhead has one |
| Tare position: "tare position of bulkhead B1 unknown: the worse end of its range is used (RE-01)" | `in_tare` with `tare_cog_x_cm` `None` | the position is declared |
| Certificate: "per-compartment ATP classes assumed valid for every position in the declared range; check the certificate (TE-01, TE-02)" | any `atp_class` of a band is used | (deferred confirmation flag) |
| "No ATP class" (existing) | ranged units in a compartment with neither a band class nor the vehicle class applicable | a class applies |

The setting, cooling, return-gap, mass and tare-position warnings come from `check_bulkheads`
and `check_airflow`; the ATP lines from the temperature check. The freezing warning of ADR-0062
is unchanged.

Voids and securing (`find_gaps`, `_row_voids`, AR-03, warnings as today):

- Each slab bounds the voids of the units facing it: from a unit in front, to `x_k`; from a
  unit behind, to `x_k + t_k`. A gap above `max_gap_cm` is a `void` "to bulkhead B1". With
  return gaps every face has a void of at least `g_k`, which is the intent: securing is needed.
- `Gap` gains `bulkhead: str | None = None`; `wall` stays `None`; `unit_ids` hold the unit
  only. Hint `LOCKING_BAR` with the text "locking bar anchored in the side-wall rails, rated for
  the blocking force; do not load against the bulkhead" when the body has rails or locking bars,
  else `LASH_DIRECTLY`. No dunnage or bracing against a bulkhead (no rated strength).
- Rows are summed per compartment: slabs split a row, and a slab is not free space.
- A slab is not a blocking surface: no contact chain of `_Chains` passes or ends at it, and a
  tipping message names it ("not against bulkhead B1: it holds nothing"). The units resting
  against a face, their contact chains and the units on them get a `blocking_capacity` warning
  with the force they need to be secured against: the rule set's `rearward_g` at the front face,
  `forward_g` at the back face, never a hardcoded value; without the coefficient the warning
  says the securing cannot be sized (DM-03). Implemented in P2.84 (validator only: the engine
  already keeps every unit stable by itself).

### 5. Engine (`tlo_engine`)

- `compartments.admissible` applies containment and the crossable rule; it is called on the
  vehicle with the engine's derived clearances appended (declared and default gaps). Each ideal
  is clamped into its evaporator bounds; the demand estimate counts the thicknesses only (the
  return gaps cost fill, not safety; a later tuning may subtract them).
  `MAX_POSITION_TRIES` and `MAX_LAYOUT_PROBES` are unchanged.
- `tlo_engine.airflow` appends the evaporator layers and, per chosen layout, the bulkhead return
  gaps as forbidden `AIRFLOW_CLEARANCE` zones of the hold's effective vehicle; an intruding
  candidate is refused with `ZONE`.
- `AxleModel(vehicle, tractor, rules, bulkhead_positions_cm=())`: the masses of section 3 join
  the carrier's internal masses (negative and bounded variables allowed internally), the
  payload budget and the load curve as section 3 says. Each candidate layout gets its own model;
  `recompute` and `fill` use the plan's positions.
- `Hold`'s ATP check follows section 4 (compartment-0 fallback, classless frozen band refused
  with `TEMPERATURE`).
- Strictness: tolerances on the safe side (ADR-0062), so an engine plan never gets
  `BULKHEAD_POSITION`, `AIRFLOW`, `TEMPERATURE` or an axle error from these rules. No new
  `UnplacedReason`; "no admissible bulkhead layout" keeps its `ZONE` detail and names what blocks.

### 6. Public interface

| Code or field | Kind | Requirements |
| --- | --- | --- |
| `Evaporator`, `CompartmentBand.evaporator` | domain, default `None` | TE-02, TE-03 |
| `MovableBulkhead.return_gap_cm` | domain, default `None` | TE-03 |
| `CompartmentBand.atp_class` | domain, default `None` | TE-01, TE-02 |
| `BulkheadMass`, `MovableBulkhead.mass` | domain, default `None` | RE-01, RE-03, TE-02 |
| `CatalogLayout`, `CatalogEntry.multi_temperature` | domain, default `None` | FL-08, LO-09, TE-02 |
| `ViolationCode.BULKHEAD_POSITION` requirements + TE-03 | code metadata | TE-03 |
| `Gap.bulkhead` | validator, default `None` | AR-03 |
| `AxleModel(..., bulkhead_positions_cm=())` | engine, default `()` | RE-01 |

No new violation code or reason. OpenAPI, the Zod schema and the catalogue endpoint carry the
new fields through the embedded models; fr, de and en texts for the new warnings and hint.

### 7. In scope and deferred

Implemented in two plan steps. **P2.75**: sections 1, 2 and 4 except the voids, the
`Evaporator`, `return_gap_cm` and `atp_class` fields, the catalogue entry, and the engine
rules of section 5 except `AxleModel`; until P2.82 the mass warning reads "the shift of the
bulkheads' mass with their position is not in the axle loads: the tare is taken to include
them". **P2.82**: section 3 (`BulkheadMass`, `MovableBulkhead.mass`, `AxleModel`) and the
tare-position warning; ADR-0071 amends section 3 (unknown tare inclusion, an unknown weighing
position over the whole cargo space) and moves its presentation to **P2.85**. **P2.84** (split
from P2.82): the voids and securing at a bulkhead face (section 4).

In scope overall: sections 1 to 6; `docs/algorithms.md`, `docs/domain-model.md`, the user guide
(fr, de, en: evaporators, return gaps, bulkhead mass and tare, ATP per compartment, securing at
a bulkhead); a catalogue entry `semi-trailer-reefer-multitemp` (Krone SDR 27 eL4-MT data
sheet, 05/2021): its interior, unverified; its tare (printed without the cooling unit) and its
layout (no rail range, pitch, thickness, mass or evaporator position published) missing. Every
value names its source. A copy of an entry whose layout is missing has no bulkheads: the
user adds them on the vehicle (the form comes with P2.76), and the entry's note says so; make-specific values (evaporator position, mass, return
gap, classes) are given `unverified` with a source, or left out (LO-09), and the matching
warning then stays for copies of the entry.

Deferred, each to its own step:

- A confirmation flag on the vehicle that the certificate covers the declared ranges (would
  remove the certificate line), and certified configuration tables (A2).
- Separating per-request data (bands) from hardware (evaporators, classes, masses) on
  `CompartmentBand`: hardware moves to the bulkhead or layout level later.
- A clearance between an evaporator and a bulkhead face (the return gap of section 2 already
  keeps a gap at each face).
- Evaporators mounted on a bulkhead (E3), several per compartment, their width and y position,
  their throw direction (would make the return gap one-sided), per-evaporator capability.
- A bulkhead stowed or moved between stops (today at its set position in every travel state).
- A warning for a unit resting on a non-rigid boundary (curtain or bulkhead) without a void.
- The UI for the new fields (P2.76 covers the layout form; `ui-designer` review).

### Consequences

- Good, because the cooling, mass, tare-position and ATP assumptions each disappear on their
  own as the data are declared, and each is checked once declared.
- Good, because moving a bulkhead included in the tare shifts the axle loads with the gross mass
  unchanged, including the minimum steering-axle and coupling loads; an unknown tare position
  takes the worse end instead of a guess.
- Good, because a remote compartment no longer inherits the host unit's class, a void at a
  bulkhead face gets the right size and hint, and return air is kept at each face.
- Bad, because the evaporator bounds and the return gaps take floor: fill may drop and the
  engine may choose other positions. The plan stays valid.
- Bad, because stored vehicles with a frozen band behind a bulkhead and no band class are now
  refused there (`TEMPERATURE`), and stored plans may get `AIRFLOW` at bulkhead faces: the safe
  direction, stated in the changelog.

### Confirmation

Domain tests: new fields optional, old vehicle, plan and catalogue JSON valid;
`tare_cog_x_cm` only with `in_tare`, within `[0, L]`; `length_cm > 0` when `x_cm > 0`;
evaporators inside, ordered, unique, no zone-name clash; band `atp_class` pattern (`FRC`,
`frc`, `F R C` pass, `FRX` refused); `foremost()` honours evaporators; `to_vehicle` needs
confirmation of an unverified layout.

The reviewer's tests, each in the validator with its requirement marker and, where the engine
has the rule, as an engine property:

1. Crossable clearances (TE-03): a slab touching a declared zone `[0, 10] x [0, W] x [1, H]`
   passes, 0.01 cm overlap gives `BULKHEAD_POSITION`; a local ceiling zone
   `[300, 400] x [0, W] x [H - 30, H]` crossed gives `BULKHEAD_POSITION`; a full ceiling layer
   and a full-length wall channel crossed pass; a slab in the derived front or rear gap gives
   `BULKHEAD_POSITION`.
2. Containment (TE-02): a slab across an evaporator, or an evaporator in the wrong compartment,
   gives `BULKHEAD_POSITION`; at the bound it passes.
3. Tare shift (RE-01): with `in_tare` and a known position, the same plan at two positions has
   the same gross mass and support loads differing by `m (s_2 - s_1) / span`; a rearward
   bulkhead on a rigid truck with an overhang can trigger `AXLE_UNDERLOAD` on the steering axle.
4. Unknown tare position: the checked loads equal the worse of the two declared extremes, the
   gross mass is unchanged, and the tare-position warning names the bulkhead.
5. Not in the tare: gross mass and payload rise by `m` once each (`PAYLOAD` at the limit), also
   on a body without supports; the load-curve payload and centroid include it; RE-02 does not.
6. Return gaps (TE-03): a unit touching a gap passes, 0.01 cm into it gives `AIRFLOW`; a
   declared 0 removes it with the "below default" warning; default used gives the cooling
   warning.
7. ATP (TE-01): the band class is used; the vehicle class reaches compartment 0 only; a ranged
   unit in a classless chilled rear band gets the "no ATP class" warning; every ranged unit
   in a classless rear band below 0 °C gets `TEMPERATURE` (a unit without a range gets the
   freezing warning of ADR-0062); the certificate line appears whenever a band
   class is used.
8. Voids and securing (AR-03): a 30 cm gap to a face gives a `void` "to bulkhead B1" with the
   locking-bar text or `LASH_DIRECTLY`; rows are summed per compartment; a unit touching a slab
   gets no blocking credit (tipping-unstable unit gives `TIPPING`).
9. Loading progress (SI-05): before `before_step` the bulkhead is at its tare position or not
   counted; from that step on at its set position; full-load state equals `load_states`.
10. Presentation: support and load-state outputs show "bulkhead B1 shift" and never a negative
    mass.

Warnings: the cooling warning disappears only when every band has an evaporator and every
bulkhead declares `return_gap_cm`; the mass and tare-position warnings only when their data are
declared.

Property tests (Hypothesis) in engine and validator over random layouts, evaporators, return
gaps, masses (in the tare with known or unknown position, or not) and load lists: every engine
plan passes the validator without `BULKHEAD_POSITION`, `AIRFLOW`, `TEMPERATURE` or axle errors;
every declared evaporator lies in its compartment; with `in_tare` the gross mass does not depend
on the positions and the support loads sum to it; the engine's support loads equal the
validator's within the tolerance; same seed, same plan.

Golden scenarios: `tests/scenarios/multi-temperature.json` keeps its input and its expected
metrics (every unit loaded, no error); the default return gaps may move the bulkhead by a grid
step, and its warnings become the setting, cooling, mass and "no ATP class" ones. New
`tests/scenarios/multi-temperature-declared.json`: the same load with a host evaporator
(x 0, length 0), a remote evaporator for the chilled band, declared return gaps, a 60 kg
bulkhead in the tare at a known position and a class per band (`FRC`, `FRA`): every unit
loaded, no error, only the setting warning and the certificate line left.

## More Information

Requirements TE-02, TE-03, RE-01, RE-03, TE-01, AR-03, FL-07, FL-08, LO-09, SI-05, DM-02. Builds
on ADR-0004, ADR-0005, ADR-0015, ADR-0016, ADR-0017, ADR-0052, ADR-0062, ADR-0063 and ADR-0064.
Plan step P2.75. Reviewed by the domain expert (correct with remarks, all applied). Values from
secondary sources, unverified (risk R1): bulkhead mass about 40 to 100 kg; remote evaporators
about 20 to 30 cm below the ceiling and narrower than the body; one evaporator per compartment
numbered by the controller; a return-air gap of the rear-door default at each bulkhead face.
The ATP Annex 1 multi-temperature marking and the binding of a certificate to bulkhead positions
are unverified. Decision support, not certification (AR-07).
