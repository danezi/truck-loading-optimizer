"""Strap slots of the lashing mode: centred floor positions top-over straps can hold.

Plan step P2.89, ADR-0080 (AR-04, AR-05). The extreme points put units against the walls and
against each other, where a top-over strap gets uneven or flat legs and cannot hold a unit
that tips sideways (ADR-0079 rule 5a). A **strap slot** is a floor position centred between
the two lashing points of a strap, with nothing above the strap's leg lines beside it.

- **When.** Only in the lashing mode, for a strappable unit that every ordinary candidate
  refused, at least once for tipping, and that tips sideways only in the rotation tried
  (forward and rearward tipping are never credited, ADR-0079 rule 1). A unit a wall or a
  neighbour already holds is accepted at an ordinary position and never reaches a slot.
- **Where.** At the front x of a floor extreme point (at most :data:`SLOT_X_LIMIT` of them),
  centred in y on the midpoint of the anchor pair nearest the unit's centre along its length,
  rounded to 0.1 cm towards the vehicle centreline.
- **Pre-checks.** Enough anchor pairs of at least the strap LC within its length, both legs
  at least ``min_top_over_angle_deg``, the clamp force of the minimum number of straps within
  what the unit takes on top (ADR-0079 rules 13 and 14), and the space above the leg lines
  free. The candidate then goes through :meth:`tlo_engine.hold.Hold.reason` like any other.
- **Placement tolerance (ADR-0081).** The crew may place the unit ``t`` off its slot
  (``placement_tolerance_cm``): the anchors lie ``t`` further inside its length, the pairs
  straddle its centre of gravity by more than ``t``, the legs hold with the unit ``t`` to
  either side, and a neighbour must stay clear of the slot at all three positions.

The straps themselves are still chosen by :func:`tlo_engine.strapping.assign_straps`, and the
validator judges them independently (ADR-0004). The result is decision support to be checked
by a trained person (AR-07).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum
from math import atan2, ceil, degrees, floor
from typing import Final

from tlo_domain.load_list import ExpandedUnit
from tlo_domain.plan import LoadPlan
from tlo_domain.rotation import Rotation
from tlo_domain.vehicle import Vehicle

from tlo_engine.geometry import TOLERANCE_CM, Placed, placed_from_plan
from tlo_engine.hold import G, Hold
from tlo_engine.strapping import ANGLE_MARGIN_DEG, StrapSettings

__all__ = ["SLOT_X_LIMIT", "SlotPlanner", "SlotTry", "StrapSlot", "listed_slots"]

#: The front positions tried per rotation (ADR-0080 section 6, OP-01).
SLOT_X_LIMIT: Final = 16

#: Left and right tipping directions (0 forward, 1 rearward, 2 left, 3 right).
_SIDEWAYS: Final = frozenset({2, 3})

#: The width of the engine's lenient touch band (the strap assignment uses the same).
_TOUCH_CM: Final = 2 * TOLERANCE_CM

#: A lashing point: index, x, y and z (cm).
_Anchor = tuple[int, float, float, float]


@dataclass(frozen=True)
class StrapSlot:
    """The space a strap slot reserves (ADR-0080 sections 2 and 4), in cm.

    The leg lines run to the anchors of the centring pair only. Other pairs in the swept range
    may lie elsewhere (rails at other heights): the strap assignment judges them, and a column
    it refuses costs a lashing round, never a wrong credit.

    Attributes:
        x0: Front face of the slot unit (the swept range starts here at the earliest).
        x1: Rear face of the slot unit.
        y0: Left face of the slot unit.
        y1: Right face of the slot unit.
        top_z: Top of the slot unit: the leg lines start at its top corners.
        stop: Stop sequence of the slot unit (rule 11: one stop per strap).
        left_y: Lateral position of the left anchor of the centring pair.
        left_z: Height of that anchor.
        right_y: Lateral position of the right anchor of the centring pair.
        right_z: Height of that anchor.
        clamp_kg: The clamp force of the minimum number of straps, as a mass (rule 14).
        shift_cm: The placement tolerance across (ADR-0081): the space is reserved for the
            slot unit moved by ``-shift_cm``, 0 and ``+shift_cm``.
    """

    x0: float
    x1: float
    y0: float
    y1: float
    top_z: float
    stop: int | None
    left_y: float
    left_z: float
    right_y: float
    right_z: float
    clamp_kg: float
    shift_cm: float

    def blocks(self, low: tuple[float, float, float], high: tuple[float, float, float],
               stop: int | None) -> bool:  # fmt: skip
        """Whether a box would take the space the slot reserves (ADR-0080 section 4).

        Requirements: AR-04, AR-05.

        Args:
            low: The box's low corner (cm).
            high: The box's high corner (cm).
            stop: The stop sequence of its unit.

        Returns:
            False outside the slot's x range. Over the slot unit's width (a unit on its
            column, which moves with it), True only for another stop: the column rules of the
            hold apply. Beside the slot, True unless the box has the slot's stop, lies within
            the anchors and, with the slot unit at each shift of the placement tolerance, lies
            beside it with both its top corners below the leg line on its side by more than the
            touch band.
        """
        (x0, y0, _), (x1, y1, _) = low, high
        if x1 <= self.x0 + TOLERANCE_CM or x0 >= self.x1 - TOLERANCE_CM:
            return False
        if y0 >= self.y0 - TOLERANCE_CM and y1 <= self.y1 + TOLERANCE_CM:
            return stop != self.stop  # on the column: its stop (rule 11), then the column rules
        if stop != self.stop or y0 < self.left_y or y1 > self.right_y:
            return True
        shifts = (0.0,) if self.shift_cm <= 0 else (-self.shift_cm, 0.0, self.shift_cm)
        return any(self._beside_blocks(low, high, s) for s in shifts)

    def _beside_blocks(self, low: tuple[float, float, float],
                       high: tuple[float, float, float], shift: float) -> bool:  # fmt: skip
        """Whether a box beside the slot meets the slot unit or its legs moved by ``shift``."""
        (_, y0, _), (_, y1, z1) = low, high
        left_face, right_face = self.y0 + shift, self.y1 + shift
        if y1 <= left_face + TOLERANCE_CM:
            run = left_face - self.left_y
            if run <= 0:
                return True
            rise = self.top_z - self.left_z
            lines = [self.left_z + rise * (y - self.left_y) / run for y in (y0, y1)]
        elif y0 >= right_face - TOLERANCE_CM:
            run = self.right_y - right_face
            if run <= 0:
                return True
            rise = self.top_z - self.right_z
            lines = [self.right_z + rise * (self.right_y - y) / run for y in (y0, y1)]
        else:
            return True  # partly over the slot unit: it would bridge the column
        return any(z1 >= line - _TOUCH_CM for line in lines)


@dataclass(frozen=True)
class SlotTry:
    """One strap slot candidate for a unit.

    Attributes:
        point: The low corner (cm).
        rotation: The rotation tried.
        size: The placed size in that rotation (cm).
        slot: The space it reserves.
    """

    point: tuple[float, float, float]
    rotation: Rotation
    size: tuple[float, float, float]
    slot: StrapSlot


class _Stage(IntEnum):
    """How far a unit got towards a slot; the furthest stage explains a missing slot."""

    FORWARD = 0
    NO_PAIR = 1
    NARROW = 2
    FEW_PAIRS = 3
    STRADDLE = 4
    ROOF = 5
    OUTSIDE = 6
    LEGS = 7
    CLAMP = 8
    SPACE = 9


class SlotPlanner:
    """The strap slot candidates of one run of the lashing mode (ADR-0080).

    Args:
        settings: The rule-set values of the straps (:func:`tlo_engine.strapping.strap_settings`).
        vehicle: The vehicle, with its lashing points.
    """

    def __init__(self, settings: StrapSettings, vehicle: Vehicle) -> None:
        """Keep the lashing points of at least the strap LC, in the strap assignment's order."""
        self._settings = settings
        points = vehicle.equipment.lashing_points
        order = sorted(range(len(points)), key=lambda i: (points[i].position.x_cm,
                                                          points[i].position.y_cm, i))  # fmt: skip
        self._rank = {i: r for r, i in enumerate(order)}
        self._half = vehicle.interior.width_cm / 2
        self._roof_cm = vehicle.interior.height_cm
        self._strong: list[_Anchor] = [(i, points[i].position.x_cm, points[i].position.y_cm,
                         points[i].position.z_cm)
                        for i in order if points[i].capacity_n >= settings.lc_n]  # fmt: skip

    def candidates(self, unit: ExpandedUnit,
                   options: list[tuple[Rotation, tuple[float, float, float]]], hold: Hold,
                   front_xs: list[float]) -> tuple[list[SlotTry], str | None]:  # fmt: skip
        """The slot candidates of a unit every ordinary candidate refused, or why there is none.

        Requirements: AR-04, AR-05 (ADR-0080 sections 1, 2 and 7).

        Args:
            unit: The unit; its information is cached in ``hold``.
            options: Its rotations with their placed sizes (cm), in the order tried.
            hold: The units on board, in the lashing mode.
            front_xs: The front x of the floor extreme points, ascending (cm).

        Returns:
            The candidates in rotation order, then ascending x; when there is none, the
            reason the furthest try stopped at ("" when no rotation tips sideways only).
        """
        s = self._settings
        hold.info(unit)
        tries: list[SlotTry] = []
        furthest: tuple[_Stage, int] | None = None
        seen: set[tuple[tuple[float, float, float], Rotation]] = set()
        for rotation, size in options:
            length, width, height = size
            probe = Placed(unit.id, unit.article, rotation, (0.0, 0.0, 0.0), size,
                           unit.stop_sequence, len(hold.placed) + 1)  # fmt: skip
            tips = hold.tips_alone(probe)
            if not tips or not hold.strappable(probe):
                continue  # stands alone, or straps may not hold it: no slot in this rotation
            if not tips <= _SIDEWAYS:
                furthest = max(furthest or (_Stage.FORWARD, 0), (_Stage.FORWARD, 0))
                continue
            n_min = max(s.minimum, 1)
            long_unit = length > s.two_strap_cm - TOLERANCE_CM
            if long_unit:
                n_min = max(n_min, s.min_straps, 2)
            clamp_kg = n_min * s.clamp_n / G
            clamp_ok = hold.clamp_fits_new(probe, clamp_kg)
            for x in front_xs[:SLOT_X_LIMIT]:
                found = self._slot(unit, rotation, size, x, n_min, hold)
                if isinstance(found, _Stage):
                    furthest = max(furthest or (found, n_min), (found, n_min))
                    continue
                (y, left, right) = found
                placed = Placed(unit.id, unit.article, rotation, (x, y, 0.0), size,
                                unit.stop_sequence, len(hold.placed) + 1)  # fmt: skip
                if not clamp_ok:
                    furthest = max(furthest or (_Stage.CLAMP, n_min), (_Stage.CLAMP, n_min))
                    continue
                slot = StrapSlot(x0=x, x1=x + length, y0=y, y1=y + width, top_z=height,
                                 stop=unit.stop_sequence, left_y=left[0], left_z=left[1],
                                 right_y=right[0], right_z=right[1], clamp_kg=clamp_kg,
                                 shift_cm=s.tolerance_cm)  # fmt: skip
                if hold.slot_space_taken(slot):
                    furthest = max(furthest or (_Stage.SPACE, n_min), (_Stage.SPACE, n_min))
                    continue
                key = (placed.low, rotation)
                if key not in seen:
                    seen.add(key)
                    tries.append(SlotTry(placed.low, rotation, size, slot))
        if tries:
            return tries, None
        if furthest is None:
            return [], ""
        reason = _REASONS[furthest[0]].format(n=furthest[1], angle=s.min_angle_deg)
        if furthest[0] in _TOLERANCE_STAGES and s.tolerance_cm > 0:
            reason += (
                f" (checked with the unit up to {s.tolerance_cm:g} cm off its planned position, "
                "placement tolerance)"
            )
        return [], reason

    def _slot(self, unit: ExpandedUnit, rotation: Rotation, size: tuple[float, float, float],
              x: float, n_min: int, hold: Hold
              ) -> tuple[float, tuple[float, float], tuple[float, float]] | _Stage:  # fmt: skip
        """The slot's y and its centring anchors ``(y, z)`` at front ``x``, or the stage failed."""
        s = self._settings
        length, width, height = size
        t = s.tolerance_cm
        # ADR-0081: the unit may stand t off along the length, so the anchors lie t inside it.
        lo = x + s.margin_cm + TOLERANCE_CM / 2 + t
        hi = x + length - s.margin_cm - TOLERANCE_CM / 2 - t
        strong = [p for p in self._strong if lo <= p[1] <= hi]
        lefts = [p for p in strong if p[2] < self._half]
        rights = [p for p in strong if p[2] > self._half]
        if not lefts or not rights:
            return _Stage.NO_PAIR
        # The same pairing as the strap assignment (tlo_engine.strapping._column_straps): each
        # left point in order with the nearest free right point within half the offset.
        taken: set[int] = set()
        narrow = False
        pairs: list[tuple[_Anchor, _Anchor]] = []
        for left in lefts:
            near = [r for r in rights
                    if r[0] not in taken and abs(r[1] - left[1]) <= s.offset_cm / 2]  # fmt: skip
            if not near:
                continue
            right = min(near, key=lambda r: (abs(r[1] - left[1]), self._rank[r[0]]))
            if right[2] - left[2] < width + 2 * TOLERANCE_CM:
                narrow = True  # the unit is wider than the anchors: a leg would cross it
                continue
            taken.add(right[0])
            pairs.append((left, right))
        if not pairs:
            return _Stage.NARROW if narrow else _Stage.NO_PAIR
        if len(pairs) < n_min:
            return _Stage.FEW_PAIRS
        if length > s.two_strap_cm - TOLERANCE_CM:
            probe = Placed(unit.id, unit.article, rotation, (x, 0.0, 0.0), size,
                           unit.stop_sequence, len(hold.placed) + 1)  # fmt: skip
            gx = probe.centre_of_gravity()[0]
            xs = [(a[1] + b[1]) / 2 for a, b in pairs]
            if not (min(xs) < gx - TOLERANCE_CM - t and max(xs) > gx + TOLERANCE_CM + t):
                return _Stage.STRADDLE
        if height > self._roof_cm - s.clearance_cm - TOLERANCE_CM:
            return _Stage.ROOF  # too little room over it for a strap (ADR-0079 rule 10)
        middle = x + length / 2

        def nearness(pair: tuple[_Anchor, _Anchor]) -> tuple[float, float, int]:
            centre = (pair[0][1] + pair[1][1]) / 2
            return abs(centre - middle), centre, self._rank[pair[0][0]]

        left, right = min(pairs, key=nearness)
        raw = (left[2] + right[2]) / 2 - width / 2
        # Rounded to 0.1 cm towards the vehicle centreline (ADR-0080 section 2.3).
        if raw + width / 2 < self._half:
            y = ceil(round(raw * 10, 6)) / 10
        elif raw + width / 2 > self._half:
            y = floor(round(raw * 10, 6)) / 10
        else:
            y = round(raw, 1)
        low_y, high_y = hold.usable_low[1], hold.usable_high[1]
        y = min(max(y, low_y), high_y - width)
        left_run, right_run = y - left[2], right[2] - (y + width)
        # ADR-0081: the unit must stay within the anchors when placed t towards one, and each
        # leg is flattest with the unit t away from its anchor.
        if left_run - t <= 0 or right_run - t <= 0:
            return _Stage.OUTSIDE
        legs = (degrees(atan2(height - left[3], left_run + t)),
                degrees(atan2(height - right[3], right_run + t)))  # fmt: skip
        if min(legs) < s.min_angle_deg + ANGLE_MARGIN_DEG:
            return _Stage.LEGS
        return y, (left[2], left[3]), (right[2], right[3])


