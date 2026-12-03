# Algorithms

This page explains how the engine builds a plan and how the validator re-checks it, with the
physical formulas and their sources. It is written together with the code in Phase 1; each
section below names the plan steps and requirement IDs that fill it.

## Pipeline

```mermaid
flowchart LR
    input[Validated input<br/>items, vehicle, rules, seed] --> engine[Engine<br/>construct + improve]
    engine --> plan[Candidate plan]
    plan --> validator[Validator<br/>independent re-check]
    validator -->|all hard constraints hold| ok[Plan shown as valid]
    validator -->|a violation| ko[Plan rejected,<br/>reason reported]
```

## Engine

- **Construction:** extreme-point heuristics (Crainic, Perboli and Tadei, 2008) place items one
  by one at candidate positions generated from the corners of items already placed.
- **Improvement:** adaptive large neighbourhood search (ALNS) under a time budget.
- **Determinism** ([ADR-0005](adr/0005-determinism-policy.md)): all randomness comes from an
  injected, seeded random number generator; the same input, parameters and seed give a
  byte-identical plan.
- **Language** ([ADR-0006](adr/0006-pure-python-engine.md)): pure Python first; measured hot
  spots move to native code only if the time targets OP-01 to OP-03 are missed.
- **Explainability:** an item that cannot be placed gets the precise reason (the constraint that
  blocked every candidate position).

## Hard constraints

Each hard constraint is implemented twice (engine and validator) and covered by property-based
tests. The list follows the specification §6.2:

| Constraint | Specification |
| --- | --- |
| Inside the cargo space, no overlap | §6.2 |
| Payload and gross vehicle weight | §5.1 |
| Axle loads, minimum steering axle load | §5.2 |
| Orientation and "nothing on top" | §4.3 |
| Support area (static stability) | §5.5 |
| Packaging strength (stacking load) | §4.2 |
| Delivery order (last in, first out per stop) | §6.2 |
| Dangerous-goods segregation (ADR) | §5.4 |
| Temperature compatibility | §4.4 |

## Shared geometric definitions

The engine and the validator implement the rules independently (ADR-0004), so the words the
rules use are defined once here:

All comparisons use the geometric tolerance t = 0.0001 cm.

- **a above b**: the bottom of a is at or above the top of b minus t, and their footprints
  overlap in x/y with a positive area (more than t along both x and y; touching edges do not
  count), at any height (a leak runs down), not only when a rests directly on b. Used by the
  "never above" rules (CO-02) and by "dangerous goods never under heavy loads" (AD-04).
- **a next to b**: their height ranges overlap and the horizontal gap between them is below a
  threshold that is not defined yet; until it is, compatibility data with a "never next to"
  rule are refused.
- **separated by d**: the shortest horizontal distance between the two boxes is at least d − t,
  or a partition at least as high as the goods stands between them when the rule allows it
  (AD-02 wording).

## Physics and formulas

Formulas are documented here with their source and requirement ID when they are implemented,
for example the simplified McKee formula for the box compression strength of corrugated
cardboard (§4.2) and the securing forces of EN 12195-1 (§5.3). The cited standards are paid
documents: values taken from secondary sources are checked against the official texts first.
