---
status: accepted
date: 2026-12-05
---

# 0021 Multi-start ALNS improvement

## Context and Problem Statement

Plan step P1.19 asks for an improvement metaheuristic on the loading order and orientation
(multi-start and ALNS) under a time budget, deterministic with the seed, with secondary
criteria (low and centred centre of gravity, few gaps, grouping). The improved plan must never
be worse than the constructive one on the objective, and a fixed seed with a fixed iteration
budget must give the same plan (CA-01, CA-04, OP-05). The constructive builders (ADR-0018,
ADR-0020) take the units in one fixed order and the first rotation that fits at the best point,
which can leave much space unused on mixed loads.

## Decision Drivers

- Safety: every plan the search returns must pass the engine's check of every hard constraint
  and the validator, like a constructive plan.
- Never worse than the constructive plan; mandatory units never fewer.
- Reproducible: a time budget must not make a plan impossible to recompute.
- No hidden I/O in the engine (CLAUDE.md section 8).

## Considered Options

- ALNS over the loading order and preferred rotations, each candidate rebuilt by the
  constructive builder
- Local moves on the placed boxes (shift, swap positions) with re-checking
- Simulated annealing over the order without adaptive operators

### Pros and cons of the rejected options

- **Moves on placed boxes.** Good, because cheaper per move. Bad, because every move must
  re-check support, stacking, delivery order and axle loads incrementally: a second, subtle
  implementation of the hard rules inside the engine, exactly where errors hide.
- **Plain simulated annealing.** Good, because simple. Bad, because accepting worse candidates
  needs a temperature schedule tuned per load, and a fixed set of moves adapts poorly to loads
  where only rotations or only order matter.

## Decision Outcome

Chosen option: "ALNS over the loading order and preferred rotations", because each candidate
is a constructive plan, so the hard checks stay in one place and the search only ranks plans.

- **Candidate.** The loading order of each priority class and a preferred rotation per unit
  (which wins ties between rotations at one point).
- **Starts.** The constructive candidate, then `starts - 1` candidates with every block of
  units of the same class and stop shuffled.
- **ALNS.** From the best start, `iterations` iterations; an operator (swap, relocate, reverse,
  promote a unit left out, turn) is chosen by roulette on adaptive weights (Ropke and
  Pisinger, 2006: reaction 0.2, rewards 3, 2, 1, 0, minimum weight 0.1). A neighbour is
  accepted when it scores at least as well as the current candidate (plateau moves allowed);
  the best candidate is replaced only by a strictly better one. Moves stay inside a block, so
  later stops stay deeper.
- **Score.** Mandatory units loaded; the objective over the mandatory, desired and optional
  units in turn (SA-06); then a low centre of gravity, a laterally centred one, a short loading length and
  compact groups, each rounded to the millimetre.
- **Budgets.** `starts` (1 to 100) and `iterations` (0 to 100 000) bound the work. The time
  budget (`time_budget_s`) needs an injected clock. The plan records `starts_run` and
  `iterations_run`; since the first `k` iterations never depend on the budget, a run with
  those budgets and no clock rebuilds the same placements and unplaced units. The clock is
  read between rebuilds, so a run can exceed its budget by about two rebuilds.
- **Default.** No search (`starts=1`, `iterations=0`): the plan is the constructive one.
  The engine version moves to 0.4.0.

### Consequences

- Good, because the result is never worse than the constructive plan for the score, which a
  property test checks on random instances, and it passes the validator.
- Good, because a mixed van load goes from about 20 % to over 40 % fill rate with a few dozen
  iterations in the tests.
- Bad, because each iteration rebuilds a whole plan (about 0.1 to 1 s for tens of units in pure
  Python), so useful budgets are tens to hundreds of iterations until the hot spots are
  optimised (ADR-0006).
- Bad, because with the search, mandatory units are no longer placed as if alone: they are
  never fewer, but their positions may change with the other lines.

### Confirmation

`packages/engine/tests/test_search.py`: never worse than the constructive plan (property test
over random instances and objectives), byte-identical plans for a fixed seed and iteration
budget, a run stopped by a fake clock rebuilt from its recorded budgets, improvement on a mixed
van load, mandatory units never fewer, settings validation, and the operators keeping every
unit in its class and stop block.

## More Information

Specification CA-01, CA-04, OP-05. ADR-0005, ADR-0006, ADR-0018, ADR-0020. Ropke, S. and
Pisinger, D. (2006), "An adaptive large neighborhood search heuristic for the pickup and
delivery problem with time windows", Transportation Science 40 (secondary source).
