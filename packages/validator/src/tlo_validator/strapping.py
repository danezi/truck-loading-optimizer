"""Top-over straps of the lashing mode: path, anchors, clamp force and credit (AR-05, ADR-0079).

The validator's own reading of the straps a plan lists (ADR-0004): it never reads a count the
engine computed. Every value comes from the rule set (``lashing.*``, all unverified, R1).

- **Strap.** Its two declared lashing points (anchors) define it. Its swept range is the x
  range between them, widened on both sides by ``strap_edge_margin_cm``; every unit overlapping
  that range is *crossed*.
- **Path (rule 2).** The upper convex hull, in the (y, z) cross-section, of the two anchors and
  the top corners of every crossed unit: a tensioned strap lies on it. A unit is *touched*
  when one of its top corners lies on the path; it takes the strap's clamp force.
- **Leg angle (rule 3).** At a block's top corner, the slope of the path segment leaving it
  outwards; the smaller leg counts.
- **Uneven legs (rule 5a).** A strap whose legs differ pushes the block sideways at its top by
  ``T x |cos(left leg) - cos(right leg)|``. That moment is taken off the restoring one (a strap
  that pushes more than it holds gives no credit) and the push is added to the stack's sliding.
- **Strap problems (rules 9 to 12, 15).** A strap gives no credit when the vehicle is a van,
  an anchor holds less than the strap LC, the anchors are too far apart along the length, a
  crossed unit lies outside the anchors, the crossed units belong to several stops, one is
  loaded after the strap, or the load under the strap leaves too little room to the roof.
- **Clamp force (rule 13).** ``2 x max(strap_pretension_max_n, strap_stf_n)`` per strap on
  every touched unit, whatever the credit: a strap is applied as listed. The transient rise of
  the tension while driving is not modelled.
- **Block credit (rules 4 to 8).** :func:`block_credit` decides whether the straps credited
  to a floor stack hold one tipping block sideways.
- **Placement tolerance (ADR-0081).** A crew places a unit only to ``placement_tolerance_cm``.
  The path is computed with the strap's credited stack moved by ``-t``, ``0`` and ``+t``
  across (anchors and other units fixed): the credit needs the strap to bear on the block at
  every shift, counts the flattest leg and the largest push over them, and every unit touched
  at any shift takes the clamp force. Along the length, the swept range lies ``t`` inside the
  block and the straps straddle each centre of gravity by more than ``t``.

The result is decision support to be checked by a trained person (AR-07).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import Final

from tlo_domain.article import (
    Article,
    BoxShape,
    IbcShape,
    MachineShape,
    PackagingType,
    PalletShape,
    RollCageShape,
)
from tlo_domain.geometry import Point3
from tlo_domain.plan import LoadPlan, Strap
from tlo_domain.rules import RuleSet
from tlo_domain.vehicle import BodyCertification

from tlo_validator.geometry import TOLERANCE_CM, Extent, extents
from tlo_validator.lashing import tipping_lashing_count
from tlo_validator.stacking import Rect

__all__ = [
    "BlockCase",
    "BlockMember",
    "Credit",
    "StrapPath",
    "StrapValues",
    "block_credit",
    "clamp_loads_n",
    "strap_paths",
    "strap_values",
    "tolerance_note",
]

#: Vehicles up to this gross weight are vans: no credit until VDI 2700 sheet 16 is checked.
_LIGHT_VEHICLE_KG: Final = 3500.0

#: Packagings that may give way under a strap (ADR-0079 rule 8): film, unknown and other.
_SOFT: Final = frozenset({PackagingType.FILM, PackagingType.UNKNOWN, PackagingType.OTHER})

#: Cartons: edge protectors are mandatory and the straps must be re-tensioned.
_CARTONS: Final = frozenset({
    PackagingType.SINGLE_WALL_CARTON, PackagingType.DOUBLE_WALL_CARTON,
    PackagingType.TRIPLE_WALL_CARTON,
})  # fmt: skip


@dataclass(frozen=True)
class StrapValues:
    """The rule-set values of the lashing mode (ADR-0079 section 6), in cm, N and degrees."""

    offset_cm: float
    margin_cm: float
    clamp_n: float
    min_straps: int
    two_strap_length_cm: float
    min_angle_deg: float
    max_angle_deg: float
    clearance_cm: float
    lc_n: float
    stf_n: float
    declared_lc_n: float | None
    placement_tolerance_cm: float


def strap_values(plan: LoadPlan, rules: RuleSet) -> StrapValues | str:
    """The values of the lashing mode, or the names of the missing ones (DM-03).

    Requirements: AR-05 (ADR-0079 section 6).

    Args:
        plan: The plan; its load list may declare the user's straps.
        rules: The rule set (``lashing.*``).

    Returns:
        The values, or the comma-separated names of the missing ones.

    The count uses the lower of the rule-set STF and the user's declared STF (more straps);
    the anchor check and the clamp force use the rule-set values only (ADR-0079 section 1).
    """
    lash = rules.lashing
    named = {
        "lashing.strap_anchor_offset_cm": lash.strap_anchor_offset_cm,
        "lashing.strap_edge_margin_cm": lash.strap_edge_margin_cm,
        "lashing.strap_pretension_max_n": lash.strap_pretension_max_n,
        "lashing.min_straps_per_unblocked_block": lash.min_straps_per_unblocked_block,
        "lashing.two_strap_block_length_cm": lash.two_strap_block_length_cm,
        "lashing.min_top_over_angle_deg": lash.min_top_over_angle_deg,
        "lashing.max_vertical_angle_deg": lash.max_vertical_angle_deg,
        "lashing.strap_min_top_clearance_cm": lash.strap_min_top_clearance_cm,
        "lashing.strap_lc_n": lash.strap_lc_n,
        "lashing.strap_stf_n": lash.strap_stf_n,
        "lashing.placement_tolerance_cm": lash.placement_tolerance_cm,
    }
    missing = [name for name, field in named.items() if field is None]
    if missing:
        return ", ".join(missing)
    v = {name: field.value for name, field in named.items() if field is not None}
    stf = v["lashing.strap_stf_n"]
    declared = plan.load_list.securing.strap_stf_n if plan.load_list.securing else None
    return StrapValues(
        offset_cm=v["lashing.strap_anchor_offset_cm"],
        margin_cm=v["lashing.strap_edge_margin_cm"],
        clamp_n=2 * max(v["lashing.strap_pretension_max_n"], stf),
        min_straps=math.ceil(v["lashing.min_straps_per_unblocked_block"]),
        two_strap_length_cm=v["lashing.two_strap_block_length_cm"],
        min_angle_deg=v["lashing.min_top_over_angle_deg"],
        max_angle_deg=v["lashing.max_vertical_angle_deg"],
        clearance_cm=v["lashing.strap_min_top_clearance_cm"],
        lc_n=v["lashing.strap_lc_n"],
        stf_n=min(stf, declared) if declared is not None else stf,
        declared_lc_n=plan.load_list.securing.strap_lc_n if plan.load_list.securing else None,
        placement_tolerance_cm=v["lashing.placement_tolerance_cm"],
    )


def _height(hull: tuple[tuple[float, float], ...], y: float) -> float:
    """The height of a path above ``y`` (cm), its end height outside the anchors."""
    if y <= hull[0][0]:
        return hull[0][1]
    for (y0, z0), (y1, z1) in pairwise(hull):
        if y <= y1:
            return z0 if y1 - y0 <= 0 else z0 + (z1 - z0) * (y - y0) / (y1 - y0)
    return hull[-1][1]


def _leg(hull: tuple[tuple[float, float], ...], y: float, z: float, outward: int) -> float:
    """The angle of a path leaving ``(y, z)`` to the left (-1) or the right (+1), degrees."""
    if any(abs(p[0] - y) <= TOLERANCE_CM and p[1] < z - TOLERANCE_CM for p in hull):
        return 90.0  # the leg drops straight down to an anchor at the edge
    ahead = [p for p in hull if (p[0] - y) * outward > TOLERANCE_CM]
    if not ahead:
        return 0.0
    far_y, far_z = ahead[0] if outward > 0 else ahead[-1]
    return math.degrees(math.atan2(z - far_z, abs(far_y - y)))


@dataclass(frozen=True)
class Shifted:
    """A strap's path with its credited stack moved across by ``shift`` cm (ADR-0081).

    Requirements: AR-04, AR-05.

    Attributes:
        shift: The shift across (cm), negative to the left.
        moved: The labels of the strap's credited stack, which move by ``shift``.
        hull: The path's corners ``(y, z)`` at that position, from the left anchor (cm).
    """

    shift: float
    moved: frozenset[str]
    hull: tuple[tuple[float, float], ...]

    def ys(self, label: str, box: Extent) -> tuple[float, float]:
        """The box's left and right faces at this shift (cm)."""
        s = self.shift if label in self.moved else 0.0
        return box.low[1] + s, box.high[1] + s

    def on_path(self, y: float, z: float) -> bool:
        """True if the point ``(y, z)`` lies on this path, within the tolerance."""
        return z >= _height(self.hull, y) - TOLERANCE_CM

    def leg_deg(self, y: float, z: float, outward: int) -> float:
        """The angle of this path leaving ``(y, z)`` outwards (degrees)."""
        return _leg(self.hull, y, z, outward)