#: Why a unit got no strap slot, by the furthest stage (ADR-0080 section 7).
_REASONS: Final = {
    _Stage.FORWARD: "it would also tip forward or rearward",
    _Stage.NO_PAIR: "no pair of lashing points of at least the strap LC within its length",
    _Stage.NARROW: "its lashing points are closer together across than it is wide",
    _Stage.FEW_PAIRS: "fewer than {n} anchor pairs fit within its length",
    _Stage.STRADDLE: "no anchor pair on each side of its centre of gravity",
    _Stage.ROOF: "too little room between its top and the roof for a strap",
    _Stage.OUTSIDE: "it would stand outside its lashing points",
    _Stage.LEGS: "its legs would be flatter than {angle:g} degrees",
    _Stage.CLAMP: "its straps' clamp force exceeds what it takes on top",
    _Stage.SPACE: "the space above the leg lines is taken",
}

#: The stages the placement tolerance tightens: their reason names it (ADR-0081).
_TOLERANCE_STAGES: Final = frozenset({
    _Stage.NO_PAIR, _Stage.FEW_PAIRS, _Stage.STRADDLE, _Stage.OUTSIDE, _Stage.LEGS, _Stage.SPACE,
})  # fmt: skip


def listed_slots(plan: LoadPlan, settings: StrapSettings) -> dict[str, StrapSlot]:
    """The strap slots of a stored plan: its strapped columns (ADR-0080, CA-07).

    A recomputation keeps the units of a plan where they still hold. The floor unit of every
    column a listed strap is credited to stood in a slot (or, in a plan of P2.87, at a position
    its straps hold all the same): it keeps the relaxed rule of ADR-0079 and its reserved space.
    The centring pair is the listed strap nearest the unit's centre along its length; the clamp
    force counts every strap listed for it.

    Requirements: AR-04, AR-05.

    Args:
        plan: A stored plan with its straps.
        settings: The rule-set values of the straps.

    Returns:
        The slots by the id of their floor unit.
    """
    points = plan.vehicle.equipment.lashing_points
    placed = {p.unit_id: p for p in placed_from_plan(plan)}
    found: dict[str, StrapSlot] = {}
    for uid in sorted({s.credited_to for s in plan.straps}):
        unit = placed.get(uid)
        if unit is None or unit.low[2] > TOLERANCE_CM:
            continue
        straps = [s for s in plan.straps if s.credited_to == uid]
        middle = (unit.low[0] + unit.high[0]) / 2
        strap = min(straps, key=lambda s: (abs(s.x_cm - middle), s.x_cm, s.left_anchor))
        left, right = points[strap.left_anchor].position, points[strap.right_anchor].position
        found[uid] = StrapSlot(x0=unit.low[0], x1=unit.high[0], y0=unit.low[1], y1=unit.high[1],
                               top_z=unit.high[2], stop=unit.stop, left_y=left.y_cm,
                               left_z=left.z_cm, right_y=right.y_cm, right_z=right.z_cm,
                               clamp_kg=len(straps) * settings.clamp_n / G,
                               shift_cm=settings.tolerance_cm)  # fmt: skip
    return found
