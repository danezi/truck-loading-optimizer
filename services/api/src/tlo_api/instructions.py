"""Loading instructions per unit, as structured data for the screens (SI-02, SI-03, DO-03, AR-03).

:func:`loading_instructions` gives one step per placed unit in loading order: what it rests on,
the validator's securing hints and the validator's findings that name it. The screens only
translate and lay this out (ADR-0040); the PDF document (:mod:`tlo_api.documents.content`) uses
the same support rule, so both say the same.

A refused plan has no instructions: it is never a loading instruction (CLAUDE.md 2.2).

Example:
    >>> # see services/api/tests/test_documents.py
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final, Literal

from pydantic import BaseModel
from tlo_domain.article import DataSource
from tlo_domain.geometry import Point3
from tlo_domain.plan import LoadPlan, ViolationCode
from tlo_domain.rules import RuleSet
from tlo_validator.axles import loading_progress
from tlo_validator.cargo import Way, ways_in
from tlo_validator.geometry import TOLERANCE_CM
from tlo_validator.loads import STANDARD_GRAVITY_M_S2, LoadCapacity, load_capacities
from tlo_validator.securing import Direction, Hint, HintKind
from tlo_validator.strapping import StrapValues, strap_paths, strap_values

from tlo_api.figures import AxleFigure, plan_figures
from tlo_api.planning import Checked, PlanStatus, reference

__all__ = ["CapacityOut", "Corners", "InstructionsOut", "PathPointOut", "StepAxleOut",
           "StepHintOut", "StepLoadOut", "StepOut", "StrapStepOut", "Wall", "estimated_units",
           "hint_key", "loading_instructions", "neighbour_ranks", "step_loads", "strap_steps",
           "support_ranks", "touched_walls"]  # fmt: skip

#: A wall bounding a void, as the validator names it (``tlo_validator.securing.Gap.towards``).
Wall = Literal["headboard", "rear wall", "left wall", "right wall"]


#: Two faces closer than this touch (cm): the validator's own tolerance, so that "rests on"
#: names the supports the validator judged.
TOUCH_CM: Final = TOLERANCE_CM

#: The same void seen from the unit on its other side.
_OPPOSITE: Final = {Direction.FORWARD: Direction.REARWARD, Direction.REARWARD: Direction.FORWARD,
                    Direction.LEFT: Direction.RIGHT, Direction.RIGHT: Direction.LEFT}  # fmt: skip

#: Lowest and highest corner of a placed unit (cm).
Corners = tuple[tuple[float, float, float], tuple[float, float, float]]


class StepHintOut(BaseModel):
    """A securing measure for a void next to the step's unit (AR-03, RP-04).

    Attributes:
        kind: The proposed measure.
        size_cm: Width of the void (cm).
        direction: Side of the unit where the void lies.
        wall: The wall bounding the void (``headboard``, ``rear wall``, ``left wall``, ``right
            wall``), or ``None`` when a unit or a bulkhead bounds it.
        other_rank: The step of the unit on the other side, or ``None`` for a wall or a
            bulkhead.
        bulkhead: The label of the movable bulkhead bounding the void, or ``None``; it holds
            nothing, so the void needs securing (TE-02, ADR-0069 section 4).
    """

    kind: HintKind
    size_cm: float
    direction: Direction
    wall: Wall | None
    other_rank: int | None
    bulkhead: str | None = None


class StepAxleOut(AxleFigure):
    """An axle load at a loading step, with the lowest load for lift-off (SI-05, RE-01).

    ``load_kg`` is the highest load over the mass ranges, as for the full load; ``lowest_kg`` the
    lowest, as the validator's lift-off check takes it. Below zero the support lifts off.
    """

    lowest_kg: float


class StepLoadOut(BaseModel):
    """The load on board once the step's unit is in, from the validator (SI-05, RE-01, RE-02).

    Attributes:
        mass_kg: Total high mass of the units loaded so far (kg).
        centre_of_gravity: Their centre of gravity with high masses, in the vehicle frame (cm).
        axles: The highest and lowest load on every support against its limit, as the
            validator's axle check judges them; empty without axle data or rule set. A load
            beyond its limit while loading is not a plan finding: the check judges the full load
            and the load after each stop.
    """

    mass_kg: float
    centre_of_gravity: Point3
    axles: list[StepAxleOut]


class CapacityOut(BaseModel):
    """The load resting on the step's unit with the full load, against its limit (SI-04, EM-03).

    The forces are what the validator compares. A loader thinks in kilograms, and "10 N is about
    1 kg" would overstate the limit by the dynamic factor, so the same figures are also given as
    static masses: ``limit_kg * dynamic_factor * g == limit_n`` (ADR-0042).

    Attributes:
        load_n: Static load on top times the vertical dynamic factor (N).
        limit_n: The lowest limit the validator applies (N); 0 when nothing may rest on the
            unit; ``None`` when it cannot be determined.
        nothing_on_top: Whether nothing may rest on the unit.
        dynamic_factor: The vertical dynamic factor of the rule set, ``None`` without one.
        load_kg: Mass resting on the unit, directly or through others (kg, static).
        limit_kg: Largest static mass it may carry under that factor (kg); ``None`` when the
            limit is unknown.
    """

    load_n: float
    limit_n: float | None
    nothing_on_top: bool
    dynamic_factor: float | None
    load_kg: float
    limit_kg: float | None


class StepOut(BaseModel):
    """One loading step (SI-03).

    Attributes:
        rank: Loading order, 1 first.
        unit_id: The unit.
        on_floor: Whether it stands on the floor.
        support: Steps whose tops carry this unit (empty on the floor).
        neighbours: Steps whose units touch this one at a side: in front, behind, left or right
            (CF-02). Units below and above are in ``support`` of one of the two.
        walls: The walls of the cargo space it touches (CF-02): for blocking they matter as
            much as the neighbours.
        estimated: Whether its size or weight is estimated (DM-02).
        hints: Voids to fill at this step: next to a wall, or between this unit and an earlier
            one (a void between two units exists only once both are loaded).
        later_hints: Steps at which a void next to this unit is filled.
        findings: Indices into the plan answer's ``validation`` of the findings that name this
            unit, without the void findings already given as hints.
        load: Mass, centre of gravity and axle loads once this unit is in (SI-05).
        capacity: Load on this unit against its limit with the full load (SI-04); ``None``
            without a rule set.
        ways_in: The openings it can come in through at this step, free of the units loaded
            before it, as the validator finds them (ST-05, ADR-0061); every opening of the
            vehicle is assumed usable. Empty when none is free (a ``loading_access`` error).
    """

    rank: int
    unit_id: str
    on_floor: bool
    support: list[int]
    neighbours: list[int]
    walls: list[Wall]
    estimated: bool
    hints: list[StepHintOut]
    later_hints: list[int]
    findings: list[int]
    load: StepLoadOut
    capacity: CapacityOut | None
    ways_in: list[Way]


class BulkheadStepOut(BaseModel):
    """When the loader sets a movable bulkhead (TE-02, SI-03, ADR-0062).

    Attributes:
        label: The bulkhead's name on the vehicle.
        position_cm: Front face x of the bulkhead (cm from the headboard).
        thickness_cm: Its extent along x (cm).
        before_step: The rank of the first unit loaded behind it: set the bulkhead just before
            that step. ``None`` when nothing lies behind it: set it after loading.
    """

    label: str
    position_cm: float
    thickness_cm: float
    before_step: int | None


class PathPointOut(BaseModel):
    """A corner of a strap's path across the width (cm): ``y`` from the left wall, ``z`` up."""

    y_cm: float
    z_cm: float


