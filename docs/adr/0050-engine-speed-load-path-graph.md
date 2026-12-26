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

- Same input, same seed, same plan: a speed-up of the engine must not change a single byte of
  the plan it builds (CLAUDE.md 2.3). The web app's choice of a short search (below) changes
  its requests on purpose; it is a separate decision.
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
  - The answer of the checks depends on the unit's article and stop and on the load on board.
    It does not depend on the unit's id: the id only names the candidate, keys a cache and
    breaks ties between units at the same height, and ids are unique.
  - When a unit is refused and nothing has been loaded since, the extreme points and the load
    are unchanged. The next identical unit (same article object, stop, class and preferred
    rotation) then gets the same refusal, with the same reason and detail, without a new
    search.
- **Guarded graph.** `Hold.placed` is read-only: `place` and `restore` are the only ways to
  change the load. `place` refuses a unit id that is already on board, and `restore` copies
  its argument first, so the hold's own list can be passed back.
- **Tighter loops.** The overlap test against the units near a candidate (`overlaps_any`) and
  the footprint test of the scan are written out without generators.
- **Benchmark gate.** `make bench` now requires OP-01, OP-02 and OP-03, so a missed target
  turns the CI job red.
- **Short improvement search in the web app** (decision D2 of the Phase 1 gate). A list of up
  to 50 units gets 30 rounds of the seeded search (ADR-0021); a longer list gets the
  constructive plan.
  - On a 7.5 t truck with little front-axle reserve, the constructive plan placed 12 of 24
    units, and 20 rounds placed all of them in about a second.
  - The search is seeded, so the same list and vehicle give the same plan as long as the
    search finishes its rounds. The API gives every search its time budget (30 s by default);
    if a busy server cuts the search, the plan records it (`iterations_run`). The worst case
    of the web app, 50 units with 30 rounds, takes about 6 s on the development machine.

### Consequences

- Good, because the 300-unit benchmark plan has the same hash as before (`c80d880d0fc6`), and
  the brute-force references of `test_speed.py` still give byte-identical plans with every
  fast path turned off.
- Good, because the engine stays pure Python: no toolchain, no wheels.
- Bad, because the graph must follow every change of the load. `place` and `restore` are the
  only ways to change it (the list of units on board is read-only, a repeated id is refused);
  a new way would have to keep the graph up to date as well.
- Bad, because the margin on OP-01 is moderate (7.1 s against 10 s on CI). A heavier rule may
  need the native kernel later (ADR-0006 keeps that path).

### Confirmation

- `packages/engine/tests/test_speed.py`:
  - It builds random, stacked and overloaded loads twice: once with the fast paths, once with
    brute-force references for the carriers, load paths, units below and the point filter,
    with the reused refusal turned off. This covers the constructive plan and the improvement
    search with its preferred rotations. The plans must be byte-identical.
  - It checks that the overloaded load really reuses refusals.
  - It checks that the graph equals a pairwise scan of the units, after placements in any
    order and after `restore`.
  - It checks that `overlaps_any` matches `overlaps`.
- The golden scenarios keep their metrics, and the 1,000 random instances pass the validator
  without errors.
- The CI job `benchmark` fails when OP-01, OP-02 or OP-03 is missed.

## More Information

- Requirements: OP-01, OP-02. Plan step P2.11.
- Local measurements on the development machine, which is about 1.5 times slower than the CI
  runner:
  - 300 units: 88.9 s before, 11.5 s after;
  - 1,000 units: about 32 s after, with 600 units placed.
- **CI runner (pull request #73):** with zero validator errors,
  - 300 units: 58.2 s → 7.14 s (OP-01: 10 s);
  - 1,000 units: 636 s → 21.6 s, with 600 units placed (OP-02: 60 s);
  - minor change: 0.43 s (OP-03: 3 s).
- The benchmark times one run per case. The margin on OP-01 is about 30 %. If shared runners
  make it flaky, the answer is more speed (ADR-0006), not a measure that hides slow runs.
