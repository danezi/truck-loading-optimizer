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
from tlo_domain.plan import EdgePurpose, EquipmentKind, LoadPlan, ViolationCode
from tlo_domain.rules import RuleSet
from tlo_validator.axles import loading_progress
from tlo_validator.bars import ListedReading, listed_bars
from tlo_validator.cargo import Way, ways_in
from tlo_validator.edges import edge_purpose
from tlo_validator.geometry import TOLERANCE_CM
from tlo_validator.loads import STANDARD_GRAVITY_M_S2, LoadCapacity, load_capacities
from tlo_validator.securing import Direction, Hint, HintKind
from tlo_validator.strapping import StrapValues, strap_paths, strap_values

from tlo_api.figures import AxleFigure, plan_figures
from tlo_api.planning import Checked, PlanStatus, reference

__all__ = [
    "CapacityOut",
    "Corners",
    "EdgeProtectorOut",
    "InstructionsOut",
    "LockingBarOut",
    "PathPointOut",
    "StepAxleOut",
    "StepHintOut",
    "StepLoadOut",
    "StepOut",
    "StrapPlacementOut",
    "StrapStepOut",
    "Wall",
    "edge_protectors_by_strap",
    "equipment_by_unit",
    "estimated_units",
    "hint_key",
    "loading_instructions",
    "locking_bar_steps",
    "neighbour_ranks",
    "shown_purpose",
    "step_loads",
    "strap_placements",
    "strap_steps",
    "support_ranks",
    "touched_walls",
]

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


#: Why a strapped column must stand exactly where shown (ADR-0081 sections 7 and 10, P2.92):
#: ``across``: another strapped column stands within twice the tolerance beside it, so both
#: could close to contact; ``along``: another column's strap range (fixed anchors) comes
#: within ``max(2t, t + 2.5 cm)`` of it (the validator's strap range: anchors' x widened by the
#: strap's edge margin); ``near``: a unit outside the strapped columns stands within twice the
#: tolerance of the column or of its straps' range (the check held it fixed; moved, it could meet
#: the strap or the column); ``unknown``: the rule set lacks the tolerance or a strap value, or
#: the tolerance is 0.
ExactReason = Literal["across", "along", "near", "unknown"]


class StrapPlacementOut(BaseModel):
    """How precisely a unit of a strapped column must stand (AR-04, AR-05, ADR-0081, P2.92).

    The validator counted the top-over straps with the column's floor unit up to the
    placement tolerance off its position, across and along, with every other unit and strap
    fixed (ADR-0081). The crew gets that margin only where nothing held fixed can come near
    (ADR-0081 section 10); otherwise the unit is placed exactly. A unit above the floor unit is
    placed on the unit below as shown, measured from it: the check moved it only with the floor
    unit.

    Attributes:
        column_step: The loading step of the column's floor unit (the unit the straps are
            credited to).
        floor: Whether this step is that floor unit.
        below_steps: The steps this unit rests on directly (empty for the floor unit): an
            upper unit is measured from them.
        wall: The nearer side wall of the floor unit.
        distance_cm: The floor unit's distance from that wall (cm).
        tolerance_cm: The placement error the check allowed for (cm, across and along), or
            ``None`` when the unit must stand exactly where shown.
        exact_reason: Why the unit must stand exactly (see :data:`ExactReason`), or ``None``
            when a tolerance is given.
    """

    column_step: int
    floor: bool
    below_steps: list[int] = []
    wall: Literal["left wall", "right wall"]
    distance_cm: float
    tolerance_cm: float | None
    exact_reason: ExactReason | None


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
        strap_placement: How precisely it must stand when it belongs to a column held by
            top-over straps (ADR-0081, P2.92); ``None`` otherwise.
        equipment: The securing equipment to lay before this unit goes in, from the plan's
            equipment list (AR-06, ADR-0082): an anti-slip mat under its whole footprint.
        locking_bars: The numbers of the locking bars set after this step (ADR-0084), in
            ``InstructionsOut.locking_bars``.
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
    strap_placement: StrapPlacementOut | None = None
    equipment: list[EquipmentKind] = []
    locking_bars: list[int] = []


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


