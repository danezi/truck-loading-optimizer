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
from collections.abc import Callable, Collection, Iterable, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Final

from tlo_domain.adr import AdrTables
from tlo_domain.article import Article, Fragility
from tlo_domain.compatibility import CompatibilityData, effective_handling, tags_of
from tlo_domain.data_quality import estimated_data_violations
from tlo_domain.load_list import (
    ExpandedUnit,
    LineVariant,
    LoadLine,
    LoadList,
    OpeningSide,
    Priority,
)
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

from tlo_engine.airflow import with_airflow
from tlo_engine.axles import AxleModel, NotComputableError
from tlo_engine.bars import with_locking_bars
from tlo_engine.compartments import (
    admissible,
    band_count,
    bulkhead_payload_kg,
    candidate_layouts,
    compartment_rank,
)
from tlo_engine.geometry import (
    TOLERANCE_CM,
    Placed,
    allowed_rotations,
    moved_by_hand,
    placed_size,
    static_fit,
)
from tlo_engine.hold import Hold
from tlo_engine.openings import OpeningsInUse, in_use, openings_notices, reach_notices
from tlo_engine.reach import PUSH_REACH_CM
from tlo_engine.search import Candidate, Score, SearchSpace, search
from tlo_engine.slots import SlotPlanner, StrapSlot
from tlo_engine.strapping import (
    StrapSettings,
    assign_straps,
    explained,
    lashing_possible,
    strap_settings,
)
from tlo_engine.walls import WallLayout, choose_layout

__all__ = [
    "BULKHEADS_PINNED",
    "ENGINE_VERSION",
    "Builder",
    "EngineParameters",
    "Objective",
    "Scoring",
    "build_plan",
    "default_scoring",
    "dismantle_safe",
    "dismantling_needed",
    "dismantling_notices",
    "ergonomic_excess",
]

#: Detail of every unit when no bulkhead layout is admissible (ADR-0062).
NO_LAYOUT: Final = "no admissible bulkhead layout"

