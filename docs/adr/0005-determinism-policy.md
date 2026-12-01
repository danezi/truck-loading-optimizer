---
status: accepted
date: 2026-12-02
---

# 0005 Determinism and reproducibility policy

## Context and Problem Statement

The optimizer uses randomised search (multi-start, ALNS). A customer must be able to understand
why a plan looks the way it does, a support engineer must be able to reproduce a reported plan,
and an archived plan must be recomputable identically (OP-05, QL-03). Randomness, time limits,
hash ordering, floating-point differences and changing dependencies can all make the output
vary. What do we guarantee, and how?

## Decision Drivers

- Same input + same parameters + same seed = byte-identical output (CLAUDE.md principle 3).
- Archived plans must say which engine and rule-set versions produced them (QL-03).
- Golden tests need stable expected results.

## Considered Options

- Strict determinism: seeded injected RNG, iteration-based budgets, canonical ordering and
  serialisation, versions recorded in every plan
- Best effort: seed the global random generator, accept small variations
- No randomness at all (purely deterministic heuristics)

## Decision Outcome

Chosen option: "Strict determinism", because explainability, support and golden tests all depend
on it, and randomised search still finds better plans than purely deterministic heuristics.

1. **Randomness** comes only from a random number generator passed in explicitly and created
   from the seed in the request. No module uses the global `random` state, the time or the
   process ID.
2. **Budgets** are counted in iterations or evaluations, not wall-clock time. A wall-clock limit
   may only stop the search *between* deterministic iterations, and the plan records where it
   stopped, so that the same budget reproduces the same plan.
3. **Ordering:** no result depends on the iteration order of sets or on hash values; ties are
   broken by a total order on stable keys (e.g. item ID).
4. **Numbers:** geometric comparisons use a documented tolerance; values are rounded in a defined
   way before serialisation.
5. **Serialisation:** plans are written with sorted keys and a fixed number format.
6. **Versions:** every plan records the engine version, the rule-set version and the seed.
7. **Environment:** lock files are committed and tool versions are pinned; the devcontainer and
   CI use the same versions. Generated files (Word plan, requirements page) are byte-identical
   across machines.

### Consequences

- Good, because any reported plan can be reproduced from its input, seed and versions.
- Good, because golden scenarios can assert exact results.
- Bad, because iteration budgets must be calibrated per machine class to meet the time targets
  (OP-01 to OP-03).
- Bad, because parallel search needs care: workers get derived seeds and results are merged in a
  fixed order.

### Confirmation

Property-based tests run the engine twice on the same input and seed and compare the serialised
plans byte for byte (plan steps P1.16 and P1.19). The docx and requirements generators have
byte-comparison tests today.

## More Information

Specification §6.4 (OP-05) and §9.6 (QL-03).