@dataclass(frozen=True)
class StrapPath:
    """One listed strap as the validator reads it (ADR-0079 rules 2 to 4 and 9 to 12).

    ``number`` counts from 1 in the plan's order. ``hull`` lists the path's corners from the
    left anchor to the right one, as ``(y, z)`` in cm, at the planned position. ``problem``
    says why the strap gives no credit at all, or is ``None``. ``shifted`` holds the path with
    the credited stack moved by each shift of the placement tolerance, and ``touched`` every
    unit touched at any of them (ADR-0081); ``touched_planned`` only those touched at the
    planned position. ``shift_problem`` says why the strap gives no credit once the stack is
    moved within the tolerance, or is ``None``.
    """

    number: int
    strap: Strap
    left: Point3
    right: Point3
    x_low: float
    x_high: float
    crossed: tuple[str, ...]
    touched: tuple[str, ...]
    hull: tuple[tuple[float, float], ...]
    problem: str | None
    shifted: tuple[Shifted, ...]
    shift_problem: str | None
    touched_planned: tuple[str, ...]

    def height_at(self, y: float) -> float:
        """The height of the path above ``y`` (cm), its end height outside the anchors."""
        return _height(self.hull, y)

    def on_path(self, y: float, z: float) -> bool:
        """True if the point ``(y, z)`` lies on the path, within the tolerance."""
        return z >= self.height_at(y) - TOLERANCE_CM

    def leg_deg(self, y: float, z: float, outward: int) -> float:
        """The angle of the path leaving ``(y, z)`` to the left (-1) or the right (+1), degrees.

        Positive when the path goes down towards the anchor; 0 or less when the leg is flat or
        rises (the anchor is above the edge).
        """
        return _leg(self.hull, y, z, outward)


