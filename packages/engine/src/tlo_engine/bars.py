"""Locking bars the engine lists behind the rear faces of the load (AR-06, AR-03, ADR-0084).

The engine's own reading of ADR-0084 section 3 (ADR-0004: written apart from the validator,
which derives the same bars and fails a plan that leaves one out):

- **Trigger.** Only on a vehicle with rails (``has_rails``). A unit with a void towards the
  doors above ``stowage.max_gap_cm``, to the nearest unit behind it that overlaps it across and
  in height, to a set bulkhead's front face or to the rear wall. A lying cylinder rolling along
  the length gets chocks, not a bar. A top-over strap does not exempt the unit.
- **Section.** ``securing.locking_bar_section_cm``, else the void must exceed
  ``stowage.void_dunnage_bag_max_cm`` and that value stands for the section; half of it is the
  margin ``s`` from a unit's bottom and top.
- **Group.** From the rearmost rear face forwards: the candidates within ``max_gap_cm`` of it,
  added from the floor up while a rail height reaches every one between ``z_low + s`` and
  ``z_top - s`` and at or above its centre of gravity.
- **Rail.** With declared heights, a declared rail must lie in the band; without them the bar is
  listed with its band (the validator's message makes it conditional).
- **Fit.** The full-width slab behind the rear face, a section deep, over the band widened by
  ``s``, holds no unit and no bulkhead and lies inside the body.

- **After each stop (ADR-0084 section 9).** The same reading on the units left after each stop
  (those without a stop or with a later one), one state at a time. A bar stays in place while
  its units are on board and no bar listed later at its position (overlapping band, all its
  units) replaces it; a bar is listed for the stop only when it is not in place. Beyond
  ``MAX_STOP_STATE_UNITS`` units on board over the states after the stops, only the full load
  is read.

The bars are recomputed from the final geometry on every build, recompute and fill. Plans on
vehicles without rails are returned unchanged, so their bytes stay the same.
"""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Sequence
from dataclasses import dataclass
from math import ceil, floor, inf
from typing import Final

from tlo_domain.article import CylinderAxis, CylinderShape
from tlo_domain.plan import MAX_EQUIPMENT, EquipmentItem, EquipmentKind, LoadPlan
from tlo_domain.rules import RuleSet, SourcedValue

from tlo_engine.geometry import TOLERANCE_CM, Placed, placed_from_plan

__all__ = ["EquipmentLimitError", "bar_records", "with_locking_bars"]

#: Grid cell for finding the units behind a unit across and in height (cm).
_CELL_CM: Final = 50.0

#: Unit identifiers a reason names before "and N more" (T17).
_NAMED: Final = 5

#: The most units one equipment item names (``EquipmentItem.unit_ids``).
_MAX_UNITS: Final = 500


class EquipmentLimitError(ValueError):
    """The plan would list more equipment items than a plan holds (``MAX_EQUIPMENT``).

    Raised instead of dropping a bar: a bar left out would leave a void unsecured.
    """


@dataclass(frozen=True)
class _Values:
    """The rule-set values a bar is measured with (cm)."""

    single: float
    minimum: float
    section: float
    half: float


def _value(field: SourcedValue | None) -> float | None:
    return field.value if field is not None else None


def _values(rules: RuleSet) -> _Values | None:
    """The void threshold and the bar section, or ``None`` when a value is missing."""
    single = _value(rules.stowage.max_gap_cm)
    if single is None:
        return None
    section = _value(rules.securing.locking_bar_section_cm)
    if section is not None:
        return _Values(single, section - TOLERANCE_CM, section, section / 2)
    dunnage = _value(rules.stowage.void_dunnage_bag_max_cm)
    if dunnage is None:
        return None
    # No sourced section: only voids a dunnage bag cannot fill, with that value as the section.
    return _Values(single, dunnage + TOLERANCE_CM, dunnage, dunnage / 2)


def _rolls_along_x(unit: Placed) -> bool:
    """True if the unit is a lying cylinder whose rolling direction is the length."""
    shape = unit.article.shape
    if not isinstance(shape, CylinderShape):
        return False
    own = "H" if shape.axis is CylinderAxis.VERTICAL else "L"
    value = unit.rotation.value
    placed_axis = {value[1]: 0, value[3]: 1, value[5]: 2}[own]
    # The cylinder's own axis lies along y: it rolls along x.
    return placed_axis == 1


def _cells(unit: Placed) -> list[tuple[int, int]]:
    y0, y1 = floor(unit.low[1] / _CELL_CM), floor(unit.high[1] / _CELL_CM)
    z0, z1 = floor(unit.low[2] / _CELL_CM), floor(unit.high[2] / _CELL_CM)
    return [(y, z) for y in range(y0, y1 + 1) for z in range(z0, z1 + 1)]