#: Parameter recorded when the caller pinned the bulkhead positions (ADR-0062, P2.76).
BULKHEADS_PINNED: Final = "bulkhead_positions_pinned"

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

    def __init__(self, vehicle: Vehicle, low: tuple[float, float, float] = (0.0, 0.0, 0.0),
                 sides: Collection[OpeningSide] = tuple(OpeningSide),
                 high_y: float | None = None) -> None:  # fmt: skip
        """Start at the headboard corner and at the corners zones create on the floor.

        A temperature compartment starts at its own corner; a forbidden zone on the floor adds
        the corners beyond it, so that the cargo space behind it is reachable before any unit
        is placed there. A side or roof opening adds the floor corner at its front edge: a unit
        must lie within its span to come in through it (ST-05, ADR-0061); only the openings on
        ``sides``, the sides open at loading, add one (ADR-0067). ``low`` is the usable
        corner left by the air gaps of a reefer (TE-03, ADR-0063): every starting point is
        moved into the usable space.

        A right side opening open at loading also starts **right points** (:attr:`right`): a
        unit goes with its right face on the point's y, against the right wall or the unit
        beside it. Units loaded by hand or forks through that opening must lie within reach of
        the wall (ADR-0068), which corners on the left wall do not give. ``high_y`` is the
        usable right edge (the body width without air gaps).
        """
        self.points: set[Point] = {(0.0, 0.0, 0.0)}
        self.right: set[Point] = set()
        # Back points: a unit goes with its back face on the point's x, on top of the unit
        # below, flush with its back. On a long lower unit the front corner may be out of a
        # loader's reach while the back end is not (ADR-0068).
        self.back: set[Point] = set()
        walls, roofs = in_use(vehicle, sides)
        right_y = vehicle.interior.width_cm if high_y is None else high_y
        for opening in walls:
            if opening.wall is Wall.RIGHT:
                self.right.add((max(opening.offset_cm, low[0]), right_y, low[2]))
            if opening.wall is not Wall.REAR and opening.offset_cm > TOLERANCE_CM:
                self.points.add((opening.offset_cm, 0.0, 0.0))
        # Right points stay on for the whole build, even when the set is empty for a while:
        # later units create new right-aligned spots.
        self.right_on = bool(self.right)
        for roof in roofs:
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
        backs = {q for q in self.back if not _inside_back(q, unit)}
        top = (xh, y, zh)
        # Only a unit longer than a pushed reach has a back end a loader reaches while its front
        # corner is out of reach; shorter ones would only add tries (ADR-0068, OP-01).
        if xh - x > PUSH_REACH_CM and not any(_inside_back(top, p) for p in placed):
            backs.add(top)
        self.back = backs
        if not self.right_on:
            return
        # Right points: along x on the same right line, left of the unit, on top of it.
        rights: set[Point] = set()
        for cx, cy, cz in ((xh, yh, z), (x, y, z), (x, yh, zh)):
            rights.add((cx, cy, cz))
            # Lowered onto the highest surface just left of the right line.
            rights.add((cx, cy, self._drop((cx, cy - 2 * TOLERANCE_CM, cz), placed)[2]))
        kept_right = {q for q in self.right if not _inside_right(q, unit)}
        kept_right |= {q for q in rights - kept_right
                       if not any(_inside_right(q, p) for p in placed)}  # fmt: skip
        self.right = kept_right

    def add_slot(self, unit: Placed, placed: Sequence[Placed], low_y: float,
                 high_y: float) -> None:  # fmt: skip
        """Add the floor corners behind a unit placed in a strap slot (ADR-0080 section 4).

        A slot stands away from the walls, so the usual corners leave the floor behind it at
        the walls unreachable: the left wall corner (and the right one when right points are
        on) at its rear face are added, unless a unit fills them.
        """
        x1 = unit.high[0]
        left = (x1, low_y, 0.0)
        if not any(_inside(left, p) for p in placed):
            self.points.add(left)
        right = (x1, high_y, 0.0)
        if self.right_on and not any(_inside_right(right, p) for p in placed):
            self.right.add(right)

    def state(self) -> _PointState:
        """The points, right points and back points, to go back to later."""
        return frozenset(self.points), frozenset(self.right), frozenset(self.back)

    def set_state(self, state: _PointState) -> None:
        """Go back to a state from :meth:`state`."""
        self.points, self.right, self.back = set(state[0]), set(state[1]), set(state[2])

    def candidates(self, size: Size) -> list[Point]:
        """The low corners where a unit of this placed size may go.

        Points, right points and back points. Back points serve a loader's reach (ADR-0068);
        offered to every unit, they also give a fuller load (a fallback pass only after the
        other points loaded fewer units in the golden scenarios).
        """
        found = set(self.points)
        found |= {(x, y - size[1], z) for x, y, z in self.right if y - size[1] >= -TOLERANCE_CM}
        found |= {(x - size[0], y, z) for x, y, z in self.back if x - size[0] >= -TOLERANCE_CM}
        return sorted(found)


#: The longest detail with the strap slot note: ``tlo_domain.plan.Text`` holds 1000
#: characters, the rest is left for the note of a later lashing round.
_SLOT_DETAIL_MAX: Final = 700

#: The points of :class:`_Points`, its right points and its back points.
_PointState = tuple[frozenset[Point], frozenset[Point], frozenset[Point]]


def _inside_back(point: Point, unit: Placed) -> bool:
    """True if the space just in front of a back point lies strictly inside a placed unit."""
    x, y, z = point
    return _inside((x - 2 * TOLERANCE_CM, y + 2 * TOLERANCE_CM, z + 2 * TOLERANCE_CM), unit)


