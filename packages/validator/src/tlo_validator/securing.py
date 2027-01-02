"""Tipping, blocking, gap detection and strap counts (AR-01 to AR-05, AR-07, RP-04; ADR-0017).

The validator re-checks the plan with its own code (ADR-0004). EN 12195-1, EN 12642, ISO 1496
and VDI 2700 are paid standards: every value comes from the rule sets, from secondary sources
flagged as unverified (risk R1). The result is decision support (AR-07).

- **Coefficients (AR-01).** ``forward_g`` and ``rearward_g``; sideways the larger of
  ``sideways_g`` and ``sideways_tipping_g`` for tipping, ``sideways_g`` for sliding. A missing
  value makes the check impossible: an error, never a fallback.
- **Tipping (AR-04, spec §5.3).** A unit is stable in a direction without securing when
  ``b >= c x h``: ``b`` the horizontal distance from its centre of gravity to the edge of its
  support in that direction, ``h`` the height of the centre of gravity above its bottom. With a
  centred centre of gravity this is the specification's ``b / (2 h_G) >= c``. The support is
  the bearing base on the floor (a pallet's blocks), else the bounding rectangle of the bearing
  base over the bearing faces below. A lying cylinder has ``b = 0`` across its axis: it rolls.
  An unstable unit is accepted only when it is **blocked** in that direction; otherwise
  ``tipping`` (error).
- **Stacks (AR-04).** Units that are each stable can tip together: every unit is also checked
  with everything resting on it, directly or through others (its stack), about its own support.
  It stands when ``sum(m_i x (b_i - c x h_i)) >= 0``; each mass takes the worst end of its band
  for that direction (ADR-0011): high where the unit's own margin is negative, low where it is
  positive, and nothing for a unit on top that also rests outside the stack. It is accepted
  when it stands or when a unit of the stack is held, over a face reaching the stack's highest
  centre of gravity (high mass on top, low below). A stack is checked only where the unit alone
  stands or is held, so a unit's own error and its stack's error never repeat each other; in a
  column, the stacks on several units can each be reported.
- **Blocked.** A unit touches (gap at most t; at the headboard ``max_headboard_gap_cm`` + t) a
  rigid wall, or a unit that is itself held: a chain of touching units, each overlapping the
  next across and in height, ends at a rigid wall. Against tipping, the first contact also
  covers the unit's centre of gravity across and reaches its height (CTU Code and VDI practice,
  project rule). Curtains and open sides are no walls. A movable bulkhead is no wall either
  (no rated strength, ADR-0069): no chain passes through or ends at it.
- **Wall forces (AR-02).** For each wall, the units whose chain ends at it push with
  ``g x sum(m_high) x max(0, c - mu x f_mu x c_z)``; friction counts only when the floor's
  coefficient, ``f_mu`` and ``c_z`` are known. The wall's capacity comes from its declared
  strength, else from its certification class and the rated payload. Exceeding it, or an
  unknown capacity, is a ``blocking_capacity`` warning: securing measures are needed.
- **Bulkhead faces (AR-02, AR-05, TE-02).** The units resting against a bulkhead face, their
  contact chains and the units resting on them need their own securing: a
  ``blocking_capacity`` warning with ``rearward_g`` at the front face and ``forward_g`` at the
  back face; a missing coefficient says the securing cannot be sized (DM-03).
- **Voids (AR-03, RP-04).** Every horizontal void above ``max_gap_cm`` next to a unit, and
  every row whose voids add up to more than ``max_total_gap_cm``, is a ``void`` warning with a
  securing hint. A bulkhead face bounds a void like a wall ("to bulkhead B1"), with a locking
  bar or direct lashing as hint, never bracing against it; rows are summed per compartment.
- **Strap count (AR-05, AR-07, ADR-0078).** Each floor stack gets an indicative number of
  top-over straps against sliding at every interface and sideways tipping, from
  :mod:`tlo_validator.lashing`, as a ``lashing`` warning stating its inputs; a direction held by
  a wall that holds the load needs none. To be checked by a trained person.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Final

from tlo_domain.article import CylinderAxis, CylinderShape, UndersideMaterial
from tlo_domain.data_quality import conservative_stacking
from tlo_domain.plan import (
    DECISION_SUPPORT_NOTICE,
    EquipmentKind,
    LoadPlan,
    Severity,
    Violation,
    ViolationCode,
)
from tlo_domain.rules import RuleSet, SourcedValue
from tlo_domain.vehicle import BodyCertification, BodyType, FloorMaterial, Vehicle

from tlo_validator.airflow import cooled
from tlo_validator.axles import unit_centre_of_gravity
from tlo_validator.compartments import with_compartments
from tlo_validator.edges import check_edge_protectors
from tlo_validator.geometry import TOLERANCE_CM, Extent, extents
from tlo_validator.lashing import friction_lashing_count, tipping_lashing_count
from tlo_validator.stacking import Rect, _below_map, _intersection, _Unit
from tlo_validator.strapping import (
    BlockCase,
    BlockMember,
    Credit,
    StrapPath,
    block_credit,
    strap_paths,
    strap_values,
    tolerance_note,
)

if TYPE_CHECKING:
    from tlo_validator.bars import BarDerivation

__all__ = [
    "STANDARD_GRAVITY_M_S2",
    "Direction",
    "Gap",
    "Hint",
    "HintKind",
    "SecuringReport",
    "check_securing",
    "find_gaps",
]

#: Standard gravity in m/s² (3rd CGPM, 1901), kg to N.
STANDARD_GRAVITY_M_S2: Final = 9.80665

#: Relative slack of the stability comparison (rounding only; the rule reads "b >= c h").
_RATIO_SLACK: Final = 1e-9

_RIGID_BODIES: Final = frozenset({BodyType.BOX, BodyType.REEFER, BodyType.CONTAINER})


class Direction(StrEnum):
    """Horizontal direction of an acceleration acting on the load, in the vehicle frame."""

    FORWARD = "forward"  # towards the headboard (-x), braking
    REARWARD = "rearward"  # towards the doors (+x)
    LEFT = "left"  # towards y = 0
    RIGHT = "right"  # towards y = width


#: Axis and sign of each direction.
_AXIS: Final = {
    Direction.FORWARD: (0, -1),
    Direction.REARWARD: (0, 1),
    Direction.LEFT: (1, -1),
    Direction.RIGHT: (1, 1),
}

_WALLS: Final = {
    Direction.FORWARD: "headboard",
    Direction.REARWARD: "rear wall",
    Direction.LEFT: "left wall",
    Direction.RIGHT: "right wall",
}


class HintKind(StrEnum):
    """Securing measures proposed for a void (AR-03, RP-04); translated by key in the UI."""

    DUNNAGE_BAG_OR_WEDGES = "dunnage_bag_or_wedges"
    BRACING_OR_FILL = "bracing_or_fill"
    REPOSITION_OR_FILL = "reposition_or_fill"
    LOCKING_BAR = "locking_bar"
    LASH_DIRECTLY = "lash_directly"
    TIMBER_BRACING = "timber_bracing"
    CHOCKS = "chocks"


_HINT_TEXT: Final = {
    HintKind.DUNNAGE_BAG_OR_WEDGES: "a dunnage bag or wooden wedges",
    HintKind.BRACING_OR_FILL: "wooden bracing, empty pallets or fill material (for a private "
                              "move: blankets or soft bags)",
    HintKind.REPOSITION_OR_FILL: "repositioning the units, or fill material and bracing",
    HintKind.LOCKING_BAR: "a locking bar in the rails",
    HintKind.LASH_DIRECTLY: "direct lashing: there is no wall to brace against (AR-05)",
    HintKind.TIMBER_BRACING: "a timber beam bracing across the body",
    HintKind.CHOCKS: "wedges or chocks (a lying cylinder rolls)",
}  # fmt: skip


@dataclass(frozen=True)
class Gap:
    """A horizontal void next to a unit (AR-03): its size and what bounds it.

    ``towards`` is the unit, wall or bulkhead on the other side (``headboard``, ``rear wall``,
    ``left wall``, ``right wall``, ``bulkhead B1``); ``wall`` is the wall's direction, ``None``
    for a unit or a bulkhead; ``bulkhead`` the label of a movable bulkhead bounding the void
    (ADR-0069 section 4), else ``None``.
    """

    unit_id: str
    direction: Direction
    size_cm: float
    towards: str
    wall: Direction | None = None
    bulkhead: str | None = None


@dataclass(frozen=True)
class Hint:
    """A securing measure proposed for a void, with the void it fills."""

    gap: Gap
    kind: HintKind


@dataclass(frozen=True)
class SecuringReport:
    """The result of :func:`check_securing`: violations, hints and the AR-07 notice.

    ``notice`` is always :data:`tlo_domain.plan.DECISION_SUPPORT_NOTICE`.
    """

    violations: tuple[Violation, ...]
    hints: tuple[Hint, ...]
    notice: str = DECISION_SUPPORT_NOTICE


def _violation(code: ViolationCode, message: str, unit_ids: tuple[str, ...] = (), *,
               severity: Severity = Severity.ERROR, **values: object) -> Violation:  # fmt: skip
    return Violation.model_validate({"code": code, "severity": severity, "message": message,
                                     "unit_ids": unit_ids, **values})  # fmt: skip


def _overlap(a: Extent, b: Extent, axis: int) -> bool:
    # Called for every pair of units: conditional expressions instead of min()/max() calls.
    ah, bh, al, bl = a.high[axis], b.high[axis], a.low[axis], b.low[axis]
    return (ah if ah < bh else bh) - (al if al > bl else bl) > TOLERANCE_CM


#: Grid cell for finding the boxes that overlap a box across and in height (cm): a coarse grid
#: so that a box is compared with its neighbours only, not with every box of the plan.
_CELL_CM: Final = 50.0


def _facing_lists(boxes: Sequence[Extent], across: int) -> list[list[int]]:
    """For each box, the indexes of the other boxes overlapping it across and in height.

    Two boxes that overlap on both axes share a point of the plane (across, height), so they
    share a grid cell; only boxes of shared cells are compared. The lists are in box order.
    """

    def cells(box: Extent) -> list[tuple[int, int]]:
        a0, a1 = (math.floor(box.low[across] / _CELL_CM), math.floor(box.high[across] / _CELL_CM))
        z0, z1 = math.floor(box.low[2] / _CELL_CM), math.floor(box.high[2] / _CELL_CM)
        return [(a, z) for a in range(a0, a1 + 1) for z in range(z0, z1 + 1)]

    grid: dict[tuple[int, int], list[int]] = {}
    for index, box in enumerate(boxes):
        for cell in cells(box):
            grid.setdefault(cell, []).append(index)
    found = []
    for index, box in enumerate(boxes):
        near = sorted({j for cell in cells(box) for j in grid[cell]})
        found.append([j for j in near if j != index and _overlap(box, boxes[j], across)
                      and _overlap(box, boxes[j], 2)])  # fmt: skip
    return found


def _value(field: SourcedValue | None) -> float | None:
    return field.value if field is not None else None


# --- walls ----------------------------------------------------------------------------------


def _rigid(vehicle: Vehicle, direction: Direction) -> bool:
    """True if the wall in ``direction`` can block (curtains and open sides cannot)."""
    body, equipment = vehicle.body_type, vehicle.equipment
    certification = equipment.body_certification
    if direction is Direction.FORWARD:
        certified = certification in (BodyCertification.EN12642_L, BodyCertification.EN12642_XL,
                                      BodyCertification.ISO_1496)  # fmt: skip
        return body in _RIGID_BODIES or certified or equipment.headboard_strength_n is not None
    if direction is Direction.REARWARD:
        closed = body in _RIGID_BODIES or body is BodyType.CURTAINSIDER
        return closed or equipment.rear_wall_strength_n is not None
    xl = certification is BodyCertification.EN12642_XL
    return body in _RIGID_BODIES or xl or equipment.side_wall_strength_n is not None


def _capacity_n(vehicle: Vehicle, direction: Direction, rules: RuleSet) -> float | None:
    """Blocking capacity of a wall in N (AR-02), or ``None`` when it cannot be derived."""
    equipment, securing = vehicle.equipment, rules.securing
    declared = {
        Direction.FORWARD: equipment.headboard_strength_n,
        Direction.REARWARD: equipment.rear_wall_strength_n,
    }.get(direction, equipment.side_wall_strength_n)
    if declared is not None:
        return declared
    payload_n = vehicle.weights.payload_kg * STANDARD_GRAVITY_M_S2
    certification = equipment.body_certification
    side = direction in (Direction.LEFT, Direction.RIGHT)
    if certification is BodyCertification.EN12642_L:
        if side:
            if vehicle.body_type not in _RIGID_BODIES:
                return 0.0
            side_share = _value(securing.en12642_l_side_share)
            return None if side_share is None else side_share * payload_n
        share, cap = (
            (securing.en12642_l_front_share, securing.en12642_l_front_cap_n)
            if direction is Direction.FORWARD
            else (securing.en12642_l_rear_share, securing.en12642_l_rear_cap_n)
        )
        if share is None or cap is None:
            return None
        return min(share.value * payload_n, cap.value)
    fields = {
        BodyCertification.EN12642_XL: (securing.en12642_xl_front_share,
                                       securing.en12642_xl_rear_share,
                                       securing.en12642_xl_side_share),
        BodyCertification.ISO_1496: (securing.iso1496_end_wall_share,
                                     securing.iso1496_door_share, securing.iso1496_side_share),
    }.get(certification)  # fmt: skip
    if fields is None:
        return None  # ISO 27956 without a declared value, none or unknown
    index = 2 if side else (0 if direction is Direction.FORWARD else 1)
    share_value = _value(fields[index])
    return None if share_value is None else share_value * payload_n


# --- blocking chains ------------------------------------------------------------------------


@dataclass(frozen=True)
class _Placed:
    """A placed unit with its centre of gravity and stacking geometry."""

    unit: _Unit
    centre: tuple[float, float, float]

    @property
    def box(self) -> Extent:
        return self.unit.box

    @property
    def label(self) -> str:
        return self.unit.label


def _gap_to_wall(box: Extent, direction: Direction, limits: tuple[float, float, float]) -> float:
    axis, sign = _AXIS[direction]
    return limits[axis] - box.high[axis] if sign > 0 else box.low[axis]


def _touching(a: Extent, b: Extent, direction: Direction) -> bool:
    """True if ``b`` touches ``a`` on its side facing ``direction`` (gap at most t)."""
    axis, sign = _AXIS[direction]
    gap = b.low[axis] - a.high[axis] if sign > 0 else a.low[axis] - b.high[axis]
    return -TOLERANCE_CM <= gap <= TOLERANCE_CM


class _Chains:
    """Which units are held by a chain of contacts ending at a rigid wall, per direction."""

    def __init__(self, units: list[_Placed], vehicle: Vehicle, headboard_gap_cm: float,
                 slabs: Sequence[tuple[str, float, float]] = ()) -> None:  # fmt: skip
        self._units = units
        # A movable bulkhead is no wall and no contact passes through it (ADR-0069 section 4).
        self._slabs = slabs
        self._vehicle = vehicle
        self._limits = vehicle.interior.as_tuple()
        self._headboard = headboard_gap_cm
        self._held: dict[tuple[str, Direction], bool] = {}
        self._contacts: dict[tuple[str, Direction], list[_Placed]] = {}
        self._facing: dict[int, dict[str, list[_Placed]]] = {}

    def at_wall(self, unit: _Placed, direction: Direction) -> bool:
        """True if the unit touches a rigid wall in ``direction``."""
        allowed = TOLERANCE_CM + (self._headboard if direction is Direction.FORWARD else 0.0)
        gap = _gap_to_wall(unit.box, direction, self._limits)
        return gap <= allowed and _rigid(self._vehicle, direction)

    def contacts(self, unit: _Placed, direction: Direction) -> list[_Placed]:
        """Units touching ``unit`` in ``direction``, overlapping it across and in height."""
        key = (unit.label, direction)
        if key not in self._contacts:
            across = 1 - _AXIS[direction][0]
            # Overlap across and in height is the same for both directions of an axis.
            by_label = self._facing.get(across)
            if by_label is None:
                lists = _facing_lists([u.box for u in self._units], across)
                by_label = self._facing[across] = {
                    u.label: [self._units[j] for j in near]
                    for u, near in zip(self._units, lists, strict=True)}  # fmt: skip
            facing = by_label[unit.label]
            self._contacts[key] = [o for o in facing if _touching(unit.box, o.box, direction)
                                   and not self._apart(unit.box, o.box, direction)]  # fmt: skip
        return self._contacts[key]

    def _apart(self, a: Extent, b: Extent, direction: Direction) -> bool:
        """True if a bulkhead stands between two boxes along the length (never a contact)."""
        if _AXIS[direction][0] != 0:
            return False
        left, right = (a, b) if a.low[0] <= b.low[0] else (b, a)
        return any(front >= left.high[0] - TOLERANCE_CM and back <= right.low[0] + TOLERANCE_CM
                   for _, front, back in self._slabs)  # fmt: skip

    def slab_at(self, unit: _Placed, direction: Direction) -> str | None:
        """The bulkhead whose face the unit touches in ``direction`` (it holds nothing)."""
        axis, sign = _AXIS[direction]
        if axis != 0:
            return None
        for label, front, back in self._slabs:
            gap = front - unit.box.high[0] if sign > 0 else unit.box.low[0] - back
            if -TOLERANCE_CM <= gap <= TOLERANCE_CM:
                return label
        return None

    def held(self, unit: _Placed, direction: Direction) -> bool:
        """True if a chain of contacts from ``unit`` ends at a rigid wall (sliding).

        Contacts always lie further towards the wall, so the units are processed from the wall
        back, without recursion: every contact is decided before the unit that touches it.
        """
        key = (unit.label, direction)
        if key not in self._held:
            axis, sign = _AXIS[direction]
            ordered = sorted(self._units, key=lambda u: -u.box.high[axis] if sign > 0
                             else u.box.low[axis])  # fmt: skip
            for item in ordered:
                self._held[(item.label, direction)] = self.at_wall(item, direction) or any(
                    self._held.get((o.label, direction), False)
                    for o in self.contacts(item, direction)
                )
        return self._held[key]

    def blocks_tipping(self, unit: _Placed, direction: Direction) -> bool:
        """True if the unit is held in ``direction`` at the height of its centre of gravity."""
        if self.at_wall(unit, direction):
            return True
        across = 1 - _AXIS[direction][0]
        cog_across, cog_height = unit.centre[across], unit.centre[2]
        return any(
            o.box.low[across] - TOLERANCE_CM <= cog_across <= o.box.high[across] + TOLERANCE_CM
            and o.box.high[2] >= cog_height - TOLERANCE_CM
            and self.held(o, direction)
            for o in self.contacts(unit, direction)
        )


# --- tipping (AR-04) ------------------------------------------------------------------------


def _support(unit: _Unit, below: list[_Unit]) -> Rect | None:
    """The rectangle the unit can tip about: its bearing base, or that part on the units below."""
    base = unit.bearing_base()
    if unit.on_floor:
        return base
    parts = []
    for lower in below:
        face = lower.bearing_face()
        part = _intersection(base, face) if face is not None else None
        if part is not None:
            parts.append(part)
    if not parts:
        return None  # unsupported: reported by the support check (ST-01)
    return (min(p[0] for p in parts), max(p[1] for p in parts),
            min(p[2] for p in parts), max(p[3] for p in parts))  # fmt: skip


def _rolling_axis(unit: _Unit) -> int | None:
    """The horizontal axis a lying cylinder rolls along (0: x, 1: y), or ``None``."""
    shape = unit.article.shape
    if not isinstance(shape, CylinderShape):
        return None
    own = "H" if shape.axis is CylinderAxis.VERTICAL else "L"
    value = unit.placement.rotation.value
    placed = {value[1]: 0, value[3]: 1, value[5]: 2}[own]
    return None if placed == 2 else 1 - placed


def _arm(direction: Direction, support: Rect, centre: tuple[float, float, float]) -> float:
    x0, x1, y0, y1 = support
    return {
        Direction.FORWARD: centre[0] - x0,
        Direction.REARWARD: x1 - centre[0],
        Direction.LEFT: centre[1] - y0,
        Direction.RIGHT: y1 - centre[1],
    }[direction]


def _tipping_coefficients(rules: RuleSet) -> dict[Direction, float] | None:
    accelerations = rules.accelerations
    forward, rearward = _value(accelerations.forward_g), _value(accelerations.rearward_g)
    sideways, tipping = _value(accelerations.sideways_g), _value(accelerations.sideways_tipping_g)
    if forward is None or rearward is None or tipping is None:
        return None
    side = max(tipping, sideways) if sideways is not None else tipping
    return {Direction.FORWARD: forward, Direction.REARWARD: rearward, Direction.LEFT: side,
            Direction.RIGHT: side}  # fmt: skip


def _stacks(placed: list[_Placed], below_of: dict[str, list[_Unit]]) -> dict[str, list[_Placed]]:
    """For each unit, the units resting on it directly or through others, by label."""
    by_label = {p.label: p for p in placed}
    above_of: dict[str, list[str]] = {p.label: [] for p in placed}
    for item in placed:
        for lower in below_of[item.label]:
            above_of[lower.label].append(item.label)
    stacks = {}
    for item in placed:
        seen: set[str] = set()
        frontier = list(above_of[item.label])
        while frontier:
            label = frontier.pop()
            if label in seen or label == item.label:
                continue
            seen.add(label)
            frontier += above_of[label]
        stacks[item.label] = [by_label[label] for label in sorted(seen)]
    return stacks


def _worst_masses(item: _Placed, carried: list[_Placed], shared: set[str], support: Rect,
                  direction: Direction, c: float) -> list[tuple[float, _Placed]]:  # fmt: skip
    """The mass of each unit of a stack that is worst for tipping in ``direction`` (ADR-0011).

    The stack stands when ``sum(m_i x (b_i - c x h_i)) >= 0`` (spec §5.3, AR-04): linear in each
    mass, so the worst case takes the high mass where a unit's own margin is negative and the
    low mass where it is positive. A unit on top that also rests outside the stack bears on it
    with an unknown share: its stabilising part counts as nothing.
    """
    bottom = item.box.low[2]
    weighted = []
    for member in (item, *carried):
        low, high = member.unit.article.mass_band_kg
        margin = _arm(direction, support, member.centre) - c * (member.centre[2] - bottom)
        if margin < 0:
            weighted.append((high, member))
        else:
            weighted.append((0.0 if member.label in shared else low, member))
    return weighted


def _centre(weighted: list[tuple[float, _Placed]]) -> tuple[float, float, float] | None:
    total = math.fsum(m for m, _ in weighted)
    if total <= 0:
        return None
    x, y, z = (math.fsum(m * p.centre[i] for m, p in weighted) / total for i in range(3))
    return (x, y, z)


def _stable(arm: float, c: float, height: float) -> bool:
    return (arm >= c * height * (1 - _RATIO_SLACK) and arm > 0) or height <= 0


@dataclass(frozen=True)
class _Tip:
    """A ``tipping`` error with the block it concerns: ``item`` alone or its stack."""

    violation: Violation
    item: _Placed
    direction: Direction
    support: Rect
    alone: bool


def _check_tipping(placed: list[_Placed], chains: _Chains,
                   coefficients: dict[Direction, float]) -> list[_Tip]:  # fmt: skip
    below_of = _below_map([p.unit for p in placed])
    stacks = _stacks(placed, below_of)
    shared = _shared(stacks, below_of, placed)
    found = []
    for item in placed:
        unit = item.unit
        support = _support(unit, below_of[unit.label])
        if support is None:
            continue
        height = item.centre[2] - unit.box.low[2]
        rolls = _rolling_axis(unit)
        declared = unit.article.center_of_gravity is not None
        for direction, c in coefficients.items():
            arm = 0.0 if rolls == _AXIS[direction][0] else _arm(direction, support, item.centre)
            if _stable(arm, c, height) or chains.blocks_tipping(item, direction):
                # Held alone; the stack on it may still tip, or reach above the blocking.
                found += _check_stack(item, stacks[item.label], shared[item.label], support,
                                      direction, c, chains)  # fmt: skip
                continue
            ratio = arm / height
            cog = "" if declared else ", centre of gravity assumed centred"
            how = (
                "it rolls: chock it on both sides"
                if rolls == _AXIS[direction][0]
                else "block it up to its centre of gravity or lash it directly"
            )
            slab = chains.slab_at(item, direction)
            if slab is not None:
                how += f" (not against bulkhead {slab}: it holds nothing)"
            found.append(_Tip(_violation(
                ViolationCode.TIPPING,
                f"{unit.label} can tip {direction.value}: b/h = {ratio:.2f} below c = {c:g}"
                f"{cog}; {how} (AR-04, AR-05)", (unit.label,),
                measured=ratio, limit=c, unit_of_measure="ratio",
            ), item, direction, support, alone=True))  # fmt: skip
    return found


def _check_stack(item: _Placed, carried: list[_Placed], shared: set[str], support: Rect,
                 direction: Direction, c: float, chains: _Chains) -> list[_Tip]:  # fmt: skip
    """The ``tipping`` error of the stack on a unit that is held alone, if any (AR-04)."""
    if not carried:
        return []
    centre = _centre(_worst_masses(item, carried, shared, support, direction, c))
    if centre is None:
        return []  # every unit counts as weightless: nothing can tip
    arm = _arm(direction, support, centre)
    height = centre[2] - item.box.low[2]
    if _stable(arm, c, height) or _stack_blocked(item, carried, direction, chains):
        return []
    ratio = arm / height
    labels = (item.label, *(p.label for p in carried))
    how = "block it up to its centre of gravity, lash it directly or stack lower"
    slab = chains.slab_at(item, direction)
    if slab is not None:
        how += f" (not against bulkhead {slab}: it holds nothing)"
    return [_Tip(_violation(
        ViolationCode.TIPPING,
        f"the stack on {item.label} ({len(labels)} units) can tip {direction.value}: "
        f"b/h = {ratio:.2f} below c = {c:g}; {how} (AR-04, AR-05)", labels,
        measured=ratio, limit=c, unit_of_measure="ratio",
    ), item, direction, support, alone=False)]  # fmt: skip


def _stack_blocked(item: _Placed, carried: list[_Placed], direction: Direction,
                   chains: _Chains) -> bool:  # fmt: skip
    """True if a unit of the stack is held up to the stack's highest centre of gravity.

    The highest centre takes the units on top at their high mass and the unit below at its low
    mass. A unit of the stack must cover it across and touch a rigid wall, or a held unit that
    also covers it, over a face that reaches its height: a wall touching the lower unit alone
    does not hold a stack whose centre of gravity lies above that unit.
    """
    weighted = [(item.unit.article.mass_band_kg[0], item)]
    weighted += [(p.unit.article.mass_band_kg[1], p) for p in carried]
    centre = _centre(weighted)
    if centre is None:
        return False
    across = 1 - _AXIS[direction][0]
    reach = centre[2] - TOLERANCE_CM

    def covers(box: Extent) -> bool:
        return box.low[across] - TOLERANCE_CM <= centre[across] <= box.high[across] + TOLERANCE_CM

    for member in (item, *carried):
        if not covers(member.box):
            continue
        if chains.at_wall(member, direction) and member.box.high[2] >= reach:
            return True
        if any(
            covers(o.box)
            and min(o.box.high[2], member.box.high[2]) >= reach
            and chains.held(o, direction)
            for o in chains.contacts(member, direction)
        ):
            return True
    return False


# --- wall forces (AR-02) --------------------------------------------------------------------


def _friction(plan: LoadPlan, rules: RuleSet) -> float:
    """Mu x f_mu x c_z credited against blocking; 0 unless all three are known (DM-03)."""
    mu = plan.vehicle.floor.friction_coefficient
    factor = _value(rules.securing.friction_safety_factor)
    vertical = _value(rules.securing.vertical_acceleration_g)
    if mu is None or factor is None or vertical is None:
        return 0.0
    return mu * factor * vertical


@dataclass(frozen=True)
class _WallLoad:
    """The load against one wall (AR-02): its units, coefficient, force and capacity (N)."""

    blocked: tuple[_Placed, ...]
    c: float | None
    force_n: float | None
    capacity_n: float | None
    credit: float = 0.0
    mass_kg: float = 0.0

    @property
    def holds(self) -> bool:
        """True if the wall's capacity is known and covers the force."""
        return (self.force_n is not None and self.capacity_n is not None
                and self.force_n <= self.capacity_n * (1 + _RATIO_SLACK))  # fmt: skip

    def holds_at(self, c: float, friction: bool) -> bool:
        """True if the wall's capacity covers the load at coefficient ``c`` (ADR-0078 point 4).

        ``friction`` false drops the floor friction credit: it holds a sliding unit, not one
        tipping against the wall.
        """
        if self.capacity_n is None:
            return False
        credit = self.credit if friction else 0.0
        force = STANDARD_GRAVITY_M_S2 * self.mass_kg * max(0.0, c - credit)
        return force <= self.capacity_n * (1 + _RATIO_SLACK)


