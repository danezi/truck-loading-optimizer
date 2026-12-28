"""Delivery order, dangerous goods, food separation, compatibility and temperature checks.

Requirements: LI-04, AD-01, AD-02, AD-04, CO-01, CO-02, TE-01 (ADR-0016).

The validator re-checks the plan with its own code (ADR-0004):

- **Delivery order (LI-04).** Stop 1 is unloaded first. A unit is blocked when a unit of a
  later stop is above it, or lies in every way out (corridor) to an opening; a unit without
  any way out cannot be verified and is reported when a later stop is on board.
- **Mixed loading (AD-01).** Every pair of labelled dangerous-goods units against the tables of
  ADR 7.5.2.1 (by label) and 7.5.2.2 (class 1 by compatibility group), read from the
  versioned data of :mod:`tlo_domain.adr`. A cell allowed only under a note is accepted when
  the note's condition can be read from the data (1.4S; life-saving appliances; UN 0503 with
  UN 3268; the same UN number for groups L and N), otherwise reported for the safety adviser.
  Limited quantities only follow 7.5.2.4; excepted quantities are exempt.
- **Accessible (AD-04).** Dangerous goods and chemicals have nothing above them and one empty
  way out.
- **Food (AD-02, ADR 7.5.4).** Goods of class or label 6.1 or 6.2, and class 9 goods with the
  UN numbers of 7.5.4, are kept at least 0.8 m (horizontal distance) from food-like goods
  (food, animal feed, pharmaceuticals, unknown contents), unless a wall of packages that are
  neither toxic nor food-like, or a forbidden bulkhead, fills the gap between them. Stacking is
  always reported. Whether goods are toxic for food comes from CV28 of ADR table A once the
  table is verified; before that, and for a UN number the table does not list, every 6.1 and
  6.2 entry is treated as CV28: conservative.
- **Table A (AD-01, ADR-0059).** Every dangerous-goods unit's declaration is looked up in ADR
  table A by :mod:`tlo_validator.table_a`: a contradiction is an error, completed values and an
  unknown UN number are warnings; the checks above use the completed labels.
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
from collections.abc import Iterable
from dataclasses import dataclass
from math import hypot
from typing import Final

from tlo_domain.adr import AdrTables
from tlo_domain.adr_table_a import TableAFinding, TableAFindingCode
from tlo_domain.article import AdrClass, Article, DangerousGoods
from tlo_domain.compatibility import (
    CompatibilityData,
    PairCheck,
    Relation,
    Tag,
    effective_handling,
    tags_of,
)
from tlo_domain.plan import LoadPlan, Severity, Violation, ViolationCode
from tlo_domain.vehicle import Vehicle, Wall, Zone, ZoneKind

from tlo_validator.geometry import TOLERANCE_CM, Extent, extents
from tlo_validator.table_a import lookup

__all__ = ["check_cargo", "horizontal_distance_cm"]

#: Tags that ADR 7.5.4 protects: foodstuffs, other consumables (pharmaceuticals), animal feed,
#: and contents that could be any of them.
_FOOD_TAGS: Final = frozenset({Tag.FOOD, Tag.ANIMAL_FEED, Tag.PHARMACEUTICAL, Tag.UNKNOWN_CONTENTS})

#: Zones that act as a solid partition (ADR 7.5.4 (a)).
_PARTITIONS: Final = frozenset({ZoneKind.BULKHEAD, ZoneKind.MOVABLE_BULKHEAD})

_CLASS_1_CODE: Final = re.compile(r"^1\.([1-6])([A-HJKLNS])$")


def _error(code: ViolationCode, message: str, unit_ids: Iterable[str]) -> Violation:
    return Violation.model_validate({"code": code, "severity": Severity.ERROR,
                                     "message": message, "unit_ids": tuple(unit_ids)})  # fmt: skip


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


def _corridors(unit: Extent, vehicle: Vehicle) -> list[tuple[str, Extent]]:
    """The ways out of a unit, as boxes swept from it to an opening (shared definition).

    Rear: from the unit's back face to the end of the body, across its own width and height.
    Side: from the unit's side face to that wall, when the unit lies within the opening's span
    along x and between its sill and its top. A unit far from a narrow rear door only needs a
    small sideways move, which is accepted.
    """
    length, width, _ = vehicle.interior.as_tuple()
    (x0, y0, z0), (x1, y1, z1) = unit.low, unit.high
    result = []
    walls = {o.wall for o in vehicle.openings}
    if Wall.REAR in walls:
        result.append(("rear", Extent("rear", (x1, y0, z0), (max(length, x1), y1, z1))))
    for wall, low, high in ((Wall.LEFT, (x0, 0.0, z0), (x1, y0, z1)),
                            (Wall.RIGHT, (x0, y1, z0), (x1, max(width, y1), z1))):  # fmt: skip
        fits = any(
            o.wall is wall
            and x0 >= o.offset_cm - TOLERANCE_CM
            and x1 <= o.offset_cm + o.width_cm + TOLERANCE_CM
            and z0 >= o.sill_cm - TOLERANCE_CM
            and z1 <= o.sill_cm + o.height_cm + TOLERANCE_CM
            for o in vehicle.openings
        )
        if fits:
            result.append((wall.value, Extent(wall.value, low, high)))
    return result


def _in(corridor: Extent, others: Iterable[Extent]) -> list[str]:
    """Labels of the boxes that share a volume with a corridor (strict overlap, > t)."""
    return [o.label for o in others if all(_overlap(corridor, o, i) for i in range(3))]


def _check_delivery_order(plan: LoadPlan, units: list[_Unit]) -> list[Violation]:
    """No unit of a later stop above or in every way out of a unit (LI-04).

    Units without a stop stay on board to the end: they can block others, never be blocked.
    A unit without any way out (no rear opening and not within a side opening) cannot be
    verified and is reported when a later stop is on board (conservative).
    """
    found = []
    for unit in units:
        if unit.stop is None:
            continue
        later = [u.box for u in units if u.stop is None or u.stop > unit.stop]
        on_top = sorted(o.label for o in later if _above(o, unit.box))
        if on_top:
            found.append(_error(ViolationCode.DELIVERY_ORDER,
                                f"{unit.id} (stop {unit.stop_id}) is under {', '.join(on_top)} "
                                "of later stops", (unit.id, *on_top)))  # fmt: skip
            continue
        corridors = _corridors(unit.box, plan.vehicle)
        if not corridors:
            if later:
                found.append(_error(ViolationCode.DELIVERY_ORDER,
                                    f"{unit.id} (stop {unit.stop_id}) has no way out to an "
                                    "opening: the delivery order cannot be verified",
                                    (unit.id,)))  # fmt: skip
            continue
        blocked = [_in(c, later) for _, c in corridors]
        if all(blocked):
            closed = sorted({b for group in blocked for b in group})
            found.append(
                _error(
                    ViolationCode.DELIVERY_ORDER,
                    f"{unit.id} (stop {unit.stop_id}) cannot be unloaded: blocked by "
                    f"{', '.join(closed)} of later stops",
                    (unit.id, *closed),
                )
            )
    return found


def _check_accessible(plan: LoadPlan, units: list[_Unit], data: CompatibilityData
                      ) -> list[Violation]:  # fmt: skip
    """Units to keep accessible (dangerous goods, chemicals) can be removed first (AD-04).

    Project rule (ADR-0016): nothing is above the unit, and at least one way out holds no unit
    at all, whatever its stop. Nothing above also means it is never under a heavy load.
    """
    found = []
    boxes = [u.box for u in units]
    for unit in units:
        if not effective_handling(unit.article, data).handling.accessible:
            continue
        others = [b for b in boxes if b.label != unit.id]
        on_top = sorted(o.label for o in others if _above(o, unit.box))
        corridors = _corridors(unit.box, plan.vehicle)
        free = any(not _in(c, others) for _, c in corridors)
        if on_top:
            found.append(
                _error(
                    ViolationCode.DANGEROUS_GOODS,
                    f"{unit.id} must stay accessible and never under a load, but "
                    f"{', '.join(on_top)} is above it (AD-04)",
                    (unit.id, *on_top),
                )
            )
        elif not corridors:
            found.append(_error(ViolationCode.DANGEROUS_GOODS,
                                f"{unit.id} must stay accessible but has no way out to any "
                                "opening (AD-04)", (unit.id,)))  # fmt: skip
        elif not free:
            found.append(_error(ViolationCode.DANGEROUS_GOODS,
                                f"{unit.id} must stay accessible: every way out to an opening "
                                "is blocked by other units (AD-04)", (unit.id,)))  # fmt: skip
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


def _check_food(plan: LoadPlan, units: list[_Unit], tables: AdrTables,
                toxic_ids: frozenset[str]) -> list[Violation]:  # fmt: skip
    """ADR 7.5.4: 0.8 m, a partition, or unlabelled packages between toxic goods and food."""
    found: list[Violation] = []
    toxic = [u for u in units if u.id in toxic_ids]
    food = [u for u in units if _is_food(u.article)]
    if not toxic or not food:
        return found
    partitions = _partitions(plan.vehicle.zones)
    neutral = [u.box for u in units
               if u.id not in toxic_ids and not _is_food(u.article)]  # fmt: skip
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


_FINDING_TEXT: Final = {
    TableAFindingCode.CLASS_MISMATCH: "class",
    TableAFindingCode.CLASSIFICATION_CODE_MISMATCH: "classification code",
    TableAFindingCode.PACKING_GROUP_MISMATCH: "packing group",
    TableAFindingCode.LABEL_MISSING: "danger labels missing",
    TableAFindingCode.LIMITED_QUANTITY_NOT_ALLOWED: "no limited quantity allowed",
    TableAFindingCode.EXCEPTED_QUANTITY_NOT_ALLOWED: "no excepted quantity allowed",
    TableAFindingCode.CARRIAGE_PROHIBITED: "carriage prohibited",
    TableAFindingCode.SEVERAL_ROWS_MERGED: "several entries, the most severe values used",
    TableAFindingCode.LABEL_EXTRA: "more labels than the table lists",
    TableAFindingCode.LABEL_DERIVED: "danger labels taken from the table",
    TableAFindingCode.TUNNEL_CODE_STRICTER: "stricter tunnel code of the table used",
    TableAFindingCode.FIELD_DERIVED: "value taken from the table",
    TableAFindingCode.NOT_SUBJECT_TO_ADR: "the table says not subject to ADR",
    TableAFindingCode.UNKNOWN_UN: "UN number not in the table; conservative defaults kept",
    TableAFindingCode.NO_TABLE: "no table A loaded; conservative defaults kept",
}
_UNKNOWN: Final = frozenset({TableAFindingCode.UNKNOWN_UN, TableAFindingCode.NO_TABLE})


def _finding_text(finding: TableAFinding) -> str:
    text = _FINDING_TEXT[finding.code]
    details = []
    if finding.declared is not None:
        details.append(f"declared {finding.declared}")
    if finding.table is not None:
        details.append(f"table {finding.table}")
    if finding.field is not None:
        return f"{text} ({finding.field}{': ' if details else ''}{'; '.join(details)})"
    return f"{text} ({'; '.join(details)})" if details else text


def _table_a(units: list[_Unit], tables: AdrTables
             ) -> tuple[list[_Unit], frozenset[str], list[Violation]]:  # fmt: skip
    """Look up every dangerous-goods unit in table A (AD-01, ADR-0059).

    Returns the units with their completed declarations, the ids of the units ADR 7.5.4 keeps
    apart from food, and the violations: ``adr_declaration`` errors first, then the warnings
    ``adr_unknown_un`` and ``adr_table_a_adjusted``.
    """
    completed: list[_Unit] = []
    toxic: set[str] = set()
    errors: list[Violation] = []
    warnings: list[Violation] = []
    for unit in units:
        goods = unit.article.dangerous_goods
        if goods is None:
            completed.append(unit)
            continue
        found = lookup(goods, tables.table_a,
                       fallback_food_toxic=_toxic_for_food(goods, tables))  # fmt: skip
        if found.food_toxic:
            toxic.add(unit.id)
        effective = goods.model_copy(update={"labels": found.labels,
                                             "packing_group": found.packing_group,
                                             "tunnel_code": found.tunnel_code})  # fmt: skip
        article = unit.article.model_copy(update={"dangerous_goods": effective})
        completed.append(_Unit(unit.box, article, unit.stop, unit.stop_id))
        cite = found.citation.text() if found.citation is not None else "no table A"
        head = f"{unit.id} (UN {goods.un_number}, {cite})"
        bad = [f for f in found.findings if f.severity is Severity.ERROR]
        if bad:
            errors.append(_error(ViolationCode.ADR_DECLARATION,
                                 f"{head}: the declaration contradicts ADR table A: "
                                 + "; ".join(map(_finding_text, bad)), (unit.id,)))  # fmt: skip
        notes = [f for f in found.findings if f.severity is Severity.WARNING]
        for code, items in (
            (ViolationCode.ADR_UNKNOWN_UN, [f for f in notes if f.code in _UNKNOWN]),
            (ViolationCode.ADR_TABLE_A_ADJUSTED, [f for f in notes if f.code not in _UNKNOWN]),
        ):
            if items:
                warnings.append(Violation.model_validate({
                    "code": code, "severity": Severity.WARNING,
                    "message": f"{head}: " + "; ".join(map(_finding_text, items)),
                    "unit_ids": (unit.id,)}))  # fmt: skip
    return completed, frozenset(toxic), errors + warnings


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


def _atp_problem(vehicle: Vehicle, band_low: float) -> str | None:
    """Why the ATP class cannot hold a band starting at ``band_low`` (°C), or ``None``."""
    marking = vehicle.atp_class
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
    """
    found = []
    ranged = [u.id for u in units if u.article.contents.temperature_min_c is not None
              or u.article.contents.temperature_max_c is not None]  # fmt: skip
    if ranged and plan.vehicle.atp_class is None:
        found.append(Violation.model_validate({
            "code": ViolationCode.ESTIMATED_DATA, "severity": Severity.WARNING,
            "message": "the vehicle has no ATP class: the temperature band it declares is not "
                       "verified against its equipment (TE-01)",
            "unit_ids": tuple(ranged),
        }))  # fmt: skip
    for unit in units:
        contents = unit.article.contents
        need_low, need_high = contents.temperature_min_c, contents.temperature_max_c
        if need_low is None and need_high is None:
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
        problem = _atp_problem(plan.vehicle, low)
        if problem is not None:
            found.append(
                _error(
                    ViolationCode.TEMPERATURE,
                    f"{unit.id} needs {wanted} in {where}: {problem}",
                    (unit.id,),
                )
            )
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
                   "or an authorised person (AD-05); not checked: the stowage codes of ADR "
                   "table A column 18 other than CV28, quantity limits of 7.5.5, the exemption "
                   "of 1.1.3.6, tunnel restrictions on the route and vehicle approvals",
        "unit_ids": tuple(goods),
    })]  # fmt: skip


