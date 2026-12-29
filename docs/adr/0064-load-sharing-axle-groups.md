---
status: accepted
date: 2026-12-29
---

# 0064 Load-sharing axle groups: declared ratios turn three or four supports into two lever points, every band end and lift state checked by engine and validator independently

## Context and Problem Statement

Plan step P2.38 implements RE-04 (more than two supports) and part of RG-03 (the real tare).
The axle model of ADR-0015 is the lever rule between two supports (specification §5.2). A body
that rests on three or more load-carrying supports is statically indeterminate: force and
moment balance give two equations for three or more unknown loads. Until now the validator
reported such a vehicle as not computable and the engine refused it, so common vehicles could
not be planned at all: 6x2 rigid trucks with a tag or pusher axle, 8x4 rigid trucks, and 6x2
tractors with a liftable axle under a semi-trailer. (The statics of an 8x4 now compute, but the
rule sets hold no legal gross weight for a four-axle rigid: above 3.5 t it stays a blocking gap
until P2.79 adds it.)

The split between such axles is not a matter of statics alone: it is set by the suspension
(equalising beams, air-bag pressure ratio) and, for a liftable axle, by whether the axle is
down. The questions are:

- what the vehicle data must state so that the loads become determinate;
- what happens to a liftable axle whose state the plan cannot know;
- which legal limits apply to the new configurations (gross weight, tandem);
- how engine and validator compute this without sharing rule code (ADR-0004).

## Decision Drivers

- Safety first (CLAUDE.md 2.1): a plan must hold in every state the vehicle can really be in
  on the road; when in doubt, check the worse one.
- No silent fallbacks (CLAUDE.md 2.5, DM-02, DM-03): a missing figure is a blocking gap, not
  an estimate hidden in the model.
- Independent validation (ADR-0004) and pure, deterministic packages (ADR-0005).
- Additive public changes only (ADR-0052): stored vehicles and plans stay valid, and a vehicle
  on two supports keeps its results with the same loads and checks, apart from a few safe changes (see Consequences).
- No false precision: the model may only need data a user can obtain from the body builder,
  the suspension maker or a weighbridge.

## Considered Options

- **O1. Refuse vehicles with more than two supports** (status quo).
- **O2. Equal split** between neighbouring axle groups.
- **O3. Elastic stiffness model**: each axle group as a spring with its own stiffness, the loads
  from compatibility of deflections.
- **O4. Declared load sharing**: the vehicle names pairs of neighbouring axle groups and the
  share (or band of shares) the first group carries; each pair becomes one lever point.

### Pros and cons of the rejected options

- **O1.** Good, because it never claims a check it cannot make. Bad, because it excludes a large
  part of the heavy fleet (tag and pusher axles, 8x4, tractors with a lift axle) and pushes users
  to fake a two-axle vehicle, which hides the real limits.
- **O2.** Good, because it needs no data. Bad, because a tag axle is usually lighter rated and
  set to carry less than the drive axle: an equal split overloads the drive axle on paper or
  hides a real overload of the tag axle. Unsafe in both directions.
- **O3.** Good, because it is the textbook solution of an indeterminate beam. Bad, because
  stiffnesses of springs, air bags, tyres and frame are not available to users, vary with load
  and pressure, and would give loads to the kilogram that nobody can verify: false precision.

## Decision Outcome

Chosen option: "O4. Declared load sharing", because the ratio is the figure body builders and
suspension makers actually give, a band covers a pair that is not equalised, the lever rule
between the two remaining points stays exact, and every assumption is visible in the vehicle
data.

### 1. Domain (`tlo_domain.vehicle`)

`LiftControl` (`unknown`, `automatic`, `manual`): who raises and lowers a liftable group.

`LoadSharing`: `supports` (two labels, front first), `first_share_min` and `first_share_max`
(dimensionless, each strictly between 0 and 1, min at most max) = share of the pair's load
carried by the first group, a band for a pair that is not equalised, and `lift_control`
(default `unknown`). The two labels must differ.

`Vehicle.load_sharing` and `Tractor.load_sharing`: tuples of at most two pairs, default empty.
`Tractor.supports` now has at most four entries (two lever points, at most two pairs). Model validation (`_check_sharing`):

- every label names a support of the body;
- the two supports are neighbours in the support order, front first;
- a support belongs to one pair at most;
- both members are `AXLE_GROUP` supports (a kingpin or a drawbar coupling never shares);
- at most one member of a pair is liftable;
- both members give their tare load, and with any sharing every support of the body does;
- a liftable member is not the body's only driven or only steering axle;
- with any sharing, exactly two lever points remain (supports minus pairs equals two).