def _sliding(rules: RuleSet) -> dict[Direction, float | None]:
    accelerations = rules.accelerations
    return {Direction.FORWARD: _value(accelerations.forward_g),
            Direction.REARWARD: _value(accelerations.rearward_g),
            Direction.LEFT: _value(accelerations.sideways_g),
            Direction.RIGHT: _value(accelerations.sideways_g)}  # fmt: skip


def _wall_loads(plan: LoadPlan, placed: list[_Placed], chains: _Chains, rules: RuleSet
                ) -> dict[Direction, _WallLoad]:  # fmt: skip
    """For each wall with units held against it, the load it must take (AR-02)."""
    credit = _friction(plan, rules)
    by_label = {p.label: p for p in placed}
    carried = _carried(placed)
    loads = {}
    for direction, c in _sliding(rules).items():
        # The units resting on a held unit push through it by friction (AR-02).
        names = [p.label for p in placed if chains.held(p, direction)]
        index = 0
        while index < len(names):
            names += [n for n in carried[names[index]] if n not in names]
            index += 1
        blocked = tuple(by_label[n] for n in sorted(names))
        if not blocked:
            continue
        force = capacity = None
        mass = math.fsum(p.unit.article.mass_band_kg[1] for p in blocked)
        if c is not None:
            force = STANDARD_GRAVITY_M_S2 * mass * max(0.0, c - credit)
            capacity = _capacity_n(plan.vehicle, direction, rules)
        loads[direction] = _WallLoad(blocked, c, force, capacity, credit, mass)
    return loads