def _upper_hull(points: list[tuple[float, float]]) -> tuple[tuple[float, float], ...]:
    # Monotone chain, upper part only: a tensioned strap spans the highest points.
    hull: list[tuple[float, float]] = []
    for p in sorted(set(points)):
        while len(hull) >= 2:
            (y1, z1), (y2, z2) = hull[-2], hull[-1]
            if (y2 - y1) * (p[1] - z1) - (z2 - z1) * (p[0] - y1) >= 0:
                hull.pop()  # hull[-1] lies on or below the chord: not a corner
            else:
                break
        hull.append(p)
    return tuple(hull)


def _is_van(plan: LoadPlan) -> bool:
    vehicle = plan.vehicle
    return (vehicle.weights.gross_vehicle_weight_kg <= _LIGHT_VEHICLE_KG
            or vehicle.equipment.body_certification is BodyCertification.ISO_27956)  # fmt: skip


def _problem(plan: LoadPlan, values: StrapValues, strap: Strap, left: Point3,
             right: Point3, crossed: list[Extent], hull_top: float,
             ranks: dict[str, int]) -> str | None:  # fmt: skip
    points = plan.vehicle.equipment.lashing_points
    if values.declared_lc_n is not None and values.declared_lc_n < values.lc_n:
        return (f"the declared straps have an LC of {values.declared_lc_n / 10:.0f} daN, below "
                f"the {values.lc_n / 10:.0f} daN of the rule set")  # fmt: skip
    if _is_van(plan):
        return ("the vehicle is a van (3.5 t or less, or ISO 27956 body): no credit until "
                "VDI 2700 sheet 16 is checked")  # fmt: skip
    for index in (strap.left_anchor, strap.right_anchor):
        capacity = points[index].capacity_n
        if capacity < values.lc_n:
            return (f"lashing point {index} holds {capacity / 10:.0f} daN, below the strap LC "
                    f"of {values.lc_n / 10:.0f} daN")  # fmt: skip
    if abs(left.x_cm - right.x_cm) > values.offset_cm + TOLERANCE_CM:
        return (f"its anchors lie {abs(left.x_cm - right.x_cm):.0f} cm apart along the length, "
                f"more than {values.offset_cm:g} cm")  # fmt: skip
    if any(e.low[1] < left.y_cm - TOLERANCE_CM or e.high[1] > right.y_cm + TOLERANCE_CM
           for e in crossed):  # fmt: skip
        return "a unit under it lies outside its anchors"
    stops = {plan.unit(e.label).stop_id for e in crossed}
    if len(stops) > 1:
        return "it crosses units of several stops (one stop per strap)"
    late = [e.label for e in crossed if ranks[e.label] > strap.after_rank]
    if late:
        return f"{late[0]} under it is loaded after the strap (step {strap.after_rank})"
    for slab in _slabs(plan):
        if (
            slab[1] > min(left.x_cm, right.x_cm) - TOLERANCE_CM
            and slab[0] < max(left.x_cm, right.x_cm) + TOLERANCE_CM
        ):
            return "it would pass through a movable bulkhead"
    if hull_top > plan.vehicle.interior.height_cm - values.clearance_cm + TOLERANCE_CM:
        return (f"the load under it leaves less than {values.clearance_cm:g} cm to the roof: "
                "the strap cannot be applied")  # fmt: skip
    return None