class StrapStepOut(BaseModel):
    """When and where the loader applies a listed top-over strap (AR-05, ADR-0079 section 5).

    Attributes:
        number: The strap's number, 1 first, in the plan's order.
        after_step: The loading step after which it is applied.
        credited_to: The floor unit whose stack it holds.
        x_cm: Its position along the length (cm from the headboard).
        left: The left lashing point (cm, vehicle frame).
        right: The right lashing point (cm, vehicle frame).
        path: The strap's corners across the width, left anchor to right anchor, as the
            validator reads the path (the upper hull of the anchors and the tops
            of the units it crosses). Only the anchors when the path cannot be read, with the
            reason in ``problem``.
        problem: Why the validator gives the strap no credit, or ``None``.
        stf_n: The STF the count assumes (N): the lower of the rule set's and the user's
            declared value. The loader tensions until the indicator on the far side shows it.
            ``None`` when the path cannot be read.
        stf_max_n: The highest tension per leg the check allowed for (N): the clamp force of
            ADR-0079 rule 13 over two legs, ``max(strap_pretension_max_n, STF)``. Beyond it the
            goods below carry more than the crushing, load-on-top and floor checks proved.
        lc_n: The LC the anchor check assumes (N, the rule set's value): the straps' label must
            show at least this.
        left_point: Index of the left lashing point in the vehicle's equipment, as the
            validator's findings name it.
        right_point: Index of the right lashing point.
    """

    number: int
    after_step: int
    credited_to: str
    x_cm: float
    left: Point3
    right: Point3
    path: list[PathPointOut]
    problem: str | None
    stf_n: float | None = None
    stf_max_n: float | None = None
    lc_n: float | None = None
    left_point: int = 0
    right_point: int = 0