def _check_walls(plan: LoadPlan, loads: dict[Direction, _WallLoad], rules: RuleSet
                 ) -> list[Violation]:  # fmt: skip
    factor = _value(rules.securing.friction_safety_factor)
    vertical = _value(rules.securing.vertical_acceleration_g)
    found = []
    for direction, load in loads.items():
        blocked, c = load.blocked, load.c
        wall = _WALLS[direction]
        ids = tuple(p.label for p in blocked)
        if c is None or load.force_n is None:
            found.append(_violation(ViolationCode.BLOCKING_CAPACITY,
                                    f"the load against the {wall} cannot be checked: no "
                                    f"{direction.value} coefficient (AR-01)", ids,
                                    severity=Severity.WARNING))  # fmt: skip
            continue
        mass = sum(p.unit.article.mass_band_kg[1] for p in blocked)
        force, capacity = load.force_n, load.capacity_n
        if capacity is None:
            found.append(_violation(ViolationCode.BLOCKING_CAPACITY,
                                    f"the {wall} must hold {force / 10:.0f} daN but its capacity "
                                    "is unknown (no declared strength or usable certification):"
                                    " secure the load otherwise (AR-02)", ids,
                                    severity=Severity.WARNING, measured=force,
                                    unit_of_measure="N"))  # fmt: skip
        elif force > capacity * (1 + _RATIO_SLACK):
            # Friction would have to bring c - mu x f_mu x c_z down to capacity / (g m).
            friction = ""
            if factor is not None and vertical is not None:
                mu_needed = (c - capacity / (STANDARD_GRAVITY_M_S2 * mass)) / (factor * vertical)
                friction = f" (or a floor friction coefficient of at least {mu_needed:.2f})"
            found.append(_violation(ViolationCode.BLOCKING_CAPACITY,
                                    f"the {wall} holds {capacity / 10:.0f} daN but the load "
                                    f"against it needs {force / 10:.0f} daN: not safe without "
                                    f"additional securing of {(force - capacity) / 10:.0f} daN"
                                    f"{friction} (AR-02)",
                                    ids, severity=Severity.WARNING, measured=force,
                                    limit=capacity, unit_of_measure="N"))  # fmt: skip
    return found


def _carried(placed: list[_Placed]) -> dict[str, list[str]]:
    """The units resting directly on each unit (they push through it by friction, AR-02)."""
    units = [p.unit for p in placed]
    carried: dict[str, list[str]] = {p.label: [] for p in placed}
    below_of = _below_map(units)
    for upper in units:
        for lower in below_of[upper.label]:
            carried[lower.label].append(upper.label)
    return carried


def _face_load(side_units: list[_Placed], seeds: list[str], chains: _Chains,
               direction: Direction, carried: dict[str, list[str]]) -> list[str]:  # fmt: skip
    """The units that push on a face: the seeds, their contact chains and what rests on them.

    Contacts and resting are closed together until nothing is added: an upper unit that only
    touches another upper unit pushes through it too (as in :func:`_check_walls`).
    """
    members = set(seeds)
    while True:
        grown = set(members)
        for name in members:
            grown.update(carried[name])
        for item in side_units:
            if item.label not in grown and any(
                    o.label in grown for o in chains.contacts(item, direction)):  # fmt: skip
                grown.add(item.label)
        if grown == members:
            return sorted(members)
        members = grown