def _slabs(plan: LoadPlan) -> list[tuple[float, float]]:
    """The x ranges of the set movable bulkheads (cm, ADR-0062)."""
    layout = plan.vehicle.multi_temperature
    if layout is None:
        return []
    positions = plan.bulkhead_positions_cm
    return [(x, x + b.thickness_cm) for b, x in zip(layout.bulkheads, positions, strict=False)]


def _resting_on(boxes: Sequence[Extent], root: str) -> frozenset[str]:
    """The labels of ``root`` and every box resting on it, directly or through others.

    A box rests on another when its bottom meets the other's top and their footprints overlap
    with a positive area: the validator's own reading of a stack, for the placement tolerance.
    """
    by_label = {e.label: e for e in boxes}
    if root not in by_label:
        return frozenset()
    found, frontier = {root}, [by_label[root]]
    while frontier:
        lower = frontier.pop()
        for e in boxes:
            if (e.label not in found and abs(e.low[2] - lower.high[2]) <= TOLERANCE_CM
                    and e.low[0] < lower.high[0] - TOLERANCE_CM
                    and e.high[0] > lower.low[0] + TOLERANCE_CM
                    and e.low[1] < lower.high[1] - TOLERANCE_CM
                    and e.high[1] > lower.low[1] + TOLERANCE_CM):  # fmt: skip
                found.add(e.label)
                frontier.append(e)
    return frozenset(found)