def _overlaps(a: Placed, b: Placed, axis: int) -> bool:
    return min(a.high[axis], b.high[axis]) - max(a.low[axis], b.low[axis]) > TOLERANCE_CM


def _rear_voids(placed: Sequence[Placed], length_cm: float,
                slabs: Sequence[tuple[float, float]]) -> dict[str, float]:  # fmt: skip
    """The void behind each unit towards the doors (cm): to a unit, a bulkhead or the rear.

    Each grid cell keeps its units sorted by front face: the nearest unit behind is found by
    bisection and a forward scan that stops at the first one overlapping across and in height
    (T17: no scan of a whole row along the length).
    """
    grid: dict[tuple[int, int], list[int]] = {}
    for index, unit in enumerate(placed):
        for cell in _cells(unit):
            grid.setdefault(cell, []).append(index)
    fronts: dict[tuple[int, int], list[float]] = {}
    for cell, members in grid.items():
        members.sort(key=lambda j: (placed[j].low[0], j))
        fronts[cell] = [placed[j].low[0] for j in members]
    voids = {}
    for index, unit in enumerate(placed):
        size = length_cm - unit.high[0]
        for cell in _cells(unit):
            members = grid[cell]
            for j in members[bisect_left(fronts[cell], unit.high[0] - TOLERANCE_CM) :]:
                other = placed[j]
                if other.low[0] - unit.high[0] >= size:
                    break
                if j != index and _overlaps(unit, other, 1) and _overlaps(unit, other, 2):
                    size = other.low[0] - unit.high[0]
                    break
        faces = [front - unit.high[0] for front, _ in slabs
                 if front >= unit.high[0] - TOLERANCE_CM]  # fmt: skip
        if faces and min(faces) < size:
            size = min(faces)
        voids[unit.unit_id] = max(size, 0.0)
    return voids


def _band(units: Sequence[Placed], half: float) -> tuple[float, float]:
    low = max(max(u.low[2] + half, u.centre_of_gravity()[2]) for u in units)
    high = min(u.high[2] - half for u in units)
    return low, high


def _in_rail(low: float, high: float, heights: Sequence[float]) -> bool:
    return any(low - TOLERANCE_CM <= h <= high + TOLERANCE_CM for h in heights)


@dataclass(frozen=True)
class _Obstacles:
    """What a bar's slab must not meet: units by x bucket, bulkheads and forbidden zones."""

    buckets: dict[int, list[Placed]]
    slabs: tuple[tuple[float, float], ...]
    #: ``(x0, x1, z0, z1)`` of each forbidden zone (a wheel arch interrupts the rail).
    zones: tuple[tuple[float, float, float, float], ...]

    def units(self, x0: float, x1: float) -> dict[str, Placed]:
        found: dict[str, Placed] = {}
        for key in range(floor(x0 / _CELL_CM), floor(x1 / _CELL_CM) + 1):
            for unit in self.buckets.get(key, ()):
                found.setdefault(unit.unit_id, unit)
        return found


def _obstacles(plan: LoadPlan, placed: Sequence[Placed],
               slabs: Sequence[tuple[float, float]]) -> _Obstacles:  # fmt: skip
    buckets: dict[int, list[Placed]] = {}
    for unit in placed:
        for key in range(floor(unit.low[0] / _CELL_CM), floor(unit.high[0] / _CELL_CM) + 1):
            buckets.setdefault(key, []).append(unit)
    zones = []
    for zone in plan.vehicle.zones:
        if zone.forbidden:
            lo, hi = zone.region.origin.as_tuple(), zone.region.max_corner_cm
            zones.append((lo[0], hi[0], lo[2], hi[2]))
    return _Obstacles(buckets, tuple(slabs), tuple(zones))


def _fits(
    units: Sequence[Placed],
    obstacles: _Obstacles,
    values: _Values,
    heights: Sequence[float],
    length_cm: float,
) -> tuple[float, float, float] | None:
    """``(x_bar, low, high)`` if the bar can be set behind these units, else ``None``."""
    x_bar = max(u.high[0] for u in units)
    low, high = _band(units, values.half)
    if low > high + TOLERANCE_CM:
        return None
    if heights and not _in_rail(low, high, heights):
        return None
    end = x_bar + values.section
    if end > length_cm + TOLERANCE_CM:
        return None
    z0, z1 = low - values.half, high + values.half
    for other in obstacles.units(x_bar, end).values():
        if (min(other.high[0], end) - max(other.low[0], x_bar) > TOLERANCE_CM
                and min(other.high[2], z1) - max(other.low[2], z0) > TOLERANCE_CM):  # fmt: skip
            return None
    if any(min(back, end) - max(front, x_bar) > TOLERANCE_CM for front, back in obstacles.slabs):
        return None
    for zx0, zx1, zz0, zz1 in obstacles.zones:
        if (min(zx1, end) - max(zx0, x_bar) > TOLERANCE_CM
                and min(zz1, z1) - max(zz0, z0) > TOLERANCE_CM):  # fmt: skip
            return None
    return x_bar, low, high


