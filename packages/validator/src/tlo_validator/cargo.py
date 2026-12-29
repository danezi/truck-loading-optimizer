"""Loading access, delivery order, dangerous goods, food separation, compatibility, temperature.

Requirements: ST-03, ST-05, LI-04, AD-01, AD-02, AD-04, CO-01, CO-02, TE-01, MA-08 (ADR-0016,
ADR-0061, ADR-0065, ADR-0067).

The validator re-checks the plan with its own code (ADR-0004):

- **Loading access (ST-03, ST-05).** At its loading rank, a unit has a free way in from an
  opening (rear, left, right or roof): nothing loaded before it is above it or in that
  corridor. Only the openings on the sides the list declares open at loading count, the rear
  only when it declares none (ADR-0067).
- **Delivery order (LI-04).** Stop 1 is unloaded first. A unit is blocked when a unit of a
  later stop is above it, or lies in every way out (corridor) to an opening open at its stop;
  a unit without any way out cannot be verified and is reported when a later stop is on
  board.
- **Mixed loading (AD-01).** Every pair of labelled dangerous-goods units against the tables of
  ADR 7.5.2.1 (by label) and 7.5.2.2 (class 1 by compatibility group), read from the
  versioned data of :mod:`tlo_domain.adr`. A cell allowed only under a note is accepted when
  the note's condition can be read from the data (1.4S; life-saving appliances; UN 0503 with
  UN 3268; the same UN number for groups L and N), otherwise reported for the safety adviser.
  Limited quantities only follow 7.5.2.4; excepted quantities are exempt.
- **Accessible (AD-04, MA-08).** Dangerous goods and chemicals, and units the customer requires
  to stay accessible, have nothing above them and one empty way out through a side open at
  loading and at every stop of the list's lines; the roof never counts, since an incident or
  a roadside inspection needs access without a crane. A unit that is both is reported once,
  under dangerous goods.
- **Loading direction (MA-08).** A face the customer names points the required way and a
  required travel axis lies along x, read from the recorded rotation with the validator's own
  matrix (never the canonical rotation).
- **Food (AD-02, ADR 7.5.4).** Goods of class or label 6.1 or 6.2, and class 9 goods with the
  UN numbers of 7.5.4, are kept at least 0.8 m (horizontal distance) from food-like goods
  (food, animal feed, pharmaceuticals, unknown contents), unless a wall of packages that are
  neither toxic nor food-like, or a forbidden bulkhead, fills the gap between them. Stacking is
  always reported. Since ADR table A (special provision CV28) is not in the data yet, every
  6.1 and 6.2 entry is treated as CV28: conservative.
- **Compatibility (CO-01, CO-02).** Content tags forbidden together, separated tags closer than
  their distance without a wall the rule allows, and "never above" pairs (shared definition of
  "a above b"); a pair already reported under ADR 7.5.4 is not reported twice.
- **Temperature (TE-01).** The band kept where a unit travels (its compartment, or the body)
  lies within the unit's range, and the vehicle's ATP class can reach it.

The shared definitions (corridor, wall, accessible, toxic, food-like, band) are in
``docs/algorithms.md``.
"""

from __future__ import annotations

import re
from bisect import bisect_left
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from math import hypot, inf
from typing import Final, Literal, NamedTuple, cast

from tlo_domain.adr import AdrTables
from tlo_domain.article import AdrClass, Article, DangerousGoods
from tlo_domain.compatibility import (
    CompatibilityData,
    PairCheck,
    Relation,
    Tag,
    effective_handling,
    tags_of,
)
from tlo_domain.load_list import OpeningSide
from tlo_domain.plan import LoadPlan, Severity, Violation, ViolationCode
from tlo_domain.rules import RuleSet
from tlo_domain.vehicle import Vehicle, Wall, Zone, ZoneKind

from tlo_validator.compartments import BULKHEAD_PREFIX, with_compartments
from tlo_validator.ergonomics import carried_by_hand
from tlo_validator.geometry import TOLERANCE_CM, Extent, extents, on_sides, passes_an_opening
from tlo_validator.reach import fork_reach_cm, lane_cm, rear_lane_free, standing_depth_cm

__all__ = ["Way", "check_cargo", "horizontal_distance_cm", "ways_in"]

#: Tags that ADR 7.5.4 protects: foodstuffs, other consumables (pharmaceuticals), animal feed,
#: and contents that could be any of them.
_FOOD_TAGS: Final = frozenset({Tag.FOOD, Tag.ANIMAL_FEED, Tag.PHARMACEUTICAL, Tag.UNKNOWN_CONTENTS})

#: Zones that act as a solid partition (ADR 7.5.4 (a)).
_PARTITIONS: Final = frozenset({ZoneKind.BULKHEAD, ZoneKind.MOVABLE_BULKHEAD})

_CLASS_1_CODE: Final = re.compile(r"^1\.([1-6])([A-HJKLNS])$")


def _error(code: ViolationCode, message: str, unit_ids: Iterable[str]) -> Violation:
    return Violation.model_validate({"code": code, "severity": Severity.ERROR,
                                     "message": message, "unit_ids": tuple(unit_ids)})  # fmt: skip


#: Placed axis and sign of the outward normal for each direction of the vehicle frame (MA-08).
_DIRECTIONS: Final = {"rear": (0, 1), "front": (0, -1), "left": (1, -1), "right": (1, 1)}

#: Index of an own axis in the rotation matrix columns.
_AXIS: Final = {"L": 0, "W": 1, "H": 2}


@dataclass(frozen=True)
class _Unit:
    """A placed unit with what the checks need."""

    box: Extent
    article: Article
    stop: int | None
    stop_id: str | None

    @property
    def id(self) -> str:
        return self.box.label


def _units(plan: LoadPlan) -> list[_Unit]:
    result = []
    for box in extents(plan):
        unit = plan.unit(box.label)
        result.append(_Unit(box, unit.article, unit.stop_sequence, unit.stop_id))
    return result


def _overlap(a: Extent, b: Extent, axis: int) -> bool:
    return min(a.high[axis], b.high[axis]) - max(a.low[axis], b.low[axis]) > TOLERANCE_CM


def _above(upper: Extent, lower: Extent) -> bool:
    """Shared definition "a above b" (docs/algorithms.md)."""
    return (upper.low[2] >= lower.high[2] - TOLERANCE_CM and _overlap(upper, lower, 0)
            and _overlap(upper, lower, 1))  # fmt: skip


def horizontal_distance_cm(a: Extent, b: Extent) -> float:
    """Shortest horizontal distance between two boxes (cm); 0 when their footprints touch."""
    dx = max(0.0, a.low[0] - b.high[0], b.low[0] - a.high[0])
    dy = max(0.0, a.low[1] - b.high[1], b.low[1] - a.high[1])
    return hypot(dx, dy)


