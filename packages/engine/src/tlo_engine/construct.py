"""Constructive heuristics: extreme points and walls (CA-01, OP-05, OP-07; ADR-0018, ADR-0020).

Units are taken one by one and put at the best feasible extreme point (Crainic, Perboli and
Tadei, 2008): the corners a placed unit creates in front of, beside and above itself, each also
dropped onto the surface below. A pluggable scoring function orders the candidate positions;
the default fills from the headboard, low first, then from the left. Every candidate passes the
engine's own check of every hard constraint (:class:`tlo_engine.hold.Hold`); a unit with no
feasible candidate is left out with the reason that blocked most candidates.

Runs of identical units (same article, same stop) can instead be built as walls and layers
(:mod:`tlo_engine.walls`): a regular grid, faster for the loader, where a unit the grid cannot
take falls back to the extreme points. With the ``best`` builder, each priority class is built
both ways from the same starting state and the better result for the objective is kept; a later
class never changes the choice made for an earlier one (SA-06).

Same inputs, parameters and seed give the same plan, byte for byte (ADR-0005): randomness only
comes from the injected, seeded generator, and every order is fully determined.
"""

from __future__ import annotations

import math
import random
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Final

from tlo_domain.adr import AdrTables
from tlo_domain.article import Article
from tlo_domain.compatibility import CompatibilityData
from tlo_domain.data_quality import estimated_data_violations
from tlo_domain.load_list import ExpandedUnit, LoadList, Priority
from tlo_domain.plan import (
    LoadPlan,
    Parameter,
    Provenance,
    Severity,
    UnplacedReason,
    UnplacedUnit,
    Violation,
    ViolationCode,
)
from tlo_domain.rotation import Rotation
from tlo_domain.rules import ErgonomicLimits, RuleSet
from tlo_domain.vehicle import Tractor, Vehicle, VehicleKind, Wall, ZoneKind

from tlo_engine.axles import AxleModel, NotComputableError
from tlo_engine.compartments import admissible, band_count, candidate_layouts, compartment_rank
from tlo_engine.geometry import (
    TOLERANCE_CM,
    Placed,
    allowed_rotations,
    moved_by_hand,
    placed_size,
)
from tlo_engine.hold import Hold
from tlo_engine.search import Candidate, Score, SearchSpace, search
from tlo_engine.walls import WallLayout, choose_layout

__all__ = [
    "ENGINE_VERSION",
    "Builder",
    "EngineParameters",
    "Objective",
    "Scoring",
    "build_plan",
    "default_scoring",
    "ergonomic_excess",
]

#: Detail of every unit when no bulkhead layout is admissible (ADR-0062).
NO_LAYOUT: Final = "no admissible bulkhead layout"

#: Version recorded in every plan's provenance (OP-05).
ENGINE_VERSION: Final = "0.5.0"

Point = tuple[float, float, float]
Size = tuple[float, float, float]

#: Orders candidate positions: lower is better. Gets the point and the placed size.
Scoring = Callable[[Point, Size], tuple[float, ...]]


class Objective(StrEnum):
    """What the engine maximises among the units it may leave out (CA-04).

    Mandatory units always come first, then desired, then optional ones (SA-06); the objective
    orders the units within each priority class. When the payload cannot carry all the units of
    a class, the objective is weighed per kilogram instead (payload-aware pre-selection).
    """

    COUNT = "count"
    VOLUME = "volume"
    WEIGHT = "weight"
    VALUE = "value"
    PRIORITY = "priority"


class Builder(StrEnum):
    """How the engine builds each priority class (CA-01, ADR-0020).

    ``extreme_points`` puts each unit at its best extreme point; ``walls`` builds runs of
    identical units as walls and layers first; ``best`` builds each class both ways and keeps
    the better result for the objective (extreme points on a tie).
    """

    EXTREME_POINTS = "extreme_points"
    WALLS = "walls"
    BEST = "best"


#: Shortest run of identical units built as a wall.
MIN_WALL_RUN: Final = 2

#: Bounds of the search settings, so that a request cannot ask for unbounded work.
MAX_STARTS: Final = 100
MAX_ITERATIONS: Final = 100_000
MAX_BULKHEAD_CANDIDATES: Final = 20
MAX_BULKHEAD_RADIUS: Final = 10


def default_scoring(point: Point, size: Size) -> tuple[float, ...]:
    """Fill from the headboard, then low, then from the left (x, z, y)."""
    del size
    return (point[0], point[2], point[1])