class InstructionsOut(BaseModel):
    """The steps of a plan and what the void check could judge.

    Attributes:
        steps: One per placed unit, in loading order.
        voids_checked: Whether the rule set allowed the void check (AR-03, DM-03). When false,
            "no void found" must never be said.
        max_gap_cm: The void allowed without a measure (cm), when known.
        bulkheads: The movable bulkheads front to back and when to set each; empty for a
            vehicle without them.
        straps: The plan's top-over straps and after which step to apply each (ADR-0079);
            empty with the lashing mode off.
    """

    steps: list[StepOut]
    voids_checked: bool
    max_gap_cm: float | None
    bulkheads: list[BulkheadStepOut] = []
    straps: list[StrapStepOut] = []


def strap_steps(plan: LoadPlan, rules: RuleSet | None) -> list[StrapStepOut]:
    """The plan's straps with their paths, as the validator reads them (ADR-0079 section 5).

    Args:
        plan: The checked plan.
        rules: Its rule set; without it, or without the strap values, a path is only its
            anchors.

    Returns:
        One entry per listed strap, in the plan's order; empty with the mode off.

    Requirements: AR-05, AR-07 (ADR-0079 section 5).
    """
    if not plan.straps:
        return []
    values = strap_values(plan, rules) if rules is not None else None
    if isinstance(values, StrapValues):
        return [StrapStepOut(number=p.number, after_step=p.strap.after_rank,
                             credited_to=p.strap.credited_to, x_cm=p.strap.x_cm,
                             left=p.left, right=p.right,
                             path=[PathPointOut(y_cm=y, z_cm=z) for y, z in p.hull],
                             problem=p.problem, stf_n=values.stf_n,
                             stf_max_n=values.clamp_n / 2, lc_n=values.lc_n,
                             left_point=p.strap.left_anchor,
                             right_point=p.strap.right_anchor)
                for p in strap_paths(plan, values)]  # fmt: skip
    # Without the values the path is unknown: only the anchors, and the reason (DM-03).
    reason = values if isinstance(values, str) else None
    problem = (f"the rule set lacks {reason}" if reason is not None
               else "no rule set to read the strap path with")  # fmt: skip
    points = plan.vehicle.equipment.lashing_points
    found = []
    for number, strap in enumerate(plan.straps, start=1):
        left = points[strap.left_anchor].position
        right = points[strap.right_anchor].position
        found.append(StrapStepOut(
            number=number, after_step=strap.after_rank, credited_to=strap.credited_to,
            x_cm=strap.x_cm, left=left, right=right,
            path=[PathPointOut(y_cm=left.y_cm, z_cm=left.z_cm),
                  PathPointOut(y_cm=right.y_cm, z_cm=right.z_cm)],
            problem=problem, left_point=strap.left_anchor,
            right_point=strap.right_anchor))  # fmt: skip
    return found