def _check_bulkhead_faces(plan: LoadPlan, placed: list[_Placed], chains: _Chains,
                          rules: RuleSet) -> list[Violation]:  # fmt: skip
    """The load against each face of a movable bulkhead, which holds nothing (ADR-0069 §4).

    A bulkhead has no rated strength: it is a wall of capacity 0 (CTU Code, Annex 7; VDI 2700
    practice). The units touching a face (a void up to ``max_gap_cm``; a larger void is a
    ``void`` warning), the units pushing on them through contacts and the units resting on
    those need their own securing: rearward at the front face (acceleration), forward at the
    back face (braking), with the force of :func:`_check_walls`. Contacts and resting are closed
    together, within the compartment on that side of the slab. Without ``max_gap_cm`` the units
    nearest the face count as resting against it (conservative). The coefficients are the rule
    set's (AR-01); without one the securing cannot be sized (DM-03).
    """
    slabs = _slabs(plan)
    if not slabs:
        return []
    accelerations = rules.accelerations
    max_gap = _value(rules.stowage.max_gap_cm)
    credit = _friction(plan, rules)
    by_label = {p.label: p for p in placed}
    carried = _carried(placed)
    # Compartment edges along the length: a chain never crosses a slab (``_Chains``).
    edges = [0.0, *(v for _, front, back in slabs for v in (front, back)),
             plan.vehicle.interior.as_tuple()[0]]  # fmt: skip
    found = []
    for index, (label, front, back) in enumerate(slabs):
        for direction, side, coefficient in (
            (Direction.REARWARD, "front face", _value(accelerations.rearward_g)),
            (Direction.FORWARD, "back face", _value(accelerations.forward_g)),
        ):
            rearward = direction is Direction.REARWARD
            gaps = {p.label: front - p.box.high[0] if rearward else p.box.low[0] - back
                    for p in placed}  # fmt: skip
            # Only the units of the compartment on this side of the slab.
            start, end = edges[2 * index:2 * index + 2] if rearward else (
                edges[2 * index + 2:2 * index + 4])  # fmt: skip
            side_units = sorted(
                (p for p in placed if gaps[p.label] >= -TOLERANCE_CM
                 and p.box.low[0] >= start - TOLERANCE_CM and p.box.high[0] <= end + TOLERANCE_CM),
                key=lambda p: (gaps[p.label], p.label))  # fmt: skip
            if not side_units:
                continue
            # Without the rule set's longest void, the nearest units are taken as resting
            # against the face: conservative, they slide onto it first (DM-03).
            nearest = min(gaps[p.label] for p in side_units)
            reach = (max_gap if max_gap is not None else max(nearest, 0.0)) + TOLERANCE_CM
            seeds = [p.label for p in side_units if gaps[p.label] <= reach]
            if not seeds:
                continue
            ids = tuple(_face_load(side_units, seeds, chains, direction, carried))
            if coefficient is None:
                found.append(_violation(
                    ViolationCode.BLOCKING_CAPACITY,
                    f"bulkhead {label} is not a blocking surface and the rule set gives no "
                    f"{direction.value} coefficient: the securing of the units against its "
                    f"{side} cannot be sized (AR-01, DM-03)", ids,
                    severity=Severity.WARNING))  # fmt: skip
                continue
            mass = sum(by_label[n].unit.article.mass_band_kg[1] for n in ids)
            force = STANDARD_GRAVITY_M_S2 * mass * max(0.0, coefficient - credit)
            if force <= 0:
                continue  # friction alone holds them
            found.append(_violation(
                ViolationCode.BLOCKING_CAPACITY,
                f"bulkhead {label} is not a blocking surface (no rated strength): "
                f"{', '.join(ids)} rest against its {side} and need their own securing against "
                f"{coefficient:g} g {direction.value}, {force / 10:.0f} daN (AR-02, AR-05, TE-02)",
                ids, severity=Severity.WARNING, measured=force, limit=0.0,
                unit_of_measure="N"))  # fmt: skip
    return found


# --- indicative strap count (AR-05, ADR-0078) -----------------------------------------------

#: Gross vehicle weight up to which EN 12195-1 does not apply (its scope; ADR-0075 section 3).
_LIGHT_VEHICLE_KG: Final = 3500.0

#: Stack length per top-over strap above which friction lashing is called impractical (cm; a
#: project assumption, ADR-0078 section 8).
_STRAP_SPACING_CM: Final = 50.0

#: Floor classes of the friction table, by floor material (ADR-0078 section 6).
_FLOOR_CLASS: Final = {
    FloorMaterial.WOOD: "plywood", FloorMaterial.HARDWOOD: "plywood",
    FloorMaterial.PLYWOOD: "plywood", FloorMaterial.FILM_FACED_PLYWOOD: "plywood",
    FloorMaterial.ALUMINIUM_T_FLOOR: "grooved_aluminium",
    FloorMaterial.ALUMINIUM: "steel_sheet", FloorMaterial.STEEL: "steel_sheet",
}  # fmt: skip

#: Underside classes of the friction table, by underside material.
_UNDERSIDE_CLASS: Final = {
    UndersideMaterial.WOOD: "planed_wood", UndersideMaterial.PLASTIC: "plastic",
    UndersideMaterial.STEEL: "steel",
}  # fmt: skip

_FLOOR_CLASSES: Final = ("plywood", "grooved_aluminium", "steel_sheet")
_UNDERSIDE_CLASSES: Final = ("planed_wood", "plastic", "steel")


@dataclass(frozen=True)
class _LashingValues:
    """The rule-set values of the strap count, all present."""

    c: dict[Direction, float]
    c_tip: float
    c_z: float
    f_mu: float
    fs: dict[Direction, float]
    k: float
    stf_n: float
    angle_cap_deg: float
    minimum: int
    table: dict[tuple[str, str], float]
    anti_slip: float | None
    van: bool


def _lashing_values(plan: LoadPlan, rules: RuleSet) -> _LashingValues | str:
    """The values of the strap count, or the names of the missing ones (DM-03)."""
    acc, sec, lash = rules.accelerations, rules.securing, rules.lashing
    named = {
        "accelerations.forward_g": acc.forward_g, "accelerations.rearward_g": acc.rearward_g,
        "accelerations.sideways_g": acc.sideways_g,
        "accelerations.sideways_tipping_g": acc.sideways_tipping_g,
        "securing.vertical_acceleration_g": sec.vertical_acceleration_g,
        "securing.friction_safety_factor": sec.friction_safety_factor,
        "lashing.fs_forward": lash.fs_forward, "lashing.fs_rearward": lash.fs_rearward,
        "lashing.fs_sideways": lash.fs_sideways, "lashing.tension_transfer_k":
        lash.tension_transfer_k, "lashing.strap_stf_n": lash.strap_stf_n,
        "lashing.max_vertical_angle_deg": lash.max_vertical_angle_deg,
        "lashing.min_top_over_lashings": lash.min_top_over_lashings,
        "lashing.light_vehicle_sideways_g": lash.light_vehicle_sideways_g,
    }  # fmt: skip
    table: dict[tuple[str, str], float] = {}
    for under in _UNDERSIDE_CLASSES:
        for floor in _FLOOR_CLASSES:
            field = getattr(rules.friction, f"{under}_on_{floor}")
            named[f"friction.{under}_on_{floor}"] = field
            if field is not None:
                table[(under, floor)] = field.value
    missing = [name for name, field in named.items() if field is None]
    if missing:
        return ", ".join(missing)
    v = {name: field.value for name, field in named.items() if field is not None}
    weights, equipment = plan.vehicle.weights, plan.vehicle.equipment
    van = (weights.gross_vehicle_weight_kg <= _LIGHT_VEHICLE_KG
           or equipment.body_certification is BodyCertification.ISO_27956)  # fmt: skip
    side = v["accelerations.sideways_g"]
    tip = max(side, v["accelerations.sideways_tipping_g"])
    if van:  # outside EN 12195-1: never below the light-vehicle assumption (ADR-0078 s. 7)
        side = max(side, v["lashing.light_vehicle_sideways_g"])
        tip = max(tip, v["lashing.light_vehicle_sideways_g"])
    return _LashingValues(
        c={Direction.FORWARD: v["accelerations.forward_g"],
           Direction.REARWARD: v["accelerations.rearward_g"],
           Direction.LEFT: side, Direction.RIGHT: side},
        c_tip=tip, c_z=v["securing.vertical_acceleration_g"],
        f_mu=v["securing.friction_safety_factor"],
        fs={Direction.FORWARD: v["lashing.fs_forward"],
            Direction.REARWARD: v["lashing.fs_rearward"],
            Direction.LEFT: v["lashing.fs_sideways"], Direction.RIGHT: v["lashing.fs_sideways"]},
        k=v["lashing.tension_transfer_k"], stf_n=_strap_stf_n(plan, v["lashing.strap_stf_n"]),
        angle_cap_deg=v["lashing.max_vertical_angle_deg"],
        minimum=math.ceil(v["lashing.min_top_over_lashings"]), table=table,
        anti_slip=_value(sec.anti_slip_mat_min_friction), van=van,
    )  # fmt: skip


def _strap_stf_n(plan: LoadPlan, rule_n: float) -> float:
    """The STF of the count: the user's straps where weaker than the rule set (ADR-0079)."""
    declared = plan.load_list.securing.strap_stf_n if plan.load_list.securing else None
    return min(rule_n, declared) if declared is not None else rule_n


def _mu(values: _LashingValues, unit: _Unit, at_floor: bool, floor: FloorMaterial | None,
        declared: float | None, mat: bool = False) -> tuple[float, bool]:  # fmt: skip
    """The friction factor under a unit and whether it was assumed (ADR-0078 section 6).

    A unit resting on other units (``at_floor`` false) takes the lowest value for its underside
    on any floor class. An unknown class (or an undeclared floor material) takes the lowest
    value of its row or column and is flagged as assumed (DM-03); a declared floor coefficient
    counts only where it is lower than the table (it is one value per floor). A floor unit on a
    listed anti-slip mat (``mat``) reads like an anti-slip floor (ADR-0082 rule 3).
    """
    under = _UNDERSIDE_CLASS.get(unit.article.underside_material)  # type: ignore[arg-type]
    unders = (under,) if under is not None else _UNDERSIDE_CLASSES
    if at_floor and (mat or floor is FloorMaterial.ANTI_SLIP) and values.anti_slip is not None:
        # The table is not consulted; on a mat an undeclared underside stays flagged: the
        # manufacturers rate mats on given pairings (wood, steel), not on any underside.
        mu, assumed = values.anti_slip, mat and under is None
    else:
        floor_class = _FLOOR_CLASS.get(floor) if at_floor and floor is not None else None
        floors = (floor_class,) if floor_class is not None else _FLOOR_CLASSES
        assumed = under is None or (at_floor and floor_class is None)
        mu = min(values.table[(u, f)] for u in unders for f in floors)
    if declared is not None and declared < mu:
        mu = declared
    return mu, assumed