@dataclass(frozen=True)
class EngineParameters:
    """Settings of a run, recorded in the plan's provenance (OP-05, CA-04).

    Attributes:
        objective: What to maximise within each priority class.
        shuffle_ties: Break ties between equal units with the seeded generator instead of
            their identifiers.
        builder: How each priority class is built.
        starts: Starts of the improvement search, the constructive one included (ADR-0021).
        iterations: Iterations of the adaptive large neighbourhood search; 0 keeps the
            constructive plan.
        bulkhead_candidates: Layouts of movable bulkheads built to choose their positions
            (TE-02, ADR-0062); recorded only for a vehicle with movable bulkheads.
        bulkhead_radius_steps: Grid steps around each bulkhead's ideal position that are tried.
        time_budget_s: Optional wall-clock budget of the search (s); needs a clock passed to
            :func:`build_plan`. The clock is read between rebuilds, so the run can exceed the
            budget by the rebuild in progress and the final rebuild of the best candidate.
            The plan records the starts and iterations actually run, so that its placements
            can be recomputed without the clock.
    """

    objective: Objective = Objective.VOLUME
    shuffle_ties: bool = False
    builder: Builder = Builder.BEST
    starts: int = 1
    iterations: int = 0
    time_budget_s: float | None = None
    # Tuning values, to confirm on the golden scenarios (ADR-0062).
    bulkhead_candidates: int = 4
    bulkhead_radius_steps: int = 2

    def __post_init__(self) -> None:
        """Accept an objective or builder given as text and refuse unknown or bad values."""
        object.__setattr__(self, "objective", Objective(self.objective))
        object.__setattr__(self, "builder", Builder(self.builder))
        if not 1 <= self.starts <= MAX_STARTS:
            raise ValueError(f"starts must be between 1 and {MAX_STARTS}")
        if not 0 <= self.iterations <= MAX_ITERATIONS:
            raise ValueError(f"iterations must be between 0 and {MAX_ITERATIONS}")
        if not 1 <= self.bulkhead_candidates <= MAX_BULKHEAD_CANDIDATES:
            raise ValueError(f"bulkhead_candidates must be between 1 and "
                             f"{MAX_BULKHEAD_CANDIDATES}")  # fmt: skip
        if not 0 <= self.bulkhead_radius_steps <= MAX_BULKHEAD_RADIUS:
            raise ValueError(f"bulkhead_radius_steps must be between 0 and {MAX_BULKHEAD_RADIUS}")
        budget = self.time_budget_s
        if budget is not None and not (math.isfinite(budget) and budget > 0):
            raise ValueError("the time budget must be a positive number of seconds")

    @property
    def searches(self) -> bool:
        """True when the improvement search runs (more than one start or any iteration)."""
        return self.starts > 1 or self.iterations > 0

    def as_parameters(self) -> tuple[Parameter, ...]:
        """The settings as plan parameters, sorted by name."""
        result = [Parameter(name="builder", value=self.builder.value),
                  Parameter(name="objective", value=self.objective.value),
                  Parameter(name="shuffle_ties", value=str(self.shuffle_ties).lower())]  # fmt: skip
        if self.searches:
            result += [Parameter(name="iterations", value=str(self.iterations)),
                       Parameter(name="starts", value=str(self.starts))]  # fmt: skip
            if self.time_budget_s is not None:
                result.append(Parameter(name="time_budget_s", value=repr(self.time_budget_s)))
        return tuple(sorted(result, key=lambda p: p.name))


def _gain(unit: ExpandedUnit, objective: Objective, per_kg: bool) -> float:
    """What loading the unit brings for the objective (higher is better)."""
    article = unit.article
    volume = article.bounding_box().volume_cm3
    mass = article.mass_band_kg[1]
    if objective is Objective.COUNT:
        gain = 1.0 / volume if not per_kg else 1.0 / mass
        return gain
    if objective is Objective.WEIGHT:
        return mass
    if objective is Objective.VALUE:
        value = unit.value or 0.0
        return value / mass if per_kg else value
    return volume / mass if per_kg else volume  # volume, and priority within its class


def _order(units: list[ExpandedUnit], objective: Objective, per_kg: bool,
           ties: random.Random | None, vehicle: Vehicle | None = None
           ) -> list[ExpandedUnit]:  # fmt: skip
    """Later stops first (deep in the body), then the objective, then ties (LI-04, CA-04).

    A unit without a stop stays on board to the end, so it goes deepest of all. With movable
    bulkheads, the compartment comes first, front to back (ADR-0062): a rear door loads one
    compartment after the other; within it, later stops first as always, then units that fit
    only this band before units that fit several (they could go elsewhere).
    """
    draws = {
        u.id: ties.random() if ties is not None else 0.0 for u in sorted(units, key=lambda u: u.id)
    }
    layout = vehicle.multi_temperature if vehicle is not None else None

    def compartment(u: ExpandedUnit) -> int:
        return compartment_rank(vehicle, u) if vehicle is not None and layout is not None else 0

    def bands(u: ExpandedUnit) -> int:
        return band_count(vehicle, u) if vehicle is not None and layout is not None else 0

    def stop(u: ExpandedUnit) -> float:
        return u.stop_sequence if u.stop_sequence is not None else math.inf

    def key(u: ExpandedUnit) -> tuple[float, ...]:
        return (compartment(u), -stop(u), bands(u), -_gain(u, objective, per_kg), draws[u.id])

    return sorted(units, key=lambda u: (key(u), u.id))


