"""Top-over straps of the lashing mode, the engine's own assignment (AR-04, AR-05, ADR-0079).

Written apart from :mod:`tlo_validator.strapping` (ADR-0004): the validator judges every plan
again and never reads the engine's count. The engine is stricter where that is cheap.

- **Which stacks.** A column (each unit resting on exactly one unit, the next one on top)
  that tips only sideways unheld by the hold's own criterion (:meth:`Hold.unheld_tips`). With
  the mode on, the hold lets such a column stand (:class:`tlo_engine.hold.Hold`,
  ``strap_credit``). Any other floor stack that tips unheld (a branching stack, a forward or
  rearward tip) is refused with its reason, so the next round builds it otherwise.
- **Candidate straps.** A left and a right declared lashing point of at least the strap LC,
  at most half ``strap_anchor_offset_cm`` apart along the length, whose swept range (widened
  by ``strap_edge_margin_cm``) lies within every unit of the column. Anchors are taken in
  ascending x, then y, never twice in a plan.
- **A candidate holds** when no crossed unit lies outside the anchors, belongs to another
  stop or reaches within ``strap_min_top_clearance_cm`` of the roof, no movable bulkhead lies
  in its range, no touched unit is a cylinder or takes nothing on top, and both top corners of
  the column's top unit lie on its path (the upper convex hull of the anchors and the crossed
  units' top corners) with both legs at least ``min_top_over_angle_deg``.
- **Count.** At least the largest of: the friction lashing count of every interface in every
  direction (no wall credit, the friction factor of each interface's pair, the lowest of its
  row or column when unknown, never above the anti-slip or declared floor value), the tipping
  count of
  every block for each side (each unit at its worse mass, the uneven-leg push taken off), the
  minimum, and two straps for a block longer than ``two_strap_block_length_cm``, straddling
  every centre of gravity. At most one strap per 50 cm of the floor unit.
- **Clamp.** Each strap presses ``2 x max(strap_pretension_max_n, rule STF)`` on every unit
  it touches; every unit below counts it in full (:meth:`Hold.clamp_fits`).
- **Applied after** the last loading step of a unit in its swept range.
- **Placement tolerance (ADR-0081).** A crew places a column only to a few centimetres. Every
  check above holds with the column moved rigidly by ``-t``, ``0`` and ``+t`` across
  (``placement_tolerance_cm``): the flattest leg, the largest push and every unit touched at
  any of them count. Along the length, the swept range lies ``t`` inside every unit and the
  straps straddle each centre of gravity by more than ``t``.

The result is decision support to be checked by a trained person (AR-07).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from itertools import pairwise
from math import asin, atan2, ceil, cos, degrees, fsum, radians, sin
from typing import Final

from tlo_domain.article import CylinderShape, UndersideMaterial
from tlo_domain.load_list import LoadList
from tlo_domain.plan import MAX_STRAPS, UnplacedUnit
from tlo_domain.rules import RuleSet, SourcedValue
from tlo_domain.vehicle import BodyCertification, FloorMaterial, Vehicle

from tlo_engine.airflow import cooled
from tlo_engine.geometry import TOLERANCE_CM, Placed
from tlo_engine.hold import G, Hold
from tlo_engine.lashing import straps_against_sliding

__all__ = [
    "ANGLE_MARGIN_DEG",
    "StrapAssignment",
    "StrapSettings",
    "assign_straps",
    "lashing_possible",
    "strap_settings",
]

#: Vehicles up to this gross weight are vans: no credit (ADR-0079 rule 15).
_VAN_KG: Final = 3500.0

#: One strap per this length of the floor unit at most (ADR-0078 "impractical").
_SPACING_CM: Final = 50.0

#: Floor classes of the EN 12195-1 friction table, by floor material (ADR-0078 section 6).
_FLOORS: Final = {
    FloorMaterial.WOOD: "plywood", FloorMaterial.HARDWOOD: "plywood",
    FloorMaterial.PLYWOOD: "plywood", FloorMaterial.FILM_FACED_PLYWOOD: "plywood",
    FloorMaterial.ALUMINIUM_T_FLOOR: "grooved_aluminium", FloorMaterial.ALUMINIUM: "steel_sheet",
    FloorMaterial.STEEL: "steel_sheet",
}  # fmt: skip

#: Underside classes of the table, by underside material.
_UNDERSIDES: Final = {UndersideMaterial.WOOD: "planed_wood", UndersideMaterial.PLASTIC: "plastic",
                      UndersideMaterial.STEEL: "steel"}  # fmt: skip

#: The engine's margins inside the validator's criteria (rounding only).
ANGLE_MARGIN_DEG: Final = 1e-6
_COUNT_MARGIN: Final = 1e-6
#: The longest detail an unplaced unit carries (``tlo_domain.plan.Text``).
_DETAIL_MAX: Final = 1000
#: Left and right tipping directions (0 forward, 1 rearward, 2 left, 3 right).
_SIDEWAYS: Final = frozenset({2, 3})


@dataclass(frozen=True)
class StrapSettings:
    """The rule-set values the engine reads for the straps (ADR-0079).

    Attributes:
        offset_cm: Largest offset of a strap's two anchors along the length (cm).
        margin_cm: Margin of a strap's swept range beyond its anchors (cm).
        clamp_n: Clamp force of one strap, ``2 x max(pretension, STF)`` (N).
        min_straps: Straps of a block longer than ``two_strap_cm``.
        two_strap_cm: Length above which a block needs two straps (cm).
        min_angle_deg: Smallest leg angle a strap is credited with (degrees).
        cap_deg: Largest leg angle counted (degrees).
        clearance_cm: Room a strap needs between the load's top and the roof (cm).
        lc_n: Lashing capacity a lashing point needs, from the rule set (N).
        stf_n: Standard tension force counted, the declared one where lower (N).
        k: Tension transfer factor.
        f_mu: Friction safety factor.
        c: Acceleration coefficients forward, rearward, left, right.
        c_tip: Sideways coefficient for tipping.
        c_z: Vertical coefficient.
        fs: Safety factors forward, rearward, left, right.
        minimum: Smallest number of straps of a column.
        table: Friction factors by underside and floor class.
        anti_slip: Friction factor of an anti-slip mat.
        floor: The vehicle's floor material.
        declared_mu: The vehicle's declared floor friction factor.
        tolerance_cm: Placement tolerance of a strapped column across and along (cm,
            ADR-0081).
        mat_thickness_cm: Thickness of an anti-slip mat, ``None`` when the load list has no
            mats or a value is missing (ADR-0082).
        on_mat: Whether the floor unit of the column being counted stands on a mat.
    """

    offset_cm: float
    margin_cm: float
    clamp_n: float
    min_straps: int
    two_strap_cm: float
    min_angle_deg: float
    cap_deg: float
    clearance_cm: float
    lc_n: float
    stf_n: float
    k: float
    f_mu: float
    c: tuple[float, float, float, float]
    c_tip: float
    c_z: float
    fs: tuple[float, float, float, float]
    minimum: int
    table: dict[tuple[str, str], float]
    anti_slip: float | None
    floor: FloorMaterial | None
    declared_mu: float | None
    tolerance_cm: float
    mat_thickness_cm: float | None = None
    on_mat: bool = False

    def mu(self, underside: UndersideMaterial | None, at_floor: bool) -> float:
        """The friction factor under a unit: its pair, else the lowest of its row or column.

        On units (not the floor) the lowest for its underside on any floor. A floor declared
        anti-slip, or a listed anti-slip mat under the column (``on_mat``), gives the mat value
        without the table; a declared floor value counts where lower (ADR-0082 rules 3 and 7,
        never above the validator's reading).
        """
        if (
            at_floor
            and self.anti_slip is not None
            and (self.on_mat or self.floor is FloorMaterial.ANTI_SLIP)
        ):
            if self.declared_mu is not None:
                return min(self.anti_slip, self.declared_mu)
            return self.anti_slip
        under = _UNDERSIDES.get(underside) if underside is not None else None
        floor = _FLOORS.get(self.floor) if at_floor and self.floor is not None else None
        values = [v for (u, f), v in self.table.items()
                  if (under is None or u == under) and (floor is None or f == floor)]  # fmt: skip
        mu = min(values)
        if at_floor and self.declared_mu is not None:
            mu = min(mu, self.declared_mu)
        return mu


def _value(field: SourcedValue | None) -> float | None:
    return None if field is None else field.value


def strap_settings(load_list: LoadList, vehicle: Vehicle, rules: RuleSet) -> StrapSettings | None:
    """The rule-set values of the straps for one load list and vehicle (ADR-0079).

    Requirements: AR-05.

    Args:
        load_list: The load list; its ``securing`` may declare a weaker strap.
        vehicle: The vehicle.
        rules: The rule set (``lashing.*``, accelerations, friction).

    Returns:
        The values, or ``None`` when one is missing or the mode cannot credit (a van, an ISO
        27956 body, declared straps below the rule set's LC).
    """
    lash, acc, sec = rules.lashing, rules.accelerations, rules.securing
    raw = [
        lash.strap_anchor_offset_cm, lash.strap_edge_margin_cm, lash.strap_pretension_max_n,
        lash.min_straps_per_unblocked_block, lash.two_strap_block_length_cm,
        lash.min_top_over_angle_deg, lash.max_vertical_angle_deg,
        lash.strap_min_top_clearance_cm, lash.strap_lc_n, lash.strap_stf_n,
        lash.tension_transfer_k, sec.friction_safety_factor, acc.forward_g, acc.rearward_g,
        acc.sideways_g, acc.sideways_tipping_g, sec.vertical_acceleration_g, lash.fs_forward,
        lash.fs_rearward, lash.fs_sideways, lash.min_top_over_lashings,
        # Read like the validator, though vans get no credit here: a rule set without it is
        # incomplete for the mode.
        lash.light_vehicle_sideways_g,
        lash.placement_tolerance_cm,
    ]  # fmt: skip
    values = [_value(f) for f in raw]
    table: dict[tuple[str, str], float] = {}
    for under in _UNDERSIDES.values():
        for floor_class in sorted(set(_FLOORS.values())):
            found = _value(getattr(rules.friction, f"{under}_on_{floor_class}", None))
            if found is None:
                return None
            table[(under, floor_class)] = found
    if any(v is None for v in values):
        return None
    v = [float(x) for x in values if x is not None]
    (offset, margin, pretension, min_straps, two_strap, min_angle, cap, clearance, lc, stf, k,
     f_mu, forward, rearward, side, side_tip, c_z, fs_f, fs_r, fs_s, minimum,
     _light, tolerance) = v  # fmt: skip
    securing = load_list.securing
    if securing is not None and securing.strap_lc_n is not None and securing.strap_lc_n < lc:
        return None
    if (vehicle.weights.gross_vehicle_weight_kg <= _VAN_KG
            or vehicle.equipment.body_certification is BodyCertification.ISO_27956):  # fmt: skip
        return None
    declared = securing.strap_stf_n if securing is not None else None
    mats = securing is not None and securing.anti_slip_mats
    thickness = _value(sec.anti_slip_mat_thickness_cm)
    anti_slip = _value(sec.anti_slip_mat_min_friction)
    return StrapSettings(
        offset_cm=offset, margin_cm=margin, clamp_n=2 * max(pretension, stf),
        min_straps=ceil(min_straps), two_strap_cm=two_strap, min_angle_deg=min_angle,
        cap_deg=cap, clearance_cm=clearance, lc_n=lc,
        stf_n=(min(stf, declared) if declared is not None else stf) * (1 - _COUNT_MARGIN),
        k=k, f_mu=f_mu, c=(forward, rearward, side, side), c_tip=max(side, side_tip), c_z=c_z,
        fs=(fs_f, fs_r, fs_s, fs_s), minimum=ceil(minimum), table=table,
        anti_slip=anti_slip, floor=vehicle.floor.material,
        declared_mu=vehicle.floor.friction_coefficient, tolerance_cm=tolerance,
        # Missing values mean no mat: the plan is counted without one (ADR-0082 rule 4). Never
        # in a cooled body: the lift would enter the air gaps, and ice makes a mat useless.
        mat_thickness_cm=(thickness if mats and anti_slip is not None and not cooled(vehicle)
                          else None),
    )  # fmt: skip


def lashing_possible(load_list: LoadList, vehicle: Vehicle, rules: RuleSet) -> bool:
    """Whether the lashing mode can credit any strap for this load list and vehicle (ADR-0079).

    Requirements: AR-05.

    Args:
        load_list: The load list; its ``securing`` turns the mode on.
        vehicle: The vehicle, with its lashing points.
        rules: The rule set.

    Returns:
        True when the mode is on, every value is in the rule set, the vehicle is no van and
        has lashing points of at least the strap LC on both halves of the width.
    """
    if not load_list.lashing_mode():
        return False
    settings = strap_settings(load_list, vehicle, rules)
    if settings is None:
        return False
    half = vehicle.interior.width_cm / 2
    strong = [p.position.y_cm for p in vehicle.equipment.lashing_points
              if p.capacity_n >= settings.lc_n]  # fmt: skip
    return any(y < half for y in strong) and any(y > half for y in strong)


@dataclass(frozen=True)
class StrapAssignment:
    """The straps the engine lists, and the floor stacks it could not hold (ADR-0079).

    Attributes:
        straps: The strap records (``left_anchor``, ``right_anchor``, ``x_cm``,
            ``credited_to``, ``after_rank``), sorted as the plan keeps them.
        failed: Why each floor stack no strap set holds is refused, by its floor unit.
        members: Every unit of those stacks, which the next lashing round may not hold with
            straps.
        reasons: The refusal reason of each unit in ``members``.
        mats: The equipment records of the anti-slip mats (``kind``, ``unit_ids``,
            ``reason``, ``requirement``), one per floor unit counted on a mat, in loading
            order (ADR-0082).
        edges: The equipment records of the edge protectors (``kind``, ``unit_ids``,
            ``straps``, ``purpose``, ``reason``), one per unit a listed strap bears on, in
            loading order (ADR-0083).
    """

    straps: tuple[dict[str, object], ...]
    failed: dict[str, str]
    members: frozenset[str]
    reasons: dict[str, str]
    mats: tuple[dict[str, object], ...] = ()
    edges: tuple[dict[str, object], ...] = ()

    @property
    def equipment(self) -> tuple[dict[str, object], ...]:
        """The plan's equipment list: the mats, then the edge protectors, each in loading order."""
        return self.mats + self.edges


@dataclass(frozen=True)
class _Path:
    """One candidate strap: anchors, swept range, crossed and touched units, hull.

    ``moved`` are the units of the column shifted by ``shift`` across (ADR-0081); the hull and
    the touched units are those of that shifted position.
    """

    left: int
    right: int
    x_cm: float
    x_low: float
    x_high: float
    crossed: tuple[Placed, ...]
    touched: tuple[Placed, ...]
    hull: tuple[tuple[float, float], ...]
    moved: frozenset[str]
    shift: float

    def ys(self, p: Placed) -> tuple[float, float]:
        """The unit's left and right faces at this path's shift (cm)."""
        s = self.shift if p.unit_id in self.moved else 0.0
        return p.low[1] + s, p.high[1] + s


def _shifts(settings: StrapSettings) -> tuple[float, ...]:
    """The shifts across a strapped column is checked at: the centre and both ends (ADR-0081).

    The leg angles, the push and the touched units are monotone in the shift while the column
    stays within the anchors, so the ends of ``[-t, +t]`` carry the worst case; the centre is
    kept as a guard.
    """
    t = settings.tolerance_cm
    return (0.0,) if t <= 0 else (-t, 0.0, t)


def _hull(points: list[tuple[float, float]]) -> tuple[tuple[float, float], ...]:
    """The upper convex hull of the points in (y, z), left to right."""
    upper: list[tuple[float, float]] = []
    for point in sorted(set(points)):
        while len(upper) >= 2:
            (ay, az), (by, bz) = upper[-2], upper[-1]
            # Keep b only if it lies strictly above the chord from a to the new point.
            if (by - ay) * (point[1] - az) - (bz - az) * (point[0] - ay) < 0:
                break
            upper.pop()
        upper.append(point)
    return tuple(upper)


def _height(hull: tuple[tuple[float, float], ...], y: float) -> float:
    if y <= hull[0][0]:
        return hull[0][1]
    for (y0, z0), (y1, z1) in pairwise(hull):
        if y <= y1:
            return z0 if y1 <= y0 else z0 + (z1 - z0) * (y - y0) / (y1 - y0)
    return hull[-1][1]


def _leg_deg(hull: tuple[tuple[float, float], ...], y: float, z: float, side: int) -> float:
    """The angle of the path leaving ``(y, z)`` outwards (``side`` -1 left, +1 right)."""
    if any(abs(py - y) <= TOLERANCE_CM / 2 and pz < z - TOLERANCE_CM for py, pz in hull):
        return 90.0
    outward = [p for p in hull if (p[0] - y) * side > TOLERANCE_CM]
    if not outward:
        return 0.0
    py, pz = outward[0] if side > 0 else outward[-1]
    return degrees(atan2(z - pz, abs(py - y)))


def _path(vehicle: Vehicle, placed: Sequence[Placed], left: int, right: int,
          settings: StrapSettings, moved: frozenset[str] = frozenset(),
          shift: float = 0.0) -> _Path:  # fmt: skip
    """The strap between two anchors with the ``moved`` units shifted by ``shift`` across."""
    points = vehicle.equipment.lashing_points
    a, b = points[left].position, points[right].position
    x_low = min(a.x_cm, b.x_cm) - settings.margin_cm
    x_high = max(a.x_cm, b.x_cm) + settings.margin_cm
    crossed = tuple(p for p in placed if p.high[0] > x_low + TOLERANCE_CM
                    and p.low[0] < x_high - TOLERANCE_CM)  # fmt: skip
    path = _Path(left, right, (a.x_cm + b.x_cm) / 2, x_low, x_high, crossed, (), (), moved,
                 shift)  # fmt: skip
    faces = [(path.ys(p), p.high[2]) for p in crossed]
    corners = [(y0, z) for (y0, _), z in faces] + [(y1, z) for (_, y1), z in faces]
    hull = _hull([(a.y_cm, a.z_cm), (b.y_cm, b.z_cm), *corners])
    # Lenient: every unit the validator may count as touched takes the clamp here too.
    touched = tuple(p for p, ((y0, y1), z) in zip(crossed, faces, strict=True)
                    if z >= _height(hull, y0) - 2 * TOLERANCE_CM
                    or z >= _height(hull, y1) - 2 * TOLERANCE_CM)  # fmt: skip
    return replace(path, touched=touched, hull=hull)


def _usable(vehicle: Vehicle, hold: Hold, path: _Path, settings: StrapSettings) -> bool:
    """The strap problems of ADR-0079 rules 9 to 12 and 14, read strictly."""
    points = vehicle.equipment.lashing_points
    a, b = points[path.left].position, points[path.right].position
    if any(path.ys(p)[0] < a.y_cm or path.ys(p)[1] > b.y_cm for p in path.crossed):
        return False
    if len({p.stop for p in path.crossed}) > 1:
        return False
    top = max((p.high[2] for p in path.crossed), default=0.0)
    if top > vehicle.interior.height_cm - settings.clearance_cm - TOLERANCE_CM:
        return False
    for front in hold.bulkheads:
        layout = vehicle.multi_temperature
        thickness = max((b.thickness_cm for b in layout.bulkheads), default=0.0) if layout else 0.0
        if front < path.x_high + TOLERANCE_CM and front + thickness > path.x_low - TOLERANCE_CM:
            return False
    return not any(isinstance(p.article.shape, CylinderShape) or hold.takes_nothing_on_top(p)
                   for p in path.touched)  # fmt: skip


def _legs(path: _Path, top: Placed) -> tuple[float, float] | None:
    """Both legs at the top unit's corners, or ``None`` when the strap does not bear on it."""
    z, (y0, y1) = top.high[2], path.ys(top)
    if (
        z < _height(path.hull, y0) - TOLERANCE_CM / 2
        or z < _height(path.hull, y1) - TOLERANCE_CM / 2
    ):
        return None
    return _leg_deg(path.hull, y0, z, -1), _leg_deg(path.hull, y1, z, +1)


def _block_count(hold: Hold, column: Sequence[Placed], index: int, flattest: float,
                 push: float, settings: StrapSettings) -> int | None:  # fmt: skip
    """Straps for the block from ``column[index]`` up, both sides, alone and as a block.

    ``flattest`` is the flattest leg (degrees) and ``push`` the largest uneven-leg push (a
    fraction of the tension) of the candidate straps: together never better than any strap.
    """
    bottom, block, top = column[index], column[index:], column[-1]
    support = hold.support_of(bottom)
    if support is None:
        return None
    y0, y1 = support[2], support[3]
    if any(p.low[1] < y0 or p.high[1] > y1 for p in block):
        return None  # overhangs its support across (rule 5)
    alpha = min(flattest, settings.cap_deg) - ANGLE_MARGIN_DEG
    rise = top.high[2] - bottom.low[2]
    worst = 0.0
    for rightward in (False, True):
        lever = min(y1 - y0, y1 - top.low[1] if rightward else top.high[1] - y0)
        if lever <= TOLERANCE_CM:
            return None
        restoring = sin(radians(alpha)) - push * rise / lever
        if restoring <= _COUNT_MARGIN:
            return None
        hold_n = (settings.k / 2) * settings.stf_n * restoring * lever
        terms = []
        for p in block:
            _, gy, gz = p.centre_of_gravity()
            arm = y1 - gy if rightward else gy - y0
            moment = settings.c_tip * (gz - bottom.low[2]) - settings.c_z * arm
            terms.append(p.mass_high_kg * moment if moment > 0 else p.mass_low_kg * moment)
        _, gy, gz = bottom.centre_of_gravity()
        arm = y1 - gy if rightward else gy - y0
        alone = bottom.mass_high_kg * (settings.c_tip * (gz - bottom.low[2]) - settings.c_z * arm)
        tipping = max(fsum(terms), alone, 0.0) * G * settings.fs[3 if rightward else 2]
        worst = max(worst, tipping / hold_n)
    return ceil(worst * (1 + _COUNT_MARGIN))


def _stack_count(column: Sequence[Placed], flattest: float, push: float,
                 settings: StrapSettings) -> int | None:  # fmt: skip
    """Friction lashing at every interface in every direction, no wall credit (ADR-0078)."""
    alpha = min(flattest, settings.cap_deg) - ANGLE_MARGIN_DEG
    straps = settings.minimum
    for index in range(len(column)):
        mass = fsum(p.mass_high_kg for p in column[index:])
        mu = settings.mu(column[index].article.underside_material, index == 0)
        if mu <= 0:
            return None  # no friction: lashing by friction holds nothing
        for k in range(4):
            angle = alpha
            if k >= 2:
                left = sin(radians(alpha)) - push / (settings.k * settings.f_mu * mu)
                if left <= _COUNT_MARGIN:
                    return None
                angle = degrees(asin(min(1.0, left)))
            count = straps_against_sliding(mass, settings.c[k], mu, settings.f_mu,
                                           settings.c_z, settings.fs[k], settings.k, angle,
                                           settings.stf_n)  # fmt: skip
            if count is None:
                return None
            straps = max(straps, count)
    return straps


def _spread(paths: list[_Path], n: int) -> list[_Path]:
    """``n`` paths spread over the length: the first, the last and evenly between."""
    if n == 1:
        return [paths[len(paths) // 2]]
    return [paths[round(i * (len(paths) - 1) / (n - 1))] for i in range(n)]


def _column_straps(
    vehicle: Vehicle,
    hold: Hold,
    placed: Sequence[Placed],
    column: list[Placed],
    used: set[int],
    settings: StrapSettings,
) -> tuple[list[_Path], bool] | str:
    """The straps of one column and whether it stands on an anti-slip mat, or why not.

    The column is counted bare first. With the mats input on, a mat is used only when its
    friction exceeds the bare reading and it lowers the count or alone lets the straps hold
    the column, and when the column lifted by the mat keeps the strap's top clearance
    (ADR-0082 rules 4 and 5).
    """
    bare = _column_straps_tolerant(vehicle, hold, placed, column, used, settings)
    thickness = settings.mat_thickness_cm
    if thickness is None:
        return bare if isinstance(bare, str) else (bare, False)
    under = column[0].article.underside_material
    mat = replace(settings, on_mat=True)
    top = max(p.high[2] for p in column) + thickness
    room = vehicle.interior.height_cm - settings.clearance_cm - TOLERANCE_CM
    if mat.mu(under, True) <= settings.mu(under, True) or top > room:
        return bare if isinstance(bare, str) else (bare, False)
    with_mat = _column_straps_tolerant(vehicle, hold, placed, column, used, mat)
    if not isinstance(with_mat, str) and (isinstance(bare, str) or len(with_mat) < len(bare)):
        return with_mat, True
    return bare if isinstance(bare, str) else (bare, False)


def _column_straps_tolerant(vehicle: Vehicle, hold: Hold, placed: Sequence[Placed],
                            column: list[Placed], used: set[int],
                            settings: StrapSettings) -> list[_Path] | str:  # fmt: skip
    """The straps of one column, or why it cannot be held.

    A column the straps hold at its planned position but not within the placement tolerance is
    refused with a reason naming the tolerance (ADR-0081).
    """
    result = _column_straps_at(vehicle, hold, placed, column, used, settings)
    t = settings.tolerance_cm
    if isinstance(result, str) and t > 0:
        exact = _column_straps_at(vehicle, hold, placed, column, used,
                                  replace(settings, tolerance_cm=0.0))  # fmt: skip
        if not isinstance(exact, str):
            return (f"its straps would hold it only if placed exactly; a placement error of up "
                    f"to {t:g} cm across or along could make them fail ({result}; placement "
                    "tolerance)")  # fmt: skip
    return result


def _column_straps_at(vehicle: Vehicle, hold: Hold, placed: Sequence[Placed],
                      column: list[Placed], used: set[int],
                      settings: StrapSettings) -> list[_Path] | str:  # fmt: skip
    """The straps of one column at every shift of the placement tolerance, or why not."""
    top = column[-1]
    if not all(hold.may_be_strapped(p) for p in column):
        return "a unit of it may not be strapped (shape, packaging or nothing on top)"
    if any(p.low[1] < top.low[1] or p.high[1] > top.high[1] for p in column):
        return "its top unit does not cover it across"
    t = settings.tolerance_cm
    # Along the length the column may stand t off too: the swept range stays t inside it.
    lo = max(p.low[0] for p in column) + settings.margin_cm + TOLERANCE_CM / 2 + t
    hi = min(p.high[0] for p in column) - settings.margin_cm - TOLERANCE_CM / 2 - t
    moved = frozenset(p.unit_id for p in column)
    shifts = _shifts(settings)
    half = vehicle.interior.width_cm / 2
    points = vehicle.equipment.lashing_points
    order = sorted(range(len(points)), key=lambda i: (points[i].position.x_cm,
                                                      points[i].position.y_cm, i))  # fmt: skip
    strong = [i for i in order if i not in used and points[i].capacity_n >= settings.lc_n
              and lo <= points[i].position.x_cm <= hi]  # fmt: skip
    lefts = [i for i in strong if points[i].position.y_cm < half]
    rights = [i for i in strong if points[i].position.y_cm > half]
    taken: set[int] = set()
    paths: list[_Path] = []
    found: list[tuple[float, float]] = []
    for left in lefts:
        lx = points[left].position.x_cm
        near = [r for r in rights if r not in taken
                and abs(points[r].position.x_cm - lx) <= settings.offset_cm / 2]  # fmt: skip
        if not near:
            continue
        right = min(near, key=lambda r: (abs(points[r].position.x_cm - lx), order.index(r)))
        # ADR-0081: the strap must hold the column at every shift; the worst case counts.
        variants = [_path(vehicle, placed, left, right, settings, moved, s) for s in shifts]
        if not all(_usable(vehicle, hold, v, settings) for v in variants):
            continue
        legs_at = [_legs(v, top) for v in variants]
        every = [legs for legs in legs_at if legs is not None]
        if len(every) < len(variants) or any(
            min(legs) < settings.min_angle_deg + ANGLE_MARGIN_DEG for legs in every
        ):
            continue
        taken.update((left, right))
        touched = {p.unit_id for v in variants for p in v.touched}
        centre = variants[shifts.index(0.0)]
        paths.append(replace(centre, touched=tuple(p for p in centre.crossed
                                                   if p.unit_id in touched)))  # fmt: skip
        found += every
    if not paths:
        return "no pair of lashing points gives a usable strap over it"
    # The flattest leg and the largest push of any candidate at any shift: whichever hold.
    flattest = min(min(legs) for legs in found)
    push = max(abs(cos(radians(a)) - cos(radians(b))) for a, b in found)
    counts = [_stack_count(column, flattest, push, settings)]
    counts += [_block_count(hold, column, i, flattest, push, settings) for i in range(len(column))]
    if any(c is None for c in counts):
        return "straps cannot hold it (angle, uneven legs or friction)"
    needed = max(c for c in counts if c is not None)
    length = max(p.high[0] for p in column) - min(p.low[0] for p in column)
    long_block = length > settings.two_strap_cm - TOLERANCE_CM
    if long_block:
        needed = max(needed, settings.min_straps, 2)
    floor_length = column[0].high[0] - column[0].low[0]
    limit = max(1, int(floor_length // _SPACING_CM))
    if needed > limit:
        return f"it needs {needed} straps, more than one per {_SPACING_CM:g} cm"
    if needed > len(paths):
        return f"it needs {needed} straps, {len(paths)} pairs of lashing points fit"
    chosen = _spread(paths, max(needed, 1))
    if long_block:
        xs = [p.x_cm for p in chosen]
        centres = [p.centre_of_gravity()[0] for p in column]
        for index in range(len(column)):
            block = column[index:]
            total = fsum(p.mass_high_kg for p in block)
            centres.append(fsum(p.mass_high_kg * p.centre_of_gravity()[0] for p in block) / total)
        if not all(min(xs) < cx - TOLERANCE_CM - t and max(xs) > cx + TOLERANCE_CM + t
                   for cx in centres):  # fmt: skip
            return "its straps cannot straddle its centre of gravity"
    return chosen


def assign_straps(load_list: LoadList, vehicle: Vehicle, hold: Hold,
                  rules: RuleSet) -> StrapAssignment:  # fmt: skip
    """The straps for every column that tips sideways, or the columns that cannot be held.

    Requirements: AR-04, AR-05 (ADR-0079 sections 2 and 3).

    Args:
        load_list: The load list; its ``securing`` turns the mode on.
        vehicle: The vehicle, with its lashing points.
        hold: The plan's units on board, in loading order
            (:func:`tlo_engine.hold.hold_for_plan`), whose criteria decide which columns tip
            sideways.
        rules: The rule set (``lashing.*``, accelerations, friction).

    Returns:
        The strap records sorted as the plan keeps them, the floor units of the columns no
        strap set holds (with the reason), and the units of those columns.
    """
    placed = list(hold.placed)
    ranks = {p.unit_id: i for i, p in enumerate(placed, start=1)}
    failed: dict[str, str] = {}
    stacks: dict[str, list[Placed]] = {}
    columns = []
    for p in placed:
        if p.low[2] > TOLERANCE_CM:
            continue
        tips = hold.unheld_tips(p)
        if not tips:
            continue
        column = hold.column_of(p)
        stacks[p.unit_id] = column if column is not None else hold.stack_of(p)
        if column is None:
            failed[p.unit_id] = "it tips and is no single column straps could hold"
        elif not tips <= _SIDEWAYS:
            failed[p.unit_id] = "it tips forward or rearward, which top-over straps do not hold"
        else:
            columns.append(column)
    if not stacks:
        return StrapAssignment((), {}, frozenset(), {})
    settings = strap_settings(load_list, vehicle, rules) if load_list.lashing_mode() else None
    chosen: list[tuple[list[Placed], list[_Path]]] = []
    on_mat: set[str] = set()
    used: set[int] = set()
    for column in columns:
        if settings is None:
            failed[column[0].unit_id] = "the lashing mode cannot credit straps here"
            continue
        result = _column_straps(vehicle, hold, placed, column, used, settings)
        if isinstance(result, str):
            failed[column[0].unit_id] = result
            continue
        paths, mat = result
        used.update(i for path in paths for i in (path.left, path.right))
        chosen.append((column, paths))
        if mat:
            on_mat.add(column[0].unit_id)
    if settings is not None:
        failed.update(_clamp_failures(hold, chosen, settings))
        # Only columns whose straps are listed can cross a mat (a refused column lists none).
        failed.update(_mat_conflicts([c for c in chosen if c[0][0].unit_id not in failed],
                                     on_mat))  # fmt: skip
    straps = []
    for column, paths in chosen:
        if column[0].unit_id in failed:
            continue
        for path in paths:
            straps.append({
                "left_anchor": path.left, "right_anchor": path.right, "x_cm": path.x_cm,
                "credited_to": column[0].unit_id,
                "after_rank": max(ranks[p.unit_id] for p in path.crossed),
            })  # fmt: skip
    if len(straps) > MAX_STRAPS:  # more than a plan lists: none of them is credited
        for column, _ in chosen:
            failed.setdefault(column[0].unit_id, "the plan would list too many straps")
        straps = []
    mats = tuple(_mat_record(p, settings) for p in placed
                 if p.unit_id in on_mat and p.unit_id not in failed
                 and settings is not None)  # fmt: skip
    straps.sort(key=lambda s: (s["x_cm"], s["credited_to"], s["left_anchor"]))
    reasons = {p.unit_id: failed[root] for root, stack in sorted(stacks.items())
               if root in failed for p in stack}  # fmt: skip
    listed = [paths for column, paths in chosen if column[0].unit_id not in failed]
    # A mat lifts its column by up to its thickness (ADR-0082 §2), which the paths leave out:
    # units that close below the hull may touch a strap too, so they get a protector as well.
    band = (settings.mat_thickness_cm or 0.0) if mats and settings is not None else 0.0
    edges = _edge_records(placed, straps, listed, band) if straps else ()
    return StrapAssignment(tuple(straps), failed, frozenset(reasons), reasons, mats, edges)


#: Packagings a strap cuts into (ADR-0083 rule 3); ``none`` too: the goods' own surface.
_GIVES_WAY: Final = frozenset({
    "single_wall_carton", "double_wall_carton", "triple_wall_carton", "film", "none",
    "unknown", "other",
})  # fmt: skip


def _edge_purpose(unit: Placed) -> str:
    """Why an edge protector goes on a (non-cylindrical) unit (ADR-0083 rule 3).

    ``packaging`` when the strap could cut into the goods or their packaging (undeclared
    fragility counts as fragile, DM-03), ``strap`` when a crate's or a steel frame's edge could
    cut the strap.
    """
    article = unit.article
    fragility = article.contents.fragility
    if (
        article.packaging.type.value in _GIVES_WAY
        or fragility is None
        or fragility.value in {"medium", "high"}
    ):
        return "packaging"
    return "strap"


def _edge_records(placed: Sequence[Placed], straps: Sequence[dict[str, object]],
                  listed: Sequence[Sequence[_Path]],
                  band_cm: float = 0.0) -> tuple[dict[str, object], ...]:  # fmt: skip
    """The edge protectors under the listed straps, one per unit in loading order (ADR-0083).

    Every unit a listed strap touches at any shift of the placement tolerance (read leniently,
    :func:`_path`) gets one, except a cylinder (rounded edges). The strap numbers are the
    straps' 1-based places in the plan's sorted list. With a mat in the plan, ``band_cm`` is its
    thickness: a crossed unit whose top lies within it below the strap's hull is listed too
    (conservative; the validator accepts a protector on any crossed unit).
    """
    numbers = {(s["left_anchor"], s["right_anchor"]): i for i, s in enumerate(straps, start=1)}
    under: dict[str, set[int]] = {}
    for paths in listed:
        for path in paths:
            near = [p for p in path.crossed if band_cm > 0 and _under_hull(path, p, band_cm)]
            for p in (*path.touched, *near):
                if not isinstance(p.article.shape, CylinderShape):
                    under.setdefault(p.unit_id, set()).add(numbers[(path.left, path.right)])
    records: list[dict[str, object]] = []
    for p in placed:
        if p.unit_id not in under:
            continue
        numbers_of = sorted(under[p.unit_id])
        purpose = _edge_purpose(p)
        which = ("the goods or their packaging from the straps" if purpose == "packaging"
                 else "the straps from its sharp edges")  # fmt: skip
        many = len(numbers_of) > 1
        records.append({
            "kind": "edge_protector", "unit_ids": (p.unit_id,), "straps": tuple(numbers_of),
            "purpose": purpose,
            "reason": (f"edge protectors where strap{'s' if many else ''} "
                       f"{', '.join(map(str, numbers_of))} bear{'' if many else 's'} on the top "
                       f"edges of {p.unit_id}: they protect {which} (AR-06)"),
        })  # fmt: skip
    return tuple(records)


def _under_hull(path: _Path, p: Placed, band_cm: float) -> bool:
    """Whether a top corner of ``p`` lies within ``band_cm`` below the strap's hull."""
    y0, y1 = path.ys(p)
    z = p.high[2]
    return any(z >= _height(path.hull, y) - 2 * TOLERANCE_CM - band_cm for y in (y0, y1))


def _mat_conflicts(chosen: list[tuple[list[Placed], list[_Path]]],
                   on_mat: set[str]) -> dict[str, str]:  # fmt: skip
    """The columns on a mat that a strap of another column crosses (ADR-0082 rule 5).

    The mat lifts the column; the other column's strap was laid out without that lift, so its
    clearance and path no longer hold. Such a column is refused rather than checked lifted.
    """
    failed: dict[str, str] = {}
    for column, _ in chosen:
        root = column[0].unit_id
        if root not in on_mat:
            continue
        # The whole lifted column: an upper unit may stick out beyond the floor unit along x.
        low, high = min(p.low[0] for p in column), max(p.high[0] for p in column)
        for other, paths in chosen:
            if other[0].unit_id != root and any(
                p.x_low < high - TOLERANCE_CM and p.x_high > low + TOLERANCE_CM for p in paths
            ):
                failed[root] = (f"its anti-slip mat would lift it under a strap of "
                                f"{other[0].unit_id}")  # fmt: skip
                break
    return failed


def _mat_record(unit: Placed, settings: StrapSettings) -> dict[str, object]:
    """The equipment record of the anti-slip mat under one floor unit (ADR-0082 rule 4)."""
    bare = settings.mu(unit.article.underside_material, True)
    mat = replace(settings, on_mat=True).mu(unit.article.underside_material, True)
    return {
        "kind": "anti_slip_mat", "unit_ids": (unit.unit_id,),
        "reason": (f"anti-slip mat under the whole footprint of {unit.unit_id}: its straps are "
                   f"counted with friction {mat:g} instead of {bare:g} (AR-06)"),
    }  # fmt: skip


def _clamp_failures(hold: Hold, chosen: list[tuple[list[Placed], list[_Path]]],
                    settings: StrapSettings) -> dict[str, str]:  # fmt: skip
    """The columns whose straps overload a unit with their clamp force (rule 14)."""
    by_id = {p.unit_id: p for p in hold.placed}
    extra: dict[str, float] = {}
    sources: dict[str, set[str]] = {}
    for column, paths in chosen:
        for path in paths:
            for touched in path.touched:
                for uid in hold.load_path_down(touched):
                    extra[uid] = extra.get(uid, 0.0) + settings.clamp_n / G
                    sources.setdefault(uid, set()).add(column[0].unit_id)
    failed: dict[str, str] = {}
    for uid in sorted(extra):
        if not hold.clamp_fits(by_id[uid], extra[uid]):
            for root in sorted(sources[uid]):
                failed[root] = f"the clamp force of its straps overloads {uid}"
    return failed


def explained(unit: UnplacedUnit, refusals: Mapping[str, str]) -> UnplacedUnit:
    """An unplaced unit with why straps could not hold it in an earlier round (ADR-0079).

    Requirements: AR-05 (explainability, ADR-0079 section 8).

    Args:
        unit: An unplaced unit.
        refusals: The refusal reasons of the lashing rounds (:attr:`StrapAssignment.reasons`).

    Returns:
        The unit, its detail extended with the refusal when there is one.
    """
    refusal = refusals.get(unit.unit_id)
    if refusal is None:
        return unit
    note = f"top-over lashing refused: {refusal} (ADR-0079)"
    detail = f"{unit.detail}; {note}" if unit.detail else note
    return unit.model_copy(update={"detail": detail[:_DETAIL_MAX]})
