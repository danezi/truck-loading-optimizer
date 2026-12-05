---
status: accepted
date: 2026-12-05
---

# 0019 Objectives, priority classes and unit value

## Context and Problem Statement

Plan step P1.17 asks for configurable objectives (item count, volume, weight, value, priority,
CA-04), mandatory units before optional ones (SA-06), a payload-aware pre-selection when weight
is the bottleneck, and a precise reason for every unit left out (CA-06, OP-06). The load list
has no value per unit, and a single ordering of all units by stop could let an optional unit of
a later stop take the space a mandatory unit of an earlier stop needs.

## Decision Drivers

- A mandatory unit must never be dropped because an optional one was loaded.
- The objective must not weaken any rule; it only orders the units.
- Every unit left out is explained, with figures where they exist.

## Considered Options

- Priority classes loaded one after the other, the objective ordering units within a class
- One ordering of all units with priority as a key after the stop
- A weighted score mixing priority and objective

### Pros and cons of the rejected options

- **One ordering.** Good, because later stops always go deepest. Bad, because an optional unit
  of a later stop is loaded before a mandatory unit of an earlier stop and can take its place.
- **Weighted score.** Good, because flexible. Bad, because some weight would always let enough
  optional value outweigh a mandatory unit, against SA-06.

## Decision Outcome

Chosen option: "priority classes one after the other", because the mandatory units are then
placed exactly as if they were alone, whatever else the list holds.

- **Classes.** Mandatory, then desired, then optional; within a class later stops first, then
  the objective. Later classes fill the space left and must keep the delivery order of the
  units already loaded. The look-ahead of later stops (a unit without a way out) counts only
  the classes loaded so far, so a stop of an optional line never refuses a mandatory unit.
- **Objectives.** `count` (smallest first), `volume` (largest first, the default), `weight`
  (heaviest first), `value` (highest unit value first), `priority` (classes only).
- **Payload bottleneck.** When the payload left cannot carry a whole class, the objective is
  weighed per kilogram, and a desired or optional unit heavier than the payload left is left
  out with `payload` without being tried. Mandatory units are always tried.
- **Unit value.** `LoadLine.value` is the worth of one unit in the client's own currency; an
  assembled unit carries it, a dismantled part does not. It orders units, never affects a
  safety rule, and counts as 0 when missing; the provenance then records how many units had
  none (`units_without_value`).
- **Reasons.** Each unit left out gets a typed reason and a detail: refused candidate positions
  per rule, or the reason no position was possible.

### Consequences

- Good, because the mandatory units of a plan do not depend on the optional lines, which a
  property test checks.
- Good, because the objective is recorded in the provenance and the plan can be recomputed;
  the engine version moves to 0.2.0, since the same input and seed now give another plan.
- Bad, because a later class can no longer reach the deep positions the earlier classes took;
  the local search (P1.18) can rearrange them.

### Confirmation

`packages/engine/tests/test_objectives.py` (objectives under a payload bottleneck, payload
reasons, provenance, mandatory and desired first, refusal details) and the property tests in
`packages/engine/tests/test_construct.py` (every unit left out has a typed reason and a detail;
the mandatory units loaded are the same with and without the other lines).

## More Information

Specification CA-04, CA-06, OP-06, SA-06. ADR-0018.