def check_cargo(plan: LoadPlan, compatibility: CompatibilityData, adr: AdrTables
                ) -> tuple[Violation, ...]:  # fmt: skip
    """Check delivery order, dangerous goods, food separation, compatibility and temperature.

    Requirements: LI-04, AD-01, AD-02, AD-04, CO-01, CO-02, TE-01 (ADR-0016).

    Args:
        plan: The plan to check.
        compatibility: The content compatibility data (CO-01, CO-02, AD-04 handling).
        adr: The ADR tables of the edition in force (AD-01, AD-02).

    Returns:
        Violations in a deterministic order: the table A findings (``adr_declaration``
        errors, ``adr_table_a_adjusted`` and ``adr_unknown_un`` warnings, ADR-0059), errors
        ``delivery_order``, ``dangerous_goods``
        (mixed loading and AD-04), ``food_separation`` (ADR 7.5.4 and content compatibility),
        ``temperature``; and the ``adr_review_required`` warning when dangerous goods are on
        board (AD-05).
    """
    units, toxic_ids, table_a = _table_a(_units(plan), adr)
    food = _check_food(plan, units, adr, toxic_ids)
    reported = {frozenset(v.unit_ids) for v in food}
    return tuple(
        table_a
        + _check_delivery_order(plan, units)
        + _check_mixed_loading(units, adr)
        + _check_accessible(plan, units, compatibility)
        + food
        + _check_compatibility(plan, units, compatibility, reported)
        + _check_temperature(plan, units)
        + _review_reminder(units)
    )