def _named(ids: Sequence[str]) -> str:
    """Up to five identifiers, then how many more: the reason stays within its length."""
    rest = len(ids) - _NAMED
    return ", ".join(ids[:_NAMED]) + (f" and {rest} more" if rest > 0 else "")


#: A bar as it is compared between load states: units, position and band (cm).
_Key = tuple[tuple[str, ...], float, float, float]


#: The most units on board, summed over the load states after the stops, for which the engine
#: derives bars again (T17). Beyond it only the full load's bars are listed; the validator
#: refuses such a plan with its reason.
MAX_STOP_STATE_UNITS: Final = 200_000


def _stops(plan: LoadPlan, placed: Sequence[Placed]) -> list[tuple[str, set[str]]]:
    """Each stop of a placed unit, in stop order, with the units unloaded there (RE-01)."""
    unloaded: dict[tuple[int, str], set[str]] = {}
    for p in placed:
        unit = plan.unit(p.unit_id)
        if unit.stop_sequence is not None and unit.stop_id is not None:
            unloaded.setdefault((unit.stop_sequence, unit.stop_id), set()).add(p.unit_id)
    return [(stop, ids) for (_, stop), ids in sorted(unloaded.items())]


def _same_place(new: _Key, old: _Key) -> bool:
    """A new bar takes the old one's place: same position, overlapping band, all its units."""
    return (abs(new[1] - old[1]) <= TOLERANCE_CM
            and min(new[3], old[3]) >= max(new[2], old[2]) - TOLERANCE_CM
            and set(old[0]) <= set(new[0]))  # fmt: skip


def _state_bars(plan: LoadPlan, placed: Sequence[Placed], values: _Values,
                slabs: Sequence[tuple[float, float]]
                ) -> list[tuple[_Key, float]]:  # fmt: skip
    """The bars of one load state, rearmost first: ``(key, largest void)``."""
    vehicle = plan.vehicle
    length = vehicle.interior.length_cm
    voids = _rear_voids(placed, length, slabs)
    obstacles = _obstacles(plan, placed, slabs)
    heights = vehicle.equipment.rail_heights_cm
    order = sorted((p for p in placed if voids[p.unit_id] > values.single + TOLERANCE_CM
                    and voids[p.unit_id] >= values.minimum and not _rolls_along_x(p)),
                   key=lambda p: (-p.high[0], p.rank, p.unit_id))  # fmt: skip
    bars: list[tuple[_Key, float]] = []
    done: set[str] = set()
    start = 0
    while start < len(order):
        if order[start].unit_id in done:
            start += 1
            continue
        x_bar = order[start].high[0]
        flush = []  # a prefix of the list, which runs from the rearmost face forwards
        for p in order[start:]:
            if p.high[0] < x_bar - values.single - TOLERANCE_CM:
                break
            if p.unit_id not in done:
                flush.append(p)
        group: list[Placed] = []
        low, high = -inf, inf
        for p in sorted(flush, key=lambda p: (p.low[2], -p.high[2], p.rank, p.unit_id)):
            p_low, p_high = _band((p,), values.half)
            new_low, new_high = max(low, p_low), min(high, p_high)
            # A unit joins only while the band (and, if declared, a rail in it) remains.
            if new_low <= new_high + TOLERANCE_CM and (
                    not heights or _in_rail(new_low, new_high, heights)):  # fmt: skip
                group.append(p)
                low, high = new_low, new_high
        if not group:
            done.add(order[start].unit_id)
            continue
        # At most as many units as an equipment item names; the rest form the next group.
        group = group[:_MAX_UNITS]
        fit = _fits(group, obstacles, values, heights, length)
        if fit is not None:
            ordered = tuple(p.unit_id for p in sorted(group, key=lambda p: (p.rank, p.unit_id)))
            void = max(voids[uid] for uid in ordered)
            bars.append(((ordered, fit[0], fit[1], fit[2]), void))
        done.update(p.unit_id for p in group)
    return bars