def _angle_deg(item: _Placed, width_cm: float, cap_deg: float) -> float:
    """Vertical angle of the strap legs: the flatter side, at most the cap (ADR-0078 s. 5).

    The leg runs from the floor at the side wall to the top of the unit on the floor (the
    lower edge: conservative for a stack with smaller units on top).
    """
    top = item.box.high[2]
    sides = (item.box.low[1], width_cm - item.box.high[1])
    flattest = min(90.0 if d <= TOLERANCE_CM else math.degrees(math.atan2(top, d))
                   for d in sides)  # fmt: skip
    return min(cap_deg, flattest)


def _wall_holds(blocked: bool, load: _WallLoad | None, c: float, friction: bool) -> bool:
    """True if a unit blocked in a direction rests against a wall that holds the load.

    The capacity is judged at the coefficient of the count it would remove: sliding (raised
    for vans) or sideways tipping, without friction credit for tipping (ADR-0078 point 4).
    """
    return blocked and load is not None and load.holds_at(c, friction)


def _shared(stacks: dict[str, list[_Placed]], below_of: dict[str, list[_Unit]],
            placed: list[_Placed]) -> dict[str, set[str]]:  # fmt: skip
    """For each unit, the units of its stack that also rest outside it (unknown share)."""
    result = {}
    for item in placed:
        members = {q.label for q in stacks[item.label]}
        result[item.label] = {p.label for p in stacks[item.label]
                              if any(lower.label != item.label and lower.label not in members
                                     for lower in below_of[p.label])}  # fmt: skip
    return result


def _tipping_masses(item: _Placed, carried: list[_Placed], shared: set[str], support: Rect,
                    direction: Direction, values: _LashingValues
                    ) -> list[tuple[float, _Placed]]:  # fmt: skip
    """The mass of each unit that is worst for the tipping strap count (ADR-0011).

    The moment ``sum(m_i x (c x h_i - c_z x b_i))`` is linear in each mass: the high mass where
    a unit's own term overturns, the low mass where it stabilises, nothing for a stabilising
    unit that also rests outside the stack (its share is unknown).
    """
    bottom = item.box.low[2]
    weighted = []
    for member in (item, *carried):
        low, high = member.unit.article.mass_band_kg
        term = values.c_tip * (member.centre[2] - bottom) - values.c_z * _arm(
            direction, support, member.centre
        )
        if term > 0:
            weighted.append((high, member))
        else:
            weighted.append((0.0 if member.label in shared else low, member))
    return weighted


def _refused(tip: _Tip, reason: str) -> Violation:
    """The tipping error with the reason the listed straps do not hold it (ADR-0079)."""
    note = f" Top-over lashing (lashing mode) does not hold it: {reason}."
    message = tip.violation.message
    room = 1000 - len(message)
    return tip.violation.model_copy(update={"message": message + note[:room]})


def _members(block: list[_Placed]) -> list[BlockMember]:
    found = []
    for p in block:
        article = p.unit.article
        lying = isinstance(article.shape, CylinderShape) and not p.unit.axis_vertical()
        found.append(BlockMember(p.label, p.box, article, lying,
                                 not conservative_stacking(article).nothing_on_top))  # fmt: skip
    return found


def _block_cases(tip: _Tip, carried: list[_Placed], shared: set[str],
                 values: _LashingValues) -> list[BlockCase]:  # fmt: skip
    """The mass cases a strap must hold: the unit alone and its stack, at their worst masses."""
    cases = []
    if tip.alone:
        cases.append(BlockCase(tip.item.unit.article.mass_band_kg[1], tip.item.centre))
    weighted = _tipping_masses(tip.item, carried, shared, tip.support, tip.direction, values)
    centre = _centre(weighted)
    if centre is not None:
        cases.append(BlockCase(math.fsum(m for m, _ in weighted), centre))
    return cases


def _credit_straps(plan: LoadPlan, placed: list[_Placed], tips: list[_Tip], chains: _Chains,
                   loads: dict[Direction, _WallLoad], rules: RuleSet
                   ) -> tuple[list[Violation], frozenset[str]]:  # fmt: skip
    """Sideways tipping errors the listed straps hold, as ``lashing_required`` (ADR-0079).

    Requirements: AR-04, AR-05, AR-07.

    In the lashing mode each sideways ``tipping`` error is credited when the straps credited to
    the stack on its floor unit hold its block (:func:`tlo_validator.strapping.block_credit`)
    and, for the whole stack, there are at least its ADR-0078 count of straps without a problem,
    with the legs at the flattest credited angle, and at most one per 50 cm of its length. A
    stack whose sideways errors are all held gets one ``lashing_required`` warning; any other
    error stays, with the reason when the mode is on. Forward and rearward tipping are never
    credited.

    Returns:
        The tipping errors left and the ``lashing_required`` warnings, and the floor units of
        the credited stacks.
    """
    plain = [t.violation for t in tips]
    sideways = [t for t in tips if t.direction in (Direction.LEFT, Direction.RIGHT)]
    if not plan.load_list.lashing_mode() or not sideways:
        return plain, frozenset()
    values = _lashing_values(plan, rules)
    straps = strap_values(plan, rules)
    if isinstance(values, str) or isinstance(straps, str):
        lack = values if isinstance(values, str) else straps
        return [_refused(t, f"the rule set lacks {lack}") if t in sideways else t.violation
                for t in tips], frozenset()  # fmt: skip
    paths = strap_paths(plan, straps)
    mats = _mat_units(plan)  # read once: each stack asks for its floor unit
    below_of = _below_map([p.unit for p in placed])
    stacks = _stacks(placed, below_of)
    shared = _shared(stacks, below_of, placed)
    roots: dict[str, list[str]] = {p.label: [] for p in placed}
    for p in placed:
        if p.unit.on_floor:
            for member in (p, *stacks[p.label]):
                roots[member.label].append(p.label)
    by_label = {p.label: p for p in placed}
    found: list[Violation] = [t.violation for t in tips if t not in sideways]
    held: dict[str, list[tuple[_Tip, Credit]]] = {}
    spoiled: set[str] = set()  # floor units with a sideways error the straps do not hold
    for tip in sideways:
        under = roots[tip.item.label]
        carried = stacks[tip.item.label]
        if not under:
            found.append(_refused(tip, "it has no load path to the floor"))
            continue
        if len(under) > 1 or any(roots[p.label] != under for p in carried):
            # A deliberate simplification: a block bridging to another floor stack is held by
            # friction only (ADR-0079 section 7).
            found.append(_refused(tip, "it or a unit on it rests on several stacks on the floor"))
            spoiled.update(under)
            continue
        result = block_credit(
            paths, straps, _members([tip.item, *carried]), tip.support,
            _AXIS[tip.direction][1] > 0, under[0],
            _block_cases(tip, carried, shared[tip.item.label], values),
            (values.c_tip, values.c_z, values.fs[tip.direction], values.k))  # fmt: skip
        if isinstance(result, str):
            found.append(_refused(tip, result))
            spoiled.add(under[0])
        else:
            held.setdefault(under[0], []).append((tip, result))
    credited = []
    for root, holds in sorted(held.items()):
        item = by_label[root]
        # Only straps shown to bear on a credited block of the stack count for it.
        numbers = sorted({p.number for _, c in holds for p in c.paths})
        own = [p for p in paths if p.number in numbers]
        alpha = min(c.alpha_deg for _, c in holds)
        push = max(c.push for _, c in holds)
        count = _stack_count(item, stacks, shared[root], alpha, values, chains, loads, plan,
                             push, root in mats)  # fmt: skip
        required = max(count.straps, *(c.needed for _, c in holds))
        limit = max(1, math.floor((item.box.high[0] - item.box.low[0]) / _STRAP_SPACING_CM))
        thin = _least_covered(item, stacks, own, straps.placement_tolerance_cm)
        reason = None
        if root in spoiled:
            reason = f"another block of the stack on {root} is not held"
        elif count.impossible:
            reason = f"the stack on {root} cannot be held by friction lashing ({count.impossible})"
        elif len(own) < required:
            reason = (f"the stack on {root} needs {required} straps ({count.reason}), "
                      f"{len(own)} listed straps bear on it"
                      f"{tolerance_note(straps.placement_tolerance_cm)}")  # fmt: skip
        elif thin is not None and thin[1] < required:
            reason = (f"{thin[0]} of the stack on {root} lies under {thin[1]} of the listed "
                      f"straps, {required} needed"
                      f"{tolerance_note(straps.placement_tolerance_cm)}")  # fmt: skip
        elif len(own) > limit:
            reason = (f"{len(own)} straps over {item.box.high[0] - item.box.low[0]:.0f} cm of the "
                      f"stack on {root}: more than one per {_STRAP_SPACING_CM:g} cm is "
                      "impractical")  # fmt: skip
        if reason is not None and root not in spoiled and root not in mats:
            reason += _mat_hint(plan, item, stacks, shared[root], alpha, push, values, chains,
                                loads, own, holds, straps.placement_tolerance_cm,
                                rules)  # fmt: skip
        if reason is not None:
            found += [_refused(tip, reason) for tip, _ in holds]
            continue
        credited.append(root)
        found.append(_required(root, stacks[root], own, holds, required, alpha, count.assumed,
                               straps.placement_tolerance_cm))  # fmt: skip
    return found, frozenset(credited)


def _mat_hint(plan: LoadPlan, item: _Placed, stacks: dict[str, list[_Placed]],
              shared: set[str], alpha: float, push: float, values: _LashingValues,
              chains: _Chains, loads: dict[Direction, _WallLoad], own: list[StrapPath],
              holds: list[tuple[_Tip, Credit]], tolerance_cm: float,
              rules: RuleSet) -> str:  # fmt: skip
    """The advice that an anti-slip mat would let the listed straps hold the stack (ADR-0082).

    Asked only for a floor unit without a listed mat; given when the mat friction exceeds the
    bare reading and, counted with it, the listed straps would be enough. Advice only: the plan
    stays refused.
    """
    thickness = _value(rules.securing.anti_slip_mat_thickness_cm)
    clearance = _value(rules.lashing.strap_min_top_clearance_cm)
    top = max(p.box.high[2] for p in (item, *stacks[item.label]))
    if (
        values.anti_slip is None
        or thickness is None
        or clearance is None
        or shared
        or cooled(plan.vehicle)
        or top + thickness > plan.vehicle.interior.as_tuple()[2] - clearance + TOLERANCE_CM
    ):
        return ""  # a mat the equipment check would refuse is never advised  # fmt: skip
    floor, declared = plan.vehicle.floor.material, plan.vehicle.floor.friction_coefficient
    bare, _ = _mu(values, item.unit, True, floor, declared)
    with_mat, _ = _mu(values, item.unit, True, floor, declared, mat=True)
    if with_mat <= bare:
        return ""
    count = _stack_count(item, stacks, shared, alpha, values, chains, loads, plan, push, True)
    required = max(count.straps, *(c.needed for _, c in holds))
    thin = _least_covered(item, stacks, own, tolerance_cm)
    limit = max(1, math.floor((item.box.high[0] - item.box.low[0]) / _STRAP_SPACING_CM))
    if (count.impossible or len(own) < required or len(own) > limit
            or (thin is not None and thin[1] < required)):  # fmt: skip
        return ""
    securing = plan.load_list.securing
    off = securing is None or not securing.anti_slip_mats
    return (
        f"; an anti-slip mat under {item.label} (friction at least {with_mat:g}) would let "
        "the straps hold it; the plan does not list one"
        + ("; turn on anti-slip mats in the load list if you have them" if off else "")
    )