# --- delivery order (LI-04) -----------------------------------------------------------------


def _rear_spans(unit: Extent, vehicle: Vehicle, sides: Collection[OpeningSide]
                ) -> list[tuple[float, float]]:  # fmt: skip
    """The y-spans of the rear openings on ``sides`` the unit's placed size passes."""
    short = min(unit.high[0] - unit.low[0], unit.high[1] - unit.low[1])
    tall = unit.high[2] - unit.low[2]
    walls, _ = on_sides(vehicle, sides)
    return [(o.offset_cm, o.offset_cm + o.width_cm) for o in walls
            if o.wall is Wall.REAR and tall <= o.height_cm + TOLERANCE_CM
            and short <= o.width_cm + TOLERANCE_CM]  # fmt: skip


def _corridors(unit: Extent, plan: LoadPlan, sides: Collection[OpeningSide], *, by_hand: bool,
               rules: RuleSet | None, roof: bool = True) -> list[tuple[str, Extent]]:  # fmt: skip
    """The ways in and out of a unit, as boxes swept from it to an opening (shared definition).

    Rear, moved with equipment: when the unit passes a rear opening and lies below its top
    (the raised mast passes under its frame), from its back face to the end of the body across
    its own width, from the floor up to its top. Rear, carried by hand: the straight corridor at
    its own height, used to name blockers; the lane model decides whether the way is free
    (:func:`_free`, ADR-0068).
    Side: from the unit's side face to that wall, when the unit lies within the opening's span
    along x and between its sill and its top, and within reach of the wall: a loader's reach
    by hand, the forks' side reach otherwise (ADR-0068). Top: from its top to the roof, when its
    footprint lies within a roof opening (ADR-0061).

    Args:
        unit: The placed box.
        plan: The plan (vehicle, declared fork reach).
        sides: The sides open where the unit goes in or out (ADR-0067); other openings do not
            count.
        by_hand: Whether people carry the unit in (manual kind, light enough; ADR-0060).
        rules: The rule set (shoulder band limit); ``None`` uses the defaults.
        roof: Whether the roof way counts (not for AD-04).
    """
    vehicle = plan.vehicle
    length, width, height = vehicle.interior.as_tuple()
    (x0, y0, z0), (x1, y1, z1) = unit.low, unit.high
    short = min(x1 - x0, y1 - y0)
    walls, roofs = on_sides(vehicle, sides)
    result = []
    if by_hand:
        if _rear_spans(unit, vehicle, sides):
            # The straight corridor names the blockers; the lane model decides (_free).
            result.append(("rear", Extent("rear", (x1, y0, z0), (max(length, x1), y1, z1))))
        reach = standing_depth_cm(y1 - y0, z0, z1 - z0, plan.unit(unit.label).article, rules)
        reach += TOLERANCE_CM
        within = {Wall.LEFT: y0 <= reach, Wall.RIGHT: width - y1 <= reach}
    else:
        if any(o.wall is Wall.REAR and z1 - z0 <= o.height_cm + TOLERANCE_CM
               and short <= o.width_cm + TOLERANCE_CM
               and z1 <= o.sill_cm + o.height_cm + TOLERANCE_CM for o in walls):  # fmt: skip
            result.append(("rear", Extent("rear", (x1, y0, 0.0), (max(length, x1), y1, z1))))
        forks = fork_reach_cm(plan.load_list.fork_side_reach_cm) + TOLERANCE_CM
        within = {Wall.LEFT: y1 <= forks, Wall.RIGHT: width - y0 <= forks}
    for wall, low, high in ((Wall.LEFT, (x0, 0.0, z0), (x1, y0, z1)),
                            (Wall.RIGHT, (x0, y1, z0), (x1, max(width, y1), z1))):  # fmt: skip
        fits = within[wall] and any(
            o.wall is wall
            and x0 >= o.offset_cm - TOLERANCE_CM
            and x1 <= o.offset_cm + o.width_cm + TOLERANCE_CM
            and z0 >= o.sill_cm - TOLERANCE_CM
            and z1 <= o.sill_cm + o.height_cm + TOLERANCE_CM
            for o in walls
        )
        if fits:
            result.append((wall.value, Extent(wall.value, low, high)))
    within_roof = any(
        x0 >= r.offset_x_cm - TOLERANCE_CM
        and x1 <= r.offset_x_cm + r.length_cm + TOLERANCE_CM
        and y0 >= r.offset_y_cm - TOLERANCE_CM
        and y1 <= r.offset_y_cm + r.width_cm + TOLERANCE_CM
        for r in roofs
    )
    if roof and within_roof:
        result.append(("top", Extent("top", (x0, y0, z1), (x1, y1, max(height, z1)))))
    return result


def _free(name: str, corridor: Extent, unit: Extent, article: Article, plan: LoadPlan,
          sides: Collection[OpeningSide], blockers: Iterable[Extent], *, by_hand: bool,
          rules: RuleSet | None, access: bool = False) -> bool:  # fmt: skip
    """True if a way is clear of the blockers: the lane model for the rear by hand (ADR-0068).

    For ``access`` (AD-04, MA-08) a unit held above the floor counts only by its straight
    corridor to the rear doors, within a rear opening's span: never held at reach and shifted.
    """
    if name == "rear" and by_hand and access and unit.low[2] > TOLERANCE_CM:
        return (any(a - 2 * TOLERANCE_CM <= unit.low[1] and unit.high[1] <= b + 2 * TOLERANCE_CM
                    for a, b in _rear_spans(unit, plan.vehicle, sides))
                and not any(corridor.overlaps(o) for o in blockers))  # fmt: skip
    if name == "rear" and by_hand:
        return rear_lane_free(
            unit, blockers, plan.vehicle.interior.as_tuple(),
            _rear_spans(unit, plan.vehicle, sides),
            standing_depth_cm(unit.high[0] - unit.low[0], unit.low[2],
                              unit.high[2] - unit.low[2], article, rules),
            lane_cm(unit.high[1] - unit.low[1], article, rules))  # fmt: skip
    return not any(corridor.overlaps(o) for o in blockers)


def _blockers(corridors: Iterable[tuple[str, Extent]], unit: Extent, others: list[Extent],
              length: float) -> list[str]:  # fmt: skip
    """The labels to name for a unit without a free way.

    Those in its corridors, else every box between it and the doors (a lane closed beside the
    unit, ADR-0068).
    """
    named = sorted({b for _, c in corridors for b in _in(c, others)})
    if named:
        return named
    region = Extent("behind", (unit.high[0], -1e9, -1e9), (max(length, unit.high[0]), 1e9, 1e9))
    return sorted(_in(region, others))


def _in(corridor: Extent, others: Iterable[Extent]) -> list[str]:
    """Labels of the boxes that share a volume with a corridor (strict overlap, > t)."""
    return [o.label for o in others if all(_overlap(corridor, o, i) for i in range(3))]