def strap_paths(plan: LoadPlan, values: StrapValues) -> tuple[StrapPath, ...]:
    """Every listed strap with its path, crossed and touched units and problem (ADR-0079).

    Requirements: AR-04, AR-05 (ADR-0079 rules 2, 3, 9 to 12 and 15; ADR-0081).

    The path is also computed with the strap's credited stack moved across by each shift of
    the placement tolerance (``-t``, ``0``, ``+t``); a unit touched at any of them counts as
    touched, and a crossed unit that leaves the anchors at one of them spoils the credit.

    Args:
        plan: The plan; its straps refer to ``plan.vehicle.equipment.lashing_points``.
        values: The rule-set values of the lashing mode.

    Returns:
        One :class:`StrapPath` per strap, in the plan's order.
    """
    boxes = extents(plan)
    points = plan.vehicle.equipment.lashing_points
    ranks = {p.unit_id: p.loading_rank for p in plan.placements}
    t = values.placement_tolerance_cm
    shifts = (0.0,) if t <= 0 else (-t, 0.0, t)
    found = []
    for number, strap in enumerate(plan.straps, start=1):
        left, right = points[strap.left_anchor].position, points[strap.right_anchor].position
        x_low = min(left.x_cm, right.x_cm) - values.margin_cm
        x_high = max(left.x_cm, right.x_cm) + values.margin_cm
        crossed = [e for e in boxes if e.high[0] > x_low + TOLERANCE_CM
                   and e.low[0] < x_high - TOLERANCE_CM]  # fmt: skip
        moved = _resting_on(boxes, strap.credited_to)
        views: list[Shifted] = []
        for s in shifts:
            view = Shifted(s, moved, ())
            faces = [(view.ys(e.label, e), e.high[2]) for e in crossed]
            corners = [(y0, z) for (y0, _), z in faces] + [(y1, z) for (_, y1), z in faces]
            views.append(Shifted(s, moved, _upper_hull(
                [(left.y_cm, left.z_cm), (right.y_cm, right.z_cm), *corners])))  # fmt: skip
        planned = views[shifts.index(0.0)]
        top = max((e.high[2] for e in crossed), default=0.0)
        touched = tuple(e.label for e in crossed if any(
            v.on_path(v.ys(e.label, e)[0], e.high[2]) or v.on_path(v.ys(e.label, e)[1], e.high[2])
            for v in views))  # fmt: skip
        problem = _problem(plan, values, strap, left, right, crossed, top, ranks)
        outside = next(((e.label, v.shift) for v in views for e in crossed
                        if v.ys(e.label, e)[0] < left.y_cm - TOLERANCE_CM
                        or v.ys(e.label, e)[1] > right.y_cm + TOLERANCE_CM), None)  # fmt: skip
        shift_problem = (None if outside is None else
                         f"{outside[0]} would stand outside its lashing points if placed "
                         f"{abs(outside[1]):g} cm further {'left' if outside[1] < 0 else 'right'} "
                         "(placement tolerance)")  # fmt: skip
        planned_touched = tuple(e.label for e in crossed
                                if planned.on_path(e.low[1], e.high[2])
                                or planned.on_path(e.high[1], e.high[2]))  # fmt: skip
        found.append(StrapPath(number, strap, left, right, x_low, x_high,
                               tuple(e.label for e in crossed), touched, planned.hull, problem,
                               tuple(views), shift_problem, planned_touched))  # fmt: skip
    return tuple(found)


