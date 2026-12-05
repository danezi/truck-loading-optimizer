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
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from tlo_domain.adr import AdrTables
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
from tlo_domain.rules import RuleSet
from tlo_domain.vehicle import Tractor, Vehicle, VehicleKind, ZoneKind

from tlo_engine.axles import AxleModel, NotComputableError
from tlo_engine.geometry import TOLERANCE_CM, Placed, allowed_rotations, placed_size
from tlo_engine.hold import Hold
from tlo_engine.walls import WallLayout, choose_layout

__all__ = [
    "ENGINE_VERSION",
    "Builder",
    "EngineParameters",
    "Objective",
    "Scoring",
    "build_plan",
    "default_scoring",
]

#: Version recorded in every plan's provenance (OP-05).
ENGINE_VERSION: Final = "0.3.0"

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
    """

    objective: Objective = Objective.VOLUME
    shuffle_ties: bool = False
    builder: Builder = Builder.BEST

    def __post_init__(self) -> None:
        """Accept an objective or builder given as text and refuse an unknown one at once."""
        object.__setattr__(self, "objective", Objective(self.objective))
        object.__setattr__(self, "builder", Builder(self.builder))

    def as_parameters(self) -> tuple[Parameter, ...]:
        """The settings as plan parameters, sorted by name."""
        return (Parameter(name="builder", value=self.builder.value),
                Parameter(name="objective", value=self.objective.value),
                Parameter(name="shuffle_ties", value=str(self.shuffle_ties).lower()))  # fmt: skip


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
           ties: random.Random | None) -> list[ExpandedUnit]:  # fmt: skip
    """Later stops first (deep in the body), then the objective, then ties (LI-04, CA-04).

    A unit without a stop stays on board to the end, so it goes deepest of all.
    """
    draws = {
        u.id: ties.random() if ties is not None else 0.0 for u in sorted(units, key=lambda u: u.id)
    }
    return sorted(units, key=lambda u: (-(u.stop_sequence if u.stop_sequence is not None
                                          else math.inf), -_gain(u, objective, per_kg),
                                        draws[u.id], u.id))  # fmt: skip


class _Points:
    """The extreme points: corners where the next unit may go."""

    def __init__(self, vehicle: Vehicle) -> None:
        """Start at the headboard corner and at the corners zones create on the floor.

        A temperature compartment starts at its own corner; a forbidden zone on the floor adds
        the corners beyond it, so that the cargo space behind it is reachable before any unit
        is placed there.
        """
        self.points: set[Point] = {(0.0, 0.0, 0.0)}
        for zone in vehicle.zones:
            (x0, y0, z0), (x1, y1, _) = zone.region.origin.as_tuple(), zone.region.max_corner_cm
            if zone.kind is ZoneKind.TEMPERATURE_COMPARTMENT:
                self.points.add((x0, y0, z0))
            elif zone.forbidden and z0 <= TOLERANCE_CM:
                self.points |= {(x1, y0, 0.0), (x0, y1, 0.0), (x1, 0.0, 0.0), (0.0, y1, 0.0)}

    def _drop(self, point: Point, placed: list[Placed]) -> Point:
        """The point lowered onto the highest surface under it (or the floor)."""
        x, y, z = point
        tops = [p.high[2] for p in placed
                if p.low[0] - TOLERANCE_CM <= x < p.high[0] - TOLERANCE_CM
                and p.low[1] - TOLERANCE_CM <= y < p.high[1] - TOLERANCE_CM
                and p.high[2] <= z + TOLERANCE_CM]  # fmt: skip
        return (x, y, max(tops, default=0.0))

    def add(self, unit: Placed, placed: list[Placed]) -> None:
        """Add the corners a newly placed unit creates and drop the points it now fills."""
        (x, y, z), (xh, yh, zh) = unit.low, unit.high
        for corner in ((xh, y, z), (x, yh, z), (x, y, zh)):
            self.points.add(corner)
            self.points.add(self._drop(corner, placed))
        self.points = {
            q for q in self.points
            if not any(all(p.low[i] - TOLERANCE_CM < q[i] < p.high[i] - TOLERANCE_CM
                           for i in range(3)) for p in placed)
        }  # fmt: skip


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
    rotations = allowed_rotations(unit.article, compatibility)
    if not rotations:
        return UnplacedUnit(
            unit_id=unit.id,
            reason=UnplacedReason.NO_ALLOWED_ROTATION,
            detail="no orientation is allowed by the shape and the shipper",
        )
    sized = [(r, placed_size(unit.article, r)) for r in rotations]
    inside = [(r, s) for r, s in sized
              if all(s[i] <= interior[i] + TOLERANCE_CM for i in range(3))]  # fmt: skip
    if not inside:
        return UnplacedUnit(
            unit_id=unit.id,
            reason=UnplacedReason.DOES_NOT_FIT_VEHICLE,
            detail="larger than the cargo space in every allowed orientation",
        )
    inside = [(r, s) for r, s in inside if hold.fits_a_door(s)]
    if not inside:
        return UnplacedUnit(
            unit_id=unit.id,
            reason=UnplacedReason.DOES_NOT_FIT_DOOR,
            detail="passes no opening in any allowed orientation",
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
           scoring: Scoring) -> dict[str, object] | UnplacedUnit:  # fmt: skip
    """Put one unit at its best feasible candidate, or say why it cannot go anywhere."""
    inside = _options(unit, hold, compatibility)
    if isinstance(inside, UnplacedUnit):
        return inside
    candidates = sorted(((scoring(p, s), p, r.value, r, s) for p in points.points
                         for r, s in inside), key=lambda c: (c[0], c[1], c[2]))  # fmt: skip
    counts: Counter[UnplacedReason] = Counter()
    for _, point, _, rotation, size in candidates:
        problem = hold.reason(unit, rotation, point)
        if problem is None:
            return _record(unit, rotation, point, size, hold, points)
        counts[problem] += 1
    reason, detail = _reason(counts)
    return UnplacedUnit(unit_id=unit.id, reason=reason, detail=detail)


def _runs(units: Sequence[ExpandedUnit]) -> dict[str, int]:
    """For the first unit of each run of identical units (article and stop), the run length."""
    starts: dict[str, int] = {}
    i = 0
    while i < len(units):
        j = i + 1
        while (j < len(units) and units[j].article == units[i].article
               and units[j].stop_sequence == units[i].stop_sequence):  # fmt: skip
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
    start = max((p.high[0] for p in hold.placed), default=0.0)
    return choose_layout(options, start, hold.vehicle.interior.as_tuple(), count, levels)


@dataclass
class _Outcome:
    """What building one priority class gave: placements, unplaced units and the state."""

    placements: list[dict[str, object]]
    unplaced: list[UnplacedUnit]
    placed: list[Placed]
    points: set[Point]


def _build_class(ordered: list[ExpandedUnit], priority: Priority, walls: bool, hold: Hold,
                 points: _Points, compatibility: CompatibilityData, scoring: Scoring,
                 tight: bool, left_kg: float) -> _Outcome:  # fmt: skip
    """Load one priority class in order, with walls for runs of identical units if asked."""
    placements: list[dict[str, object]] = []
    unplaced: list[UnplacedUnit] = []
    runs = _runs(ordered) if walls else {}
    layout: WallLayout | None = None
    cursor = 0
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
            outcome = _place(unit, hold, points, compatibility, scoring)
        if isinstance(outcome, UnplacedUnit):
            unplaced.append(outcome)
        else:
            placements.append(outcome)
            left_kg -= mass
    return _Outcome(placements, unplaced, list(hold.placed), set(points.points))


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
            tight: bool, left_kg: float, by_id: dict[str, ExpandedUnit]
            ) -> tuple[Builder, _Outcome]:  # fmt: skip
    """Build a class with the requested builder; with ``best``, both ways, keep the better.

    Both attempts start from the same state (the units on board and the extreme points); the
    hold is left in the state of the result kept. Walls are tried only when the class has a
    run of identical units, since otherwise they give the extreme-point result.
    """

    def run(builder: Builder) -> _Outcome:
        return _build_class(ordered, priority, builder is Builder.WALLS, hold, points,
                            compatibility, scoring, tight, left_kg)  # fmt: skip

    if parameters.builder is not Builder.BEST:
        return parameters.builder, run(parameters.builder)
    if max(_runs(ordered).values(), default=0) < MIN_WALL_RUN:
        return Builder.EXTREME_POINTS, run(Builder.EXTREME_POINTS)
    start_placed, start_points = list(hold.placed), set(points.points)
    first = run(Builder.EXTREME_POINTS)
    hold.placed[:], points.points = list(start_placed), set(start_points)
    second = run(Builder.WALLS)
    objective = parameters.objective
    if _score(second, priority, objective, by_id) > _score(first, priority, objective, by_id):
        return Builder.WALLS, second
    hold.placed[:], points.points = first.placed, first.points
    return Builder.EXTREME_POINTS, first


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
) -> LoadPlan:
    """Build a load plan with extreme points and walls (CA-01, OP-05, OP-07).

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

    Returns:
        The plan: placements in loading order, every other unit unplaced with a typed reason,
        and the violations the plan itself must carry (estimated data, mandatory units left
        out). Every placement passes the engine's own checks; the validator re-checks them.

    Example:
        >>> # see packages/engine/tests/test_construct.py
    """
    if tractor is not None and vehicle.kind is not VehicleKind.SEMI_TRAILER:
        raise ValueError("a tractor goes only with a semi-trailer")
    units = load_list.expand()
    placements: list[dict[str, object]] = []
    unplaced: list[UnplacedUnit] = []
    used: dict[Priority, Builder] = {}
    by_id = {u.id: u for u in units}
    blocked: str | None = None
    try:
        axles = AxleModel(vehicle, tractor, rules)
    except NotComputableError as error:
        blocked, axles = f"axle loads cannot be checked: {error}", None
    hold = Hold(vehicle, tractor, rules, compatibility, adr, axles, {}) if axles else None
    if hold is not None and None in hold.coefficients:
        blocked = "tipping cannot be checked: acceleration coefficients missing"
    if hold is None or blocked is not None:
        unplaced = [UnplacedUnit(unit_id=u.id, reason=UnplacedReason.MISSING_DATA, detail=blocked)
                    for u in units]  # fmt: skip
    else:
        points = _Points(vehicle)
        classes = (Priority.MANDATORY, Priority.DESIRED, Priority.OPTIONAL)
        for index, priority in enumerate(classes):
            group = [u for u in units if u.priority is priority]
            if not group:
                continue
            hold.set_later_stops(_later_stops([u for u in units if u.priority in
                                               classes[: index + 1]]))  # fmt: skip
            # Each class draws its own ties, so earlier classes never depend on later ones.
            ties = (random.Random(f"{seed}:{priority.value}")  # noqa: S311 - reproducible
                    if parameters.shuffle_ties else None)  # fmt: skip
            left_kg = vehicle.weights.payload_kg - sum(p.mass_high_kg for p in hold.placed)
            tight = sum(u.article.mass_band_kg[1] for u in group) > left_kg
            ordered = _order(group, parameters.objective, tight, ties)
            choice, outcome = _choose(ordered, priority, parameters, hold, points, compatibility,
                                      scoring, tight, left_kg, by_id)  # fmt: skip
            used[priority] = choice
            placements += outcome.placements
            unplaced += outcome.unplaced
    order = {u.id: i for i, u in enumerate(units)}
    violations = list(estimated_data_violations(units))
    missing = sorted(u.unit_id for u in unplaced
                     if by_id[u.unit_id].priority is Priority.MANDATORY)  # fmt: skip
    if missing:
        violations.append(Violation(code=ViolationCode.MANDATORY_NOT_LOADED,
                                    severity=Severity.ERROR,
                                    message=f"{len(missing)} mandatory unit(s) not loaded",
                                    unit_ids=tuple(missing)))  # fmt: skip
    provenance = Provenance(
        engine_version=ENGINE_VERSION, rule_set_id=rules.id, rule_set_version=rules.version,
        compatibility_id=compatibility.id, compatibility_version=compatibility.version,
        seed=seed, objective=parameters.objective.value,
        parameters=_parameters(parameters, units, used),
    )  # fmt: skip
    return LoadPlan.model_validate({
        "name": name, "vehicle": vehicle, "tractor": tractor, "load_list": load_list,
        "placements": placements, "unplaced": sorted(unplaced, key=lambda u: order[u.unit_id]),
        "violations": violations,
        "provenance": provenance,
    })  # fmt: skip