def _inside_right(point: Point, unit: Placed) -> bool:
    """True if the space just left of a right point lies strictly inside a placed unit."""
    x, y, z = point
    return _inside((x, y - 2 * TOLERANCE_CM, z), unit)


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
            points: _Points, slot: StrapSlot | None = None) -> dict[str, object]:  # fmt: skip
    """Load a unit at a checked position and return its placement.

    ``slot`` records it in a strap slot of the lashing mode (ADR-0080).
    """
    placed = Placed(unit.id, unit.article, rotation, point, size, unit.stop_sequence,
                    len(hold.placed) + 1)  # fmt: skip
    hold.place(placed, slot)
    points.add(placed, hold.placed)
    if slot is not None:
        points.add_slot(placed, hold.placed, hold.usable_low[1], hold.usable_high[1])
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
                         for r, s in inside for p in points.candidates(s)),
                        key=lambda c: (c[0], c[1], c[2], c[3]))  # fmt: skip
    counts: Counter[UnplacedReason] = Counter()
    for _, point, _, _, rotation, size in candidates:
        problem = hold.reason(unit, rotation, point)
        if problem is None:
            return _record(unit, rotation, point, size, hold, points)
        counts[problem] += 1
    reason, detail = _reason(counts)
    planner = hold.slot_planner
    if planner is not None and counts[UnplacedReason.TIPPING]:
        # ADR-0080: a strappable unit every ordinary candidate refused, at least once for
        # tipping, may go to a strap slot; the slots come after every ordinary candidate.
        fronts = sorted({hold.usable_low[0]} | {p[0] for _, s in inside
                                                for p in points.candidates(s)
                                                if p[2] <= TOLERANCE_CM})  # fmt: skip
        tries, why = planner.candidates(unit, inside, hold, fronts)
        refused: Counter[UnplacedReason] = Counter()
        for found in tries:
            problem = hold.reason(unit, found.rotation, found.point, slot=found.slot)
            if problem is None:
                return _record(unit, found.rotation, found.point, found.size, hold, points,
                               found.slot)  # fmt: skip
            refused[problem] += 1
        if tries:
            why = "every slot position is refused by the other rules (" + ", ".join(
                f"{r.value} {n}" for r, n in sorted(refused.items(),
                                                    key=lambda kv: (-kv[1], kv[0].value))
            ) + ")"  # fmt: skip
        if why:
            # Room is left for the note of a later lashing round (strapping.explained).
            detail = f"{detail}; strap slot: {why}"[:_SLOT_DETAIL_MAX]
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
    points: _PointState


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
            if (
                refused is not None
                and _same_checks(refused[0], unit)
                and refused[1] is wish
                and hold.strap_banned(refused[0].id) == hold.strap_banned(unit.id)
            ):
                # The checks read the article, the stop and the load on board, and the unit's id
                # only for the lashing rounds' ban (ADR-0079, compared above): an identical unit
                # facing the same load gets the same answer, so it is not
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
    return _Outcome(placements, unplaced, list(hold.placed), points.state())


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
    start_placed, start_points = list(hold.placed), points.state()
    first = run(Builder.EXTREME_POINTS)
    hold.restore(list(start_placed))
    points.set_state(start_points)
    second = run(Builder.WALLS)
    objective = parameters.objective
    if _score(second, priority, objective, by_id) > _score(first, priority, objective, by_id):
        return Builder.WALLS, second
    hold.restore(first.placed)
    points.set_state(first.points)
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
    #: Units placed in a strap slot (ADR-0080), for the ``lashing_slots`` parameter.
    slot_count: int = 0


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
    #: The sides open at loading and at each stop (ST-05, ADR-0067).
    openings: OpeningsInUse
    #: Front face x of each movable bulkhead (TE-02, ADR-0062); empty without them.
    bulkheads: tuple[float, ...] = ()
    #: The lashing mode's relaxed tipping rule and the units it may not hold (ADR-0079);
    #: ``None`` keeps the rule of the mode off.
    strap_credit: frozenset[str] | None = None
    #: The strap values of the lashing mode, for its strap slots (ADR-0080); ``None`` with the
    #: mode off.
    slot_settings: StrapSettings | None = None