def clamp_loads_n(paths: Sequence[StrapPath], values: StrapValues) -> dict[str, float]:
    """The clamp force on the top of each touched unit, in N (ADR-0079 rules 13 and 14).

    Requirements: AR-05, EM-03.

    Every touched unit takes the full force of each strap touching it (no sharing); the
    forces of several straps add up. The load propagation passes them down to the floor.

    Args:
        paths: The plan's straps (:func:`strap_paths`).
        values: The rule-set values; ``clamp_n`` is the force of one strap.

    Returns:
        The force per touched unit label, sorted by label.
    """
    loads: dict[str, float] = {}
    for path in paths:
        for label in path.touched:
            loads[label] = loads.get(label, 0.0) + values.clamp_n
    return dict(sorted(loads.items()))


@dataclass(frozen=True)
class BlockCase:
    """One mass case of a tipping block: total mass (kg) and centre of gravity (cm)."""

    mass_kg: float
    centre: tuple[float, float, float]


@dataclass(frozen=True)
class Credit:
    """Straps that hold a block sideways: the paths, the leg angle and the count needed.

    ``alpha_deg`` is the flattest credited leg (capped); ``push`` the largest sideways push of
    one strap with uneven legs, ``|cos(left leg) - cos(right leg)|``, as a fraction of its
    tension (ADR-0079 rule 5a).
    """

    paths: tuple[StrapPath, ...]
    alpha_deg: float
    needed: int
    cartons: bool
    push: float


def _ineligible(label: str, article: Article) -> str | None:
    """Why a unit cannot be held by top-over lashing (ADR-0079 rule 8), or ``None``.

    Only box-like shapes (box, pallet, IBC, machine, roll cage) have the straight top edges the
    strap path assumes: bags, long goods and cylinders (standing or lying) get no credit.
    """
    shape = article.shape
    if not isinstance(shape, BoxShape | PalletShape | IbcShape | MachineShape | RollCageShape):
        return f"{label} is not box-like (bag, long goods or cylinder)"
    if article.packaging.type in _SOFT:
        return (f"{label} has {article.packaging.type.value} packaging, which may give way "
                "under a strap: declare its packaging")  # fmt: skip
    return None


@dataclass(frozen=True)
class BlockMember:
    """A unit of a tipping block as the credit needs it."""

    label: str
    box: Extent
    article: Article
    lying_cylinder: bool
    takes_load_on_top: bool


def tolerance_note(t: float) -> str:
    """The note ending a refusal the placement tolerance tightened (ADR-0081).

    Requirements: AR-05 (explainability).

    Args:
        t: The placement tolerance (cm).

    Returns:
        The note, with a leading space, or ``""`` when ``t`` is 0.
    """
    return (
        f" (counted with the units up to {t:g} cm off their position, placement tolerance)"
        if t > 0
        else ""
    )


