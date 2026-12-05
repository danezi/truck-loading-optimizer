"""Multi-start and adaptive large neighbourhood search over loading orders (CA-01; ADR-0021).

The constructive builders (:mod:`tlo_engine.construct`) are deterministic functions of the
order in which they take the units and of a preferred rotation per unit. This module searches
that space: a few diversified starts, then an adaptive large neighbourhood search (ALNS; Ropke
and Pisinger, 2006, secondary source) whose operators change the order within a block of units
of the same priority class and stop, or a unit's preferred rotation. Each candidate is rebuilt
by the constructive builder, so every plan the search sees passes the engine's check of every
hard constraint; the search only ranks them.

The search keeps the best candidate seen and starts from the constructive one, so the result is
never worse than the constructive plan for the score (strict improvement only). All randomness
comes from the generator it is given; the clock, when a time budget is set, is injected too
(no hidden I/O). Iterations are numbered, and the sequence of the first ``k`` iterations does
not depend on the budget: a run stopped by the clock after ``k`` iterations is reproduced
exactly by a run with an iteration budget of ``k`` (OP-05).
"""

from __future__ import annotations

import random
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Final

from tlo_domain.rotation import Rotation

__all__ = ["OPERATORS", "Candidate", "SearchOutcome", "SearchSpace", "search"]

#: A score: higher is better, compared as a tuple.
Score = tuple[float, ...]

#: Reaction factor of the adaptive weights (Ropke and Pisinger, 2006).
_REACTION: Final = 0.2
#: Rewards: new best, better than the current candidate, accepted as equal, rejected.
_REWARDS: Final = (3.0, 2.0, 1.0, 0.0)
#: Smallest operator weight, so that no operator is ever switched off for good.
_MIN_WEIGHT: Final = 0.1


@dataclass(frozen=True)
class Candidate:
    """What the constructive builder needs besides the inputs: orders and preferred rotations.

    Attributes:
        orders: Unit identifiers in loading order, one tuple per priority class (mandatory,
            desired, optional).
        preferred: A preferred rotation per unit identifier, sorted by identifier; it wins
            ties between candidate positions at the same point.
    """

    orders: tuple[tuple[str, ...], ...]
    preferred: tuple[tuple[str, Rotation], ...] = ()

    def preferred_map(self) -> dict[str, Rotation]:
        """The preferred rotations as a mapping."""
        return dict(self.preferred)


@dataclass(frozen=True)
class SearchSpace:
    """What the operators may change.

    Attributes:
        stop_of: The stop sequence of each unit (``None`` without a stop). Units are only moved
            within a block of the same class and stop, so later stops stay deeper.
        rotations: The rotations each unit may take.
    """

    stop_of: Mapping[str, int | None]
    rotations: Mapping[str, tuple[Rotation, ...]]


@dataclass(frozen=True)
class SearchOutcome:
    """The best candidate, its score and how far the search went."""

    candidate: Candidate
    score: Score
    starts_run: int
    iterations_run: int
    operator_weights: tuple[tuple[str, float], ...] = field(default=())


def _blocks(candidate: Candidate, space: SearchSpace) -> list[tuple[int, int, int]]:
    """Blocks as (class index, start, end): consecutive units of one class and stop."""
    blocks: list[tuple[int, int, int]] = []
    for c, order in enumerate(candidate.orders):
        start = 0
        for i in range(1, len(order) + 1):
            if i == len(order) or space.stop_of[order[i]] != space.stop_of[order[start]]:
                blocks.append((c, start, i))
                start = i
    return blocks


def _with_order(candidate: Candidate, c: int, order: list[str]) -> Candidate:
    orders = list(candidate.orders)
    orders[c] = tuple(order)
    return Candidate(orders=tuple(orders), preferred=candidate.preferred)


def _pick_block(candidate: Candidate, space: SearchSpace, rng: random.Random,
                minimum: int = 2) -> tuple[int, int, int] | None:  # fmt: skip
    blocks = [b for b in _blocks(candidate, space) if b[2] - b[1] >= minimum]
    return rng.choice(blocks) if blocks else None


def _swap(candidate: Candidate, space: SearchSpace, unplaced: Sequence[str],
          rng: random.Random) -> Candidate | None:  # fmt: skip
    """Swap two units of a block."""
    del unplaced
    block = _pick_block(candidate, space, rng)
    if block is None:
        return None
    c, start, end = block
    i, j = rng.sample(range(start, end), 2)
    order = list(candidate.orders[c])
    order[i], order[j] = order[j], order[i]
    return _with_order(candidate, c, order)


def _relocate(candidate: Candidate, space: SearchSpace, unplaced: Sequence[str],
              rng: random.Random) -> Candidate | None:  # fmt: skip
    """Move one unit to another place in its block."""
    del unplaced
    block = _pick_block(candidate, space, rng)
    if block is None:
        return None
    c, start, end = block
    i, j = rng.sample(range(start, end), 2)
    order = list(candidate.orders[c])
    order.insert(j, order.pop(i))
    return _with_order(candidate, c, order)


def _reverse(candidate: Candidate, space: SearchSpace, unplaced: Sequence[str],
             rng: random.Random) -> Candidate | None:  # fmt: skip
    """Reverse a segment of a block (a large move: many units change neighbours)."""
    del unplaced
    block = _pick_block(candidate, space, rng, minimum=3)
    if block is None:
        return None
    c, start, end = block
    # A segment of at least two units, so that the move always changes the order.
    i = rng.randrange(start, end - 1)
    j = rng.randrange(i + 2, end + 1)
    order = list(candidate.orders[c])
    order[i:j] = reversed(order[i:j])
    return _with_order(candidate, c, order)