def _mat_units(plan: LoadPlan) -> frozenset[str]:
    """The units the plan lists an anti-slip mat under, with the mats input on (ADR-0082)."""
    securing = plan.load_list.securing
    if securing is None or not securing.anti_slip_mats:
        return frozenset()
    # Only the mats: edge protectors are checked apart (tlo_validator.edges, ADR-0083).
    mats = [item for item in plan.equipment if item.kind == EquipmentKind.ANTI_SLIP_MAT.value]
    return frozenset(uid for item in mats for uid in item.unit_ids)


def _check_equipment(plan: LoadPlan, placed: list[_Placed], rules: RuleSet) -> list[Violation]:
    """The listed anti-slip mats and the declared anti-slip floor (AR-06, ADR-0082 rules 5-7).

    A mat lies under a unit on the floor and lifts its stack by its thickness: the stack's top
    must stay below the roof, and below the strap's top clearance when a strap is credited to
    it. The lift is checked only where it cannot change anything else: no mat in a cooled body
    (air gaps, ice), none under a stack another stack's unit also rests on (the lift would take
    its support away), and none under a strap credited to another stack (laid out without the
    lift). Each valid mat is a condition of the plan (``anti_slip_required`` warning), and so is
    a floor declared anti-slip when the plan relies on straps. The own straps' angles and
    tipping are checked without the lift: it makes the legs steeper, and the tipping lever is
    measured from the unit's own base.
    """
    found: list[Violation] = []
    mats = _mat_units(plan)
    by_label = {p.label: p for p in placed}
    below_of = _below_map([p.unit for p in placed])
    stacks = _stacks(placed, below_of) if mats else {}
    shared = _shared(stacks, below_of, placed) if mats else {}
    values = strap_values(plan, rules) if mats and plan.straps else None
    ranges = ([(p.strap.credited_to, p.x_low, p.x_high) for p in strap_paths(plan, values)]
              if values is not None and not isinstance(values, str) else
              [(s.credited_to, -math.inf, math.inf) for s in plan.straps])  # fmt: skip
    thickness = _value(rules.securing.anti_slip_mat_thickness_cm)
    friction = _value(rules.securing.anti_slip_mat_min_friction)
    clearance = _value(rules.lashing.strap_min_top_clearance_cm)
    height = plan.vehicle.interior.as_tuple()[2]
    strapped = {s.credited_to for s in plan.straps}
    for uid in sorted(mats, key=lambda u: (by_label[u].unit.placement.loading_rank, u)):
        item = by_label[uid]
        if not item.unit.on_floor:
            found.append(_violation(
                ViolationCode.EQUIPMENT, f"an anti-slip mat is listed under {uid}, which does "
                "not stand on the floor: a mat counts only under a floor unit (AR-06)",
                (uid,)))  # fmt: skip
            continue
        lacking = [name for name, v in (("securing.anti_slip_mat_thickness_cm", thickness),
                                        ("securing.anti_slip_mat_min_friction", friction))
                   if v is None]  # fmt: skip
        if uid in strapped and clearance is None:
            lacking.append("lashing.strap_min_top_clearance_cm")
        if lacking or thickness is None or friction is None:
            found.append(_violation(
                ViolationCode.EQUIPMENT, f"the anti-slip mat under {uid} cannot be checked: the "
                f"rule set lacks {', '.join(lacking)} (AR-06, DM-03)", (uid,)))  # fmt: skip
            continue
        # The whole lifted stack: an upper unit may stick out beyond the floor unit along x.
        lifted = (item, *stacks[uid])
        low = min(p.box.low[0] for p in lifted)
        high = max(p.box.high[0] for p in lifted)
        crossing = sorted({root for root, x0, x1 in ranges if root != uid
                           and x0 < high - TOLERANCE_CM and x1 > low + TOLERANCE_CM})  # fmt: skip
        problem = (
            "the body is temperature-controlled: the lift would enter the air gaps and ice makes "
            "a mat ineffective" if cooled(plan.vehicle)
            else f"{', '.join(sorted(shared[uid]))} also rest(s) outside its stack and would "
            "lose support" if shared[uid]
            else f"a strap credited to {', '.join(crossing)} crosses it, laid out without the "
            "lift" if crossing else None
        )  # fmt: skip
        if problem is not None:
            found.append(_violation(
                ViolationCode.EQUIPMENT, f"the anti-slip mat under {uid} cannot be used: "
                f"{problem} (AR-06)", (uid,)))  # fmt: skip
            continue
        column = (item, *stacks[uid])
        top = max(p.box.high[2] for p in column) + thickness
        limit = height - (clearance or 0.0) if uid in strapped else height
        if top > limit + TOLERANCE_CM:
            what = "the strap's top clearance" if uid in strapped else "the roof"
            found.append(_violation(
                ViolationCode.EQUIPMENT, f"the anti-slip mat under {uid} lifts its stack by "
                f"{thickness:g} cm to {top:.1f} cm, above {what} at {limit:.1f} cm (AR-06)",
                tuple(p.label for p in column), measured=top, limit=limit,
                unit_of_measure="cm"))  # fmt: skip
            continue
        found.append(_violation(
            ViolationCode.ANTI_SLIP_REQUIRED, f"Valid only with an anti-slip mat at most "
            f"{thickness:g} cm thick under the whole footprint of {uid}, in one layer on a swept, "
            "dry floor, the unit set down on it, not pushed on. Friction "
            f"{friction:g} is the manufacturer's minimum, taken from a secondary source and not "
            "verified. A mat is not effective when wet, oily, icy or worn; it settles under the "
            "load: re-tension the straps after the first kilometres (AR-06).", (uid,),
            severity=Severity.WARNING))  # fmt: skip
    securing = plan.load_list.securing
    if securing is not None and securing.anti_slip_mats and cooled(plan.vehicle) and not mats:
        # Never a silent no-op (CLAUDE.md 2.5): the input is on, but no mat counts here.
        found.append(_violation(
            ViolationCode.LASHING, "anti-slip mats are not counted in a temperature-controlled "
            "body (air gaps, ice): the straps are counted without them (ADR-0082, AR-05, AR-06).",
            severity=Severity.WARNING))  # fmt: skip
    if plan.straps and plan.vehicle.floor.material is FloorMaterial.ANTI_SLIP:
        found.append(_violation(
            ViolationCode.ANTI_SLIP_REQUIRED, "Valid only with an intact, clean, dry anti-slip "
            "floor surface under every bearing face (declared by the vehicle; not verified) "
            "(AR-06).", severity=Severity.WARNING))  # fmt: skip
    return found


def _least_covered(item: _Placed, stacks: dict[str, list[_Placed]], own: list[StrapPath],
                   tolerance_cm: float) -> tuple[str, int] | None:  # fmt: skip
    """The unit of the stack under the fewest listed straps, and their number (ADR-0079).

    A strap presses on a unit when its swept range lies within the unit's length, ``t`` inside
    it for the placement tolerance (ADR-0081), and it touches the unit or a unit resting on it:
    only those straps hold that unit's interfaces.
    """
    worst: tuple[str, int] | None = None
    for member in (item, *stacks[item.label]):
        column = {member.label, *(p.label for p in stacks[member.label])}
        low = member.box.low[0] - TOLERANCE_CM + tolerance_cm
        high = member.box.high[0] + TOLERANCE_CM - tolerance_cm
        n = sum(1 for p in own if p.x_low >= low and p.x_high <= high
                and not column.isdisjoint(p.touched))  # fmt: skip
        if worst is None or n < worst[1]:
            worst = (member.label, n)
    return worst


def _required(root: str, carried: list[_Placed], own: list[StrapPath],
              holds: list[tuple[_Tip, Credit]], required: int, alpha: float,
              assumed: bool, tolerance_cm: float) -> Violation:  # fmt: skip
    """The ``lashing_required`` warning of a stack held by its listed straps (ADR-0079).

    The disclaimer and the counts come first; the strap list comes last and is shortened to
    fit the 1000-character message, so the disclaimer is never cut.
    """
    labels = (root, *(p.label for p in carried))
    sides = sorted({tip.direction.value for tip, _ in holds})
    cartons = any(c.cartons for _, c in holds)
    head = (
        f"Valid only with {len(own)} listed top-over straps ({required} required): the plan "
        f"is valid only with these straps, to be applied and checked by a trained person; "
        f"values not verified against EN 12195-1; not a certification (AR-04, AR-05, AR-07). "
        f"They hold the stack on {root} ({len(labels)} unit{'s' if len(labels) > 1 else ''}) "
        f"against tipping {' and '.join(sides)}, legs at {alpha:.0f} degrees or more."
        # ADR-0081: states what the check allowed for. Only the loading steps may grant it to
        # the crew, where ADR-0081 section 7 holds (P2.92); elsewhere the units stand exactly.
        + (f" The check allows for the floor unit standing up to {tolerance_cm:g} cm off its "
           "position across and along, units above it placed on it as shown; place the units "
           "as the loading steps say, exactly where they give no tolerance (placement "
           "tolerance, project assumption, verify)." if tolerance_cm > 0 else "")
        + (" Friction factor assumed." if assumed else "")
        + (" Cartons: edge protectors on every edge, re-tension after the first kilometres "
           "and after each stop." if cartons else "")
    )  # fmt: skip
    room = 1000 - len(head) - len(" Straps: .")
    parts: list[str] = []
    for i, p in enumerate(own):
        part = (f"{p.number} at x {p.strap.x_cm:.0f} cm on points {p.strap.left_anchor} and "
                f"{p.strap.right_anchor} after step {p.strap.after_rank}")  # fmt: skip
        more = f" and {len(own) - i} more"
        if len("; ".join([*parts, part])) + len(f" and {len(own) - i - 1} more") > room:
            parts.append(more.strip())
            break
        parts.append(part)
    message = f"{head} Straps: {'; '.join(parts)}."
    return _violation(ViolationCode.LASHING_REQUIRED, message[:1000], labels,
                      severity=Severity.WARNING, measured=float(len(own)),
                      limit=float(required), unit_of_measure="straps")  # fmt: skip


@dataclass(frozen=True)
class _Count:
    """The indicative strap count of one floor stack (ADR-0078)."""

    straps: int
    reason: str
    impossible: str
    assumed: bool