class _Points:
    """The extreme points: corners where the next unit may go."""

    def __init__(self, vehicle: Vehicle,
                 low: tuple[float, float, float] = (0.0, 0.0, 0.0)) -> None:  # fmt: skip
        """Start at the headboard corner and at the corners zones create on the floor.

        A temperature compartment starts at its own corner; a forbidden zone on the floor adds
        the corners beyond it, so that the cargo space behind it is reachable before any unit
        is placed there. A side or roof opening adds the floor corner at its front edge: a unit
        must lie within its span to come in through it (ST-05, ADR-0061). ``low`` is the usable
        corner left by the air gaps of a reefer (TE-03, ADR-0063): every starting point is
        moved into the usable space.
        """
        self.points: set[Point] = {(0.0, 0.0, 0.0)}
        for opening in vehicle.openings:
            if opening.wall is not Wall.REAR and opening.offset_cm > TOLERANCE_CM:
                self.points.add((opening.offset_cm, 0.0, 0.0))
        for roof in vehicle.roof_openings:
            self.points.add((roof.offset_x_cm, roof.offset_y_cm, 0.0))
        for zone in vehicle.zones:
            (x0, y0, z0), (x1, y1, _) = zone.region.origin.as_tuple(), zone.region.max_corner_cm
            if zone.kind is ZoneKind.TEMPERATURE_COMPARTMENT:
                self.points.add((x0, y0, z0))
            elif zone.forbidden and z0 <= TOLERANCE_CM:
                self.points |= {(x1, y0, 0.0), (x0, y1, 0.0), (x1, 0.0, 0.0), (0.0, y1, 0.0)}
        if low != (0.0, 0.0, 0.0):
            self.points = {(max(x, low[0]), max(y, low[1]), z) for x, y, z in self.points}

    def _drop(self, point: Point, placed: Sequence[Placed]) -> Point:
        """The point lowered onto the highest surface under it (or the floor)."""
        x, y, z = point
        tops = [p.high[2] for p in placed
                if p.low[0] - TOLERANCE_CM <= x < p.high[0] - TOLERANCE_CM
                and p.low[1] - TOLERANCE_CM <= y < p.high[1] - TOLERANCE_CM
                and p.high[2] <= z + TOLERANCE_CM]  # fmt: skip
        return (x, y, max(tops, default=0.0))

    def add(self, unit: Placed, placed: Sequence[Placed]) -> None:
        """Add the corners a newly placed unit creates and drop the points it now fills.

        The points already kept lie inside no unit placed before (each call keeps that true),
        so only the new unit can fill them; the new corners are checked against every unit.
        This gives the same set as checking every point against every unit, in linear time.
        """
        (x, y, z), (xh, yh, zh) = unit.low, unit.high
        corners: set[Point] = set()
        for corner in ((xh, y, z), (x, yh, z), (x, y, zh)):
            corners.add(corner)
            corners.add(self._drop(corner, placed))
        kept = {q for q in self.points if not _inside(q, unit)}
        kept |= {q for q in corners - kept if not any(_inside(q, p) for p in placed)}
        self.points = kept


def _inside(point: Point, unit: Placed) -> bool:
    """True if a point lies strictly inside a placed unit (beyond the tolerance)."""
    return all(unit.low[i] - TOLERANCE_CM < point[i] < unit.high[i] - TOLERANCE_CM
               for i in range(3))  # fmt: skip


def _reason(counts: Counter[UnplacedReason]) -> tuple[UnplacedReason, str]:
    """The reason that blocked most candidates (any rule before lack of space), with counts."""
    detail = "candidate positions refused: " + ", ".join(
        f"{r.value} {n}" for r, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0].value))
    )
    rules = [(n, r.value, r) for r, n in counts.items() if r is not UnplacedReason.NO_SPACE]
    if rules:
        return max(rules)[2], detail
    return UnplacedReason.NO_SPACE, detail if counts else "no candidate position"


def _later_stops(units: list[ExpandedUnit]) -> dict[int, bool]:
    """For each stop, whether a later stop (or a unit without a stop) is among ``units``."""
    stops = sorted({u.stop_sequence for u in units if u.stop_sequence is not None})
    unstopped = any(u.stop_sequence is None for u in units)
    return {s: unstopped or any(t > s for t in stops) for s in stops}


def _parameters(parameters: EngineParameters, units: tuple[ExpandedUnit, ...],
                used: dict[Priority, Builder]) -> tuple[Parameter, ...]:  # fmt: skip
    """The run settings, the builder kept for each class, and units the value objective ranked 0."""
    result = list(parameters.as_parameters())
    if used:
        kept = ",".join(f"{priority.value}:{builder.value}" for priority, builder in used.items())
        result.append(Parameter(name="builders_used", value=kept))
    if parameters.objective is Objective.VALUE:
        missing = sum(1 for u in units if u.value is None)
        result.append(Parameter(name="units_without_value", value=str(missing)))
    return tuple(sorted(result, key=lambda p: p.name))


def _options(unit: ExpandedUnit, hold: Hold, compatibility: CompatibilityData
             ) -> list[tuple[Rotation, Size]] | UnplacedUnit:  # fmt: skip
    """The rotations that fit the cargo space and a door, or why there is none."""
    interior = hold.vehicle.interior.as_tuple()
    rotations = allowed_rotations(unit.article, compatibility, unit.customer_requirements)
    if not rotations and allowed_rotations(unit.article, compatibility):
        return UnplacedUnit(
            unit_id=unit.id,
            reason=UnplacedReason.LOADING_DIRECTION,
            detail="no orientation allowed by the shape and the shipper gives the loading "
            "direction the customer requires (MA-08)",
        )
    if not rotations:
        return UnplacedUnit(
            unit_id=unit.id,
            reason=UnplacedReason.NO_ALLOWED_ROTATION,
            detail="no orientation is allowed by the shape and the shipper",
        )
    wanted = unit.customer_requirements
    # Explainability (OP-06): say when the customer's direction is what removed the others.
    directed = (" that gives the loading direction the customer requires (MA-08)"
                if wanted is not None and wanted.directed else "")  # fmt: skip
    sized = [(r, placed_size(unit.article, r)) for r in rotations]
    inside = [(r, s) for r, s in sized
              if all(s[i] <= interior[i] + TOLERANCE_CM for i in range(3))]  # fmt: skip
    if not inside:
        return UnplacedUnit(
            unit_id=unit.id,
            reason=UnplacedReason.DOES_NOT_FIT_VEHICLE,
            detail=f"larger than the cargo space in every allowed orientation{directed}",
        )
    inside = [(r, s) for r, s in inside if hold.fits_a_door(s)]
    if not inside:
        return UnplacedUnit(
            unit_id=unit.id,
            reason=UnplacedReason.DOES_NOT_FIT_DOOR,
            detail=f"passes no opening in any allowed orientation{directed}",
        )
    return inside