def support_ranks(unit_id: str, boxes: Mapping[str, Corners], rank: Mapping[str, int]
                  ) -> list[int] | None:  # fmt: skip
    """The steps whose tops touch this unit's bottom with overlapping footprints (SI-03).

    Args:
        unit_id: The unit.
        boxes: Corners of every placed unit (cm).
        rank: Loading rank of every placed unit.

    Returns:
        ``None`` when the unit stands on the floor, else the supporting ranks in order (empty if
        nothing touches, which the validator reports as a support finding).
    """
    low, high = boxes[unit_id]
    if low[2] <= TOUCH_CM:
        return None
    return sorted(
        rank[other] for other, (o_low, o_high) in boxes.items()
        if other != unit_id and abs(o_high[2] - low[2]) <= TOUCH_CM
        and min(high[0], o_high[0]) - max(low[0], o_low[0]) > TOUCH_CM
        and min(high[1], o_high[1]) - max(low[1], o_low[1]) > TOUCH_CM
    )  # fmt: skip


def neighbour_ranks(unit_id: str, boxes: Mapping[str, Corners], rank: Mapping[str, int]
                    ) -> list[int]:  # fmt: skip
    """The steps whose units touch this one at a side, with a shared face (CF-02).

    Two units are neighbours when a face across x or y of one lies on a face of the other
    (within the validator's tolerance) and the two faces overlap by more than that tolerance on
    both other axes. Touching only along an edge or at a corner is no neighbourhood.

    Args:
        unit_id: The unit.
        boxes: Corners of every placed unit (cm).
        rank: Loading rank of every placed unit.

    Returns:
        The neighbouring ranks in order; empty when nothing touches the unit's sides.

    Example:
        >>> boxes = {"A": ((0.0, 0.0, 0.0), (60.0, 40.0, 40.0)),
        ...          "B": ((60.0, 0.0, 0.0), (120.0, 40.0, 40.0))}
        >>> neighbour_ranks("A", boxes, {"A": 1, "B": 2})
        [2]
    """
    low, high = boxes[unit_id]

    def overlap(o_low: tuple[float, float, float], o_high: tuple[float, float, float],
                axis: int) -> bool:  # fmt: skip
        return min(high[axis], o_high[axis]) - max(low[axis], o_low[axis]) > TOUCH_CM

    found = []
    for other, (o_low, o_high) in boxes.items():
        if other == unit_id:
            continue
        for axis, (a, b) in ((0, (1, 2)), (1, (0, 2))):
            touching = (abs(o_low[axis] - high[axis]) <= TOUCH_CM
                        or abs(o_high[axis] - low[axis]) <= TOUCH_CM)  # fmt: skip
            if touching and overlap(o_low, o_high, a) and overlap(o_low, o_high, b):
                found.append(rank[other])
                break
    return sorted(found)


def touched_walls(box: Corners, plan: LoadPlan) -> list[Wall]:
    """The walls of the cargo space a unit touches, within the validator's tolerance (CF-02).

    Args:
        box: Lowest and highest corner of the unit (cm).
        plan: The plan, for the size of the cargo space.

    Returns:
        In the order headboard, rear wall, left wall, right wall.

    Example:
        >>> # see services/api/tests/test_control.py
    """
    (x0, y0, _), (x1, y1, _) = box
    interior = plan.vehicle.interior
    found: list[Wall] = []
    if x0 <= TOUCH_CM:
        found.append("headboard")
    if x1 >= interior.length_cm - TOUCH_CM:
        found.append("rear wall")
    if y0 <= TOUCH_CM:
        found.append("left wall")
    if y1 >= interior.width_cm - TOUCH_CM:
        found.append("right wall")
    return found


def estimated_units(plan: LoadPlan) -> set[str]:
    """The units whose size or weight is estimated (DM-02).

    From the articles' own data sources, and from what the plan records as estimated, so that
    the flag does not depend on the engine reporting it.

    Args:
        plan: The plan.

    Returns:
        The ids of the placed and unplaced units with an estimated size or weight.
    """
    flagged = {u for v in plan.violations if v.code is ViolationCode.ESTIMATED_DATA
               for u in v.unit_ids}  # fmt: skip
    ids = [p.unit_id for p in plan.placements] + [u.unit_id for u in plan.unplaced]
    for unit_id in ids:
        article = plan.unit(unit_id).article
        if DataSource.ESTIMATED in (article.mass_source, article.dimensions_source):
            flagged.add(unit_id)
    return flagged


