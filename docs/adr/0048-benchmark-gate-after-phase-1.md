---
status: accepted
date: 2026-12-24
---

# 0048 Benchmark gate after Phase 1: block on validator errors and OP-03, report OP-01 and OP-02 until a performance step meets them

## Context and Problem Statement

[ADR-0006](0006-pure-python-engine.md) chose a pure-Python engine. It also set two conditions:

- the benchmarks become blocking at the Phase 1 gate (P1.49);
- a missed target opens a new ADR before that gate.

The CI benchmark on `main` (`54bb770`, 2026-12-24) gives these results:

| Case | Requirement | Time | Target | Validator errors |
| --- | --- | --- | --- | --- |
| 300 units | OP-01 | 58.2 s | 10 s | none |
| 1000 units | OP-02 | 636 s (600 of 1,000 placed) | 60 s | none |
| Minor change | OP-03 | 0.5 s | 3 s | none |

OP-03 is met since the incremental recalculation ([ADR-0030](0030-plan-api-and-recalculation.md)).
OP-01 and OP-02 are missed by a factor of about 6 and 11. If the gate made the whole job blocking
(`--strict`), every pull request would fail until the engine is faster. Until then, the job does
not block anything, not even a validator error in a large plan.

## Decision Drivers

- Safety first: a validator error in a benchmark plan must stop a merge. The benchmark plans
  are the largest loads the tests build.
- A gate that is always red is ignored, so it must only check what the engine can meet today.
- OP-01 and OP-02 stay must-haves: the miss must stay visible and tracked, not be hidden.

## Considered Options

1. Block on validator errors and on OP-03; report OP-01 and OP-02 until a performance step
   meets them.
2. Make the whole job blocking with `--strict`, as ADR-0006 planned.
3. Leave the job informative, as in Phase 1.

### Pros and cons of the rejected options

- **`--strict` now.** It keeps the letter of ADR-0006, but CI would stay red until the
  performance work is done. Every pull request would need an exception, and the rule would lose
  its meaning.
- **Informative.** A validator error in a 1,000-unit plan would not stop a merge, which breaks
  the safety-first principle for the largest loads.

## Decision Outcome

Chosen option: "1. Block on validator errors and on OP-03", because it gates everything the
engine meets today and keeps OP-01 and OP-02 visible in every job summary.

- `tools/bench/benchmark.py` gets `--require REQ` (repeatable): a case of that requirement that
  misses its target fails the run. A validator error fails it in any case.
- `make bench` passes `--require OP-03`. The CI job `benchmark` loses `continue-on-error`, so a
  red benchmark blocks the merge like any other job.
- A performance step at the start of Phase 2 works on OP-01 and OP-02. That step is P2.11 in the
  plan, added when the owner approved the Phase 1 gate (decision D1 of the
  [gate report](../reports/phase-1-gate.md)). It follows the path of ADR-0006:
  - algorithmic work first: fewer candidate positions and a spatial index for collision checks;
  - then the Rust kernel with PyO3 and maturin, behind the same interface and determinism tests.
- When a requirement meets its target on the CI runner, `make bench` adds `--require` for it.
  When all three pass, it switches to `--strict`.

### Consequences

- Good, because the largest plans the tests build now block a merge when the validator finds an
  error.
- Good, because OP-03 cannot get slower without notice.
- Bad, because the job adds about 12 minutes to every pull request as a blocking check, as it did
  before as an informative one.
- Bad, because OP-01 and OP-02 remain missed must-have requirements at the end of Phase 1. The
  gate report names them as covered by a test but not met.

### Confirmation

- `tools/bench/tests/test_benchmark.py` checks that `--require` fails only for its requirement.
- `tools/tests/test_workflows.py` checks that the job is blocking and that `make bench` requires
  OP-03.
- The job summary of every CI run shows the times against all three targets.

## More Information

- Supersedes the "become blocking at the Phase 1 gate" sentence of
  [ADR-0006](0006-pure-python-engine.md), which stays accepted for the choice of language.
- Requirements: OP-01, OP-02, OP-03, QL-02. Plan step P1.49.

**Update (P2.11, 2026-12-26):** the engine meets OP-01 and OP-02, and `make bench` now requires
all three targets ([ADR-0050](0050-engine-speed-load-path-graph.md)).