A body with three supports and no sharing stays valid data: the checks report it as not
computable, as before.

### 2. Statics model (shared written definition, `docs/algorithms.md`)

A pair with first share `r` at positions `x1 < x2` is one lever point at its resultant
`r * x1 + (1 - r) * x2`. The lever rule between the two lever points is exact; the first group
carries `r` of its point's load, the second `1 - r`. Each group also carries its own tare load.
This equals a single support at the resultant (verified by a property test).

**Configurations.** Each lever point has one or more ways of carrying its load:

- a pair is checked at each end of its band (`first_share_min` and `first_share_max`, one way if
  they are equal). The lever point moves with `r`, so each member's load is a linear-fractional
  function of `r` with a positive denominator: it only rises or only falls over the band, and
  its extremes are at the two ends;
- if a member is liftable and `lift_control` is `unknown` or `automatic`, the raised state is a
  further way: the other member carries the whole point at its own position. The raised group's
  tare load still acts at its own `x` and is levered onto the two lever points like any mass;
- `automatic` control raises the group at light load, typically after a stop (RE-01): every
  check applies in the raised state (steering and drive shares, lift-off, the other lever
  point's overload, kingpin and fifth wheel) except the overload of the member left down beside
  it, which the control prevents by lowering the group; the raised group still counts for the
  legal gross weight. A warning says so;
- `manual` control: lowered states only, with a warning "keep it lowered while the vehicle is
  loaded" (`COMBINATION_NOT_CHECKED`, severity warning);
- the domain rejects a liftable group that is the body's only driven or only steering axle;
  the checks also report "no driven/steering axle on the road" as an error, never a pass;
- the minimum steering share counts only driver-steered axles at or ahead of the first driven
  axle: a self-steering tag or pusher axle behind the drive does not help the driver steer;
- the weighed tare loads of a pair should split as declared (weighed with every group lowered);
  a split more than 5 points outside the declared band is an `estimated_data` warning (RG-03);
- a liftable group outside any sharing keeps the old warning "checked lowered; the lifted
  state is not checked", now pointing to `load_sharing`.

A body's configurations are the product of its two lever points' ways (at most three per pair,
so at most nine per body); a tractor and its semi-trailer combine as the product of both. The
nominal configuration is every group lowered at the first ratio of each pair.

**Tare.** With sharing, every support of the body must give its tare load: estimating one
support from the total would hide where the rest of the tare goes. The difference between the
sum of the tare loads and the body tare is handled as in ADR-0015 (shortfall added for overload,
excess taken off for underload, never assigned to one support).

### 3. Checks in every configuration (validator `tlo_validator.axles`)

Every axle and weight check of a load state (ADR-0033 single path) runs in every
configuration: overload, underload and lift-off, steering and drive shares, coupling minimum,
tractor weight, gross weights and the load distribution plan. With more than one configuration,
the state label of each violation carries the configuration name, for example
`full load (tag raised)` or `full load (drive 50% / tag 50%)`. A raised group carries nothing:
that is not a lift-off.

**Legal gross weight by axles on the road.** The rigid and articulated gross-weight limits
count the axle groups on the road in that configuration: a 6x2 rigid with its tag axle raised is
a two-axle rigid and gets the 18 t limit.

**Tandem limit of a sharing pair.** Two single axles that share a lever are a tandem in
Directive 96/53/EC (Annex I points 3.2 and 3.5, secondary source, risk R1). In each lowered
configuration the pair's summed load is checked, in addition to each axle's own limit, against:

- for a motor vehicle, the motor tandem limit by spacing (with the air-suspension twin-tyre
  variant for 130 to 180 cm); 180 cm or more apart: single axles, no pair limit;
- for a trailer, the trailer tandem limit by spacing.

A pair whose members total more than two axles has no covering limit: blocking gap
(`AXLE_OVERLOAD`, DM-03). No new violation code: the existing axle codes are used.

**Views.** `support_loads` and `loading_progress` show each support's highest load over the
configurations (and the lowest for lift-off, ignoring a raised group). `load_states` shows the
nominal configuration and says so in its docstring.

### 4. Engine (`tlo_engine.axles`)

The engine implements the same written definition with its own code (ADR-0004): lever points,
band ends, the raised state for unknown control, the raised group's tare levered onto the
points, gross limits by axles on the road and the tandem limit of a pair. A candidate passes
only if every configuration passes. Data the model cannot use (a sharing without every tare
load, a pair with more than two axles, a missing legal value) raises `NotComputableError`; the
engine then places nothing, so no plan claims a check that was not made. The engine is at
least as strict as the validator.

### 5. Public interface

| Code or field | Kind | Requirements |
| --- | --- | --- |
| `LiftControl`, `LoadSharing` | domain models, exported from `tlo_domain` | RE-04 |
| `Vehicle.load_sharing`, `Tractor.load_sharing` | domain fields, default `()`, at most 2 | RE-04 |
| `Tractor.supports` | at most 4 entries (new upper bound) | RE-04 |
| Configuration name in violation messages | validator output text | RE-04, OP-06 |
| Tandem limit of a sharing pair | validator and engine check | RG-01, RE-04 |

The API vehicle and tractor models carry the new fields through the embedded domain models.
The OpenAPI document and the generated web types follow; the vehicle form does not edit load
sharing yet (it keeps the values of an edited vehicle), and the user guides in fr, de and en say
so. The change is additive (ADR-0052).

### 6. Deferred (new plan steps)

- **P2.77** (RG-03): a tare tolerance by tare source (registration, weighbridge, estimate) and a
  flag stating whether the tare includes the running order (driver, fuel).
- **P2.78**: a rigid truck with a centre-axle or drawbar trailer checked as one road train.
- **P2.79**: a liftable axle inside a multi-axle group (a semi-trailer tridem with a lift axle:
  the raised group drops to the tandem limit and its centre moves by half a spacing), the legal
  gross weight of a four-axle rigid (96/53/EC Annex I 2.2.3) and the 26 t of a 6x2 whose single
  drive axle has twin tyres and air suspension (today the stricter 25 t applies). Until then a
  liftable axle inside a group stays a warning and a pair of more than two axles a blocking gap.
- Thresholds of automatic lift controls (the load at which the axle comes down), to check the
  raised state below them instead of assuming the control acts in time.

### Consequences

- Good, because tag and pusher axles and tractors with a lift axle can be planned and checked
  instead of refused (8x4 rigid trucks above 3.5 t after P2.79).
- Good, because the raised state of a lift axle of unknown control is checked, not assumed
  away, and the stricter two-axle gross limit applies to it.
- Good, because every assumption (ratio band, lift control, tare per support) is explicit
  vehicle data, visible to the reviewer.
- Good, because vehicles on two supports keep their loads and checks, apart from safe changes:
  the liftable note and the not-computable message name `load_sharing`; a steering axle behind
  the first driven axle no longer counts for the steering share; the engine refuses a motor
  vehicle with no driven or steering axle on the road instead of skipping the share.
- Bad, because each configuration repeats every check: up to nine per body, multiplied for a
  tractor and its semi-trailer. The cost stays linear in the number of units per configuration.
- Bad, because a sharing needs measured tare loads on every support; vehicles with only a total
  tare stay not computable until weighed.
- Neutral: the model is rigid-body statics with a declared ratio; real ratios drift with load
  and pressure, which the band covers only as far as the user declares it.

### Confirmation

- Domain tests (RE-04): a sharing round-trips; unknown, non-neighbouring, reversed or repeated
  labels, a share of 0 or 1, min above max, two liftable members, a missing tare load and more
  than two lever points are rejected; a tractor may share its rear load over two axles.
- Validator property test (Hypothesis, RE-04, RE-02): support loads equal an exact reference
  solver (force balance, moment balance and one ratio equation per pair, Gaussian elimination
  on `Fraction`) for a front pair, a rear pair and two pairs; the supports carry exactly tare
  plus payload.
- Validator property test: a pair carries what one support at its resultant would.
- Validator tests: a tag axle of unknown control is checked raised (drive overload, 18 t
  two-axle limit); an automatic one is checked raised after a stop (steering share) without the
  drive overload; a manual one gives the warning and no error; a self-steering tag does not
  count for the steering share; tares contradicting the ratio are flagged; a band is
  checked at both ends; two single axles 130 cm apart keep the motor tandem limit; a 6x2 tractor
  carries the kingpin on three axles; sharing without every tare is not computable; loading
  steps show the worst configuration; the load distribution plan holds in every configuration;
  only the axle violation codes are used.
- Engine property test: the engine's loads equal the same exact reference; engine tests for the
  raised state, the tandem limit and the missing tare; an engine plan on a 6x2 tag-axle truck
  passes the validator with no error.
- The existing axle tests and golden scenarios on two-support vehicles are unchanged.

## More Information

Requirements RE-04, RG-03 (partly), RE-01, RE-02, RG-01, DM-02, DM-03, OP-06. Builds on
ADR-0004, ADR-0005, ADR-0015, ADR-0018, ADR-0033 and ADR-0052. Plan step P2.38; follow-ups
P2.77, P2.78 and P2.79. Directive 96/53/EC Annex I points 3.2 and 3.5 read through secondary sources,
unverified (risk R1). Decision support, not certification (AR-07).