def bar_records(plan: LoadPlan, rules: RuleSet) -> tuple[dict[str, object], ...]:
    """The locking bars of the plan's load states, as equipment records (ADR-0084 §3, §9).

    Requirements: AR-06, AR-03, RE-01.

    Args:
        plan: The plan with its final placements.
        rules: The resolved rule set (voids and the bar section).

    Returns:
        The records of the full load, rearmost first, then for each stop in order those that
        are new or changed on the load left then, with ``stop_id``. Each names its units by
        loading rank. Empty without rails or without the rule-set values.

    Example:
        Two pallets side by side at the headboard of a box body with rails give one record
        naming both, with a reason that gives the void and the rail band.
    """
    vehicle = plan.vehicle
    values = _values(rules)
    if not vehicle.equipment.has_rails or values is None:
        return ()
    placed = placed_from_plan(plan)
    layout = vehicle.multi_temperature
    # No admissible layout leaves the positions empty: then no bulkhead stands in the body.
    positions = plan.bulkhead_positions_cm
    slabs = [(x, x + b.thickness_cm)
             for b, x in zip(layout.bulkheads if layout and positions else (), positions,
                             strict=True)]  # fmt: skip
    records: list[dict[str, object]] = []
    stops = _stops(plan, placed)
    left, after = len(placed), 0
    for _, removed in stops:
        left -= len(removed)
        after += left
    # Beyond the limit only the full load is read (T17); the validator says why.
    states: list[tuple[str | None, set[str]]] = [(None, set())]
    if after <= MAX_STOP_STATE_UNITS:
        states += stops
    on_board = {p.unit_id for p in placed}
    in_place: list[_Key] = []
    for stop_id, removed in states:
        on_board -= removed
        if not on_board:
            break
        units = [p for p in placed if p.unit_id in on_board]
        bars = _state_bars(plan, units, values, slabs)
        # A bar stays in place while its units are on board; one derived again is not listed.
        kept = [k for k in in_place if on_board.issuperset(k[0])]
        new = [(key, void) for key, void in bars if key not in kept]
        in_place = [k for k in kept if not any(_same_place(n, k) for n, _ in new)]
        in_place += [key for key, _ in new]
        if len(records) + len(new) > MAX_EQUIPMENT:
            raise EquipmentLimitError(f"the plan would list more than {MAX_EQUIPMENT} equipment "
                                      "items")  # fmt: skip
        for key, void in new:
            ids, x_bar, low, high = key
            record: dict[str, object] = {
                "kind": EquipmentKind.LOCKING_BAR.value,
                "unit_ids": ids,
                "reason": (f"locking bar behind {_named(ids)} at {x_bar:.0f} cm from the "
                           f"headboard, in a rail between {ceil(low - 1e-9)} and "
                           f"{floor(high + 1e-9)} cm: up to {void:.0f} cm of void towards the "
                           "doors (AR-06, AR-03)"),
            }  # fmt: skip
            if stop_id is not None:
                record["stop_id"] = stop_id
                record["reason"] = f"after unloading at stop {stop_id}: {record['reason']}"
            records.append(record)
    return tuple(records)


def with_locking_bars(plan: LoadPlan, rules: RuleSet) -> LoadPlan:
    """The plan with its locking bars derived again from its geometry (ADR-0084 section 5).

    The mats and edge protectors are kept; the bars of the plan are replaced by those of the
    final placements, and the list is sorted by kind, stop (loading first), loading rank of the
    first unit, units.

    Args:
        plan: The plan.
        rules: The resolved rule set.

    Returns:
        The same plan object on a vehicle without rails (bytes unchanged), else the plan with
        its new bar list.

    Raises:
        EquipmentLimitError: If the list would exceed ``MAX_EQUIPMENT`` items.
    """
    if not plan.vehicle.equipment.has_rails:
        return plan
    ranks = {p.unit_id: p.loading_rank for p in plan.placements}
    # Validated once: the sort key reads typed items (kind, units), never raw records.
    bars = [EquipmentItem.model_validate(r) for r in bar_records(plan, rules)]
    kept = [e for e in plan.equipment if e.kind is not EquipmentKind.LOCKING_BAR]
    if len(kept) + len(bars) > MAX_EQUIPMENT:
        raise EquipmentLimitError(f"the plan would list {len(kept) + len(bars)} equipment "
                                  f"items; at most {MAX_EQUIPMENT} are accepted")  # fmt: skip
    stage = {s.id: s.sequence for s in plan.load_list.stops}
    ordered = sorted([*kept, *bars], key=lambda e: (
        e.kind.value, 0 if e.stop_id is None else stage[e.stop_id], ranks[e.unit_ids[0]],
        e.unit_ids))  # fmt: skip
    items = [e.model_dump(mode="json") for e in ordered]
    data = plan.model_dump(mode="json")
    data["equipment"] = items
    return LoadPlan.model_validate(data)