def _construct(setup: _Setup, candidate: Candidate | None) -> _Built:
    """Build every class in turn; ``candidate`` overrides the orders and prefers rotations."""
    units, vehicle, parameters = setup.units, setup.vehicle, setup.parameters
    hold = Hold(vehicle, setup.tractor, setup.rules, setup.compatibility, setup.adr, setup.axles,
                {}, openings=setup.openings, bulkheads=setup.bulkheads,
                sequencing=True, strap_credit=setup.strap_credit)  # fmt: skip
    if setup.strap_credit is not None and setup.slot_settings is not None:
        hold.slot_planner = SlotPlanner(setup.slot_settings, vehicle)
    # The hold's vehicle carries the compartments: each one adds its corner (ADR-0062).
    points = _Points(hold.vehicle, hold.usable_low, setup.openings.loading, hold.usable_high[1])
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
        left_kg = (vehicle.weights.payload_kg - sum(p.mass_high_kg for p in hold.placed)
                   - bulkhead_payload_kg(vehicle))  # fmt: skip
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
    built.slot_count = hold.slot_count
    # The loading rank is the position in the hold's loading order, which an insertion may
    # have changed (ST-03, ADR-0068).
    rank_of = {p.unit_id: i for i, p in enumerate(built.placed, start=1)}
    for placement in built.placements:
        placement["loading_rank"] = rank_of[str(placement["unit_id"])]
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
                setup.axles, {}, openings=setup.openings, bulkheads=setup.bulkheads)  # fmt: skip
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
    # Each layout has its own axle model: the bulkheads' mass follows them (ADR-0069 section 3).
    first = replace(setup, bulkheads=layouts[0], axles=setup.axles.at_bulkheads(layouts[0]))
    built = _construct(first, None)
    best = (_plan_score(built, first, by_id), layouts[0], first, built)
    runs = 1
    for positions in layouts[1:]:
        if budget is not None and clock is not None and clock() - started >= budget:
            break
        trial = replace(setup, bulkheads=positions, axles=setup.axles.at_bulkheads(positions))
        built = _construct(trial, None)
        runs += 1
        score = _plan_score(built, trial, by_id)
        # Higher score first; among equal scores the lower positions.
        if score > best[0] or (score == best[0] and positions < best[1]):
            best = (score, positions, trial, built)
    return best[2], best[3], runs


#: Lashing rounds before the plan is built with the rule of the mode off (ADR-0079).
_LASHING_ROUNDS: Final = 4