def _judged(path: StrapPath, top: BlockMember, values: StrapValues, rise: float,
            lever: float) -> tuple[float, float, float] | str:  # fmt: skip
    """The capped leg, push and restoring term of a strap at its worst shift, or why not.

    The strap must bear on the block's top unit with both legs at least the minimum angle and
    a positive restoring term at every shift of the placement tolerance (ADR-0081); the
    flattest leg and the largest push over the shifts count. The planned position is judged
    fully first, so a strap that fails where the unit stands says so without the tolerance;
    the shifted positions follow, bearing first, then the legs, then the push.
    """
    if not path.shifted:
        return f"strap {path.number} has no path within the placement tolerance"
    views = sorted(path.shifted, key=lambda v: (abs(v.shift), v.shift))
    if any(v.shift and top.label not in v.moved for v in views):
        # The stack of the strap and the block are read apart: never judge it unmoved.
        return (f"strap {path.number}: {top.label} is not read as part of the stack it is "
                "credited to, so it cannot be judged within the placement tolerance")  # fmt: skip
    z = top.box.high[2]

    def prefix(view: Shifted) -> str:
        if not view.shift:
            return ""
        side = "left" if view.shift < 0 else "right"
        return (f"with {top.label} placed {abs(view.shift):g} cm further {side} (placement "
                "tolerance), ")  # fmt: skip

    def bearing(view: Shifted) -> str | None:
        y0, y1 = view.ys(top.label, top.box)
        if view.on_path(y0, z) and view.on_path(y1, z):
            return None
        return (
            f"{prefix(view)}strap {path.number} does not bear on {top.label}: a neighbour lifts it"
        )

    def legs(view: Shifted) -> tuple[float, float] | str:
        y0, y1 = view.ys(top.label, top.box)
        left, right = view.leg_deg(y0, z, -1), view.leg_deg(y1, z, +1)
        alpha = min(left, right)
        if alpha <= 0 or alpha < values.min_angle_deg - 1e-9:
            return (f"{prefix(view)}strap {path.number} leaves {top.label} at "
                    f"{max(alpha, 0.0):.0f} degrees, below {values.min_angle_deg:g}")  # fmt: skip
        return left, right

    # Rule 5a: with uneven legs the strap pushes the block sideways at its top, towards the
    # flatter leg, by T x |cos a_left - cos a_right|. Its moment about the tipping edge is taken
    # off the restoring one in either direction (conservative; secondary sources).
    def pushed(view: Shifted, left: float, right: float) -> float | str:
        one = abs(math.cos(math.radians(left)) - math.cos(math.radians(right)))
        capped = min(left, right, values.max_angle_deg)
        if math.sin(math.radians(capped)) - one * rise / lever <= 1e-9:
            return (f"{prefix(view)}strap {path.number} has uneven legs ({left:.0f} and "
                    f"{right:.0f} degrees): it pushes {top.label} over more than it holds "
                    "it")  # fmt: skip
        return one

    groups = [[v for v in views if not v.shift], [v for v in views if v.shift]]
    angles: list[tuple[Shifted, float, float]] = []
    for group in groups:
        for view in group:
            if (missing := bearing(view)) is not None:
                return missing
        found = []
        for view in group:
            got = legs(view)
            if isinstance(got, str):
                return got
            found.append((view, *got))
        for view, left, right in found:
            if isinstance(one := pushed(view, left, right), str):
                return one
        angles += found
    capped = min(min(left, right, values.max_angle_deg) for _, left, right in angles)
    push = max(abs(math.cos(math.radians(left)) - math.cos(math.radians(right)))
               for _, left, right in angles)  # fmt: skip
    restoring = math.sin(math.radians(capped)) - push * rise / lever
    if restoring <= 1e-9:  # the flattest leg and the largest push of different shifts
        return (f"strap {path.number} has uneven legs within the placement tolerance: it "
                f"pushes {top.label} over more than it holds it")  # fmt: skip
    return capped, push, restoring


