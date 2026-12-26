---
status: accepted
date: 2026-12-26
---

# 0050 Engine speed: a load path graph and reused refusals in pure Python, no native kernel yet

## Context and Problem Statement

At the Phase 1 gate the engine missed its time targets on the CI runner. 300 units took 58 s
against a target of 10 s (OP-01), and 1,000 units took 636 s against 60 s (OP-02).
[ADR-0048](0048-benchmark-gate-after-phase-1.md) left both targets as reports only and added
plan step P2.11. [ADR-0006](0006-pure-python-engine.md) sets the order of the work: profile
first, then improve the algorithm, and write a native kernel only if that is not enough.

Profiling the 300-unit benchmark showed where the time went:

- **85 % in the stacking check.** For every candidate position, the engine searched the
  neighbourhood again: which units the candidate rests on, which units those rest on, and
  what each one carries. The answer for the units already on board changes only when a unit is
  loaded, yet it was rebuilt about 70,000 times.
- **1,000 units: the refused units.** About 400 units do not fit. Each one tried every
  candidate position, about 1,500, and each next identical unit did the same again in front
  of an unchanged load.

## Decision Drivers

- Same input, same seed, same plan: a speed-up must not change a single byte of a plan
  (CLAUDE.md 2.3).
- The two implementations of the rules stay independent: nothing changes in the validator
  (ADR-0004).
- A native kernel would add a Rust toolchain, wheels for each platform and a second language
  for the rules. That cost is only worth paying if Python cannot meet the targets.

## Considered Options

1. Algorithmic work in Python: a load path graph and reused refusals.
2. Move the stacking check to Rust (PyO3, maturin) behind the same interface.
3. Fewer candidate positions: drop extreme points by a heuristic.

### Pros and cons of the rejected options

- **Rust now.** It would make every check faster but still do the same redundant work, and it
  brings the costs listed above. It stays the next step if the targets are missed again.
- **Fewer candidates.** This changes which plans the engine finds, so it changes plans and the
  golden fill rates. It is a change of behaviour, not of speed.

## Decision Outcome

Chosen option: "1. Algorithmic work in Python", because it meets both targets with
byte-identical plans and adds no toolchain.

- **Load path graph** (`_Graph` in `hold.py`).
  - For each unit on board, the graph keeps:
    - the units it stands above (by the shared definition `is_above`);
    - the units it rests on, touching top to bottom;
    - the same two relations seen from below.
  - Each placement adds its own links and the reverse links of its neighbours. A return to a
    saved state (`restore`) rebuilds the graph by placing the units again.
  - The candidate's own links are computed once, with one scan of its neighbours, and reused
    for every unit that might carry it.
  - The possible carriers, the load paths and the units under a candidate are then walks in
    the graph instead of new searches.
- **Reused refusals** (`_build_class` in `construct.py`).
  - The checks read a unit's article, stop and class and the load on board, never its id.
  - When a unit is refused and nothing has been loaded since, the next identical unit (same
    article object, stop, class and preferred rotation) gets the same refusal, with the same
    reason and detail, without a new search.
- **Tighter loops.** The overlap test against the units near a candidate (`overlaps_any`) and
  the footprint test of the scan are written out without generators.
- **Benchmark gate.** `make bench` now requires OP-01, OP-02 and OP-03, so a missed target
  turns the CI job red.
- **Short improvement search in the web app** (decision D2 of the Phase 1 gate). A list of up
  to 50 units gets 30 rounds of the seeded search (ADR-0021); a longer list gets the
  constructive plan.
  - On a 7.5 t truck with little front-axle reserve, the constructive plan placed 12 of 24
    units, and 20 rounds placed all of them in about a second.
  - The search is seeded, so the same list and vehicle still give the same plan.

### Consequences

- Good, because the 300-unit benchmark plan has the same hash as before (`c80d880d0fc6`), and
  the brute-force references of `test_speed.py` still give byte-identical plans with every
  fast path turned off.
- Good, because the engine stays pure Python: no toolchain, no wheels.
- Bad, because the graph must follow every change of the load. `place` and `restore` are the
  only ways to change it; a new way would have to keep the graph up to date as well.
- Bad, because the measured margin on OP-01 is moderate. A heavier rule may need the native
  kernel later (ADR-0006 keeps that path).

### Confirmation

- `packages/engine/tests/test_speed.py` builds random, stacked and overloaded loads twice:
  once with the fast paths, and once with brute-force references for the carriers, load paths,
  units below and the point filter, with the reused refusal turned off. The plans must be
  byte-identical.
- The golden scenarios keep their metrics, and the 1,000 random instances pass the validator
  without errors.
- The CI job `benchmark` fails when OP-01, OP-02 or OP-03 is missed.

## More Information

- Requirements: OP-01, OP-02. Plan step P2.11.
- Local measurements on the development machine, which is about 1.5 times slower than the CI
  runner:
  - 300 units: 88.9 s before, 11.5 s after;
  - 1,000 units: about 32 s after, with 600 units placed.
- The CI times are in the `benchmark` artifact of the pull request.