def hint_key(hint: Hint) -> tuple[ViolationCode, tuple[str, ...], float]:
    """Code, unit ids and size of the void finding that goes with a hint (the validator's own)."""
    gap = hint.gap
    alone = gap.wall is not None or gap.bulkhead is not None
    ids = (gap.unit_id,) if alone else (gap.unit_id, gap.towards)
    return ViolationCode.VOID, ids, gap.size_cm


def loading_instructions(checked: Checked) -> InstructionsOut | None:
    """The loading steps of a checked plan (SI-03), ``None`` when the validator refused it.

    Args:
        checked: The plan with the independent validator's findings and hints.

    Returns:
        The steps, or ``None`` for a refused plan.
    """
    if checked.status is PlanStatus.REFUSED:
        return None
    plan = checked.plan
    sequence = plan.loading_sequence()
    rank = {p.unit_id: p.loading_rank for p in sequence}
    boxes: dict[str, Corners] = {}
    for placement in sequence:
        box = plan.placed_box(placement)
        boxes[placement.unit_id] = (box.origin.as_tuple(), box.max_corner_cm)
    estimated = estimated_units(plan)
    given = {hint_key(h) for h in checked.hints}
    findings: dict[str, list[int]] = {}
    for index, finding in enumerate(checked.findings):
        if (finding.code, finding.unit_ids, finding.measured) in given:
            continue  # said as a hint, with its measure
        for unit in dict.fromkeys(finding.unit_ids):
            findings.setdefault(unit, []).append(index)
    hints: dict[str, list[StepHintOut]] = {}
    later: dict[str, list[int]] = {}
    for hint in checked.hints:
        gap = hint.gap
        # A unit the validator names is placed: a missing one fails loudly here.
        other = None if gap.wall is not None or gap.bulkhead is not None else rank[gap.towards]
        # A void between two units is filled when the later of them is loaded.
        here, direction = gap.unit_id, gap.direction
        if other is not None and other > rank[here]:
            later.setdefault(here, []).append(other)
            here, other, direction = gap.towards, rank[here], _OPPOSITE[direction]
        wall = _wall(gap.towards) if gap.wall is not None else None
        hints.setdefault(here, []).append(StepHintOut(
            kind=hint.kind, size_cm=gap.size_cm, direction=direction, wall=wall,
            other_rank=other, bulkhead=gap.bulkhead))  # fmt: skip
    below = {p.unit_id: support_ranks(p.unit_id, boxes, rank) for p in sequence}
    loads = step_loads(checked)
    capacities: dict[str, LoadCapacity] = {}
    if checked.rules is not None:
        found = load_capacities(plan, checked.rules, reference().compatibility)
        capacities = {c.unit_id: c for c in found}
    dynamic = checked.rules.accelerations.vertical_dynamic_factor if checked.rules else None
    factor = dynamic.value if dynamic is not None else None
    free_ways = ways_in(plan, checked.rules)
    steps = [
        StepOut(rank=p.loading_rank, unit_id=p.unit_id,
                on_floor=below[p.unit_id] is None, support=below[p.unit_id] or [],
                neighbours=neighbour_ranks(p.unit_id, boxes, rank),
                estimated=p.unit_id in estimated, hints=hints.get(p.unit_id, []),
                later_hints=sorted(set(later.get(p.unit_id, []))),
                findings=findings.get(p.unit_id, []), load=load,
                walls=touched_walls(boxes[p.unit_id], plan),
                capacity=_capacity(capacities.get(p.unit_id), factor),
                ways_in=list(free_ways[p.unit_id]))
        for p, load in zip(sequence, loads, strict=True)
    ]  # fmt: skip
    unchecked = any(f.code is ViolationCode.VOID and not f.unit_ids for f in checked.findings)
    rules = checked.rules
    limit = rules.stowage.max_gap_cm if rules is not None else None
    checked_voids = rules is not None and limit is not None and not unchecked
    return InstructionsOut(steps=steps, voids_checked=checked_voids,
                           max_gap_cm=limit.value if limit is not None else None,
                           bulkheads=bulkhead_steps(plan, boxes, rank),
                           straps=strap_steps(plan, rules))  # fmt: skip