class EdgeProtectorOut(BaseModel):
    """An edge protector the loader puts under a strap (AR-06, ADR-0083 section 6).

    Attributes:
        unit_id: The unit on whose top edges the strap bears.
        purpose: ``packaging`` (protects the goods or their packaging) or ``strap`` (protects
            the strap from a sharp edge).
    """

    unit_id: str
    purpose: EdgePurpose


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
        edge_protectors: The units that get an edge protector under this strap, from the
            plan's equipment list in its order (ADR-0083); empty when none is listed.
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
    edge_protectors: list[EdgeProtectorOut] = []


class LockingBarOut(BaseModel):
    """A locking bar the loader sets in the rails (AR-06, AR-03, ADR-0084 section 8).

    The position, band, rail and force are the validator's reading of the listed bar, never the
    plan's text. No capacity is claimed: the loader checks the rated blocking capacity (BC) on
    the bars' labels against ``force_n``.

    Attributes:
        number: The bar's number, 1 first, in the plan's equipment order.
        after_step: The step after which it is set: the last of its units. For a bar set after
            a stop (``stop_id``), only the last loading step of its units: it is set when the
            truck has been unloaded at that stop, not during loading.
        unit_ids: The units whose rear faces it bears on, by loading rank.
        steps: Their loading steps.
        x_cm: Its front face, the rearmost rear face of its units (cm from the headboard).
        low_cm: Lowest rail height at which it bears on every unit (cm above the floor).
        high_cm: Highest such rail height (cm).
        rail_cm: The highest declared rail in that band; ``None`` when the vehicle declares no
            rail heights (the bar then goes in a rail in the band, if there is one; DM-03).
        force_n: The force the bars set here must take (N); ``None`` when it cannot be sized.
        spreader_board: True when a board goes between the bar and the rear faces (cartons,
            film, fragile goods).
        problem: Why the validator cannot use the listed bar, or ``None``.
        assumed_centre: Its units whose centre of gravity is not declared and is taken at
            mid-height (DM-03): the bar then goes at the upper end of the band.
        stop_id: The stop after whose unloading it is set (ADR-0084 section 9); ``None`` when
            it is set during loading.
        put_back: True when it is still in place after a later stop: taken out to unload
            there, it goes back in the same rail and position before driving on.
        ended_at: The stop after which it is no longer in place (its units are unloaded there,
            or a bar listed for that stop replaces it); ``None`` while it stays to the end.
        replaced_by: The number of the bar that replaces it at the same position, if any.
    """

    number: int
    after_step: int
    unit_ids: list[str]
    steps: list[int]
    x_cm: float | None
    low_cm: float | None
    high_cm: float | None
    rail_cm: float | None
    force_n: float | None
    spreader_board: bool
    problem: str | None
    assumed_centre: list[str] = []
    stop_id: str | None = None
    put_back: bool = False
    ended_at: str | None = None
    replaced_by: int | None = None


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
        locking_bars: The plan's locking bars and where to set each (ADR-0084); empty on a
            vehicle without rails.
    """

    steps: list[StepOut]
    voids_checked: bool
    max_gap_cm: float | None
    bulkheads: list[BulkheadStepOut] = []
    straps: list[StrapStepOut] = []
    locking_bars: list[LockingBarOut] = []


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
    edges = edge_protectors_by_strap(plan)
    values = strap_values(plan, rules) if rules is not None else None
    if isinstance(values, StrapValues):
        return [StrapStepOut(number=p.number, edge_protectors=edges.get(p.number, []),
                             after_step=p.strap.after_rank,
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
            right_point=strap.right_anchor, edge_protectors=edges.get(number, [])))  # fmt: skip
    return found


def edge_protectors_by_strap(plan: LoadPlan) -> dict[int, list[EdgeProtectorOut]]:
    """The listed edge protectors under each strap, by strap number (AR-06, ADR-0083).

    Args:
        plan: The plan; its ``equipment`` list is read as the validator accepted it.

    Returns:
        For each strap with protectors, its units in the list's (loading) order.
    """
    found: dict[int, list[EdgeProtectorOut]] = {}
    for item in plan.equipment:
        if item.kind is not EquipmentKind.EDGE_PROTECTOR:
            continue
        purpose = shown_purpose(plan, item.unit_ids[0])
        for number in item.straps:
            found.setdefault(number, []).append(
                EdgeProtectorOut(unit_id=item.unit_ids[0], purpose=purpose)
            )
    return found


def shown_purpose(plan: LoadPlan, unit_id: str) -> EdgePurpose:
    """The purpose the crew is told for a unit's edge protector (ADR-0083 section 6).

    The validator's own derivation from the article, never the listed purpose, which the
    validator does not check (an edited or imported plan may carry a wrong one). A listed
    protector on a cylinder (accepted, not needed) reads ``packaging``, the conservative text.

    Args:
        plan: The plan.
        unit_id: A unit of the plan.

    Returns:
        The purpose to print and show.
    """
    return edge_purpose(plan.unit(unit_id).article) or EdgePurpose.PACKAGING


def equipment_by_unit(plan: LoadPlan) -> dict[str, list[EquipmentKind]]:
    """The equipment to lay before each unit goes in, by unit (AR-06, ADR-0082 rule 8).

    Args:
        plan: The plan; its ``equipment`` list is read as the validator accepted it.

    Returns:
        For each unit with equipment, its kinds in the plan's order.
    """
    found: dict[str, list[EquipmentKind]] = {}
    for item in plan.equipment:
        if item.kind is not EquipmentKind.ANTI_SLIP_MAT:
            # Edge protectors go on with their strap (ADR-0083), locking bars after their last
            # unit (ADR-0084): neither before the unit goes in.
            continue
        for unit_id in item.unit_ids:
            found.setdefault(unit_id, []).append(item.kind)
    return found


def locking_bar_steps(plan: LoadPlan, rules: RuleSet | None,
                      rank: Mapping[str, int]) -> list[LockingBarOut]:  # fmt: skip
    """The plan's locking bars as the validator reads them (AR-06, AR-03, ADR-0084 section 8).

    Args:
        plan: The checked plan.
        rules: Its rule set; without it, a bar has no band, rail or force (DM-03).
        rank: Loading rank of each unit.

    Returns:
        One entry per listed bar, in the plan's order; empty without bars.
    """
    items = [e for e in plan.equipment if e.kind is EquipmentKind.LOCKING_BAR]
    if not items:
        return []
    readings: tuple[ListedReading, ...] = (
        listed_bars(plan, rules) if rules is not None
        else tuple(ListedReading(n, e.stop_id, "no rule set to read the bar with")
                   for n, e in enumerate(items, start=1)))  # fmt: skip
    found = []
    for number, (item, reading) in enumerate(zip(items, readings, strict=True), start=1):
        steps = [rank[u] for u in item.unit_ids]
        bar = reading.bar
        if isinstance(bar, str):
            found.append(LockingBarOut(
                number=number, after_step=max(steps), unit_ids=list(item.unit_ids),
                steps=steps, x_cm=None, low_cm=None, high_cm=None, rail_cm=None, force_n=None,
                spreader_board=True, problem=bar, stop_id=item.stop_id,
                put_back=reading.put_back, ended_at=reading.ended_at,
                replaced_by=reading.replaced_by))  # fmt: skip
            continue
        found.append(LockingBarOut(
            number=number, after_step=max(steps), unit_ids=list(item.unit_ids), steps=steps,
            x_cm=bar.x_cm, low_cm=bar.low_cm, high_cm=bar.high_cm, rail_cm=bar.rail_cm,
            force_n=bar.force_n, spreader_board=bar.spreader_board, problem=None,
            assumed_centre=list(bar.assumed_centre), stop_id=item.stop_id,
            # What becomes of the bar at the later stops (ADR-0084 section 9).
            put_back=reading.put_back, ended_at=reading.ended_at,
            replaced_by=reading.replaced_by))  # fmt: skip
    return found


def strap_placements(plan: LoadPlan, rules: RuleSet | None, boxes: Mapping[str, Corners],
                     rank: Mapping[str, int]) -> dict[str, StrapPlacementOut]:  # fmt: skip
    """How precisely each unit of a strapped column must stand (ADR-0081 section 7, P2.92).

    A column is the floor unit the straps are credited to and every unit resting on it, at
    any height. The floor unit gets the tolerance the validator allowed for only when nothing
    the check held fixed can come near (ADR-0081 section 10, :func:`_crowded`): no unit of
    another strapped column within twice the tolerance beside it, no other column's strap range
    and no unit outside every strapped column within ``max(2t, t + 2.5 cm)`` of its length or of
    its own straps' range.

    Args:
        plan: The checked plan.
        rules: Its rule set; without it, or without the strap values, every unit is placed
            exactly (DM-03: an allowance nobody stated is never given).
        boxes: Corners of every placed unit (cm).
        rank: Loading rank of every placed unit.

    Returns:
        One entry per unit of a strapped column; empty with the mode off.

    Requirements: AR-04, AR-05, AR-07, LO-06 (ADR-0081).
    """
    if not plan.straps:
        return {}
    values = strap_values(plan, rules) if rules is not None else None
    tolerance = values.placement_tolerance_cm if isinstance(values, StrapValues) else None
    # Each strap's range along the length as the validator reads it (its anchors' x widened by
    # the strap's edge margin): the strap stays fixed while its column moves (ADR-0081 s. 2).
    ranges = ([(p.strap.credited_to, p.x_low, p.x_high) for p in strap_paths(plan, values)]
              if isinstance(values, StrapValues) else [])  # fmt: skip
    columns = _columns(plan, boxes, rank)
    width = plan.vehicle.interior.width_cm
    found: dict[str, StrapPlacementOut] = {}
    for root, units in columns.items():
        (_, y0, _), (_, y1, _) = boxes[root]
        left = y0 <= width - y1
        reason: ExactReason | None = "unknown"
        if tolerance is not None and tolerance > 0:
            reason = _crowded(root, columns, boxes, ranges, tolerance)
        for unit in units:
            # A unit resting on two strapped columns keeps the first (lower step); the across
            # test already refuses a margin to both, since they share it.
            found.setdefault(unit, StrapPlacementOut(
                column_step=rank[root], floor=unit == root,
                below_steps=support_ranks(unit, boxes, rank) or [],
                wall="left wall" if left else "right wall",
                distance_cm=round(y0 if left else width - y1, 1),
                tolerance_cm=tolerance if reason is None else None,
                exact_reason=reason))  # fmt: skip
    return found


def _columns(plan: LoadPlan, boxes: Mapping[str, Corners], rank: Mapping[str, int]
             ) -> dict[str, list[str]]:  # fmt: skip
    """Each strapped floor unit with every unit resting on it, directly or through others.

    The supports are read once, in loading order: a unit below is always loaded earlier.
    """
    by_rank = {r: u for u, r in rank.items()}
    below = {u: support_ranks(u, boxes, rank) or [] for u in boxes}
    roots = list(dict.fromkeys(s.credited_to for s in plan.straps))
    member: dict[str, set[str]] = {root: {root} for root in roots}
    for unit in sorted(boxes, key=rank.__getitem__):
        for root in roots:
            if any(by_rank[r] in member[root] for r in below[unit]):
                member[root].add(unit)
    return {root: sorted(member[root], key=rank.__getitem__) for root in roots}


#: Half the width of a 50 mm strap (cm): the least room kept along the length between a strap
#: and a unit it does not cross, whatever the tolerance (ADR-0081 section 10).
HALF_STRAP_CM: Final = 2.5


def _crowded(root: str, columns: Mapping[str, list[str]], boxes: Mapping[str, Corners],
             ranges: list[tuple[str, float, float]], tolerance: float
             ) -> ExactReason | None:  # fmt: skip
    """Why the column on ``root`` must stand exactly (ADR-0081 sections 7 and 10), or ``None``.

    The check moved the column by up to t with every other unit and every strap fixed. The
    crew gets that margin only where nothing can come near enough for it to matter:

    - ``across``: a unit of another strapped column, along the length within 2t of this one,
      stands within 2t beside it (both may be t off towards each other);
    - ``along``: another column's strap range (anchors fixed) comes within ``max(2t, t + half
      a strap)`` of the column's length;
    - ``near``: a unit of no strapped column comes within that distance of one of the column's
      own strap ranges along the length, wherever it stands across (a strap runs wall to wall,
      and a unit under a leg may be pushed towards the anchor), or stands within 2t beside the
      column.

    Every bound includes equality: at exactly the bound the gap could close to contact.
    """
    reach = max(2 * tolerance, tolerance + HALF_STRAP_CM)
    mine = [boxes[u] for u in columns[root]]
    x_low, x_high = min(b[0][0] for b in mine), max(b[1][0] for b in mine)
    in_columns = {u for units in columns.values() for u in units}

    def beside(box: Corners) -> bool:
        (ox0, oy0, _), (ox1, oy1, _) = box
        return any(min(x1, ox1) - max(x0, ox0) >= -2 * tolerance
                   and max(oy0 - y1, y0 - oy1) <= 2 * tolerance
                   for (x0, y0, _), (x1, y1, _) in mine)  # fmt: skip

    for other, units in columns.items():
        if other != root and any(beside(boxes[u]) for u in units):
            return "across"
    for credited, low, high in ranges:
        if credited != root and low <= x_high + reach and high >= x_low - reach:
            return "along"
    own = [(low, high) for credited, low, high in ranges if credited == root]
    for unit, box in boxes.items():
        if unit in in_columns:
            continue
        (ox0, _, _), (ox1, _, _) = box
        if beside(box) or any(ox0 <= high + reach and ox1 >= low - reach for low, high in own):
            return "near"
    return None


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
    placements = strap_placements(plan, checked.rules, boxes, rank)
    equipment = equipment_by_unit(plan)
    bars = locking_bar_steps(plan, checked.rules, rank)
    bars_after: dict[int, list[int]] = {}
    for bar in bars:
        if bar.stop_id is None:  # a bar after a stop is no loading step (ADR-0084 section 9)
            bars_after.setdefault(bar.after_step, []).append(bar.number)
    steps = [
        StepOut(rank=p.loading_rank, unit_id=p.unit_id,
                on_floor=below[p.unit_id] is None, support=below[p.unit_id] or [],
                neighbours=neighbour_ranks(p.unit_id, boxes, rank),
                estimated=p.unit_id in estimated, hints=hints.get(p.unit_id, []),
                later_hints=sorted(set(later.get(p.unit_id, []))),
                findings=findings.get(p.unit_id, []), load=load,
                walls=touched_walls(boxes[p.unit_id], plan),
                capacity=_capacity(capacities.get(p.unit_id), factor),
                ways_in=list(free_ways[p.unit_id]),
                strap_placement=placements.get(p.unit_id),
                equipment=equipment.get(p.unit_id, []),
                locking_bars=bars_after.get(p.loading_rank, []))
        for p, load in zip(sequence, loads, strict=True)
    ]  # fmt: skip
    unchecked = any(f.code is ViolationCode.VOID and not f.unit_ids for f in checked.findings)
    rules = checked.rules
    limit = rules.stowage.max_gap_cm if rules is not None else None
    checked_voids = rules is not None and limit is not None and not unchecked
    return InstructionsOut(steps=steps, voids_checked=checked_voids,
                           max_gap_cm=limit.value if limit is not None else None,
                           bulkheads=bulkhead_steps(plan, boxes, rank),
                           straps=strap_steps(plan, rules), locking_bars=bars)  # fmt: skip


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
