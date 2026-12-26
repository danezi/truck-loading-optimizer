---
status: accepted
date: 2026-12-02
---

# 0006 Pure Python engine first, native code only when measurements require it

## Context and Problem Statement

The specification (§10.1) recommends a Python prototype and a production engine in Rust or C++
exposed over gRPC, for compute-intensive work and guaranteed response times. The targets are
OP-01 (semi-trailer, up to 300 items, under 10 s), OP-02 (1,000 items, under 60 s) and OP-03
(recomputation after a minor change, under 3 s). Do we write the engine in Rust or C++ from the
start?

## Decision Drivers

- Correctness and explainability of the rules come before speed (principles 1 and 4).
- The rules change often during Phase 1; they must be easy to read, test and review.
- The validator must stay independent (ADR-0004) and both must share the domain models.
- Time targets OP-01 to OP-03 must be met and measured.
- A small team: one language for the backend keeps the project easy to follow.

## Considered Options

- Pure Python engine behind a stable function interface; move measured hot spots to native code
  only when benchmarks miss the targets
- Rust (or C++) engine from the start, exposed over gRPC
- Python engine with a Rust core from the start (PyO3 extension)

## Decision Outcome

Chosen option: "Pure Python engine first", because the main risk in Phase 1 is getting the rules
right, not raw speed, and the extreme-point heuristic with a time-budgeted improvement phase is
expected to meet the targets for the instance sizes of the specification. The decision is
revisited on measurements, not on assumptions.

- The engine is a pure function: `optimise(request, seed) -> Plan`, with no I/O. This interface
  stays the same if its internals become native code.
- Benchmarks (synthetic loads on a golden scenario's vehicle) run in CI from plan step P1.20 and become blocking at the
  Phase 1 gate (P1.49).
- **Triggers to revisit this ADR:** the 95th percentile of a benchmark misses OP-01, OP-02 or
  OP-03 on the reference CI runner after algorithmic optimisation; or profiling shows that more
  than half of the time goes to a geometric kernel that native code would speed up by an order
  of magnitude.
- **Path when triggered:** first move the hot kernel (collision checks, extreme-point
  generation, support computation) to a Rust extension built with PyO3 and maturin, keeping the
  Python interface and the determinism rules of ADR-0005. A separate engine service over gRPC is
  considered only if horizontal scaling (NF-05) requires it.
- The validator stays in Python, readable and independent, whatever happens to the engine.

### Consequences

- Good, because rules are written, reviewed and tested in one language with the domain models.
- Good, because the investment in native code is made only where measurements show it pays off.
- Bad, because pure Python may need algorithmic care (spatial indexes, incremental updates)
  earlier than a native implementation would.
- Bad, because a later port of hot spots costs time; the stable interface and the golden
  scenarios keep it safe.

### Confirmation

The import-linter contract keeps the engine pure. The benchmarks of P1.20 and the Phase 1 gate
report show the measured times against OP-01 to OP-03; a miss opens a new ADR.

**Measured in P1.20 (2026-12-05, local machine, pure Python after the first algorithmic
speed-ups):** 300 units in about 125 s (OP-01: 10 s), a minor change in about 133 s (full
rebuild; OP-03: 3 s), 1000 units in about 1350 s (OP-02: 60 s), with zero validator errors. All
three targets are missed by one to two orders of magnitude. The trigger of this ADR is reached;
the follow-up decision (more algorithmic work, such as fewer candidate positions and incremental
recalculation, and/or the native kernel above) is a new ADR due before the Phase 1 gate (P1.49).
The benchmark load lists are synthetic crate mixes on the vehicle of the golden scenario
`semi-trailer-pallets`.

**Update in P1.30 (2026-12-13):** a minor change is now an incremental recalculation with the
validator's re-check, about 2.5 s for 300 units (OP-03 met on the development machine,
ADR-0030). A full computation of 300 units still takes several minutes (OP-01, OP-02 missed):
the follow-up decision remains due before the Phase 1 gate.

**Phase 1 gate (2026-12-24, CI runner, `main` at `54bb770`):** 300 units 58.2 s, 1000 units
636 s, minor change 0.5 s, zero validator errors. OP-03 is met; OP-01 and OP-02 are missed by a
factor of about 6 and 11. The follow-up decision is
[ADR-0048](0048-benchmark-gate-after-phase-1.md): the benchmark blocks on validator errors and on
OP-03, and a Phase 2 performance step follows the path above. It replaces the plan to make the
whole job blocking at the gate.

**P2.11 (2026-12-26):** the algorithmic step of this ADR met OP-01 and OP-02 in pure Python
([ADR-0050](0050-engine-speed-load-path-graph.md)): a load path graph and reused refusals, with
byte-identical plans. On the CI runner: 300 units 7.1 s, 1000 units 21.6 s, minor change 0.4 s. The native kernel stays the next step if a target is missed again.

## More Information

Specification §6.3 (algorithms), §6.4 (OP-01 to OP-03) and §10.1 (technology recommendations).