def _promote(candidate: Candidate, space: SearchSpace, unplaced: Sequence[str],
             rng: random.Random) -> Candidate | None:  # fmt: skip
    """Move a unit left out to the front of its block, so that it is tried earlier."""
    left_out = set(unplaced)
    movable = sorted((unit, c, start, i) for c, start, end in _blocks(candidate, space)
                     for i, unit in enumerate(candidate.orders[c][start:end], start)
                     if unit in left_out and i > start)  # fmt: skip
    if not movable:
        return None
    _, c, start, i = rng.choice(movable)
    order = list(candidate.orders[c])
    order.insert(start, order.pop(i))
    return _with_order(candidate, c, order)


def _turn(candidate: Candidate, space: SearchSpace, unplaced: Sequence[str],
          rng: random.Random) -> Candidate | None:  # fmt: skip
    """Give a unit another preferred rotation."""
    del unplaced
    turnable = sorted(u for u, r in space.rotations.items() if len(r) > 1)
    if not turnable:
        return None
    unit = rng.choice(turnable)
    preferred = candidate.preferred_map()
    # Without a preference the builder already tries the first rotation first.
    current = preferred.get(unit, space.rotations[unit][0])
    choices = [r for r in space.rotations[unit] if r is not current]
    preferred[unit] = rng.choice(choices)
    return Candidate(orders=candidate.orders, preferred=tuple(sorted(preferred.items())))


Operator = Callable[[Candidate, SearchSpace, Sequence[str], random.Random], Candidate | None]

#: The ALNS operators, in a fixed order (the order matters for the seeded roulette).
OPERATORS: Final[tuple[tuple[str, Operator], ...]] = (
    ("swap", _swap),
    ("relocate", _relocate),
    ("reverse", _reverse),
    ("promote", _promote),
    ("turn", _turn),
)


def _shuffled(candidate: Candidate, space: SearchSpace, rng: random.Random) -> Candidate:
    """A diversified start: every block shuffled."""
    orders = [list(o) for o in candidate.orders]
    for c, start, end in _blocks(candidate, space):
        segment = orders[c][start:end]
        rng.shuffle(segment)
        orders[c][start:end] = segment
    return Candidate(orders=tuple(tuple(o) for o in orders), preferred=candidate.preferred)


def search(initial: Candidate, evaluate: Callable[[Candidate], tuple[Score, Sequence[str]]],
           space: SearchSpace, rng: random.Random, *, starts: int, iterations: int,
           out_of_time: Callable[[], bool] = lambda: False) -> SearchOutcome:  # fmt: skip
    """Search for a better candidate than ``initial`` (CA-01, CA-04, OP-05).

    First ``starts - 1`` diversified starts (every block shuffled) are built; the ALNS then runs
    ``iterations`` iterations from the best start. Each iteration picks an operator by roulette
    on the adaptive weights, builds the neighbour and accepts it when it scores at least as well
    as the current candidate. The best candidate is replaced only by a strictly better one.

    Args:
        initial: The constructive candidate; it is evaluated first and is the floor.
        evaluate: Builds a candidate and returns its score and the units it left out.
        space: What the operators may change.
        rng: The seeded generator (the only source of randomness).
        starts: Number of starts, the constructive one included (at least 1).
        iterations: Number of ALNS iterations (at least 0).
        out_of_time: Asked before each start and iteration; ``True`` stops the search.

    Returns:
        The best candidate, its score and the starts and iterations actually run.

    Raises:
        ValueError: If ``starts`` < 1 or ``iterations`` < 0.
    """
    if starts < 1 or iterations < 0:
        raise ValueError("starts must be at least 1 and iterations at least 0")
    best_score, unplaced = evaluate(initial)
    best = current = initial
    current_score, current_unplaced = best_score, unplaced
    starts_run = 1
    for _ in range(starts - 1):
        if out_of_time():
            break
        candidate = _shuffled(initial, space, rng)
        score, left_out = evaluate(candidate)
        starts_run += 1
        if score > best_score:
            best, best_score = candidate, score
            current, current_score, current_unplaced = candidate, score, left_out
    weights = [1.0] * len(OPERATORS)
    done = 0
    for _ in range(iterations):
        if out_of_time():
            break
        done += 1
        k = rng.choices(range(len(OPERATORS)), weights=weights)[0]
        neighbour = OPERATORS[k][1](current, space, current_unplaced, rng)
        reward = _REWARDS[3]
        if neighbour is not None and neighbour != current:
            score, left_out = evaluate(neighbour)
            if score >= current_score:
                reward = _REWARDS[1] if score > current_score else _REWARDS[2]
                current, current_score, current_unplaced = neighbour, score, left_out
                if score > best_score:
                    best, best_score, reward = neighbour, score, _REWARDS[0]
        weights[k] = max(_MIN_WEIGHT, (1 - _REACTION) * weights[k] + _REACTION * reward)
    return SearchOutcome(
        candidate=best, score=best_score, starts_run=starts_run, iterations_run=done,
        operator_weights=tuple((name, round(w, 6)) for (name, _), w in zip(OPERATORS, weights,
                                                                           strict=True)),
    )  # fmt: skip
