---
status: accepted
date: 2026-12-02
---

# 0008 Vehicle model: technical limits, supports and combinations

## Context and Problem Statement

Payload, axle-load and securing rules (RG-01, RE-01 to RE-03, AR-01 to AR-04) all read the
vehicle. The specification lists the vehicle data (FL-01 to FL-07, §10.2) but leaves open how
to represent axle groups, kingpins, tractors, minimum axle loads and the gap between the
manufacturer's limits and the legal limits. A model that cannot express a real vehicle forces
users to enter made-up values, and a rule computed on made-up values is unsafe.

## Decision Drivers

- Safety first: the axle-load rules must be able to compute every vehicle they accept, and must
  refuse the ones they cannot compute rather than simplify silently.
- Real data must fit: front-wheel-drive vans, tridems, kingpins, drawbar couplings, weighbridge
  tares that do not match the registration papers to the kilogram.
- No silent fallbacks: estimated or missing values stay visible (CLAUDE.md section 2.5).

## Considered Options

- One `Vehicle` type for every load carrier with an ordered list of supports, plus a separate
  `Tractor` type composed with a semi-trailer per load plan
- One type per vehicle kind (van, rigid, trailer, container) with fixed front and rear axles
- A semi-trailer type that embeds its tractor

### Pros and cons of the options

- One type with ordered supports: one rule set for all carriers and real configurations
  (tridems, front-wheel drive, couplings); the support pattern must be validated per kind.
- One type per kind: simple fixed fields; cannot express tridems, liftable axles or
  front-wheel-drive vans without special cases, and rules multiply per type.
- Semi-trailer with embedded tractor: one object per combination; a trailer would be duplicated
  for every tractor it runs with, and swapping tractors would mean editing the trailer.

## Decision Outcome

Chosen option: "One `Vehicle` type with ordered supports, plus a separate `Tractor`", because it
expresses every carrier of FL-08 with one set of rules and keeps a trailer usable with any
tractor.

- **Supports.** A vehicle rests on an ordered list of supports, front to back: axle groups, a
  kingpin (semi-trailer) or a drawbar coupling (centre-axle trailer). Each axle group says
  whether it steers and whether it is driven; a front-wheel-drive axle does both.
- **Technical versus legal limits.** `max_load_kg` and the weights are the manufacturer's
  technical limits. Legal limits come from the versioned rule sets (RG-02). The rules always
  apply the stricter of the two.
- **Minimum axle loads** are stored as an absolute value and as a share of the actual total
  mass; the rules apply the larger of the two, because the regulations and manufacturers express
  them as a share and the actual mass changes at every stop.
- **Tare.** The tare carries its source (registration, weighed, estimated). Masses that vary
  during a trip (fuel, driver, AdBlue) are operating masses with a minimum and a maximum; the
  rules check maximum loads with them at their maximum and minimum loads at their minimum.
  Support tares must add up to the tare within max(50 kg, 5 %); smaller gaps are reported by the
  data-quality check (P1.07) instead of rejecting real vehicles.
- **Semi-trailer combinations.** The tractor is a separate `Tractor` with its own supports,
  fifth-wheel position and rating and gross combination weight. A load plan for a semi-trailer
  composes trailer and tractor. Until a plan names its tractor, the rules report the combination
  as not checked; they never pass it silently.
- **More than two supports carrying load** (RE-04) are statically indeterminate. Until RE-04 is
  implemented, the rules refuse to compute such vehicles.
- **Strict values, lenient containers.** Numbers, flags and text are strict through the
  constrained types of `tlo_domain.base` (a string is never a number, `1` is never `true`), but
  enumerations accept their value and sequences accept lists, because JSON, YAML and CSV deliver
  them that way. This replaces the global strict mode of P1.01, which rejected `"van"` for an
  enumeration and lists for sequences. A test walks every domain model and fails on a scalar
  field without strict validation; sets and one-shot iterators are rejected so that the order
  of every sequence stays reproducible (ADR-0005).
- **Model and instance.** One type serves as a catalogue model and as a registered vehicle
  (§10.2 separates them): a fleet vehicle is a copy of a model with its registration and
  deviations (FL-08). A separate type can be introduced if fleet management needs it.

Temperature data are minimal for now: `atp_class` is free text and becomes an enumeration with
the temperature step (TE-01).

### Consequences

- Good, because vans, rigid trucks, all trailer kinds, containers and swap bodies share one model
  and one set of rules.
- Good, because missing data (tare split, floor friction, wall strengths) stay visible and the
  rules can report exactly what is missing.
- Bad, because semi-trailer plans need a tractor before their axle loads can be approved.
- Bad, because the values quoted from EN 12642, EN 12195-1, ISO 27956, ISO 1496 and 96/53/EC come
  from secondary sources until the official texts are available (Phase 0 gate, risk R1).

### Confirmation

`packages/domain/tests/test_vehicle.py` rejects inconsistent vehicles and tractors and checks
that every numeric field names its unit. The `domain-expert` agent reviewed the model against the
specification. Steps P1.13 and P1.15 implement the rules on this model in the engine and the
validator.

## More Information

Specification §3.1 (FL-01 to FL-08), §5.1 to §5.3 and §10.2; Council Directive 96/53/EC; VDI 2700
sheet 4 (load distribution plan); EN 12642; EN 12195-1; ISO 27956; ISO 1496.
