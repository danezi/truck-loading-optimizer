---
status: accepted
date: 2026-12-05
---

# 0018 A conservative constructive engine

## Context and Problem Statement

Plan step P1.16 starts the engine: an extreme-point constructive heuristic (Crainic, Perboli and
Tadei, 2008) with its own implementation of every hard constraint (ADR-0004), whose plans must
pass the validator on random instances. The validator now checks about thirty rules, some of
them costly (load propagation by contact area, blocking chains, walls of units) or subtle
(ADR notes, carton strength penalties). The engine must never produce a plan the validator
rejects, yet it must not copy the validator's code.

## Decision Drivers

- Safety first: an engine plan with a validator error is a defect.
- Independence: two implementations of the rules, sharing only the domain data (ADR-0004).
- A first version that is correct before it is good; fill rate comes with later steps.

## Considered Options

- An engine that implements each rule in a simpler form that is never looser than the
  validator's (conservative mirror)
- An engine that implements each rule exactly like the validator
- An engine that calls the validator after each placement

### Pros and cons of the rejected options

- **Exact copies.** Good, because the engine would load as much as the rules allow. Bad,
  because two exact implementations of the same subtle rule tend to share the same mistakes,
  and the effort is that of the validator again.
- **Calling the validator.** Good, because one implementation of the rules. Bad, because it
  breaks the N-version principle (ADR-0004) and the import contract.

## Decision Outcome

Chosen option: "conservative mirror", because every simplification errs on the safe side, so
an engine plan passes the validator by construction, and a test on random instances shows it.

- **Simpler, never looser.** Units rest only on boxes and fully; each carrying unit counts the
  full weight of everything above it; cartons take every reduction factor and the smaller of
  the article's and the default inputs; every unit must be stable against tipping by itself;
  dangerous goods mix only where the table says X (class 1 only within one compatibility
  group); separations ignore walls of units; a vehicle the axle model cannot compute gets no
  units at all.
- **Exact where cheap.** Geometry, doors, orientation, axle loads at the worst corner of the
  mass ranges, delivery order, accessibility and temperature follow the shared definitions.
- **Acceptance.** "Zero violations" means zero error-level violations from the validator.
  Warnings (voids, wall capacity, centre of gravity, estimated data, the ADR review reminder)
  are decision support and stay.
- **Explainability.** A unit left out gets the rule that blocked most of its candidates.

### Consequences

- Good, because every engine plan passes the validator, and the two implementations differ in
  form, so a shared mistake is unlikely.
- Bad, because the engine loads less than the rules allow: about 40 % of the units of random
  instances, mostly limited by the stacking and carton rules. Later steps (objectives, local
  search, P1.17 and P1.18) raise the fill rate; any rule made less strict must keep the random
  test green.

### Confirmation

`packages/engine/tests/test_construct.py`: byte-identical plans for the same input and seed,
and a property test running every validator check on plans built from random instances (vans
and curtainsider trucks, several stops, boxes, cartons, crates, pallets and drums).
`packages/engine/tests/test_rules.py`: the engine's own rules, case by case, each also checked by
the validator; the engine's carton strength never above the validator's lowest value.

## More Information

Crainic T.G., Perboli G., Tadei R. (2008), *Extreme point-based heuristics for
three-dimensional bin packing*, INFORMS Journal on Computing 20(3). Specification §6.2,
CA-01, OP-05, OP-07. ADR-0004, ADR-0005, ADR-0011, ADR-0013 to ADR-0017.