def block_credit(paths: Sequence[StrapPath], values: StrapValues, members: Sequence[BlockMember],
                 support: Rect, rightward: bool, floor_unit: str, cases: Sequence[BlockCase],
                 coefficients: tuple[float, float, float, float]) -> Credit | str:  # fmt: skip
    """Whether the straps credited to ``floor_unit`` hold a block against sideways tipping.

    Requirements: AR-04, AR-05 (ADR-0079 rules 2 to 8, ADR-0081).

    Args:
        paths: The plan's straps (:func:`strap_paths`).
        values: The rule-set values of the lashing mode.
        members: The units of the block, the bottom unit first.
        support: The rectangle ``(x0, x1, y0, y1)`` the block tips about (cm).
        rightward: True for tipping to the right (larger y), false to the left.
        floor_unit: The unit on the floor whose stack holds the block.
        cases: The mass cases to hold; the count is the largest over them.
        coefficients: ``(c_t, c_z, fs, k)`` of the sideways tipping count (ADR-0078).

    Returns:
        The :class:`Credit`, or why there is none.
    """
    for member in members:
        reason = _ineligible(member.label, member.article)
        if reason is None and not member.takes_load_on_top:
            reason = f"{member.label} takes nothing on top"
        if reason is not None:
            return reason
    if any(m.box.low[1] < support[2] - TOLERANCE_CM or m.box.high[1] > support[3] + TOLERANCE_CM
           for m in members):  # fmt: skip
        return "its top overhangs its support across"
    top = max(members, key=lambda m: (m.box.high[2], m.label))
    if (top.box.low[1] > min(m.box.low[1] for m in members) + TOLERANCE_CM
            or top.box.high[1] < max(m.box.high[1] for m in members) - TOLERANCE_CM):  # fmt: skip
        return f"the strap would bear on {top.label} only, which does not cover the block across"
    own = [p for p in paths if p.strap.credited_to == floor_unit]
    if not own:
        return f"no strap is listed for the stack on {floor_unit}"
    # Rule 4: the swept range lies within every unit of the block, so each strap presses the
    # whole block down (a unit bridging to another stack or overhanging along x is not held).
    # ADR-0081: the block may stand t off along the length, so the range lies t inside it.
    t = values.placement_tolerance_cm
    x_in = max(m.box.low[0] for m in members) - TOLERANCE_CM + t
    x_out = min(m.box.high[0] for m in members) + TOLERANCE_CM - t
    c_t, c_z, fs, k = coefficients
    width = support[3] - support[2]
    lever = min(width, support[3] - top.box.low[1] if rightward else top.box.high[1] - support[2])
    bottom = members[0].box.low[2]
    rise = top.box.high[2] - bottom
    if lever <= TOLERANCE_CM:
        return "it has no width to lash against tipping"
    held: list[tuple[StrapPath, float, float, float]] = []
    reason = f"no strap credited to {floor_unit} lies within the block along its length" + (
        f", {t:g} cm inside its ends (placement tolerance)" if t > 0 else ""
    )
    for path in own:
        if path.problem is not None:
            reason = f"strap {path.number}: {path.problem}"
            continue
        if path.x_low < x_in or path.x_high > x_out:
            continue
        if path.shift_problem is not None:
            reason = f"strap {path.number}: {path.shift_problem}"
            continue
        judged = _judged(path, top, values, rise, lever)
        if isinstance(judged, str):
            reason = judged
            continue
        held.append((path, *judged))
    if not held:
        return reason
    if not cases:
        return "no mass case to hold"
    alpha_deg = min(a for _, a, _, _ in held)
    effective_deg = math.degrees(math.asin(min(1.0, min(r for _, _, _, r in held))))
    needed = 0
    for case in cases:
        arm = support[3] - case.centre[1] if rightward else case.centre[1] - support[2]
        count = tipping_lashing_count(case.mass_kg, c_t, c_z, arm, case.centre[2] - bottom,
                                      lever, fs, k, effective_deg, values.stf_n)  # fmt: skip
        if count is None:
            return "top-over straps give no restoring moment here"
        needed = max(needed, count)
    length = max(m.box.high[0] for m in members) - min(m.box.low[0] for m in members)
    if length > values.two_strap_length_cm + TOLERANCE_CM:
        needed = max(needed, values.min_straps)
        xs = [p.strap.x_cm for p, _, _, _ in held]
        for case in cases:
            # ADR-0081: the block may stand t off along the length.
            if not (any(x < case.centre[0] - t for x in xs)
                    and any(x > case.centre[0] + t for x in xs)):  # fmt: skip
                return (f"a block longer than {values.two_strap_length_cm:g} cm needs a strap on "
                        "each side of its centre of gravity"
                        + (f", more than {t:g} cm from it (placement tolerance)" if t > 0
                           else ""))  # fmt: skip
    if len(held) < needed:
        return f"{needed} straps must cross it, {len(held)} do{tolerance_note(t)}"
    cartons = any(m.article.packaging.type in _CARTONS for m in members)
    return Credit(tuple(p for p, _, _, _ in held), alpha_deg, needed, cartons,
                  max(push for _, _, push, _ in held))  # fmt: skip