def _record(unit: ExpandedUnit, rotation: Rotation, point: Point, size: Size, hold: Hold,
            points: _Points) -> dict[str, object]:  # fmt: skip
    """Load a unit at a checked position and return its placement."""
    placed = Placed(unit.id, unit.article, rotation, point, size, unit.stop_sequence,
                    len(hold.placed) + 1)  # fmt: skip
    hold.place(placed)
    points.add(placed, hold.placed)
    return {
        "unit_id": unit.id,
        "loading_rank": placed.rank,
        "rotation": rotation.value,
        "position": {"x_cm": point[0], "y_cm": point[1], "z_cm": point[2]},
    }


def _place(unit: ExpandedUnit, hold: Hold, points: _Points, compatibility: CompatibilityData,
           scoring: Scoring, preferred: Rotation | None = None
           ) -> dict[str, object] | UnplacedUnit:  # fmt: skip
    """Put one unit at its best feasible candidate, or say why it cannot go anywhere.

    ``preferred`` (set by the improvement search) wins ties between rotations at one point.
    """
    inside = _options(unit, hold, compatibility)
    if isinstance(inside, UnplacedUnit):
        return inside
    candidates = sorted(((scoring(p, s), p, r is not preferred, r.value, r, s)
                         for p in points.points for r, s in inside),
                        key=lambda c: (c[0], c[1], c[2], c[3]))  # fmt: skip
    counts: Counter[UnplacedReason] = Counter()
    for _, point, _, _, rotation, size in candidates:
        problem = hold.reason(unit, rotation, point)
        if problem is None:
            return _record(unit, rotation, point, size, hold, points)
        counts[problem] += 1
    reason, detail = _reason(counts)
    if counts[UnplacedReason.FLOOR_LOAD] and all(
            hold.too_heavy_for_the_floor(unit, r) for r, _ in inside):  # fmt: skip
        # Too heavy for the floor in every rotation: other refusals (support, stacking) at
        # raised positions are consequences, the floor rating is the cause (ST-02).
        reason = UnplacedReason.FLOOR_LOAD
    return UnplacedUnit(unit_id=unit.id, reason=reason, detail=detail)


def _runs(units: Sequence[ExpandedUnit]) -> dict[str, int]:
    """For the first unit of each run of identical units, the run length.

    Identical: same article, stop and customer requirements, so a run's grid rotation suits
    every unit of it (MA-08).
    """
    starts: dict[str, int] = {}
    i = 0
    while i < len(units):
        j = i + 1
        while (j < len(units) and units[j].article == units[i].article
               and units[j].stop_sequence == units[i].stop_sequence
               and units[j].customer_requirements == units[i].customer_requirements):  # fmt: skip
            j += 1
        starts[units[i].id] = j - i
        i = j
    return starts


def _layout(unit: ExpandedUnit, count: int, hold: Hold, compatibility: CompatibilityData
            ) -> WallLayout | None:  # fmt: skip
    """The wall grid for a run of ``count`` units like ``unit``, behind everything on board."""
    options = _options(unit, hold, compatibility)
    if isinstance(options, UnplacedUnit):
        return None
    levels = hold.expected_levels(unit)
    # Within the box the air gaps of a reefer leave (TE-03, ADR-0063): the grid is fitted from
    # the usable corner and shifted there.
    low, high = hold.usable_low, hold.usable_high
    start = max((p.high[0] for p in hold.placed), default=low[0])
    box = (high[0], high[1] - low[1], high[2])
    layout = choose_layout(options, max(start, low[0]), box, count, levels)
    if layout is None or low[1] == 0.0:
        return layout
    return replace(layout, positions=tuple((x, y + low[1], z) for x, y, z in layout.positions))


@dataclass
class _Outcome:
    """What building one priority class gave: placements, unplaced units and the state."""

    placements: list[dict[str, object]]
    unplaced: list[UnplacedUnit]
    placed: list[Placed]
    points: set[Point]


def _build_class(ordered: list[ExpandedUnit], priority: Priority, walls: bool, hold: Hold,
                 points: _Points, compatibility: CompatibilityData, scoring: Scoring,
                 tight: bool, left_kg: float, preferred: dict[str, Rotation]
                 ) -> _Outcome:  # fmt: skip
    """Load one priority class in order, with walls for runs of identical units if asked."""
    placements: list[dict[str, object]] = []
    unplaced: list[UnplacedUnit] = []
    runs = _runs(ordered) if walls else {}
    layout: WallLayout | None = None
    cursor = 0
    # The last refusal by the extreme points, while nothing has been loaded since (ADR-0050).
    refused: tuple[ExpandedUnit, Rotation | None, UnplacedUnit] | None = None
    for unit in ordered:
        if unit.id in runs:
            count = runs[unit.id]
            layout = _layout(unit, count, hold, compatibility) if count >= MIN_WALL_RUN else None
            cursor = 0
        mass = unit.article.mass_band_kg[1]
        if tight and priority is not Priority.MANDATORY and mass > left_kg:
            unplaced.append(
                UnplacedUnit(
                    unit_id=unit.id,
                    reason=UnplacedReason.PAYLOAD,
                    detail=f"needs {mass:g} kg, {max(left_kg, 0):g} kg of payload left",
                )
            )
            continue
        outcome: dict[str, object] | UnplacedUnit | None = None
        while layout is not None and cursor < len(layout.positions):
            point = layout.positions[cursor]
            cursor += 1
            # A refused grid position is skipped for good: the next units of the run are
            # identical, so it would usually refuse them too. It may accept one later (an axle
            # load relieved by mass further back, a support completed by the extreme points),
            # but the extreme points still offer that space.
            if hold.reason(unit, layout.rotation, point) is None:
                outcome = _record(unit, layout.rotation, point, layout.size, hold, points)
                break
        if outcome is None:
            wish = preferred.get(unit.id)
            if refused is not None and _same_checks(refused[0], unit) and refused[1] is wish:
                # The checks read the article, the stop and the load on board, never the unit's
                # id: an identical unit facing the same load gets the same answer, so it is not
                # searched again (the refused units of a long list cost most of the time).
                outcome = refused[2].model_copy(update={"unit_id": unit.id})
            else:
                outcome = _place(unit, hold, points, compatibility, scoring, wish)
            if isinstance(outcome, UnplacedUnit):
                refused = (unit, wish, outcome)
        if isinstance(outcome, UnplacedUnit):
            unplaced.append(outcome)
        else:
            refused = None
            placements.append(outcome)
            left_kg -= mass
    return _Outcome(placements, unplaced, list(hold.placed), set(points.points))