# --- loading access (ST-03, ST-05) ----------------------------------------------------------


#: A way in or out of a unit, in the fixed order of ``ways_in`` (ADR-0061).
Way = Literal["rear", "left", "right", "top"]

#: Unit identifiers a message names before "and N more": a message stays within its 1000
#: characters however many units block (T17); ``unit_ids`` keeps them all.
_NAMED: Final = 5

_SLAB_CM: Final = 50.0


def _named(ids: Iterable[str]) -> str:
    """Up to :data:`_NAMED` identifiers, then how many more."""
    listed = list(ids)
    shown = ", ".join(listed[:_NAMED])
    rest = len(listed) - _NAMED
    return f"{shown} and {rest} more" if rest > 0 else shown


class _Slabs:
    """Boxes bucketed in slabs along x: a query returns every box whose x range meets it.

    The answer is a superset; callers still run the exact test, so the result is the same as a
    scan of every box, in less time (T17, OP-01).
    """

    def __init__(self) -> None:
        self._slabs: dict[int, list[Extent]] = {}

    def _keys(self, x0: float, x1: float) -> range:
        return range(int((x0 - TOLERANCE_CM) // _SLAB_CM), int((x1 + TOLERANCE_CM) // _SLAB_CM) + 1)

    def add(self, box: Extent) -> None:
        for key in self._keys(box.low[0], box.high[0]):
            self._slabs.setdefault(key, []).append(box)

    def near(self, x0: float, x1: float) -> list[Extent]:
        found: dict[int, Extent] = {}
        for key in self._keys(x0, x1):
            for box in self._slabs.get(key, ()):
                found.setdefault(id(box), box)
        return list(found.values())


@dataclass(frozen=True)
class _Access:
    """What one pass over the loading ranks found for a unit (ADR-0061)."""

    rank: int
    unit: _Unit
    on_top: tuple[str, ...]
    corridors: tuple[tuple[str, Extent], ...]
    free: tuple[Way, ...]
    #: The units loaded before it, for naming the blockers of a unit without a free way.
    earlier: tuple[Extent, ...]


def _bulkheads(plan: LoadPlan) -> list[tuple[Extent, float]]:
    """Each movable bulkhead's slab and the x from which a unit lies behind it (ADR-0062)."""
    layout = plan.vehicle.multi_temperature
    if layout is None or not plan.bulkhead_positions_cm:
        return []
    _, width, height = plan.vehicle.interior.as_tuple()
    result = []
    for bulkhead, x in zip(layout.bulkheads, plan.bulkhead_positions_cm, strict=True):
        back = x + bulkhead.thickness_cm
        result.append((Extent(BULKHEAD_PREFIX + bulkhead.label, (x, 0.0, 0.0),
                              (back, width, height)), back))  # fmt: skip
    return result


def _active(bulkheads: list[tuple[Extent, float]], boxes: Iterable[Extent]) -> list[Extent]:
    """The bulkheads that are obstacles for a set of units (ADR-0062 section 4).

    A bulkhead is set before the first unit behind it is loaded and cannot be opened while a
    unit stays behind it: it blocks a set as soon as one unit of the set lies behind it.
    """
    if not bulkheads:
        return []
    return _set_by(bulkheads, max((b.low[0] for b in boxes), default=-inf))


def _set_by(bulkheads: list[tuple[Extent, float]], deepest: float) -> list[Extent]:
    """The bulkheads set once a unit starting at ``deepest`` (low x) is on board."""
    return [slab for slab, back in bulkheads if deepest >= back - TOLERANCE_CM]


def _units_only(labels: Iterable[str]) -> list[str]:
    """The unit identifiers among blocker labels (a bulkhead is named, never listed)."""
    return [label for label in labels if not label.startswith(BULKHEAD_PREFIX)]


def _access(plan: LoadPlan, units: list[_Unit], rules: RuleSet | None) -> list[_Access]:
    """One pass over the units in loading order: who is above, which ways are free."""
    ranks = {p.unit_id: p.loading_rank for p in plan.placements}
    ordered = sorted(((ranks[u.id], u) for u in units), key=lambda pair: (pair[0], pair[1].id))
    slabs = _Slabs()
    bulkheads = _bulkheads(plan)
    loading = plan.load_list.sides_at_loading()
    deepest = -inf  # Low x of the loaded unit nearest the doors: a running maximum.
    result = []
    for rank, unit in ordered:
        box = unit.box
        on_top = tuple(sorted(o.label for o in slabs.near(box.low[0], box.high[0])
                              if _above(o, box)))  # fmt: skip
        by_hand = carried_by_hand(unit.article, rules)
        corridors = tuple(_corridors(box, plan, loading, by_hand=by_hand, rules=rules))
        set_bulkheads = _set_by(bulkheads, deepest) if bulkheads else []
        free: tuple[Way, ...] = ()
        if not on_top:
            free = tuple(
                cast("Way", name) for name, c in corridors
                if _free(name, c, box, unit.article, plan, loading,
                         [*slabs.near(c.low[0], c.high[0]), *set_bulkheads],
                         by_hand=by_hand, rules=rules)
            )  # fmt: skip
        earlier: tuple[Extent, ...] = ()
        if not free:
            earlier = (*slabs.near(0.0, plan.vehicle.interior.length_cm), *set_bulkheads)
        result.append(_Access(rank, unit, on_top, corridors, free, earlier))
        slabs.add(box)
        deepest = max(deepest, box.low[0])
    return result


@with_compartments
def ways_in(plan: LoadPlan, rules: RuleSet | None = None) -> Mapping[str, tuple[Way, ...]]:
    """The free ways in of every placed unit at its loading rank (ST-05, ADR-0061).

    A way is free when no unit loaded before it is above the unit or in that corridor; only
    the openings on the sides open at loading count (ADR-0067).

    Args:
        plan: The plan to read.
        rules: The combined rule set; its manual handling reference decides which units are
            carried by hand. Without it only units up to 15 kg are.

    Returns:
        Per unit identifier, its free ways in the fixed order ``rear``, ``left``, ``right``,
        ``top``; empty when none is free.
    """
    return {a.unit.id: a.free for a in _access(plan, _units(plan), rules)}


def _check_loading_access(plan: LoadPlan, units: list[_Unit], rules: RuleSet | None
                          ) -> list[Violation]:  # fmt: skip
    """Every unit has a free way in at its loading rank (ST-03, ST-05).

    A unit that passes no opening at all is left to the door check (no double report).
    """
    found = []
    for a in _access(plan, units, rules):
        box = a.unit.box
        size = (box.high[0] - box.low[0], box.high[1] - box.low[1], box.high[2] - box.low[2])
        if a.free or not passes_an_opening(size, plan.vehicle, plan.load_list.sides_at_loading()):
            continue
        blocked = _blockers(a.corridors, box, list(a.earlier), plan.vehicle.interior.length_cm)
        if a.on_top:
            verb = "is" if len(a.on_top) == 1 else "are"
            reason = f"{_named(a.on_top)} placed earlier {verb} above it"
        elif a.corridors:
            ways = ", ".join(name for name, _ in a.corridors)
            # A bulkhead is not placed but set: name it apart from the units (ADR-0062).
            when = ("placed or set earlier" if len(_units_only(blocked)) != len(blocked)
                    else "placed earlier")  # fmt: skip
            reason = f"every way in ({ways}) is blocked by {_named(blocked)} {when}"
        else:
            reason = "no opening lets it in at its place"
        ids = sorted({*a.on_top, *_units_only(blocked)})
        found.append(_error(ViolationCode.LOADING_ACCESS,
                            f"{a.unit.id} cannot be loaded at step {a.rank}: {reason} "
                            "(ST-03, ST-05)", (a.unit.id, *ids)))  # fmt: skip
    return found


def _check_delivery_order(plan: LoadPlan, units: list[_Unit], rules: RuleSet | None
                          ) -> list[Violation]:  # fmt: skip
    """No unit of a later stop above or in every way out of a unit (LI-04).

    Units without a stop stay on board to the end: they can block others, never be blocked.
    A unit without any way out (no rear opening and not within a side opening) cannot be
    verified and is reported when a later stop is on board (conservative).
    """
    found = []
    bulkheads = _bulkheads(plan)
    for unit in units:
        if unit.stop is None:
            continue
        later = [u.box for u in units if u.stop is None or u.stop > unit.stop]
        on_top = sorted(o.label for o in later if _above(o, unit.box))
        later = [*later, *_active(bulkheads, later)]
        if on_top:
            found.append(_error(ViolationCode.DELIVERY_ORDER,
                                f"{unit.id} (stop {unit.stop_id}) is under {_named(on_top)} "
                                "of later stops", (unit.id, *on_top)))  # fmt: skip
            continue
        # Unloaded through the sides open at its own stop (ADR-0067).
        # A unit with a stop sequence has a stop id; the rear only is the narrowest set.
        sides = (plan.load_list.sides_at_stop(unit.stop_id) if unit.stop_id is not None
                 else (OpeningSide.REAR,))  # fmt: skip
        by_hand = carried_by_hand(unit.article, rules)
        corridors = _corridors(unit.box, plan, sides, by_hand=by_hand, rules=rules)
        if not corridors:
            if later:
                found.append(_error(ViolationCode.DELIVERY_ORDER,
                                    f"{unit.id} (stop {unit.stop_id}) has no way out to an "
                                    "opening: the delivery order cannot be verified",
                                    (unit.id,)))  # fmt: skip
            continue
        if any(_free(name, c, unit.box, unit.article, plan, sides, later, by_hand=by_hand,
                     rules=rules) for name, c in corridors):  # fmt: skip
            continue
        closed = _blockers(corridors, unit.box, later, plan.vehicle.interior.length_cm)
        found.append(
            _error(
                ViolationCode.DELIVERY_ORDER,
                f"{unit.id} (stop {unit.stop_id}) cannot be unloaded: blocked by "
                f"{_named(closed)} of later stops",
                (unit.id, *_units_only(closed)),
            )
        )
    return found


def _check_accessible(plan: LoadPlan, units: list[_Unit], data: CompatibilityData,
                      rules: RuleSet | None) -> list[Violation]:  # fmt: skip
    """Units to keep accessible can be removed first (AD-04, MA-08).

    Project rule (ADR-0016): nothing is above the unit, and at least one way out holds no unit
    at all, whatever its stop. Nothing above also means it is never under a heavy load. The
    units are dangerous goods and chemicals (``dangerous_goods``) and units the customer
    requires accessible (``customer_access``, ADR-0065); a unit that is both is reported once,
    under dangerous goods, naming both requirements. Only the sides open at loading and at
    every stop of the list's lines count (ADR-0067): an incident can happen anywhere on the
    tour. Unloading only removes units, so a unit accessible at departure through such a side
    stays accessible for the whole trip.
    """
    found = []
    boxes = [u.box for u in units]
    everywhere = set(plan.load_list.sides_at_loading())
    for stop_id in sorted({line.stop_id for line in plan.load_list.lines
                           if line.stop_id is not None}):  # fmt: skip
        everywhere &= set(plan.load_list.sides_at_stop(stop_id))
    for unit in units:
        hazardous = effective_handling(unit.article, data).handling.accessible
        wanted = plan.unit(unit.id).customer_requirements
        customer = wanted is not None and wanted.accessible
        if not (hazardous or customer):
            continue
        code = ViolationCode.DANGEROUS_GOODS if hazardous else ViolationCode.CUSTOMER_ACCESS
        cited = ", ".join(r for r, on in (("AD-04", hazardous), ("MA-08", customer)) if on)
        others = [b for b in boxes if b.label != unit.id]
        on_top = sorted(o.label for o in others if _above(o, unit.box))
        others = [*others, *_active(_bulkheads(plan), others)]
        # The roof never counts: an incident needs access without a crane (ADR-0061).
        by_hand = carried_by_hand(unit.article, rules)
        corridors = _corridors(unit.box, plan, everywhere, by_hand=by_hand, rules=rules,
                               roof=False)  # fmt: skip
        free = any(_free(name, c, unit.box, unit.article, plan, everywhere, others,
                         by_hand=by_hand, rules=rules, access=True)
                   for name, c in corridors)  # fmt: skip
        if on_top:
            found.append(
                _error(
                    code,
                    f"{unit.id} must stay accessible and never under a load, but "
                    f"{', '.join(on_top)} is above it ({cited})",
                    (unit.id, *on_top),
                )
            )
        elif not corridors:
            found.append(_error(code, f"{unit.id} must stay accessible but has no way out to "
                                "a rear or side opening usable at loading and at every stop "
                                f"({cited})", (unit.id,)))  # fmt: skip
        elif not free:
            found.append(_error(code, f"{unit.id} must stay accessible: every way out to an "
                                f"opening is blocked by other units ({cited})",
                                (unit.id,)))  # fmt: skip
    return found


def _check_direction(plan: LoadPlan) -> list[Violation]:
    """The loading direction a customer requires (MA-08, ADR-0065).

    From the recorded rotation's matrix R (placed = R · own): the own axis i of a face ``±A``
    lies along the placed axis j with ``R[j][i] != 0``; its outward normal points the sign of
    ``R[j][i]`` times the face's sign along j. A travel axis must be the one with ``R[0][i]``
    not zero.
    """
    found = []
    for placement in sorted(plan.placements, key=lambda p: p.unit_id):
        wanted = plan.unit(placement.unit_id).customer_requirements
        if wanted is None or not wanted.directed:
            continue
        matrix = placement.rotation.matrix
        problems = []
        if wanted.travel_axis is not None:
            column = _AXIS[wanted.travel_axis.value]
            if matrix[0][column] == 0:
                problems.append(f"its {wanted.travel_axis.value} axis does not lie along the "
                                "direction of travel")  # fmt: skip
        if wanted.facing is not None:
            face = wanted.facing.face.value
            column = _AXIS[face[1]]
            row = next(j for j in range(3) if matrix[j][column] != 0)
            normal = (row, matrix[row][column] * (1 if face[0] == "+" else -1))
            if normal != _DIRECTIONS[wanted.facing.toward.value]:
                problems.append(f"its face {face} does not point {wanted.facing.toward.value}")
        if problems:
            found.append(_error(ViolationCode.LOADING_DIRECTION,
                                f"{placement.unit_id} is loaded as {placement.rotation.value}: "
                                f"{' and '.join(problems)} as the customer requires (MA-08)",
                                (placement.unit_id,)))  # fmt: skip
    return found


# --- dangerous goods: mixed loading (AD-01) -------------------------------------------------


def _label_keys(goods: DangerousGoods) -> tuple[str, ...]:
    """Row keys of the 7.5.2.1 table for the labels of a unit."""
    labels = set(goods.labels)
    keys: list[str] = []
    for combined in ("4.1", "5.2"):
        if goods.labels[0] == combined and "1" in labels:
            keys.append(f"{combined}+1")
            labels -= {combined, "1"}
    for label in sorted(labels):
        if label.startswith("2."):
            keys.append("2")
        elif label.startswith("7"):
            keys.append("7")
        elif label in ("9", "9A"):
            keys.append("9")
        else:
            keys.append(label)
    return tuple(dict.fromkeys(keys))


def _group(goods: DangerousGoods) -> str | None:
    """Compatibility group of a class 1 unit from its classification code, e.g. ``1.4S``."""
    code = goods.classification_code
    match = _CLASS_1_CODE.match(code) if code is not None else None
    return match.group(2) if match else None


_CLASS_1_KEYS: Final = frozenset({"1", "1.4", "1.5", "1.6"})


def _note_holds(note: str, first: tuple[str, DangerousGoods], second: tuple[str, DangerousGoods],
                tables: AdrTables) -> bool:  # fmt: skip
    """True if the condition of a 7.5.2.1 note can be read from the data and holds."""
    pairs = (first, second), (second, first)
    if note == "a":
        return any(k == "1.4" and _group(g) == "S" for (k, g), _ in pairs)
    if note == "b":
        return any(k in _CLASS_1_KEYS and o_k == "9"
                   and o_g.un_number in tables.life_saving_appliances_un
                   for (k, _), (o_k, o_g) in pairs)  # fmt: skip
    if note == "c":
        return {first[1].un_number, second[1].un_number} == set(tables.note_c_un)
    return False  # note d needs the whole load treated as class 1: for the safety adviser


def _class_1_pair(first: DangerousGoods, second: DangerousGoods, tables: AdrTables
                  ) -> str | None:  # fmt: skip
    """Why two class 1 units may not travel together (7.5.2.2), or ``None``."""
    a, b = _group(first), _group(second)
    if a is None or b is None:
        return "the compatibility group is unknown (classification code such as 1.4S needed)"
    cell = tables.group_cell(a, b)
    if cell is None:
        return f"compatibility groups {a} and {b} are prohibited together (ADR 7.5.2.2)"
    if cell == "X" or "c" in cell:
        return None
    if cell in ("d", "b") and first.un_number == second.un_number:
        return None
    return (f"compatibility groups {a} and {b} are allowed only under note {cell} of ADR "
            "7.5.2.2, which needs the safety adviser")  # fmt: skip


def _mixed_pair(first: DangerousGoods, second: DangerousGoods, tables: AdrTables) -> str | None:
    """Why two labelled units may not travel together (7.5.2.1, 7.5.2.2), or ``None``."""
    for k1 in _label_keys(first):
        for k2 in _label_keys(second):
            if k1 in _CLASS_1_KEYS and k2 in _CLASS_1_KEYS:
                reason = _class_1_pair(first, second, tables)
            else:
                cell = tables.cell(k1, k2)
                if cell is None:
                    reason = f"labels {k1} and {k2} are prohibited together (ADR 7.5.2.1)"
                elif cell == "X" or any(_note_holds(n, (k1, first), (k2, second), tables)
                                        for n in cell):  # fmt: skip
                    reason = None
                else:
                    reason = (f"labels {k1} and {k2} are allowed only under note "
                              f"{', '.join(cell)} of ADR 7.5.2.1, whose condition is not met or "
                              "needs the safety adviser")  # fmt: skip
            if reason is not None:
                return reason
    return None


def _class_1_label_mismatch(goods: DangerousGoods) -> str | None:
    """Why the classification code of a class 1 unit does not fit its primary label."""
    code = goods.classification_code
    match = _CLASS_1_CODE.match(code) if code is not None else None
    if match is None:
        return "the classification code (division and compatibility group, e.g. 1.4S) is unknown"
    division = match.group(1)
    expected = "1" if division in "123" else f"1.{division}"
    if goods.labels[0] != expected:
        return f"classification code {code} needs the primary label {expected}"
    return None


def _check_mixed_loading(units: list[_Unit], tables: AdrTables) -> list[Violation]:
    found = []
    labelled: list[tuple[_Unit, DangerousGoods]] = []
    limited: list[tuple[_Unit, DangerousGoods]] = []
    explosives: list[tuple[_Unit, DangerousGoods]] = []
    for unit in units:
        goods = unit.article.dangerous_goods
        if goods is None or goods.excepted_quantity:
            continue
        if goods.limited_quantity:
            limited.append((unit, goods))
            continue
        if not goods.labels:
            found.append(_error(ViolationCode.DANGEROUS_GOODS,
                                f"{unit.id} (UN {goods.un_number}): mixed loading cannot be "
                                "checked: its danger labels are unknown", (unit.id,)))  # fmt: skip
            continue
        if goods.adr_class is AdrClass.CLASS_1:
            mismatch = _class_1_label_mismatch(goods)
            if mismatch is not None:
                found.append(_error(ViolationCode.DANGEROUS_GOODS,
                                    f"{unit.id} (UN {goods.un_number}): mixed loading cannot be "
                                    f"checked: {mismatch}", (unit.id,)))  # fmt: skip
                continue
            explosives.append((unit, goods))
        labelled.append((unit, goods))
    for i, (first_unit, first) in enumerate(labelled):
        for second_unit, second in labelled[i + 1 :]:
            reason = _mixed_pair(first, second, tables)
            if reason is not None:
                found.append(_error(ViolationCode.DANGEROUS_GOODS,
                                    f"{first_unit.id} (UN {first.un_number}) and {second_unit.id} "
                                    f"(UN {second.un_number}): {reason}",
                                    (first_unit.id, second_unit.id)))  # fmt: skip
    allowed = set(tables.limited_quantity_explosives_allowed_un)
    for unit, goods in limited:
        for other, explosive in explosives:
            division_1_4 = "1.4" in explosive.labels
            if not division_1_4 and explosive.un_number not in allowed:
                found.append(_error(ViolationCode.DANGEROUS_GOODS,
                                    f"{unit.id} (limited quantity, UN {goods.un_number}) may not "
                                    f"travel with the explosives {other.id} (UN "
                                    f"{explosive.un_number}) (ADR 7.5.2.4)",
                                    (unit.id, other.id)))  # fmt: skip
    return found


# --- separation: food (AD-02) and compatibility (CO-01, CO-02) ------------------------------


def _wall_covers(first: Extent, second: Extent, walls: list[Extent]) -> bool:
    """True if boxes strictly between two units fill the gap across their width and height.

    Shared definition (ADR-0016): the units are apart along x or y; a wall box counts when it
    lies wholly inside the gap along that axis. Together, the wall boxes must cover the union of
    both units' extents on the other horizontal axis, from the lower bottom to the higher top.
    Staggered boxes leaving a diagonal line of sight are accepted (known limit).
    """
    bottom = min(first.low[2], second.low[2])
    top = max(first.high[2], second.high[2])
    for axis, across in ((0, 1), (1, 0)):
        if first.high[axis] <= second.low[axis] + TOLERANCE_CM:
            start, end = first.high[axis], second.low[axis]
        elif second.high[axis] <= first.low[axis] + TOLERANCE_CM:
            start, end = second.high[axis], first.low[axis]
        else:
            continue
        low = min(first.low[across], second.low[across])
        high = max(first.high[across], second.high[across])
        rects = []
        for w in walls:
            if w.low[axis] < start - TOLERANCE_CM or w.high[axis] > end + TOLERANCE_CM:
                continue
            rect = (max(w.low[across], low), min(w.high[across], high),
                    max(w.low[2], bottom), min(w.high[2], top))  # fmt: skip
            if rect[1] > rect[0] and rect[3] > rect[2]:
                rects.append(rect)
        if rects and _covers(rects, (low, high, bottom, top)):
            return True
    return False


def _covers(rects: list[tuple[float, float, float, float]],
            target: tuple[float, float, float, float]) -> bool:  # fmt: skip
    """True if rectangles (x0, x1, y0, y1), each grown by the tolerance, cover ``target``.

    Growing by t on every side makes the rule "short by at most t" per length, as everywhere
    else (docs/algorithms.md). The compressed grid is painted once per rectangle and the first
    uncovered cell stops the search.
    """
    t = TOLERANCE_CM
    grown = [(r[0] - t, r[1] + t, r[2] - t, r[3] + t) for r in rects]
    xs = sorted({target[0], target[1], *(v for r in grown for v in r[:2]
                                         if target[0] < v < target[1])})  # fmt: skip
    ys = sorted({target[2], target[3], *(v for r in grown for v in r[2:]
                                         if target[2] < v < target[3])})  # fmt: skip
    covered = [[False] * (len(ys) - 1) for _ in range(len(xs) - 1)]
    for x0, x1, y0, y1 in grown:
        for i in range(bisect_left(xs, x0), len(xs) - 1):
            if xs[i] >= x1:
                break
            if xs[i + 1] <= x0:
                continue
            row = covered[i]
            for j in range(bisect_left(ys, y0), len(ys) - 1):
                if ys[j] >= y1:
                    break
                if ys[j + 1] > y0:
                    row[j] = True
    return all(all(row) for row in covered)


def _partitions(zones: Iterable[Zone]) -> list[Extent]:
    """Solid partitions: forbidden bulkhead zones (ADR 7.5.4 (a))."""
    return [Extent(z.label, z.region.origin.as_tuple(), z.region.max_corner_cm)
            for z in zones if z.kind in _PARTITIONS and z.forbidden]  # fmt: skip


def _toxic_for_food(goods: DangerousGoods | None, tables: AdrTables) -> bool:
    """True if ADR 7.5.4 keeps the goods apart from food.

    Class or any label 6.1 or 6.2, or class 9 with a listed UN number; limited and excepted
    quantities too (project rule, ADR-0016).
    """
    if goods is None:
        return False
    toxic = set(tables.food_toxic_labels)
    if goods.adr_class.value in toxic or toxic & set(goods.labels):
        return True
    return goods.adr_class is AdrClass.CLASS_9 and goods.un_number in tables.food_class_9_un


def _is_food(article: Article) -> bool:
    """Food, animal feed, other consumables (pharmaceuticals) or contents that could be any."""
    return article.dangerous_goods is None and bool(_FOOD_TAGS & set(tags_of(article)))


def _check_food(plan: LoadPlan, units: list[_Unit], tables: AdrTables) -> list[Violation]:
    """ADR 7.5.4: 0.8 m, a partition, or unlabelled packages between toxic goods and food."""
    found: list[Violation] = []
    toxic = [u for u in units if _toxic_for_food(u.article.dangerous_goods, tables)]
    food = [u for u in units if _is_food(u.article)]
    if not toxic or not food:
        return found
    partitions = _partitions(plan.vehicle.zones)
    neutral = [u.box for u in units
               if not _toxic_for_food(u.article.dangerous_goods, tables)
               and not _is_food(u.article)]  # fmt: skip
    minimum = tables.food_min_distance_cm
    for t in toxic:
        for f in food:
            distance = horizontal_distance_cm(t.box, f.box)
            if distance >= minimum - TOLERANCE_CM:
                continue
            if distance > 0 and _wall_covers(t.box, f.box, partitions + neutral):
                continue
            goods = t.article.dangerous_goods
            un = goods.un_number if goods is not None else "?"
            found.append(_error(ViolationCode.FOOD_SEPARATION,
                                f"{t.id} (UN {un}) is {distance:.0f} cm from the food-like "
                                f"{f.id}: ADR 7.5.4 needs {minimum:g} cm, a partition or "
                                "unlabelled packages in between", (t.id, f.id)))  # fmt: skip
    return found


def _check_compatibility(plan: LoadPlan, units: list[_Unit], data: CompatibilityData,
                         reported: set[frozenset[str]]) -> list[Violation]:  # fmt: skip
    """Forbidden, separated and "never above" pairs of content tags (CO-01, CO-02).

    A wall of units counts for a separated pair only when its rules allow it; the wall units
    then share no tag with either unit (stricter than ADR 7.5.4 (b), which accepts any package
    not labelled 6.1, 6.2 or a listed class 9). Pairs already reported by the ADR 7.5.4 check
    are not reported twice.
    """
    found = []
    partitions = _partitions(plan.vehicle.zones)
    ordered = {u.id: tags_of(u.article) for u in units}
    tags = {name: set(value) for name, value in ordered.items()}
    # The rules depend only on the tags, so each pair of tag sets is looked up once.
    cache: dict[tuple[tuple[Tag, ...], tuple[Tag, ...]], PairCheck] = {}
    for i, first in enumerate(units):
        for second in units[i + 1 :]:
            key = (ordered[first.id], ordered[second.id])
            pair = cache.get(key)
            if pair is None:
                pair = cache[key] = data.between(first.article, second.article)
            if not pair.rules:
                continue
            ids = (first.id, second.id)
            if frozenset(ids) in reported:
                continue
            sources = "; ".join(dict.fromkeys(r.source for r in pair.rules))
            if pair.relation is Relation.FORBIDDEN:
                found.append(_error(ViolationCode.FOOD_SEPARATION,
                                    f"{first.id} and {second.id} may not travel together "
                                    f"({sources})", ids))  # fmt: skip
            elif pair.relation is Relation.SEPARATED and pair.min_distance_cm is not None:
                distance = horizontal_distance_cm(first.box, second.box)
                if distance < pair.min_distance_cm - TOLERANCE_CM:
                    walls = partitions if pair.partition_allowed else []
                    if pair.separator_units_allowed:
                        both = tags[first.id] | tags[second.id]
                        walls = walls + [
                            u.box for u in units if u.id not in ids and not tags[u.id] & both
                        ]
                    if not (distance > 0 and _wall_covers(first.box, second.box, walls)):
                        found.append(_error(ViolationCode.FOOD_SEPARATION,
                                            f"{first.id} and {second.id} are {distance:.0f} cm "
                                            f"apart, less than {pair.min_distance_cm:g} cm "
                                            f"({sources})", ids))  # fmt: skip
            for upper, lower, flag in ((first, second, pair.never_above),
                                       (second, first, pair.never_below)):  # fmt: skip
                if flag and _above(upper.box, lower.box):
                    found.append(_error(ViolationCode.FOOD_SEPARATION,
                                        f"{upper.id} is above {lower.id}, which it must never "
                                        f"be ({sources})", (upper.id, lower.id)))  # fmt: skip
    return found


# --- temperature (TE-01) --------------------------------------------------------------------

#: Lowest temperature each ATP class must be able to reach (ATP Annex 1, Appendix 1 and 4;
#: UNECE, freely available; transcribed after domain-expert review, verify): mechanically
#: refrigerated (F) and refrigerated without a machine (R). Heated (C) classes keep +12 °C.
_ATP_LOWEST: Final = {
    "F": {"A": 0.0, "B": -10.0, "C": -20.0, "D": 2.0, "E": -10.0, "F": -20.0},
    "R": {"A": 7.0, "B": -10.0, "C": -20.0, "D": 0.0},
}
_HEATED_MIN_C: Final = 12.0
_ATP_MARKING: Final = re.compile(r"^(?:([FRC])([NR])([A-F])|I[NR])$")


def _atp_problem(marking: str | None, band_low: float) -> str | None:
    """Why the ATP class ``marking`` cannot hold a band starting at ``band_low`` (°C)."""
    if marking is None:
        return None
    match = _ATP_MARKING.match(marking.replace(" ", "").upper())
    if match is None:
        return f"the ATP class {marking} is not recognised"
    kind, _, klass = match.groups()
    if kind is None:
        return f"the ATP class {marking} is insulated only and cannot hold a temperature band"
    if kind == "C":
        if band_low < _HEATED_MIN_C:
            return f"the ATP class {marking} is heated only and keeps at least {_HEATED_MIN_C:g} °C"
        return None
    lowest = _ATP_LOWEST[kind].get(klass)
    if lowest is None:
        return f"the ATP class {marking} is not recognised"
    if band_low < lowest:
        return f"the ATP class {marking} reaches only {lowest:g} °C"
    return None


class _Class(NamedTuple):
    """The ATP class that applies where a unit travels (TE-01, ADR-0069 section 4).

    ``marking`` is ``None`` when none applies; ``remote`` is true for a compartment of a
    multi-temperature layout behind a bulkhead without its own class (its remote evaporator
    may only reach class A); ``own`` is true when the class is the band's own.
    """

    marking: str | None
    remote: bool = False
    own: bool = False


def _class_of(vehicle: Vehicle, where: str) -> _Class:
    """The class of the body or compartment ``where`` (as :func:`_band_of` names it).

    A band's own class comes first; the vehicle's class covers the body, fixed compartment
    zones and the front compartment of a layout when the host unit cools it (no remote
    evaporator declared there) only.
    """
    layout = vehicle.multi_temperature
    if layout is None:
        return _Class(vehicle.atp_class)
    for index, band in enumerate(layout.bands):
        if where == f"compartment {band.label}":
            if band.atp_class is not None:
                return _Class(band.atp_class, own=True)
            # The vehicle's class is the host unit's: it covers the front compartment unless that
            # compartment declares a remote evaporator of its own (ADR-0069).
            evaporator = band.evaporator
            hosted = index == 0 and (evaporator is None or evaporator.x_cm == 0)
            return _Class(vehicle.atp_class) if hosted else _Class(None, remote=True)
    return _Class(vehicle.atp_class)


def _band_of(unit: _Unit, vehicle: Vehicle) -> tuple[str, float | None, float | None] | None:
    """Where a unit travels and the band kept there; ``None`` if it is not in one compartment.

    With temperature compartments, a unit must lie wholly inside exactly one of them; the
    envelope of the body is not a temperature anything is kept at.
    """
    compartments = [z for z in vehicle.zones if z.kind is ZoneKind.TEMPERATURE_COMPARTMENT]
    if not compartments:
        return ("the body", vehicle.body_temperature_min_c, vehicle.body_temperature_max_c)
    inside = []
    for zone in compartments:
        low, high = zone.region.origin.as_tuple(), zone.region.max_corner_cm
        if all(low[i] - TOLERANCE_CM <= unit.box.low[i] and unit.box.high[i] <= high[i]
               + TOLERANCE_CM for i in range(3)):  # fmt: skip
            inside.append(zone)
    if len(inside) != 1:
        return None
    zone = inside[0]
    return (f"compartment {zone.label}", zone.temperature_min_c, zone.temperature_max_c)


def _bound(value: float | None, infinite: str) -> str:
    return infinite if value is None else f"{value:g}"


def _check_temperature(plan: LoadPlan, units: list[_Unit]) -> list[Violation]:
    """The band where a unit travels lies within the unit's range (TE-01, inclusive).

    Without an ATP marking the declared band is trusted but flagged (CLAUDE.md section 2.5).
    With a multi-temperature layout each compartment has its own class (ADR-0069): a band
    below 0 °C behind a bulkhead without one is refused.
    """
    found = []
    layout = plan.vehicle.multi_temperature
    ranged = [u.id for u in units if u.article.contents.temperature_min_c is not None
              or u.article.contents.temperature_max_c is not None]  # fmt: skip
    if ranged and plan.vehicle.atp_class is None and layout is None:
        found.append(Violation.model_validate({
            "code": ViolationCode.ESTIMATED_DATA, "severity": Severity.WARNING,
            "message": "the vehicle has no ATP class: the temperature band it declares is not "
                       "verified against its equipment (TE-01)",
            "unit_ids": tuple(ranged),
        }))  # fmt: skip
    classless: dict[str, list[str]] = {}
    band_classes = False
    freezing = []
    for unit in units:
        contents = unit.article.contents
        need_low, need_high = contents.temperature_min_c, contents.temperature_max_c
        if need_low is None and need_high is None:
            band = _band_of(unit, plan.vehicle)
            if (
                plan.vehicle.multi_temperature is not None
                and band is not None
                and (band[1] is not None and band[1] < 0)
            ):
                freezing.append(unit.id)
            continue
        wanted = f"{_bound(need_low, '-inf')} to {_bound(need_high, '+inf')} °C"
        band = _band_of(unit, plan.vehicle)
        if band is None:
            found.append(_error(ViolationCode.TEMPERATURE,
                                f"{unit.id} needs {wanted} but does not lie inside exactly one "
                                "temperature compartment", (unit.id,)))  # fmt: skip
            continue
        where, low, high = band
        if low is None or high is None:
            found.append(_error(ViolationCode.TEMPERATURE,
                                f"{unit.id} needs {wanted}; {where} keeps no temperature band",
                                (unit.id,)))  # fmt: skip
            continue
        if (need_low is not None and low < need_low) or (
            need_high is not None and high > need_high
        ):
            found.append(_error(ViolationCode.TEMPERATURE,
                                f"{unit.id} needs {wanted}; {where} keeps {low:g} to {high:g} °C",
                                (unit.id,)))  # fmt: skip
            continue
        marking, remote, own = _class_of(plan.vehicle, where)
        if remote and low < 0:
            found.append(_error(ViolationCode.TEMPERATURE,
                                f"{unit.id} needs {wanted}; {where} has no ATP class: a remote "
                                "evaporator may only reach class A (TE-01, TE-02)",
                                (unit.id,)))  # fmt: skip
            continue
        if marking is None:
            classless.setdefault(where, []).append(unit.id)
        band_classes = band_classes or own
        problem = _atp_problem(marking, low)
        if problem is not None:
            found.append(
                _error(
                    ViolationCode.TEMPERATURE,
                    f"{unit.id} needs {wanted} in {where}: {problem}",
                    (unit.id,),
                )
            )
    if layout is not None and classless:
        found.append(Violation.model_validate({
            "code": ViolationCode.ESTIMATED_DATA, "severity": Severity.WARNING,
            "message": f"no ATP class applies to {', '.join(sorted(classless))}: the band it "
                       "declares is not verified against its equipment (TE-01, TE-02)",
            "unit_ids": tuple(sorted(u for ids in classless.values() for u in ids)),
        }))  # fmt: skip
    if band_classes:
        found.append(Violation.model_validate({
            "code": ViolationCode.ESTIMATED_DATA, "severity": Severity.WARNING,
            "message": "per-compartment ATP classes are assumed valid for every bulkhead "
                       "position in the declared range: check the certificate (TE-01, TE-02)",
        }))  # fmt: skip
    if freezing:
        # Freezing can destroy goods without a declared range (drinks, eggs, liquids): a data gap
        # to confirm, not an error (TE-01, ADR-0062).
        found.append(Violation.model_validate({
            "code": ViolationCode.ESTIMATED_DATA, "severity": Severity.WARNING,
            "message": f"{_named(freezing)} travel in a compartment that can go below 0 °C "
                       "without a declared temperature range: their tolerance to freezing is not "
                       "declared (TE-01, TE-02)",
            "unit_ids": tuple(freezing),
        }))  # fmt: skip
    return found


# --- entry point ----------------------------------------------------------------------------


def _review_reminder(units: list[_Unit]) -> list[Violation]:
    """AD-05: a plan with dangerous goods is validated by the safety adviser."""
    goods = [u.id for u in units if u.article.dangerous_goods is not None]
    if not goods:
        return []
    return [Violation.model_validate({
        "code": ViolationCode.ADR_REVIEW_REQUIRED, "severity": Severity.WARNING,
        "message": "dangerous goods on board: the plan must be validated by the safety adviser "
                   "or an authorised person (AD-05); not checked: ADR table A per UN number "
                   "(special provisions such as CV28), quantity limits of 7.5.5, the exemption "
                   "of 1.1.3.6, tunnel codes and vehicle approvals",
        "unit_ids": tuple(goods),
    })]  # fmt: skip


@with_compartments
def check_cargo(plan: LoadPlan, compatibility: CompatibilityData, adr: AdrTables,
                rules: RuleSet | None = None) -> tuple[Violation, ...]:  # fmt: skip
    """Check loading access, delivery order, dangerous goods, food, compatibility, temperature.

    Requirements: ST-03, ST-05, LI-04, AD-01, AD-02, AD-04, CO-01, CO-02, TE-01, MA-08
    (ADR-0016, ADR-0061, ADR-0065).

    Args:
        plan: The plan to check.
        compatibility: The content compatibility data (CO-01, CO-02, AD-04 handling).
        adr: The ADR tables of the edition in force (AD-01, AD-02).
        rules: The combined rule set: its manual handling reference decides which units are
            carried by hand for the ways in and out (ADR-0061). Without it only units up to
            15 kg are, which is stricter.

    Returns:
        Violations in a deterministic order: errors ``loading_access``, ``delivery_order``,
        ``dangerous_goods`` (mixed loading and AD-04), ``customer_access`` and
        ``loading_direction`` (MA-08), ``food_separation`` (ADR 7.5.4 and content compatibility),
        ``temperature``; and the ``adr_review_required`` warning when dangerous goods are on
        board (AD-05).
    """
    units = _units(plan)
    food = _check_food(plan, units, adr)
    direction = _check_direction(plan)
    reported = {frozenset(v.unit_ids) for v in food}
    return tuple(
        _check_loading_access(plan, units, rules)
        + _check_delivery_order(plan, units, rules)
        + _check_mixed_loading(units, adr)
        + _check_accessible(plan, units, compatibility, rules)
        + direction
        + food
        + _check_compatibility(plan, units, compatibility, reported)
        + _check_temperature(plan, units)
        + _review_reminder(units)
    )