def _hold_of(setup: _Setup, built: _Built, by_id: dict[str, ExpandedUnit]) -> Hold:
    """A hold with the run's units on board in loading order, for the strap assignment."""
    hold = Hold(setup.vehicle, setup.tractor, setup.rules, setup.compatibility, setup.adr,
                setup.axles, {}, openings=setup.openings, bulkheads=setup.bulkheads,
                check_positions=False)  # fmt: skip
    for rank, placed in enumerate(built.placed, start=1):
        hold.info(by_id[placed.unit_id])
        hold.place(replace(placed, rank=rank))
    return hold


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
    dismantle: bool = False,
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
        dismantle: Take apart every object that needs it (LI-05, ADR-0066): a line with a
            dismantled form and no loading direction whose assembled form is larger than the
            cargo space or passes no opening in every rotation, while each part fits. The
            plan lists those lines and carries a ``dismantling_needed`` notice for each.
            Off by default: the split and rental callers map units by their assembled ids.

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
        # The front and rear air gaps count for a slab (ADR-0069): judged with the air gaps.
        problem = admissible(with_airflow(vehicle, rules), bulkhead_positions_cm) if layout else (
            "the vehicle has no movable bulkheads"
        )  # fmt: skip
        if problem is not None:
            raise ValueError(f"bulkhead positions not admissible: {problem}")
    needed = dismantling_needed(load_list, vehicle, compatibility) if dismantle else {}
    units = load_list.expand(frozenset(needed))
    by_id = {u.id: u for u in units}
    placements: list[dict[str, object]] = []
    unplaced: list[UnplacedUnit] = []
    plan_straps: tuple[dict[str, object], ...] = ()
    plan_equipment: tuple[dict[str, object], ...] = ()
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
                                          {}, openings=OpeningsInUse.every()
                                          ).coefficients:  # fmt: skip
        blocked = "tipping cannot be checked: acceleration coefficients missing"
    layouts: list[tuple[float, ...]] = []
    if layout is not None:
        layouts = ([bulkhead_positions_cm] if bulkhead_positions_cm is not None else
                   candidate_layouts(with_airflow(vehicle, rules), units,
                                     parameters.bulkhead_candidates,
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
        # LI-05: an object travels with all its parts or none. A part is never pulled out
        # from under other goods: the plan is built again without the parts of every
        # incomplete object. Each round leaves out at least one object, so it ends. Only the
        # first round uses the clock; later rounds repeat its recorded work (the chosen
        # layout, the starts and iterations it ran) without it, so the recorded parameters
        # still rebuild the plan (OP-05, ADR-0021).
        left_out: dict[str, UnplacedUnit] = {}
        round_parameters, round_layouts, round_clock = parameters, layouts or [()], clock
        rounds = 0
        # ADR-0079: in the lashing mode a column that tips only sideways may stand, and the
        # straps are assigned once a run is built. The units of a column no strap set holds may
        # not be held that way in the next round; after the last lashing round the plan is
        # built with the rule of the mode off, so the rounds end.
        banned: frozenset[str] | None = (
            frozenset() if lashing_possible(load_list, vehicle, rules) else None
        )
        lashing_rounds = 0
        refusals: dict[str, str] = {}
        slot_settings = strap_settings(load_list, vehicle, rules) if banned is not None else None
        while True:
            rounds += 1
            active = tuple(u for u in units if u.id not in left_out)
            setup, built, ran_layouts = _choose_layout(
                _Setup(active, vehicle, tractor, rules, compatibility, adr, axles, seed,
                       scoring, round_parameters, OpeningsInUse.of(load_list),
                       strap_credit=banned, slot_settings=slot_settings),
                round_layouts, round_clock, started)  # fmt: skip
            if round_parameters.searches:
                built, searched = _improve(setup, built, round_clock, started)
                if rounds == 1:
                    extra = searched
            if rounds == 1:
                built_layouts = ran_layouts
            incomplete = _incomplete_objects(active, built.placements, built.unplaced)
            straps = None
            if not incomplete and banned is not None:
                lashing_rounds += 1
                straps = assign_straps(load_list, vehicle, _hold_of(setup, built, by_id), rules)
                if straps.failed:
                    refusals.update(straps.reasons)
                    wider = banned | straps.members
                    # No new unit to leave out of the credit, or no round left: mode-off rule.
                    banned = wider if lashing_rounds < _LASHING_ROUNDS and wider != banned else None
            if not incomplete and (straps is None or not straps.failed):
                break
            left_out.update(incomplete)
            if rounds == 1:
                ran = {p.name: int(p.value) for p in extra}
                round_parameters = replace(
                    parameters, starts=max(1, ran.get("starts_run", parameters.starts)),
                    iterations=ran.get("iterations_run", parameters.iterations),
                    time_budget_s=None)  # fmt: skip
                round_layouts, round_clock = [setup.bulkheads], None
        if rounds > 1 and (lashing_rounds == 0 or left_out):
            extra = [*extra, Parameter(name="dismantle_rounds", value=str(rounds))]
        if lashing_rounds:
            extra = [*extra, Parameter(name="lashing_rounds", value=str(lashing_rounds)),
                     Parameter(name="lashing_slots", value=str(built.slot_count))]  # fmt: skip
            if slot_settings is not None:  # informational, never read back (ADR-0081)
                extra = [*extra, Parameter(name="lashing_placement_tolerance_cm",
                                           value=f"{slot_settings.tolerance_cm:g}")]  # fmt: skip
            if banned is None:  # built with the rule of the mode off (ADR-0079)
                extra = [*extra, Parameter(name="lashing_fallback", value="mode_off")]
            plan_straps = straps.straps if straps is not None else ()
            plan_equipment = straps.equipment if straps is not None else ()
        positions = setup.bulkheads
        placements, used = built.placements, built.used
        unplaced = [explained(u, refusals) for u in [*built.unplaced, *left_out.values()]]
    order = {u.id: i for i, u in enumerate(units)}
    violations = list(estimated_data_violations(units))
    violations += dismantling_notices(needed, (str(p["unit_id"]) for p in placements))
    violations += openings_notices(load_list, vehicle)
    violations += reach_notices(load_list, vehicle)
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
        if bulkhead_positions_cm is not None:
            # Set by the dispatcher: a full recomputation must keep them (ADR-0062, P2.76).
            extra.append(Parameter(name=BULKHEADS_PINNED, value="true"))
    recorded = tuple(sorted((*_parameters(parameters, units, used), *extra),
                            key=lambda p: p.name))  # fmt: skip
    provenance = Provenance(
        engine_version=ENGINE_VERSION, rule_set_id=rules.id, rule_set_version=rules.version,
        compatibility_id=compatibility.id, compatibility_version=compatibility.version,
        seed=seed, objective=parameters.objective.value, parameters=recorded,
    )  # fmt: skip
    # Locking bars from the final geometry, for every plan on a vehicle with rails (ADR-0084).
    return with_locking_bars(LoadPlan.model_validate({
        "name": name, "vehicle": vehicle, "tractor": tractor, "load_list": load_list,
        "placements": placements, "unplaced": sorted(unplaced, key=lambda u: order[u.unit_id]),
        "bulkhead_positions_cm": positions, "violations": violations,
        "dismantled_lines": tuple(sorted(needed)), "provenance": provenance,
        "straps": plan_straps, "equipment": plan_equipment,
    }), rules)  # fmt: skip


def _object_of(unit: ExpandedUnit) -> str | None:
    """The object ``line/n`` a dismantled part belongs to; None for an assembled unit."""
    if unit.variant is not LineVariant.DISMANTLED:
        return None
    return "/".join(unit.id.split("/")[:2])


def _incomplete_objects(units: Sequence[ExpandedUnit], placements: Sequence[dict[str, object]],
                        unplaced: Sequence[UnplacedUnit]) -> dict[str, UnplacedUnit]:  # fmt: skip
    """Every part of each dismantled object loaded only in part, as left out (LI-05)."""
    placed = {str(p["unit_id"]) for p in placements}
    missing = {u.unit_id: u for u in unplaced}
    parts: dict[str, list[ExpandedUnit]] = {}
    for unit in units:
        key = _object_of(unit)
        if key is not None:
            parts.setdefault(key, []).append(unit)
    result: dict[str, UnplacedUnit] = {}
    for key, members in parts.items():
        ids = [u.id for u in members]
        if not any(i in placed for i in ids) or all(i in placed for i in ids):
            continue
        first = next(missing[i] for i in ids if i in missing)
        detail = (f"object {key} incomplete: part {first.unit_id} not loaded "
                  f"({first.reason.value}); all its parts are left out (LI-05)")  # fmt: skip
        for unit_id in ids:
            result[unit_id] = UnplacedUnit(unit_id=unit_id, reason=first.reason, detail=detail)
    return result


#: Parts may weigh this much less than the object before the payload would be understated: the
#: tolerance of the data-quality check (SA-05), max(1 kg, 2 %).
_DISMANTLED_TOLERANCE_KG: Final = 1.0
_DISMANTLED_TOLERANCE_SHARE: Final = 0.02

#: Fragility ranks: unknown counts as high (limited load on top as a precaution, DM-03).
_FRAGILITY: Final = {Fragility.NONE: 0, Fragility.LOW: 1, Fragility.MEDIUM: 2,
                     Fragility.HIGH: 3, None: 3}  # fmt: skip


def _as_strict(part: Article, whole: Article, compatibility: CompatibilityData) -> bool:
    """True if a part keeps every safety attribute of the assembled object (DM-03, LI-05).

    Same dangerous goods, a temperature range inside the object's, at least its derived tags
    (categories, traits, ``liquid``, dangerous goods), at least its fragility and moisture
    sensitivity, and every handling restriction the object has. A part that drops one would
    silently lift a hard rule. Only the "this way up" the object declares for its own shape
    (an upright wardrobe) is waived: each part declares its own orientation, while an upright
    rule that comes from the contents (an override, a liquid) must stay. Stacking limits and
    packaging strength belong to each part's own shape and packaging.
    """
    a, w = part.contents, whole.contents
    if whole.dangerous_goods is not None and part.dangerous_goods != whole.dangerous_goods:
        return False
    if w.temperature_min_c is not None and (
            a.temperature_min_c is None or a.temperature_min_c < w.temperature_min_c):  # fmt: skip
        return False
    if w.temperature_max_c is not None and (
            a.temperature_max_c is None or a.temperature_max_c > w.temperature_max_c):  # fmt: skip
        return False
    if not set(tags_of(whole)) <= set(tags_of(part)):
        return False
    if w.moisture_sensitive and not a.moisture_sensitive:
        return False
    if _FRAGILITY[a.fragility] < _FRAGILITY[w.fragility]:
        return False
    shape_free = whole.model_copy(
        update={"orientation": whole.orientation.model_copy(update={"this_side_up": False})}
    )
    kept = effective_handling(part, compatibility).handling.model_dump()
    wanted = effective_handling(shape_free, compatibility).handling.model_dump()
    return all(kept[name] for name, on in wanted.items() if on)


def dismantle_safe(line: LoadLine, vehicle: Vehicle, compatibility: CompatibilityData,
                   sides: Collection[OpeningSide]) -> bool:  # fmt: skip
    """True if a line may travel taken apart in this vehicle (LI-05, MA-08, DM-03, SA-05).

    It has a dismantled form and no loading direction; every part fits the cargo space and an
    opening on ``sides``, the sides open at loading (ADR-0067); the parts weigh at least the
    object less max(1 kg, 2 %), so the payload is never understated; and every part keeps the
    object's safety attributes (:func:`_as_strict`). The engine's proposals and
    recalculations take a line apart only when this holds.
    """
    wanted = line.customer_requirements
    parts = line.dismantled_parts
    if parts is None or (wanted is not None and wanted.directed):
        return False
    whole = line.article
    parts_kg = sum(p.article.gross_mass_kg * p.quantity for p in parts)
    tolerance = max(_DISMANTLED_TOLERANCE_KG, _DISMANTLED_TOLERANCE_SHARE * whole.gross_mass_kg)
    return (parts_kg >= whole.gross_mass_kg - tolerance
            and all(static_fit(p.article, vehicle, compatibility, None, sides) is None
                    for p in parts)
            and all(_as_strict(p.article, whole, compatibility) for p in parts))  # fmt: skip


#: Why an assembled object cannot be loaded, for the ``dismantling_needed`` notice.
_WHY: Final = {
    "cargo_space": "it is larger than the cargo space in every allowed orientation",
    "opening": "it passes no opening in use in any allowed orientation",
}


def dismantling_notices(needed: dict[str, str], placed: Iterable[str] | None = None
                        ) -> list[Violation]:  # fmt: skip
    """One ``dismantling_needed`` warning per line taken apart, naming it and why (LI-05).

    With ``placed`` (the placed unit ids), a line none of whose parts is loaded says so, so
    that nobody takes apart an object that does not travel (OP-06).
    """
    loaded = None if placed is None else {u.split("/")[0] for u in placed}
    return [Violation(code=ViolationCode.DISMANTLING_NEEDED, severity=Severity.WARNING,
                      message=f"line {line_id} must be dismantled to be loaded: assembled, {why}"
                              + ("" if loaded is None or line_id in loaded
                                 else "; none of its parts is loaded in this plan"),
                      line_ids=(line_id,))
            for line_id, why in sorted(needed.items())]  # fmt: skip


def dismantling_needed(load_list: LoadList, vehicle: Vehicle, compatibility: CompatibilityData
                       ) -> dict[str, str]:  # fmt: skip
    """The lines to take apart in this vehicle and why (LI-05, ADR-0066).

    Only when the assembled object can never be loaded here (static geometry, whatever else is
    on board) and every part could be: running out of space is no reason to take an object
    apart (that stays a proposal, RP-03). Never for a line with a loading direction (MA-08),
    nor when the parts weigh less than the object beyond the data-quality tolerance (the
    payload would be understated) or drop a safety attribute of the object (DM-03): such an
    object stays assembled and is left out as too large.
    """
    needed: dict[str, str] = {}
    sides = load_list.sides_at_loading()
    for line in load_list.lines:
        if line.dismantled_parts is None:
            continue
        why = static_fit(line.article, vehicle, compatibility, line.customer_requirements, sides)
        if why is not None and dismantle_safe(line, vehicle, compatibility, sides):
            needed[line.id] = _WHY[why]
    return needed