def _same_checks(a: ExpandedUnit, b: ExpandedUnit) -> bool:
    """True if :meth:`Hold.reason` treats two units alike.

    Same article object, stop, class and customer requirements (direction and access, MA-08).
    """
    return (a.article is b.article and a.stop_sequence == b.stop_sequence
            and a.priority is b.priority
            and a.customer_requirements == b.customer_requirements)  # fmt: skip


def _score(outcome: _Outcome, priority: Priority, objective: Objective,
           by_id: dict[str, ExpandedUnit]) -> tuple[float, ...]:  # fmt: skip
    """How good a class result is: mandatory units loaded, the objective, volume, room left.

    Sums use :func:`math.fsum`, exact whatever the order, so equal sets score equal.
    """
    loaded = [by_id[str(p["unit_id"])] for p in outcome.placements]
    volume = math.fsum(u.article.bounding_box().volume_cm3 for u in loaded)
    if objective is Objective.COUNT:
        gain = float(len(loaded))
    elif objective is Objective.WEIGHT:
        gain = math.fsum(u.article.mass_band_kg[1] for u in loaded)
    elif objective is Objective.VALUE:
        gain = math.fsum(u.value or 0.0 for u in loaded)
    else:
        gain = volume
    mandatory = float(len(loaded)) if priority is Priority.MANDATORY else 0.0
    length = max((p.high[0] for p in outcome.placed), default=0.0)
    return (mandatory, gain, volume, -length)


def _choose(ordered: list[ExpandedUnit], priority: Priority, parameters: EngineParameters,
            hold: Hold, points: _Points, compatibility: CompatibilityData, scoring: Scoring,
            tight: bool, left_kg: float, by_id: dict[str, ExpandedUnit],
            preferred: dict[str, Rotation]) -> tuple[Builder, _Outcome]:  # fmt: skip
    """Build a class with the requested builder; with ``best``, both ways, keep the better.

    Both attempts start from the same state (the units on board and the extreme points); the
    hold is left in the state of the result kept. Walls are tried only when the class has a
    run of identical units, since otherwise they give the extreme-point result.
    """

    def run(builder: Builder) -> _Outcome:
        return _build_class(ordered, priority, builder is Builder.WALLS, hold, points,
                            compatibility, scoring, tight, left_kg, preferred)  # fmt: skip

    if parameters.builder is not Builder.BEST:
        return parameters.builder, run(parameters.builder)
    if max(_runs(ordered).values(), default=0) < MIN_WALL_RUN:
        return Builder.EXTREME_POINTS, run(Builder.EXTREME_POINTS)
    start_placed, start_points = list(hold.placed), set(points.points)
    first = run(Builder.EXTREME_POINTS)
    hold.restore(list(start_placed))
    points.points = set(start_points)
    second = run(Builder.WALLS)
    objective = parameters.objective
    if _score(second, priority, objective, by_id) > _score(first, priority, objective, by_id):
        return Builder.WALLS, second
    hold.restore(first.placed)
    points.points = first.points
    return Builder.EXTREME_POINTS, first


_CLASSES: Final = (Priority.MANDATORY, Priority.DESIRED, Priority.OPTIONAL)


@dataclass
class _Built:
    """One constructive run: what it placed and left out, and the orders it used."""

    placements: list[dict[str, object]]
    unplaced: list[UnplacedUnit]
    used: dict[Priority, Builder]
    orders: tuple[tuple[str, ...], ...]
    placed: list[Placed]


@dataclass(frozen=True)
class _Setup:
    """The inputs of a run that do not change between constructive runs."""

    units: tuple[ExpandedUnit, ...]
    vehicle: Vehicle
    tractor: Tractor | None
    rules: RuleSet
    compatibility: CompatibilityData
    adr: AdrTables
    axles: AxleModel
    seed: int
    scoring: Scoring
    parameters: EngineParameters
    #: Front face x of each movable bulkhead (TE-02, ADR-0062); empty without them.
    bulkheads: tuple[float, ...] = ()