def _stack_count(item: _Placed, stacks: dict[str, list[_Placed]], shared: set[str],
                 alpha: float, values: _LashingValues, chains: _Chains,
                 loads: dict[Direction, _WallLoad], plan: LoadPlan,
                 push: float = 0.0, mat: bool = False) -> _Count:  # fmt: skip
    """The straps the stack on ``item`` needs with legs at ``alpha`` degrees (ADR-0078).

    Every interface (the floor and each unit resting on another) and every direction gets the
    count of :func:`tlo_validator.lashing.friction_lashing_count` for the high mass above it;
    sideways the stack's tipping adds :func:`tlo_validator.lashing.tipping_lashing_count`. A
    direction counts nothing where the unit is held against a rigid wall whose capacity covers
    the load (AR-02). The largest count, at least ``min_top_over_lashings`` when some direction
    is free: one strap works in every direction.

    ``push`` is the sideways push of a strap with uneven legs, as a fraction of its tension
    (ADR-0079 rule 5a): sideways it lowers the strap's holding force, so the legs count at a
    flatter equivalent angle. It is 0 outside the lashing mode.

    ``mat`` tells whether the floor unit stands on an anti-slip mat listed in the plan's
    equipment (ADR-0082 rule 3); the caller reads the list once.
    """
    floor, declared = plan.vehicle.floor.material, plan.vehicle.floor.friction_coefficient
    carried = stacks[item.label]
    best: tuple[float, str] = (0.0, "")
    free = assumed = False
    impossible = ""
    for member in (item, *carried):
        above = stacks[member.label]
        mass = member.unit.article.mass_band_kg[1] + math.fsum(
            p.unit.article.mass_band_kg[1] for p in above
        )
        on_floor = member is item
        mu, guess = _mu(values, member.unit, on_floor, floor,
                        declared if on_floor else None, on_floor and mat)  # fmt: skip
        assumed = assumed or guess
        where = "on the floor" if member is item else f"under {member.label}"
        for direction in Direction:
            if _wall_holds(chains.held(member, direction), loads.get(direction),
                           values.c[direction], friction=True):  # fmt: skip
                continue  # blocked against a wall that holds the load (AR-02)
            free = True
            c, fs = values.c[direction], values.fs[direction]
            sideways = direction in (Direction.LEFT, Direction.RIGHT)
            angle = (_pushed(alpha, push / (values.k * values.f_mu * mu)) if sideways and mu > 0
                     else alpha)  # fmt: skip
            count = (None if angle is None else friction_lashing_count(
                mass, c, mu, values.f_mu, values.c_z, fs, values.k, angle,
                values.stf_n))  # fmt: skip
            if count is None:
                impossible = "no friction or no downward strap force"
            elif count > best[0]:
                best = (count, f"sliding {direction.value} {where} (mu {mu:.2f}"
                               f"{' assumed' if guess else ''}, f_mu {values.f_mu:g}, "
                               f"{mass:.0f} kg, c {c:g}, fs {fs:g})")  # fmt: skip
    support = item.unit.bearing_base()
    for direction in (Direction.LEFT, Direction.RIGHT):
        blocked = (_stack_blocked(item, carried, direction, chains) if carried
                   else chains.blocks_tipping(item, direction))  # fmt: skip
        if _wall_holds(blocked, loads.get(direction), values.c_tip, friction=False):
            continue  # blocked by a wall that holds the load (AR-02, ADR-0078 point 4)
        weighted = _tipping_masses(item, carried, shared, support, direction, values)
        centre = _centre(weighted)
        if centre is None:
            continue  # every unit counts as weightless: nothing can tip
        free = True
        total = math.fsum(m for m, _ in weighted)
        width = support[3] - support[2]
        rise = max(p.box.high[2] for p in (item, *carried)) - item.box.low[2]
        angle = _pushed(alpha, push * rise / width) if width > 0 else alpha
        count = None if angle is None else tipping_lashing_count(
            total, values.c_tip, values.c_z, _arm(direction, support, centre),
            centre[2] - item.box.low[2], width, values.fs[direction],
            values.k, angle, values.stf_n)  # fmt: skip
        if count is None:
            impossible = impossible or "a support too narrow to lash against tipping"
        elif count > best[0]:
            best = (count, f"tipping {direction.value} ({total:.0f} kg, c {values.c_tip:g}, "
                           f"fs {values.fs[direction]:g})")  # fmt: skip
    straps = int(best[0])
    if free:
        straps = max(straps, values.minimum)
    reason = best[1] or "the minimum for a stack that is not blocked"
    return _Count(straps, reason, impossible, assumed)


def _pushed(alpha_deg: float, loss: float) -> float | None:
    """The leg angle whose sine is ``sin(alpha) - loss``, or ``None`` when nothing is left.

    ADR-0079 rule 5a: the sideways push of uneven legs, as a fraction of the strap's own
    holding term. ``loss`` 0 returns ``alpha_deg`` unchanged.
    """
    if loss <= 0:
        return alpha_deg
    left = math.sin(math.radians(alpha_deg)) - loss
    return math.degrees(math.asin(min(1.0, left))) if left > 1e-9 else None


def _check_lashing(plan: LoadPlan, placed: list[_Placed], chains: _Chains,
                   loads: dict[Direction, _WallLoad], rules: RuleSet,
                   credited: frozenset[str] = frozenset()) -> list[Violation]:  # fmt: skip
    """The indicative number of top-over straps per floor stack (AR-05, AR-07, ADR-0078).

    One ``lashing`` warning per stack on a floor unit that needs straps (:func:`_stack_count`),
    with the legs from the floor at the side walls to the top of the floor unit. A stack whose
    tipping the listed straps hold (``credited``) gets a ``lashing_required`` warning instead
    (ADR-0079).
    """
    values = _lashing_values(plan, rules)
    if isinstance(values, str):
        ids = tuple(p.label for p in placed)
        return [_violation(ViolationCode.LASHING,
                           f"the indicative strap count cannot be given: the rule set lacks "
                           f"{values} (AR-05, DM-03)", ids, severity=Severity.WARNING)]  # fmt: skip
    below_of = _below_map([p.unit for p in placed])
    stacks = _stacks(placed, below_of)
    shared = _shared(stacks, below_of, placed)
    width = plan.vehicle.interior.as_tuple()[1]
    mats = _mat_units(plan)
    found = []
    for item in placed:
        if not item.unit.on_floor or item.label in credited:
            continue
        carried = stacks[item.label]
        alpha = _angle_deg(item, width, values.angle_cap_deg)
        count = _stack_count(item, stacks, shared[item.label], alpha, values, chains, loads, plan,
                             mat=item.label in mats)  # fmt: skip
        labels = (item.label, *(p.label for p in carried))
        scope = (" Van (3.5 t or lighter, or ISO 27956 body): EN 12195-1 may not apply (to "
                 "verify against VDI 2700 sheet 16); sideways counted at "
                 f"{values.c[Direction.LEFT]:g} g." if values.van else "")  # fmt: skip
        guessed = (" Friction factor assumed (lowest value of the table): declare the "
                   "underside and the floor material." if count.assumed else "")  # fmt: skip
        if count.impossible:
            found.append(_violation(
                ViolationCode.LASHING,
                f"the stack on {item.label} ({len(labels)} units) cannot be held by friction "
                f"lashing ({count.impossible}): block it or lash it "
                f"directly; to be checked by a trained person, not a certification "
                f"(EN 12195-1, AR-05, AR-07)."
                f"{scope}{guessed}", labels, severity=Severity.WARNING))  # fmt: skip
            continue
        straps = count.straps
        if straps == 0:
            continue
        spacing = max(1, math.floor((item.box.high[0] - item.box.low[0]) / _STRAP_SPACING_CM))
        impractical = (f" {straps} straps over {item.box.high[0] - item.box.low[0]:.0f} cm: "
                       "friction lashing is impractical, block it or lash it directly."
                       if straps > spacing else "")  # fmt: skip
        found.append(_violation(
            ViolationCode.LASHING,
            f"indicative: {straps} top-over strap{'s' if straps > 1 else ''} over the stack on "
            f"{item.label} ({len(labels)} unit{'s' if len(labels) > 1 else ''}), governed by "
            f"{count.reason}; straps of STF {values.stf_n / 10:.0f} daN or more, legs at "
            f"{alpha:.0f} degrees, both legs tensioned (k {values.k:g}: tension indicator and "
            f"edge protectors). A strap over several stacks side by side counts for one of "
            f"them only: add their counts. To be checked by a trained person, not a "
            f"certification (EN 12195-1, AR-05, AR-07).{impractical}{scope}{guessed}",
            labels, severity=Severity.WARNING, measured=float(straps),
            unit_of_measure="straps"))  # fmt: skip
    return found


# --- voids (AR-03, RP-04) -------------------------------------------------------------------


def _slabs(plan: LoadPlan) -> list[tuple[str, float, float]]:
    """``(label, front x, back x)`` of each set movable bulkhead, front to back (cm, TE-02).

    A bulkhead spans the full width and height (ADR-0062): it bounds longitudinal voids, but it
    is no wall: it has no rated strength and holds nothing (ADR-0069 section 4).
    """
    layout = plan.vehicle.multi_temperature
    if layout is None or not plan.bulkhead_positions_cm:
        return []
    return [(b.label, x, x + b.thickness_cm)
            for b, x in zip(layout.bulkheads, plan.bulkhead_positions_cm, strict=True)]  # fmt: skip


@with_compartments
def find_gaps(plan: LoadPlan, min_gap_cm: float,
              present: frozenset[str] | None = None) -> tuple[Gap, ...]:  # fmt: skip
    """Every horizontal void larger than ``min_gap_cm`` next to a placed unit (AR-03, RP-04).

    In each direction, the nearest box overlapping the unit across (the other horizontal axis)
    and in height bounds the void; without one, the wall does. Along the length a set movable
    bulkhead bounds it too, when nearer (ADR-0069 section 4): the void to its face needs
    securing, as the bulkhead holds nothing. A void between two units that see each other across
    it is reported once, from the unit nearer the headboard or the left wall.

    Args:
        plan: The plan.
        min_gap_cm: Voids up to this size are ignored (``max_gap_cm`` of the rule set).
        present: The units on board, for the load left after a stop (RE-01, ADR-0084
            section 9); ``None`` for the full load.

    Returns:
        The voids, in a deterministic order.
    """
    boxes = tuple(b for b in extents(plan) if present is None or b.label in present)
    limits = plan.vehicle.interior.as_tuple()
    slabs = _slabs(plan)
    gaps = []
    seen: set[tuple[str, str, int]] = set()
    # Overlap across and in height is the same for both directions of an axis: computed once.
    facing_of: dict[int, list[list[int]]] = {}
    order = sorted(_AXIS.items(), key=lambda item: -item[1][1])  # positive directions first
    for direction, (axis, sign) in order:
        across = 1 - axis
        if across not in facing_of:
            facing_of[across] = _facing_lists(boxes, across)
        for index, box in enumerate(boxes):
            facing = [boxes[j] for j in facing_of[across][index]]
            if sign > 0:
                ahead = [(o.low[axis] - box.high[axis], o.label) for o in facing
                         if o.low[axis] >= box.high[axis] - TOLERANCE_CM]  # fmt: skip
            else:
                ahead = [(box.low[axis] - o.high[axis], o.label) for o in facing
                         if o.high[axis] <= box.low[axis] + TOLERANCE_CM]  # fmt: skip
            wall = _gap_to_wall(box, direction, limits)
            size, towards = min(ahead, default=(wall, _WALLS[direction]))
            at_wall = None if ahead else direction  # units always lie nearer than the wall
            bulkhead = None
            if axis == 0:
                faces = [(front - box.high[0], label) for label, front, _ in slabs
                         if front >= box.high[0] - TOLERANCE_CM] if sign > 0 else [
                         (box.low[0] - back, label) for label, _, back in slabs
                         if back <= box.low[0] + TOLERANCE_CM]  # fmt: skip
                nearest = min(faces, default=None)
                if nearest is not None and nearest[0] < size:
                    size, bulkhead, at_wall = nearest[0], nearest[1], None
                    towards = f"bulkhead {bulkhead}"
            if size <= min_gap_cm + TOLERANCE_CM:
                continue
            # A void to a bulkhead belongs to one unit: no pair to deduplicate, and its name
            # never meets a unit label in ``seen``.
            if bulkhead is None:
                if (towards, box.label, axis) in seen:
                    continue  # already reported from the other unit, looking the other way
                seen.add((box.label, towards, axis))
            gaps.append(Gap(box.label, direction, max(size, 0.0), towards, at_wall, bulkhead))
    return tuple(gaps)


