---
status: accepted
date: 2026-12-04
---

# 0015 Axle-load model: worst case, states and limits

## Context and Problem Statement

The payload, axle-load and centre-of-gravity rules (RG-01, RE-01 to RE-03, FL-03, FL-04) must
hold for the full load and after every delivery stop, with masses that may be estimated
(ADR-0011), operating masses that vary during the trip (RG-03) and support tares that may not
add up exactly to the vehicle's tare (ADR-0008). The specification gives the lever formula
(§5.2) but not how to combine it with uncertain masses, which mass a minimum share refers to,
or what to do when a legal limit or a vehicle datum is missing.

## Decision Drivers

- Never optimistic: an uncertain mass, an unassigned tare or a missing limit must not let an
  overload or an underload pass (CLAUDE.md section 2.1, DM-03).
- Exact where it is cheap: the conservative choice should not reject plans that are safe.
- Every result names the state, the support and the limit that applies (explainability).

## Considered Options

- Worst case at the corner of the mass ranges, chosen per check by the sign of each mass's
  coefficient
- High masses for every maximum and low masses for every minimum (ADR-0011 as written)
- Nominal (high) masses only

### Pros and cons of the rejected options

- **High for maxima, low for minima.** Good, because simple. Bad, because a unit behind the
  rear axle *lowers* the front axle load as it gets heavier: its high mass is the worst case for
  the front axle's underload, not its low mass. It can miss a violation.
- **Nominal masses.** Good, because one computation per state. Bad, because estimated masses
  (a band of up to a factor of several) would be treated as known.

## Decision Outcome

Chosen option: "worst case at the corner of the mass ranges", because every check is linear in
the masses, so the corner is the exact worst case, never less conservative than the other
options and not more conservative than necessary.

- **States (RE-01).** The full load, then the load left after each stop in sequence order;
  units without a stop stay on board. Payload and gross weights are checked on the full load;
  axle loads, the load curve and the centre of gravity in every state.
- **Statics.** Two load-carrying supports per body; the tractor carries the kingpin load at its
  fifth wheel. More than two supports are reported as not computable until RE-04.
- **Tare split.** With both support tares known, a shortfall against `tare_kg` is added to each
  support for the overload checks, an excess is taken off each support for the underload
  checks, and totals use the larger tare; a semi-trailer's shortfall also reaches the tractor
  through the kingpin (each tractor axle by its share of the fifth-wheel load, and the
  tractor's gross weight in full). With one support tare known, the other is the rest; with
  none, the axle loads cannot be checked. An estimated tare is a warning.
- **Gross weights.** Payload, vehicle, combination and legal gross weights only fall at each
  stop and are checked on the full load; the tractor's own gross weight carries the kingpin
  load, which can grow when units behind the trailer axles leave, and is checked in every
  state. The legal gross weight of a rigid motor vehicle applies to vans above 3.5 t too.
- **Bases of the minimum shares** (amends ADR-0008). The steering share refers to the motor
  vehicle's own actual mass (a tractor's tare, operating masses and kingpin load), after body
  builder guidelines; the drive share (96/53/EC, 25 %) to the laden vehicle or the whole
  combination. With the whole combination as base, a 20 % steering share would ask 8 t of a
  40 t combination's tractor and reject almost every real one. A support's own
  `min_load_fraction` follows the same split.
- **Legal scope.** Directive 96/53/EC applies above 3.5 t gross vehicle weight, whatever the
  vehicle kind; at or below it, the technical limits apply alone. Legal bands are chosen by
  axle count, spacing, drive and, for the 19 t motor-vehicle tandem and the 26 t three-axle
  rigid, twin tyres with air suspension (unknown counts as no). A configuration without a band
  (four-axle rigid, motor-vehicle tridem, tandem 1.8 m or more apart on a motor vehicle,
  four-axle articulated with a semi-trailer tandem under 1.3 m) is a blocking gap.
- **Every support at least zero.** A support whose load can fall below zero lifts off: an error
  in every state, independent of any minimum.
- **Centre-axle trailer.** The coupling load must reach min(4 % of the trailer's mass, 25 kg)
  (StVZO §44(3), project default); the towing vehicle is not modelled (warning).
- **Load curve (RE-03).** The heaviest payload against the lowest point of the curve over the
  whole range of the load's centre of gravity. A vehicle without a curve gets no curve check:
  for a rigid body the curve follows mostly from the axle limits, which are checked exactly.
- **Centre of gravity (RE-02).** Warnings: lateral offset above 3 % of the width, height above
  50 % of the interior height, and for containers and swap bodies more than 60 % of the cargo
  mass in one half of the length (CTU Code; a unit straddling the middle is split by its
  length, assuming uniform density). Project assumptions and secondary sources, tunable.

### Consequences

- Good, because an estimated mass, a variable fuel load or a loose tare split can never hide an
  overload or a lifted steering axle, and each message names the state where it happens.
- Good, because the checks of a semi-trailer combination match what body builders and the
  directive actually require.
- Bad, because a unit without a declared centre of gravity acts at the centre of its box; for
  an eccentric machine this is not conservative. Declaring the centre of gravity (MA-06)
  matters for heavy items; a box-range model for heavy units is left for a later step.
- Bad, because a few configurations stay blocked until their bands are added (four-axle rigid,
  wheel-load difference with the track width, a van-specific steering share, lifted axles).

### Confirmation

`packages/validator/tests/test_axles.py`: hand-calculated lever cases, a property test comparing
every state of random stop sequences with an independent computation, the corner never beaten
by points inside the mass ranges, legal bands at their boundaries, tare split, tractor shares,
coupling minimum, load curve with interpolation and uncertain centre of gravity, warnings at
their thresholds, and a stricter rule set never removing a violation. The `domain-expert` agent
reviewed the design.

## More Information

Specification §5.1, §5.2 (RG-01, RE-01 to RE-04, FL-03, FL-04); Council Directive 96/53/EC,
Annex I; VDI 2700 sheet 4; StVZO §44(3); IMO/ILO/UNECE CTU Code (2014); truck body builder
guidelines (secondary sources, risk R1). ADR-0004, ADR-0008, ADR-0011.