def _construct(setup: _Setup, candidate: Candidate | None) -> _Built:
    """Build every class in turn; ``candidate`` overrides the orders and prefers rotations."""
    units, vehicle, parameters = setup.units, setup.vehicle, setup.parameters
    hold = Hold(vehicle, setup.tractor, setup.rules, setup.compatibility, setup.adr, setup.axles,
                {}, bulkheads=setup.bulkheads)  # fmt: skip
    # The hold's vehicle carries the compartments: each one adds its corner (ADR-0062).
    points = _Points(hold.vehicle, hold.usable_low)
    by_id = {u.id: u for u in units}
    preferred = candidate.preferred_map() if candidate is not None else {}
    built = _Built([], [], {}, (), [])
    orders: list[tuple[str, ...]] = []
    for index, priority in enumerate(_CLASSES):
        group = [u for u in units if u.priority is priority]
        hold.set_later_stops(_later_stops([u for u in units if u.priority in
                                           _CLASSES[: index + 1]]))  # fmt: skip
        # Each class draws its own ties, so earlier classes never depend on later ones.
        ties = (random.Random(f"{setup.seed}:{priority.value}")  # noqa: S311 - reproducible
                if parameters.shuffle_ties else None)  # fmt: skip
        left_kg = vehicle.weights.payload_kg - sum(p.mass_high_kg for p in hold.placed)
        tight = sum(u.article.mass_band_kg[1] for u in group) > left_kg
        if candidate is not None:
            ordered = [by_id[i] for i in candidate.orders[index]]
        else:
            ordered = _order(group, parameters.objective, tight, ties, vehicle)
        orders.append(tuple(u.id for u in ordered))
        if not ordered:
            continue
        choice, outcome = _choose(ordered, priority, parameters, hold, points,
                                  setup.compatibility, setup.scoring, tight, left_kg, by_id,
                                  preferred)  # fmt: skip
        built.used[priority] = choice
        built.placements += outcome.placements
        built.unplaced += outcome.unplaced
    built.orders = tuple(orders)
    built.placed = list(hold.placed)
    return built


#: Relative margin: a hand height equal to the limit counts as no excess (rounding only).
_ERGONOMIC_TOLERANCE = 1e-9

#: Above this multiple of the manual reference a unit is moved with equipment (ADR-0060).
_TEAM_LIFT_FACTOR = 2.0


def _hand_limit_cm(article: Article, limits: ErgonomicLimits) -> float | None:
    """Highest hand height for a unit placed by hand, or ``None`` (equipment or no limit).

    A unit above the manual handling reference takes the heaviest band's limit: it should go
    low most of all. Above twice the reference it is moved with equipment. Without the
    reference, only the bands up to 15 kg are known.
    """
    by_hand = moved_by_hand(article)
    mass_kg = article.mass_band_kg[1]
    reference = limits.manual_handling_max_kg
    if not by_hand or (reference is None and mass_kg > 15):
        return None
    if reference is not None and mass_kg > reference.value * _TEAM_LIFT_FACTOR:
        return None
    if mass_kg <= 5:
        value = limits.max_hand_height_up_to_5kg_cm
    elif mass_kg <= 10:
        value = limits.max_hand_height_5_10kg_cm
    elif mass_kg <= 15:
        value = limits.max_hand_height_10_15kg_cm
    else:
        value = limits.max_hand_height_15_25kg_cm
    return value.value if value is not None else None


def ergonomic_excess(placed: Sequence[Placed], rules: RuleSet) -> float:
    """Mass-weighted hand height above the limits, in kg·cm (ST-04, ADR-0060).

    For each unit placed by hand, ``mass x max(0, H - limit)`` with the hand height
    ``H = z + h / 2`` from the cargo floor; a height within the validator's rounding margin of
    the limit counts as none. The last tie-break of the improvement search only: the engine
    never refuses a position for it; the validator reports the warnings on its own.
    """
    total = []
    for unit in placed:
        limit = _hand_limit_cm(unit.article, rules.ergonomics)
        if limit is not None:
            hand_cm = unit.low[2] + unit.size[2] / 2
            if hand_cm > limit * (1 + _ERGONOMIC_TOLERANCE):
                total.append(unit.mass_high_kg * (hand_cm - limit))
    return math.fsum(total)


def _plan_score(built: _Built, setup: _Setup, by_id: dict[str, ExpandedUnit]) -> Score:
    """Score of a whole plan for the search: higher is better (CA-04, ADR-0021).

    In order: mandatory units loaded, then the objective over the mandatory, desired and
    optional units in turn (SA-06), then the secondary criteria: a low and laterally centred
    centre of gravity, a short loading length (few gaps), compact groups, and last the
    ergonomic excess of the units placed by hand (ST-04, ADR-0060: a soft rule, never above
    the others). Secondary figures are rounded to the millimetre (the ergonomic excess to
    0.1 kg·cm), so that rounding noise is never taken for an improvement.
    """
    objective = setup.parameters.objective
    loaded = {p.unit_id: p for p in built.placed}

    def gain(priority: Priority) -> float:
        units = [by_id[i] for i in loaded if by_id[i].priority is priority]
        if objective is Objective.COUNT:
            return float(len(units))
        if objective is Objective.WEIGHT:
            return math.fsum(u.article.mass_band_kg[1] for u in units)
        if objective is Objective.VALUE:
            return math.fsum(u.value or 0.0 for u in units)
        return math.fsum(u.article.bounding_box().volume_cm3 for u in units)

    placed = built.placed
    mass = math.fsum(p.mass_high_kg for p in placed)
    if mass > 0:
        cog_z = math.fsum(p.mass_high_kg * (p.low[2] + p.size[2] / 2) for p in placed) / mass
        cog_y = math.fsum(p.mass_high_kg * (p.low[1] + p.size[1] / 2) for p in placed) / mass
    else:
        cog_z, cog_y = 0.0, setup.vehicle.interior.width_cm / 2
    offset = abs(cog_y - setup.vehicle.interior.width_cm / 2)
    length = max((p.high[0] for p in placed), default=0.0)
    spans: dict[str, tuple[float, float]] = {}
    for p in placed:
        group = by_id[p.unit_id].group
        if group is not None:
            low, high = spans.get(group, (math.inf, -math.inf))
            spans[group] = (min(low, p.low[0]), max(high, p.high[0]))
    spread = math.fsum(high - low for low, high in spans.values())
    mandatory = sum(1 for i in loaded if by_id[i].priority is Priority.MANDATORY)
    return (float(mandatory), gain(Priority.MANDATORY), gain(Priority.DESIRED),
            gain(Priority.OPTIONAL), -round(cog_z, 1), -round(offset, 1), -round(length, 1),
            -round(spread, 1), -round(ergonomic_excess(placed, setup.rules), 1))  # fmt: skip