def _hint(gap: Gap, plan: LoadPlan, rules: RuleSet, rolling: dict[str, int | None],
          barred: frozenset[str]) -> HintKind:  # fmt: skip
    """The securing measure for a void (AR-03; bands are rule-set values, ADR-0017).

    A locking bar only where the validator derives one behind the unit (``barred``, ADR-0084
    section 7): rails are declared, the void is deep enough and a rail reaches the unit. A bar
    count without rails means clamping bars, which are not proposed. The bulkhead's back face
    (a forward void) keeps the declared rails as its condition (a follow-up of ADR-0084).
    """
    axis = _AXIS[gap.direction][0]
    if rolling.get(gap.unit_id) == axis:
        return HintKind.CHOCKS
    vehicle = plan.vehicle
    if gap.direction is Direction.REARWARD and gap.unit_id in barred:
        return HintKind.LOCKING_BAR
    if gap.bulkhead is not None:
        # No dunnage or bracing against a bulkhead: it has no rated strength (ADR-0069 §4).
        forward_bar = gap.direction is Direction.FORWARD and vehicle.equipment.has_rails
        return HintKind.LOCKING_BAR if forward_bar else HintKind.LASH_DIRECTLY
    if gap.wall is not None and not _rigid(vehicle, gap.wall):
        return HintKind.LASH_DIRECTLY  # a curtain or an open side: nothing to brace against
    if gap.wall is Direction.REARWARD:
        return HintKind.TIMBER_BRACING
    # A missing band counts as 0 cm: every void then gets the most cautious hint.
    small = _value(rules.stowage.void_dunnage_bag_max_cm) or 0.0
    medium = _value(rules.stowage.void_bracing_max_cm) or 0.0
    if gap.size_cm <= small + TOLERANCE_CM:
        return HintKind.DUNNAGE_BAG_OR_WEDGES
    if gap.size_cm <= medium + TOLERANCE_CM:
        return HintKind.BRACING_OR_FILL
    return HintKind.REPOSITION_OR_FILL


def _row_voids(plan: LoadPlan, boxes: tuple[Extent, ...], limit_cm: float, single_cm: float
               ) -> list[Violation]:  # fmt: skip
    """Rows whose small voids add up to more than ``limit_cm`` (CTU Code practice, AR-03).

    A row is the set of boxes crossed by a line through a box's middle along one axis. A row
    with a single void above ``single_cm`` is left out: that void is already reported. Along the
    length the movable bulkheads split a row (ADR-0069 section 4): each compartment's part is
    summed between its faces, and a slab is not free space.
    """
    limits = plan.vehicle.interior.as_tuple()
    slabs = _slabs(plan)
    # Compartments along the length: (start, end) between the faces of the set bulkheads.
    edges = [0.0, *(v for _, front, back in slabs for v in (front, back)), limits[0]]
    spans = {0: list(zip(edges[::2], edges[1::2], strict=True)), 1: [(0.0, limits[1])]}
    found = []
    reported: set[tuple[int, frozenset[str]]] = set()
    for axis in (0, 1):
        across = 1 - axis
        for box in boxes:
            middle = ((box.low[across] + box.high[across]) / 2, (box.low[2] + box.high[2]) / 2)
            centre = (box.low[axis] + box.high[axis]) / 2
            first, last = next(((a, b) for a, b in spans[axis] if a <= centre <= b),
                               (0.0, limits[axis]))  # fmt: skip
            row = sorted((o for o in boxes
                          if o.low[across] < middle[0] < o.high[across]
                          and o.low[2] < middle[1] < o.high[2]
                          and first - TOLERANCE_CM <= o.low[axis]
                          and o.high[axis] <= last + TOLERANCE_CM),
                         key=lambda o: o.low[axis])  # fmt: skip
            members = frozenset(o.label for o in row)
            if (axis, members) in reported:
                continue
            reported.add((axis, members))
            occupied, end, largest = 0.0, first, 0.0
            for o in row:
                largest = max(largest, o.low[axis] - end)
                start = max(o.low[axis], end)
                if o.high[axis] > start:
                    occupied += o.high[axis] - start
                end = max(end, o.high[axis])
            largest = max(largest, last - end)
            free = (last - first) - occupied
            if free > limit_cm + TOLERANCE_CM and largest <= single_cm + TOLERANCE_CM:
                along = "length" if axis == 0 else "width"
                found.append(
                    _violation(
                        ViolationCode.VOID,
                        f"the voids along the {along} in the row of "
                        f"{', '.join(sorted(members))} add up to {free:.0f} cm, "
                        f"more than {limit_cm:g} cm: fill or brace them (AR-03)",
                        tuple(sorted(members)),
                        severity=Severity.WARNING,
                        measured=free,
                        limit=limit_cm,
                        unit_of_measure="cm",
                    )
                )
    return found


def _check_voids(plan: LoadPlan, placed: list[_Placed], rules: RuleSet, bars: BarDerivation,
                 listed: frozenset[str] = frozenset()
                 ) -> tuple[list[Violation], list[Hint]]:  # fmt: skip
    stowage = rules.stowage
    single, total = _value(stowage.max_gap_cm), _value(stowage.max_total_gap_cm)
    if single is None or total is None:
        return ([_violation(ViolationCode.VOID,
                            "voids cannot be checked: the rule set needs max_gap_cm and "
                            "max_total_gap_cm (AR-03, DM-03)", severity=Severity.WARNING)],
                [])  # fmt: skip
    rolling = {p.label: _rolling_axis(p.unit) for p in placed}
    found, hints = [], []
    for gap in find_gaps(plan, single):
        kind = _hint(gap, plan, rules, rolling, bars.covered | listed)
        hints.append(Hint(gap, kind))
        found.append(_void_warning(gap, kind, plan, bars, listed, single))
    found += _row_voids(plan, extents(plan), total, single)
    return found, hints


def _void_warning(gap: Gap, kind: HintKind, plan: LoadPlan, bars: BarDerivation,
                  listed: frozenset[str], single: float, stop: str | None = None
                  ) -> Violation:  # fmt: skip
    """The ``void`` warning of one void with its measure (AR-03, RP-04, ADR-0084 section 7)."""
    alone = gap.wall is not None or gap.bulkhead is not None
    ids = (gap.unit_id,) if alone else (gap.unit_id, gap.towards)
    measure = _HINT_TEXT[kind]
    if gap.bulkhead is not None and kind is HintKind.LOCKING_BAR:
        measure += (", anchored in the side-wall rails and rated for the blocking force; do "
                    "not load against the bulkhead, it holds nothing")  # fmt: skip
    elif gap.bulkhead is not None and kind is HintKind.LASH_DIRECTLY:
        measure = "direct lashing: the bulkhead holds nothing"
    rearward = gap.direction is Direction.REARWARD
    if kind is HintKind.LOCKING_BAR and rearward and gap.unit_id in listed:
        # Only a valid listed bar, and only behind the unit: never the bulkhead's back face.
        measure += ", as listed in the securing equipment (ADR-0084)"
    elif (rearward and gap.unit_id in bars.why_not and gap.unit_id not in listed
          and plan.vehicle.equipment.has_rails):  # fmt: skip
        # Said only where rails exist: without them no bar is ever possible, and the
        # reason on every void would only hide the measure.
        measure += f" (no locking bar: {bars.why_not[gap.unit_id]})"
    refs = "AR-03, AR-05, RP-04, TE-02" if gap.bulkhead is not None else "AR-03, RP-04"
    prefix = "a" if stop is None else f"after stop {stop}: a"
    if stop is not None:
        refs += ", RE-01"
    return _violation(
        ViolationCode.VOID,
        f"{prefix} {gap.size_cm:.0f} cm void {gap.direction.value} of "
        f"{gap.unit_id} (to the {gap.towards}): use {measure} ({refs})",
        ids,
        severity=Severity.WARNING,
        measured=gap.size_cm,
        limit=single,
        unit_of_measure="cm",
    )


# --- entry point ----------------------------------------------------------------------------


@with_compartments
def check_securing(plan: LoadPlan, rules: RuleSet) -> SecuringReport:
    """Check tipping, wall blocking capacity and voids, with securing hints and strap counts.

    Requirements: AR-01, AR-02, AR-03, AR-04, AR-05, AR-07, RP-04 (ADR-0017, ADR-0078).

    Args:
        plan: The plan to check.
        rules: The resolved rule set (accelerations, securing factors, wall strengths, voids).

    Returns:
        The report: ``tipping`` errors, ``blocking_capacity``, ``void`` and ``lashing``
        (indicative strap count) warnings in a
        deterministic order, the securing hints, and the decision-support notice (AR-07), which
        every report carries, even for an empty plan.

    It complements :func:`tlo_validator.check_stacking`: a unit with no support at all is
    left to that check (ST-01) and not checked for tipping.

    Example:
        ``check_securing(plan, strictest([en_12195_1, en_12642, tlo_defaults]))`` reports a
        126 cm high 100 x 100 cm box standing free as ``tipping`` forward (50 / 63 < 0.8).
    """
    by_label = {p.unit_id: p for p in plan.placements}
    units = [_Unit(box, by_label[box.label], plan.unit(box.label).article)
             for box in extents(plan)]  # fmt: skip
    placed = [_Placed(u, unit_centre_of_gravity(plan, u.placement)) for u in units]
    headboard = _value(rules.stowage.max_headboard_gap_cm) or 0.0
    chains = _Chains(placed, plan.vehicle, headboard, _slabs(plan))
    violations: list[Violation] = []
    hints: list[Hint] = []
    if placed:
        loads = _wall_loads(plan, placed, chains, rules)
        coefficients = _tipping_coefficients(rules)
        credited: frozenset[str] = frozenset()
        if coefficients is None:
            violations.append(_violation(
                ViolationCode.TIPPING, "tipping cannot be checked: the rule set needs "
                "forward_g, rearward_g and sideways_tipping_g (AR-01, DM-03)"))  # fmt: skip
        else:
            tips = _check_tipping(placed, chains, coefficients)
            found, credited = _credit_straps(plan, placed, tips, chains, loads, rules)
            violations += found
        violations += _check_walls(plan, loads, rules)
        violations += _check_lashing(plan, placed, chains, loads, rules, credited)
        violations += _check_bulkhead_faces(plan, placed, chains, rules)
        # Imported here: tlo_validator.bars reads the voids and chains of this module.
        from tlo_validator.bars import check_locking_bars, trip_bars

        # The full load, then the load left after each stop (ADR-0084 section 9, RE-01).
        trip = trip_bars(plan, rules)
        voids, hints = _check_voids(plan, placed, rules, trip.full, trip.full_units)
        violations += voids
        violations += trip.voids
        violations += _check_equipment(plan, placed, rules)
        violations += check_edge_protectors(plan, rules)
        violations += check_locking_bars(plan, rules, trip)
    ordered = sorted(violations, key=lambda v: (v.code.value, v.unit_ids, v.message))
    return SecuringReport(tuple(ordered), tuple(hints))
