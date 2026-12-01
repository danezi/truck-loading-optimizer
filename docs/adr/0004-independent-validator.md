---
status: accepted
date: 2026-12-02
---

# 0004 Independent validator (N-version principle)

## Context and Problem Statement

A load plan that violates a hard constraint (overloaded axle, crushed box, dangerous goods next
to food) can hurt people and break the law. The optimizer is complex: heuristics, metaheuristics
and many rules interact, and a bug in a rule can go unnoticed because the optimizer only produces
plans that satisfy its own (possibly wrong) understanding of the rule. How do we make sure that
no invalid plan is ever shown as valid (OP-07, QL-02)?

## Decision Drivers

- Safety first: the optimizer never returns a plan that violates a hard constraint.
- A single implementation cannot catch its own misreading of a rule.
- The check must not slow down the development of the optimizer's search strategy.

## Considered Options

- A separate validator package with its own implementation of every hard constraint, which never
  imports engine code (N-version programming)
- Validation functions inside the engine, reused by the search
- Property-based tests of the engine only, no runtime validation

## Decision Outcome

Chosen option: "A separate validator with its own implementation of every rule", because two
independent implementations of the same specification are unlikely to share the same bug, and a
runtime check protects users even from bugs that tests did not find.

- `packages/validator` re-checks every plan before it is published, returned by the API or shown
  in the UI. A plan that fails validation is never shown as valid; the violations, with their
  requirement IDs, are shown instead.
- The validator never imports `packages/engine`, and the engine never imports the validator.
  The only shared code is `packages/domain` (models and units), which contains **no rule logic**.
- The validator favours simple, readable, exhaustive checks over speed. The engine may use
  incremental or approximate structures for its search but must still respect the rules.
- When a rule changes, both implementations change in the same pull request, written
  independently from the specification, and a property-based test cross-checks them.

### Consequences

- Good, because a misread rule in one implementation shows up as a disagreement.
- Good, because the validator can also check plans edited by hand (SI-06) or imported.
- Bad, because every rule is written twice, which costs development time.
- Bad, because both implementations could share a misreading of an ambiguous specification;
  the `domain-expert` review of every new rule and the golden scenarios reduce this risk.

### Confirmation

import-linter contract "Validator is independent of the engine" (`make lint-imports`, CI job
`python`) fails on any import between the two packages. The API tests (plan step P1.30) assert
that every returned plan went through the validator.

## More Information

Specification §6.4 (OP-07) and §9.6 (QL-02); Avizienis, *The N-Version Approach to Fault-Tolerant
Software*, IEEE Transactions on Software Engineering, 1985.