def _improve(setup: _Setup, first: _Built, clock: Callable[[], float] | None,
             started: float = 0.0) -> tuple[_Built, list[Parameter]]:  # fmt: skip
    """Run the multi-start ALNS from the constructive run and return the best run (ADR-0021)."""
    parameters = setup.parameters
    by_id = {u.id: u for u in setup.units}
    hold = Hold(setup.vehicle, setup.tractor, setup.rules, setup.compatibility, setup.adr,
                setup.axles, {}, bulkheads=setup.bulkheads)  # fmt: skip
    rotations: dict[str, tuple[Rotation, ...]] = {}
    for unit in setup.units:
        options = _options(unit, hold, setup.compatibility)
        # Only rotations that fit the cargo space and a door are worth a rebuild.
        rotations[unit.id] = () if isinstance(options, UnplacedUnit) else tuple(
            r for r, _ in options)  # fmt: skip
    space = SearchSpace(stop_of={u.id: u.stop_sequence for u in setup.units},
                        rotations=rotations)  # fmt: skip
    initial = Candidate(orders=first.orders)

    def evaluate(candidate: Candidate) -> tuple[Score, list[str]]:
        # Runs are not kept: the best candidate is rebuilt at the end, identically, so that
        # memory does not grow with the number of iterations.
        built = first if candidate == initial else _construct(setup, candidate)
        return _plan_score(built, setup, by_id), [u.unit_id for u in built.unplaced]

    # The budget counts from the start of build_plan: choosing a bulkhead layout uses it too.
    budget = parameters.time_budget_s

    def out_of_time() -> bool:
        if budget is None or clock is None:
            return False
        return clock() - started >= budget

    rng = random.Random(f"{setup.seed}:search")  # noqa: S311 - reproducible by design
    outcome = search(initial, evaluate, space, rng, starts=parameters.starts,
                     iterations=parameters.iterations, out_of_time=out_of_time)  # fmt: skip
    extra = [Parameter(name="starts_run", value=str(outcome.starts_run)),
             Parameter(name="iterations_run", value=str(outcome.iterations_run))]  # fmt: skip
    best = first if outcome.candidate == initial else _construct(setup, outcome.candidate)
    return best, extra


def _choose_layout(
    setup: _Setup,
    layouts: list[tuple[float, ...]],
    clock: Callable[[], float] | None,
    started: float = 0.0,
) -> tuple[_Setup, _Built, int]:
    """Build each bulkhead layout and keep the best plan (TE-02, ADR-0062 section 5).

    The layouts come best first; a later one wins only with a strictly better plan score, then
    with lower positions. With a time budget (counted from ``started``, shared with the search)
    the clock is read between builds; the first layout is always built. Without a budget every
    layout is built.

    Returns:
        The setup of the chosen layout, its constructive run and how many layouts were built.
    """
    by_id = {u.id: u for u in setup.units}
    budget = setup.parameters.time_budget_s
    first = replace(setup, bulkheads=layouts[0])
    built = _construct(first, None)
    best = (_plan_score(built, first, by_id), layouts[0], first, built)
    runs = 1
    for positions in layouts[1:]:
        if budget is not None and clock is not None and clock() - started >= budget:
            break
        trial = replace(setup, bulkheads=positions)
        built = _construct(trial, None)
        runs += 1
        score = _plan_score(built, trial, by_id)
        # Higher score first; among equal scores the lower positions.
        if score > best[0] or (score == best[0] and positions < best[1]):
            best = (score, positions, trial, built)
    return best[2], best[3], runs