def bulkhead_steps(plan: LoadPlan, boxes: Mapping[str, Corners], rank: Mapping[str, int]
                   ) -> list[BulkheadStepOut]:  # fmt: skip
    """When to set each movable bulkhead: before the first unit behind it (ADR-0062 section 4).

    A unit lies behind a bulkhead when its front is at or behind the bulkhead's back face (the
    shared tolerance), the same definition the validator applies.

    Args:
        plan: The checked plan.
        boxes: Low and high corner (cm) of each placed unit, by unit id.
        rank: Loading step of each placed unit, by unit id.

    Returns:
        One entry per bulkhead, front to back; empty without a layout or when the plan records
        no positions (no admissible layout, nothing placed).
    """
    layout = plan.vehicle.multi_temperature
    if layout is None or not plan.bulkhead_positions_cm:
        return []
    result = []
    for bulkhead, x in zip(layout.bulkheads, plan.bulkhead_positions_cm, strict=True):
        back = x + bulkhead.thickness_cm
        behind = [rank[u] for u, (low, _) in boxes.items() if low[0] >= back - TOLERANCE_CM]
        result.append(BulkheadStepOut(label=bulkhead.label, position_cm=x,
                                      thickness_cm=bulkhead.thickness_cm,
                                      before_step=min(behind, default=None)))  # fmt: skip
    return result


def step_loads(checked: Checked) -> list[StepLoadOut]:
    """Mass, centre of gravity and axle loads after each loading step (SI-05, RE-01, RE-02).

    The figures are the validator's (:func:`tlo_validator.axles.loading_progress`): the browser
    never computes a load (ADR-0037). The last step gives the full load's figures. A plan
    checked without a rule set has no axle figures: their limits would be unknown.

    Args:
        checked: The checked plan.

    Returns:
        One entry per placed unit, in loading order.
    """
    progress = loading_progress(checked.plan, checked.rules)
    result = [
        StepLoadOut(mass_kg=s.mass_kg, centre_of_gravity=_point(s.centre_of_gravity_cm),
                    axles=[StepAxleOut(tractor=a.tractor, label=a.label, load_kg=a.load_kg,
                                       limit_kg=a.limit_kg, lowest_kg=low)
                           for a, low in zip(s.supports, s.lowest_kg, strict=True)])
        for s in progress
    ]  # fmt: skip
    if result:
        # The last step is the full load: the very figures of the top bar, not a sum rounded
        # in another order (a 4,500.000001 kg would show 4,501 kg there).
        full = plan_figures(checked)
        last = result[-1]
        last.mass_kg = full.mass_kg
        for axle, figure in zip(last.axles, full.axles, strict=True):
            axle.load_kg = figure.load_kg
    return result


def _point(xyz: tuple[float, float, float]) -> Point3:
    x, y, z = xyz
    return Point3(x_cm=x, y_cm=y, z_cm=z)


def _capacity(found: LoadCapacity | None, factor: float | None) -> CapacityOut | None:
    if found is None:
        return None
    # The validator's design load is the static load times the factor (loads.py); undone here.
    per_kg = STANDARD_GRAVITY_M_S2 * (factor if factor is not None else 1.0)
    return CapacityOut(load_n=found.design_n, limit_n=found.limit_n,
                       nothing_on_top=found.nothing_on_top, dynamic_factor=factor,
                       load_kg=found.design_n / per_kg,
                       limit_kg=None if found.limit_n is None else found.limit_n / per_kg,
                       )  # fmt: skip


def _wall(name: str) -> Wall:
    if name == "headboard":
        return "headboard"
    if name == "rear wall":
        return "rear wall"
    if name == "left wall":
        return "left wall"
    if name == "right wall":
        return "right wall"
    raise ValueError(f"unknown wall {name!r}")