def build_plan(
    load_list: LoadList,
    vehicle: Vehicle,
    rules: RuleSet,
    compatibility: CompatibilityData,
    adr: AdrTables,
    *,
    seed: int,
    tractor: Tractor | None = None,
    scoring: Scoring = default_scoring,
    parameters: EngineParameters = EngineParameters(),
    name: str = "plan",
    clock: Callable[[], float] | None = None,
    bulkhead_positions_cm: tuple[float, ...] | None = None,
) -> LoadPlan:
    """Build a load plan: constructive heuristics, then the optional search (CA-01, OP-05).

    Args:
        load_list: The units to load.
        vehicle: The load carrier.
        rules: The resolved rule set.
        compatibility: Content compatibility data.
        adr: ADR tables of the edition in force.
        seed: Seed of the random generator (recorded in the provenance).
        tractor: The tractor of a semi-trailer.
        scoring: Orders candidate positions; lower is better.
        parameters: Run settings, recorded in the provenance.
        name: Name of the plan.
        clock: Seconds from any fixed origin (e.g. ``time.monotonic``); needed only with a
            time budget, and injected so that the engine does no hidden I/O.
        bulkhead_positions_cm: Pins the movable bulkheads (front face x, cm, front to back);
            ``None`` lets the engine choose them from their grids (TE-02, ADR-0062).

    Returns:
        The plan: placements in loading order, every other unit unplaced with a typed reason,
        and the violations the plan itself must carry (estimated data, mandatory units left
        out). Every placement passes the engine's own checks; the validator re-checks them.

    Raises:
        ValueError: For a tractor with a vehicle that is not a semi-trailer, a time budget
            without a clock, or pinned bulkhead positions that are not admissible.

    Example:
        >>> # see packages/engine/tests/test_construct.py and test_search.py
    """
    if tractor is not None and vehicle.kind is not VehicleKind.SEMI_TRAILER:
        raise ValueError("a tractor goes only with a semi-trailer")
    if parameters.time_budget_s is not None and clock is None:
        raise ValueError("a time budget needs a clock")
    layout = vehicle.multi_temperature
    if bulkhead_positions_cm == () and layout is None:
        bulkhead_positions_cm = None  # a plan's own empty positions: nothing to pin
    if bulkhead_positions_cm is not None:
        problem = admissible(vehicle, bulkhead_positions_cm) if layout is not None else (
            "the vehicle has no movable bulkheads"
        )  # fmt: skip
        if problem is not None:
            raise ValueError(f"bulkhead positions not admissible: {problem}")
    units = load_list.expand()
    by_id = {u.id: u for u in units}
    placements: list[dict[str, object]] = []
    unplaced: list[UnplacedUnit] = []
    used: dict[Priority, Builder] = {}
    extra: list[Parameter] = []
    blocked: str | None = None
    try:
        axles = AxleModel(vehicle, tractor, rules)
    except NotComputableError as error:
        blocked, axles = f"axle loads cannot be checked: {error}", None
    # The coefficients come from the rules alone: the bulkheads play no part here.
    plain = vehicle.model_copy(update={"multi_temperature": None})
    if axles is not None and None in Hold(plain, tractor, rules, compatibility, adr, axles,
                                          {}).coefficients:  # fmt: skip
        blocked = "tipping cannot be checked: acceleration coefficients missing"
    layouts: list[tuple[float, ...]] = []
    if layout is not None:
        layouts = ([bulkhead_positions_cm] if bulkhead_positions_cm is not None else
                   candidate_layouts(vehicle, units, parameters.bulkhead_candidates,
                                     parameters.bulkhead_radius_steps))  # fmt: skip
    no_layout = layout is not None and not layouts
    if no_layout and blocked is None:
        blocked = NO_LAYOUT
    # Without an admissible layout the plan records none: it places nothing (ADR-0062).
    positions: tuple[float, ...] = layouts[0] if layouts else ()
    built_layouts = 0
    if axles is None or blocked is not None:
        reason = UnplacedReason.ZONE if blocked == NO_LAYOUT else UnplacedReason.MISSING_DATA
        unplaced = [UnplacedUnit(unit_id=u.id, reason=reason, detail=blocked)
                    for u in units]  # fmt: skip
        if parameters.searches:
            extra = [Parameter(name="starts_run", value="0"),
                     Parameter(name="iterations_run", value="0")]  # fmt: skip
    else:
        started = clock() if clock is not None else 0.0
        setup, built, built_layouts = _choose_layout(
            _Setup(units, vehicle, tractor, rules, compatibility, adr, axles, seed, scoring,
                   parameters), layouts or [()], clock, started)  # fmt: skip
        positions = setup.bulkheads
        if parameters.searches:
            built, extra = _improve(setup, built, clock, started)
        placements, unplaced, used = built.placements, built.unplaced, built.used
    order = {u.id: i for i, u in enumerate(units)}
    violations = list(estimated_data_violations(units))
    missing = sorted(u.unit_id for u in unplaced
                     if by_id[u.unit_id].priority is Priority.MANDATORY)  # fmt: skip
    if missing:
        violations.append(Violation(code=ViolationCode.MANDATORY_NOT_LOADED,
                                    severity=Severity.ERROR,
                                    message=f"{len(missing)} mandatory unit(s) not loaded",
                                    unit_ids=tuple(missing)))  # fmt: skip
    if layout is not None:
        # Only for a vehicle with movable bulkheads: every other plan keeps its bytes.
        extra += [Parameter(name="bulkhead_candidates", value=str(parameters.bulkhead_candidates)),
                  Parameter(name="bulkhead_candidates_run", value=str(built_layouts)),
                  Parameter(name="bulkhead_radius_steps",
                            value=str(parameters.bulkhead_radius_steps))]  # fmt: skip
    recorded = tuple(sorted((*_parameters(parameters, units, used), *extra),
                            key=lambda p: p.name))  # fmt: skip
    provenance = Provenance(
        engine_version=ENGINE_VERSION, rule_set_id=rules.id, rule_set_version=rules.version,
        compatibility_id=compatibility.id, compatibility_version=compatibility.version,
        seed=seed, objective=parameters.objective.value, parameters=recorded,
    )  # fmt: skip
    return LoadPlan.model_validate({
        "name": name, "vehicle": vehicle, "tractor": tractor, "load_list": load_list,
        "placements": placements, "unplaced": sorted(unplaced, key=lambda u: order[u.unit_id]),
        "bulkhead_positions_cm": positions, "violations": violations,
        "provenance": provenance,
    })  # fmt: skip
