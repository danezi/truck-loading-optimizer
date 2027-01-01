"""The engine's state while it loads, and its own check of every hard constraint (ADR-0018).

``Hold.reason(...)`` says why a unit may not go to a position, or ``None``. It implements the
rules of the shared definitions (``docs/algorithms.md``) on its own code (ADR-0004), and where
a rule is costly or subtle it applies a stricter, simpler version, so that every plan it builds
passes the validator: units rest only fully on boxes, every carton reduction factor applies,
each supporting unit counts the full weight of everything above it, every unit and every stack
must be stable against tipping by itself, separations ignore walls of other units, and every
floor unit counts the full mass of everything above it against the floor rating.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from math import fsum, hypot, inf, pi
from typing import TYPE_CHECKING, Final

from tlo_domain.adr import AdrTables
from tlo_domain.article import (
    AdrClass,
    Article,
    BoxShape,
    CylinderAxis,
    CylinderShape,
    DangerousGoods,
    IbcShape,
    MachineShape,
    PackagingType,
    PalletShape,
)
from tlo_domain.compatibility import (
    CompatibilityData,
    PairCheck,
    Relation,
    Tag,
    effective_handling,
    tags_of,
)
from tlo_domain.data_quality import conservative_stacking, has_strength_model
from tlo_domain.load_list import ExpandedUnit, OpeningSide
from tlo_domain.plan import LoadPlan, UnplacedReason
from tlo_domain.rotation import Rotation
from tlo_domain.rules import RuleSet, SourcedValue
from tlo_domain.vehicle import (
    BodyCertification,
    BodyType,
    Tractor,
    Vehicle,
    Wall,
    Zone,
    ZoneKind,
)

from tlo_engine.airflow import clearances, with_airflow
from tlo_engine.axles import AxleModel
from tlo_engine.compartments import Slab, admissible, effective_vehicle, slabs
from tlo_engine.geometry import (
    TOLERANCE_CM,
    Placed,
    Rect,
    SlabIndex,
    covered,
    footprints_overlap,
    intersection,
    is_above,
    meets_direction,
    moved_by_hand,
    overlaps,
    overlaps_any,
    passes_an_opening,
    placed_from_plan,
    placed_size,
)
from tlo_engine.openings import OpeningsInUse
from tlo_engine.reach import Box, lane_width_cm, reach_allowance_cm, rear_way_free
from tlo_engine.strength import admissible_n

if TYPE_CHECKING:
    from tlo_engine.slots import SlotPlanner, StrapSlot

__all__ = ["G", "Hold", "hold_for_plan"]

#: Standard gravity (m/s², 3rd CGPM 1901), kg to N.
G: Final = 9.80665

#: Largest gap (cm) at which the engine counts a wall or a unit as blocking a stack: half the
#: validator's tolerance, so that every contact the engine credits is one for the validator.
_BLOCK_GAP_CM: Final = TOLERANCE_CM / 2

#: The engine keeps this relative margin inside the tipping criterion (rounding only).
_TIP_MARGIN: Final = 1e-6

#: Grid cell of the refusal memo along the length (cm).
_MEMO_CELL_CM: Final = 50.0

#: A spot refused by the physical checks: id of the article, whether the unit may rest on
#: others, rotation and lowest corner (cm). The article itself is kept with the answer.
_MemoKey = tuple[int, bool, Rotation, tuple[float, float, float]]

#: Relative margin inside mass limits and carton strength (rounding of the other computation).
_CAPACITY_MARGIN: Final = 1e-9

_FOOD_TAGS: Final = frozenset({Tag.FOOD, Tag.ANIMAL_FEED, Tag.PHARMACEUTICAL,
                               Tag.UNKNOWN_CONTENTS})  # fmt: skip
_ATP: Final = re.compile(r"^(?:([FRC])([NR])([A-F])|I[NR])$")
_ATP_LOWEST: Final = {"F": {"A": 0.0, "B": -10.0, "C": -20.0, "D": 2.0, "E": -10.0, "F": -20.0},
                      "R": {"A": 7.0, "B": -10.0, "C": -20.0, "D": 0.0}}  # fmt: skip
_CLASS_1_CODE: Final = re.compile(r"^1\.([1-6])([A-HJKLNS])$")

#: Packagings that may give way under a strap: no top-over credit (ADR-0079 rule 8).
_SOFT_PACKAGING: Final = frozenset({PackagingType.FILM, PackagingType.UNKNOWN,
                                    PackagingType.OTHER})  # fmt: skip

#: The tipping directions top-over straps may hold: left and right (ADR-0079 rule 1).
_SIDEWAYS: Final = frozenset({2, 3})


def _customer_access(unit: ExpandedUnit) -> bool:
    """Whether the customer requires the unit to stay accessible (MA-08)."""
    wanted = unit.customer_requirements
    return wanted is not None and wanted.accessible


def _v(value: SourcedValue | None) -> float | None:
    return value.value if value is not None else None


@dataclass(frozen=True)
class _Info:
    """What the checks need to know about a unit, computed once."""

    unit: ExpandedUnit
    tags: frozenset[Tag]
    accessible: bool
    customer_access: bool
    nothing_on_top: bool
    may_rest_on_others: bool
    max_levels: int | None
    mass_limit_kg: float | None
    strength_n: float | None
    toxic: bool
    food_like: bool


@dataclass
class _Links:
    """How one box relates to the units on board, by the shared definitions of geometry.

    ``under``: units it is above (:func:`is_above`); ``down``: those it rests on, touching top
    to bottom; ``over`` and ``up``: the same seen from below.
    """

    under: list[Placed] = field(default_factory=list)
    down: list[Placed] = field(default_factory=list)
    over: list[Placed] = field(default_factory=list)
    up: list[Placed] = field(default_factory=list)


def _stack_tips(lower: Placed, carried: list[Placed], shared: set[str], rect: Rect,
                coefficients: tuple[float, float, float]) -> list[int]:  # fmt: skip
    """The directions in which a unit and the units on it tip as one block (AR-04).

    Directions: 0 forward (-x), 1 rearward (+x), 2 left (-y), 3 right (+y). The block stands in
    a direction when ``sum(m_i x (b_i - c x h_i)) >= 0``. Linear in each mass, so the worst
    case takes a unit's high mass where its own margin is negative, its low mass where it is
    positive, and nothing for a unit on top that also rests elsewhere (ADR-0011). The margin
    keeps the engine strictly inside the validator's criterion.
    """
    forward, rearward, side = coefficients
    x0, x1, y0, y1 = rect
    bottom = lower.low[2]
    points = []
    for p in (lower, *carried):
        gx, gy, gz = p.centre_of_gravity()
        points.append((p, (gx - x0, x1 - gx, gy - y0, y1 - gy), gz - bottom))
    tipping = []
    for k, c in enumerate((forward, rearward, side, side)):
        terms = []
        for p, arms, h in points:
            margin = arms[k] - c * (1 + _TIP_MARGIN) * h
            if margin < 0:
                terms.append(p.mass_high_kg * margin)
            elif p.unit_id not in shared:
                terms.append(p.mass_low_kg * margin)
        # fsum: exactly rounded, so the answer does not depend on the order of the units.
        if fsum(terms) < 0:
            tipping.append(k)
    return tipping


#: A unit on board with its stack: support, terms per direction, member ids, units on top.
_BoardStack = tuple[Rect, tuple[list[float], ...], set[str], list[Placed]]


def _contribution(p: Placed, shared: bool, rect: Rect, bottom: float,
                  coefficients: tuple[float, float, float]) -> tuple[float, ...]:  # fmt: skip
    """One unit's term of the stack sums of :func:`_stack_tips`, per direction."""
    forward, rearward, side = coefficients
    gx, gy, gz = p.centre_of_gravity()
    h = gz - bottom
    arms = (gx - rect[0], rect[1] - gx, gy - rect[2], rect[3] - gy)
    terms = []
    for arm, c in zip(arms, (forward, rearward, side, side), strict=True):
        margin = arm - c * (1 + _TIP_MARGIN) * h
        if margin < 0:
            terms.append(p.mass_high_kg * margin)
        else:
            terms.append(0.0 if shared else p.mass_low_kg * margin)
    return tuple(terms)


def _tip_directions(centre: tuple[float, float, float], bottom: float, rect: Rect,
                    coefficients: tuple[float, float, float]) -> frozenset[int]:  # fmt: skip
    """The directions in which a body with this centre of gravity tips about ``rect`` (AR-04).

    The same criterion as :meth:`Hold._tips`, per direction (0 forward, 1 rearward, 2 left,
    3 right).
    """
    forward, rearward, side = coefficients
    gx, gy, gz = centre
    h = gz - bottom
    if h <= 0:
        return frozenset()
    arms = ((gx - rect[0], forward), (rect[1] - gx, rearward), (gy - rect[2], side),
            (rect[3] - gy, side))  # fmt: skip
    return frozenset(k for k, (arm, coefficient) in enumerate(arms)
                     if arm <= 0 or arm < coefficient * h * (1 + _TIP_MARGIN))  # fmt: skip


def _highest_centre(lower: Placed, carried: list[Placed]) -> tuple[float, float, float]:
    """The stack's centre of gravity with the units on top heavy and the one below light."""
    weighted = [(lower.mass_low_kg, lower.centre_of_gravity())]
    weighted += [(p.mass_high_kg, p.centre_of_gravity()) for p in carried]
    total = fsum(m for m, _ in weighted)
    gx, gy, gz = (fsum(m * g[i] for m, g in weighted) / total for i in range(3))
    return (gx, gy, gz)


#: Bodies whose walls block a stack in the engine (stricter than the validator: no curtains,
#: no declared strengths, no headboard gap).
_RIGID_BODIES: Final = frozenset({BodyType.BOX, BodyType.REEFER, BodyType.CONTAINER})
_FRONT_CERTIFIED: Final = frozenset({BodyCertification.EN12642_L, BodyCertification.EN12642_XL,
                                     BodyCertification.ISO_1496})  # fmt: skip


class _Graph:
    """The load path relations between the units on board, by unit id (ADR-0050).

    Each placement adds its own links and the reverse links of its neighbours, so the graph
    always equals what a scan of every pair of units on board would give.
    """

    def __init__(self) -> None:
        """Start with no unit."""
        self.under: dict[str, list[Placed]] = {}
        self.down: dict[str, list[Placed]] = {}
        self.over: dict[str, list[Placed]] = {}
        self.up: dict[str, list[Placed]] = {}

    def link(self, unit: Placed, links: _Links) -> None:
        """Add a unit, given its links to the units already on board.

        Raises:
            ValueError: If the unit's id is already in the graph: its links would be lost, and
                the stacking check would undercount the load on the units below.
        """
        uid = unit.unit_id
        if uid in self.under:
            raise ValueError(f"unit {uid} is already on board")
        self.under[uid], self.down[uid] = links.under, links.down
        self.over[uid], self.up[uid] = links.over, links.up
        for p in links.under:
            self.over[p.unit_id].append(unit)
        for p in links.down:
            self.up[p.unit_id].append(unit)
        for p in links.over:
            self.under[p.unit_id].append(unit)
        for p in links.up:
            self.down[p.unit_id].append(unit)


def _contact_m2(unit: Placed) -> float:
    """Contact area with the floor in m² (ADR-0059).

    A standing cylinder's disc, a pallet's base, else the footprint (a lower bound of the
    pressure under feet, castors or a line).
    """
    shape = unit.article.shape
    if isinstance(shape, CylinderShape):
        axis = "H" if shape.axis is CylinderAxis.VERTICAL else "L"
        if unit.rotation.value[5] == axis:
            return pi * shape.diameter_cm**2 / 4 / 1e4
    x0, x1, y0, y1 = unit.bearing_base()
    return (x1 - x0) * (y1 - y0) / 1e4


class Hold:
    """The units loaded so far and the checks a new unit must pass (ADR-0018)."""

    def __init__(self, vehicle: Vehicle, tractor: Tractor | None, rules: RuleSet,
                 compatibility: CompatibilityData, adr: AdrTables, axles: AxleModel,
                 later_stops: dict[int, bool], *, openings: OpeningsInUse,
                 bulkheads: tuple[float, ...] = (), check_positions: bool = True,
                 sequencing: bool = False,
                 strap_credit: frozenset[str] | None = None,
                 strap_zones: tuple[tuple[float, float], ...] = ()) -> None:  # fmt: skip
        """Start with an empty vehicle.

        ``strap_credit`` turns on the lashing mode's relaxed tipping rule (ADR-0079): a column of
        box-like units that would tip only sideways may stand, for top-over straps to hold it
        (:mod:`tlo_engine.strapping` then assigns them, or the plan is built again). The set
        names the units that may not be held that way (a column of them failed before);
        ``None`` keeps the rule of the mode off. ``strap_zones`` are the swept x ranges (cm)
        of the straps a stored plan lists: no new unit enters them, so the straps keep holding.

        ``openings`` are the sides open at loading, at each stop and everywhere (ST-05,
        ADR-0067): door passage and ways in use the loading set, the delivery order the set of
        the unit's stop, units kept accessible the set open everywhere.

        ``later_stops`` tells, for each stop sequence, whether a later stop exists in the load
        list (a unit without a way out may then not be loaded). ``bulkheads`` gives the front
        face x of each movable bulkhead of the vehicle (TE-02, ADR-0062): the hold works on
        the vehicle with their zones and compartments. ``check_positions=False`` takes the
        positions of a stored plan as they are: the validator judges them. A vehicle with
        movable bulkheads and no positions (no admissible layout) refuses every unit.

        ``sequencing=True`` lets a unit whose way in is blocked by units on board be inserted
        earlier in the loading order, at the latest position where its way in is free and every
        unit after it keeps its own (ST-03, ADR-0068). Not with movable bulkheads: a bulkhead
        is set by the order itself (ADR-0062).

        Raises:
            ValueError: If the positions do not match the vehicle's movable bulkheads or are
                not admissible.
        """
        # No layout chosen: nothing may be loaded, the compartments are unknown (ADR-0062).
        self._closed = vehicle.multi_temperature is not None and not bulkheads
        if check_positions and bulkheads:
            problem = admissible(with_airflow(vehicle, rules), bulkheads)
            if problem is not None:
                raise ValueError(f"bulkhead positions not admissible: {problem}")
        self.bulkheads = bulkheads
        self._slabs = slabs(vehicle, bulkheads)
        # The low x of the unit on board nearest the doors: a bulkhead it lies behind is set
        # (ADR-0062).
        self._rearmost_low_x = -inf
        vehicle = effective_vehicle(vehicle, bulkheads)
        # The air gaps of a reefer are forbidden zones of the hold (TE-03, ADR-0063).
        gaps = clearances(vehicle, rules)
        length, width, height = vehicle.interior.as_tuple()
        # The box the air gaps leave for the load: where wall grids and extreme points start.
        # Clipped to the body like the gap slabs: a default larger than a small body leaves an
        # empty box, and the zones then refuse every unit.
        if gaps is None:
            self.usable_low, self.usable_high = (0.0, 0.0, 0.0), (length, width, height)
        else:
            self.usable_low = (min(gaps.front_cm, length), min(gaps.walls_cm, width), 0.0)
            self.usable_high = (max(length - gaps.rear_cm, self.usable_low[0]),
                                max(width - gaps.walls_cm, self.usable_low[1]),
                                max(height - gaps.ceiling_cm, 0.0))  # fmt: skip
        vehicle = with_airflow(vehicle, rules, bulkheads)
        self.vehicle, self.tractor, self.rules = vehicle, tractor, rules
        self.compatibility, self.adr, self.axles = compatibility, adr, axles
        self._placed: list[Placed] = []
        self._index = SlabIndex()
        # Blocking of stacks, kept up to date as units are placed (ADR-0050 style): for each unit
        # on board its contacts per direction, and per direction the units held by a wall.
        self._touch: dict[str, tuple[list[Placed], ...]] = {}
        self._held_sets: tuple[set[str], ...] = (set(), set(), set(), set())
        # Each unit's stack, valid until the next unit is placed (_board_stack).
        self._stack_cache: dict[str, _BoardStack | None] = {}
        # The load paths between the units on board, kept up to date by place() and restore()
        # instead of searched again for every candidate (OP-01, OP-02, ADR-0050).
        self._graph = _Graph()
        # The same relations for the candidate being checked: computed once per candidate.
        self._candidate: tuple[Placed, _Links] | None = None
        # The candidate's contacts per direction, scanned once for all the units below it.
        self._candidate_contacts: tuple[Placed | None, dict[int, list[Placed]]] = (None, {})
        self._memo_clear()
        self._info: dict[str, _Info] = {}
        # The units of one line share their article object: its rules are derived once. The
        # article is kept with its entry, so its id cannot be reused while the hold lives.
        self._articles: dict[int, tuple[Article, _Info]] = {}
        # The compatibility rules read only the tags of the two articles (tags_of): one answer
        # per pair of tag sets, instead of one per pair of units.
        self._pairs: dict[tuple[frozenset[Tag], frozenset[Tag]], PairCheck] = {}
        self._later_stops = later_stops
        self.openings = openings
        self._sequencing = sequencing and not self._slabs
        # The insertion position found for the last candidate checked: (unit id, low,
        # rotation, position in the loading order).
        self._insert_at: tuple[str, tuple[float, float, float], Rotation, int] | None = None
        self._limits = vehicle.interior.as_tuple()
        accelerations = rules.accelerations
        side = _v(accelerations.sideways_tipping_g)
        sliding = _v(accelerations.sideways_g)
        if side is not None and sliding is not None:
            side = max(side, sliding)
        self.coefficients = (_v(accelerations.forward_g), _v(accelerations.rearward_g), side)
        self._f_dyn = _v(accelerations.vertical_dynamic_factor)
        self._min_support = _v(rules.stowage.min_support_ratio)
        # People carry a unit in up to twice the manual handling reference (a team of two);
        # without the reference only the light bands up to 15 kg are known (ADR-0060, 0061).
        reference = rules.ergonomics.manual_handling_max_kg
        self._carried_max_kg = 2 * reference.value if reference is not None else 15.0
        # Above the reference a team of two carries the unit (ADR-0060, ADR-0068).
        self._team_above_kg = reference.value if reference is not None else inf
        # Above the shoulder band the reach is shorter (ADR-0068); the ADR-0060 default when
        # the rule set has none.
        shoulder = rules.ergonomics.max_hand_height_10_15kg_cm
        self._shoulder_cm = shoulder.value if shoulder is not None else 130.0
        self._strap_banned = strap_credit
        self._strap_zones = strap_zones
        self._strap_protected: frozenset[str] = frozenset()
        self._strappable_articles: dict[int, tuple[Article, bool]] = {}
        #: The strap slot candidates of the lashing mode (ADR-0080), set by the builder.
        self.slot_planner: SlotPlanner | None = None
        # Every slot a unit was placed in, by unit id with its position and rotation: kept
        # across restore(), so a saved state with the unit on board keeps its slot.
        self._slots: dict[str, tuple[tuple[float, float, float], Rotation, StrapSlot]] = {}
        # The slots of the units on board now, by unit id.
        self._active_slots: dict[str, StrapSlot] = {}
        # The slot of the candidate being checked (Hold.reason), None for an ordinary one.
        self._pending_slot: StrapSlot | None = None

    # --- unit information -------------------------------------------------------------------

    def info(self, unit: ExpandedUnit) -> _Info:
        """The engine's view of a unit's rules (cached)."""
        cached = self._info.get(unit.id)
        if cached is not None:
            return cached
        article = unit.article
        same = self._articles.get(id(article))
        if same is not None and same[0] is article:
            info = replace(same[1], unit=unit, customer_access=_customer_access(unit))
            self._info[unit.id] = info
            return info
        limits = conservative_stacking(article)
        handling = effective_handling(article, self.compatibility).handling
        mass_limit = limits.max_load_on_top_kg
        if mass_limit is None and limits.max_levels is not None and not has_strength_model(article):
            mass_limit = (limits.max_levels - 1) * article.mass_band_kg[0]
        strength = None
        if has_strength_model(article):
            strength = admissible_n(article, self.rules.packaging)
        tags = frozenset(tags_of(article))
        goods = article.dangerous_goods
        info = _Info(
            unit=unit, tags=tags, accessible=handling.accessible,
            customer_access=_customer_access(unit),
            nothing_on_top=limits.nothing_on_top or handling.nothing_on_top,
            may_rest_on_others=limits.may_rest_on_others is not False,
            max_levels=limits.max_levels, mass_limit_kg=mass_limit, strength_n=strength,
            toxic=self._toxic(goods), food_like=goods is None and bool(_FOOD_TAGS & tags),
        )  # fmt: skip
        self._info[unit.id] = info
        self._articles[id(article)] = (article, info)
        return info

    def expected_levels(self, unit: ExpandedUnit) -> int | None:
        """Most units of this kind the engine expects in one stack, or ``None`` (height only).

        An estimate for laying out walls (ADR-0020), from the stacking limits, the mass limit
        and the carton strength of the unit carrying identical units on top; the checks of
        :meth:`reason` still decide every position.
        """
        info = self.info(unit)
        if info.nothing_on_top or not info.may_rest_on_others:
            return 1
        if self._f_dyn is None:
            return 1
        levels = info.max_levels
        # The load of one identical unit on top, as the stacking check counts it (N).
        unit_load_n = unit.article.mass_band_kg[1] * G * self._f_dyn
        capacities = []
        if info.mass_limit_kg is not None:
            capacities.append(info.mass_limit_kg * G / unit_load_n)
        if has_strength_model(unit.article):
            if info.strength_n is None:
                return 1
            capacities.append(info.strength_n / unit_load_n)
        for carried in capacities:
            # The bottom unit carries everything above it: floor(capacity) units at most.
            fit = int(carried * (1 - _CAPACITY_MARGIN)) + 1
            levels = fit if levels is None else min(levels, fit)
        return levels

    def _toxic(self, goods: DangerousGoods | None) -> bool:
        if goods is None:
            return False
        labels = set(self.adr.food_toxic_labels)
        if goods.adr_class.value in labels or labels & set(goods.labels):
            return True
        return goods.adr_class is AdrClass.CLASS_9 and goods.un_number in self.adr.food_class_9_un

    # --- the checks -------------------------------------------------------------------------

    def reason(self, unit: ExpandedUnit, rotation: Rotation, low: tuple[float, float, float],
               *, check_axles: bool = True, slot: StrapSlot | None = None
               ) -> UnplacedReason | None:  # fmt: skip
        """Why ``unit`` may not go to ``low`` in ``rotation``, or ``None`` if it may.

        ``check_axles=False`` leaves out payload and axle loads, for a caller that checks them
        once for a whole set of units (:func:`tlo_engine.recompute.recompute`). ``slot`` marks
        a strap slot candidate of the lashing mode (ADR-0080): the relaxed tipping rule of
        ADR-0079 applies to it, and the space it reserves must be free.
        """
        self._pending_slot = slot
        try:
            return self._reason(unit, rotation, low, check_axles)
        finally:
            self._pending_slot = None

    def _reason(self, unit: ExpandedUnit, rotation: Rotation, low: tuple[float, float, float],
                check_axles: bool) -> UnplacedReason | None:  # fmt: skip
        """The answer of :meth:`reason`."""
        if self._closed:
            return UnplacedReason.ZONE
        article = unit.article
        size = placed_size(article, rotation)
        high = (low[0] + size[0], low[1] + size[1], low[2] + size[2])
        if any(low[i] < -TOLERANCE_CM or high[i] > self._limits[i] + TOLERANCE_CM
               for i in range(3)):  # fmt: skip
            return UnplacedReason.NO_SPACE
        if not self.fits_a_door(size):
            return UnplacedReason.DOES_NOT_FIT_DOOR
        if overlaps_any(self._index.scan(low[0], high[0]), low, high):
            return UnplacedReason.NO_SPACE
        if any(high[0] > x0 - TOLERANCE_CM and low[0] < x1 + TOLERANCE_CM
               for x0, x1 in self._strap_zones):  # fmt: skip
            return UnplacedReason.ZONE  # a listed strap passes there (ADR-0079)
        if (self._active_slots or self._pending_slot is not None) and self._slot_conflict(
                low, high, unit.stop_sequence):  # fmt: skip
            return UnplacedReason.ZONE  # the space above a strap slot's leg lines (ADR-0080)
        candidate = Placed(unit.id, article, rotation, low, size, unit.stop_sequence,
                           len(self.placed) + 1)  # fmt: skip
        protected = self._strap_protected
        if protected and any(q.unit_id in protected
                             for q in self._candidate_links(candidate).down):  # fmt: skip
            return UnplacedReason.ZONE  # it would load a unit a listed strap holds or presses
        info = self.info(unit)
        for check in (self._direction, self._zones, self._temperature):
            problem = check(candidate, info)
            if problem is not None:
                return problem
        # Support, loads and tipping: after the unit's own rules, before the rules between
        # units; tipping after the others, so a full or unstackable spot keeps its reason.
        problem = self._physical(candidate, info)
        if problem is not None:
            return problem
        if self._active_slots and candidate.low[2] > TOLERANCE_CM and not self._slot_clamp(
                candidate):  # fmt: skip
            return UnplacedReason.PACKAGING_STRENGTH  # the straps' clamp force (ADR-0080)
        checks = (
            self._way_in, self._delivery_order, self._dangerous_goods, self._accessible,
            self._separation,
        )  # fmt: skip
        for check in checks:
            problem = check(candidate, info)
            if problem is not None:
                return problem
        if not check_axles:
            return None
        weight_problem = self.axles.check([*self.placed, candidate])
        if weight_problem is not None:
            weight = weight_problem in ("payload", "gross weight", "gross vehicle weight")
            return UnplacedReason.PAYLOAD if weight else UnplacedReason.AXLE_LOAD
        return None

    def fits_a_door(self, size: tuple[float, float, float]) -> bool:
        """True if a placed size passes an opening open at loading (LO-04, ST-05).

        Through a wall opening turned only about the vertical axis; through a roof opening
        lowered, with both sides of the footprint inside the rectangle, turned if needed
        (ADR-0061). Only the sides open at loading count (ADR-0067).
        """
        return passes_an_opening(self.vehicle, size, self.openings.loading)

    def set_later_stops(self, later_stops: dict[int, bool]) -> None:
        """Replace the look-ahead of later stops (one per priority class, ADR-0019).

        Only the units of the classes being loaded count: a stop of an optional line must not
        refuse a mandatory unit. The units actually on board are always re-checked.
        """
        self._later_stops = later_stops

    @property
    def placed(self) -> Sequence[Placed]:
        """The units on board in loading order; read-only, change it with place or restore."""
        return self._placed

    def place(self, placed: Placed, slot: StrapSlot | None = None) -> None:
        """Record a unit as loaded, with its links in the load path graph (ADR-0050).

        ``slot`` records it as placed in a strap slot of the lashing mode (ADR-0080).

        Raises:
            ValueError: If a unit with the same id is already on board.
        """
        self._graph.link(placed, self._links(placed))
        # A slot unit only when placed from a slot candidate (or restored into one, below):
        # an ordinary placement at the same spot never had its reserved space checked.
        if slot is not None:
            self._slots[placed.unit_id] = (placed.low, placed.rotation, slot)
            self._active_slots[placed.unit_id] = slot
        else:
            self._slots.pop(placed.unit_id, None)
        pending = self._insert_at
        if pending is not None and pending[:3] == (placed.unit_id, placed.low, placed.rotation):
            self._placed.insert(pending[3], placed)
        else:
            self._placed.append(placed)
        self._insert_at = None
        fresh = self._link_contacts(placed)
        self._memo_forget(placed, fresh)
        self._stack_cache.clear()
        self._index.add(placed)
        self._rearmost_low_x = max(self._rearmost_low_x, placed.low[0])
        self._candidate = None
        self._candidate_contacts = (None, {})

    def restore(self, placed: Sequence[Placed]) -> None:
        """Go back to a saved state: exactly these units on board, in this loading order.

        The index and the load path graph are rebuilt by placing the units again (ADR-0050).
        A unit goes back into its strap slot (ADR-0080) when it stands at the position and in
        the rotation it last had in its slot: slots are matched by pose, and the strap
        assignment and the validator judge every column whatever the record says.
        """
        units = list(placed)  # A copy: the argument may be this hold's own list.
        self._placed.clear()
        self._index.clear()
        self._touch = {}
        self._held_sets = (set(), set(), set(), set())
        self._stack_cache.clear()
        self._memo_clear()
        self._graph = _Graph()
        self._candidate = None
        self._candidate_contacts = (None, {})
        self._insert_at = None
        self._rearmost_low_x = -inf
        self._active_slots = {}
        known = dict(self._slots)
        for unit in units:
            entry = known.get(unit.unit_id)
            slot = None
            if entry is not None and entry[:2] == (unit.low, unit.rotation):
                slot = entry[2]
            self.place(unit, slot)
        # Slots of units not in this state stay known: a later restore may bring them back.
        for uid, entry in known.items():
            self._slots.setdefault(uid, entry)

    def _zones(self, c: Placed, info: _Info) -> UnplacedReason | None:
        for zone in self.vehicle.zones:
            low, high = zone.region.origin.as_tuple(), zone.region.max_corner_cm
            if zone.forbidden and overlaps(c, low, high):
                return UnplacedReason.ZONE
            if zone.max_load_kg is not None:
                rect = (low[0], high[0], low[1], high[1])
                pressing = [p for p in [*self.placed, c] if footprints_overlap(p.footprint(), rect)]
                if sum(p.mass_high_kg for p in pressing) > zone.max_load_kg:
                    return UnplacedReason.ZONE
        return None

    def _temperature(self, c: Placed, info: _Info) -> UnplacedReason | None:
        contents = c.article.contents
        need_low, need_high = contents.temperature_min_c, contents.temperature_max_c
        compartments = [z for z in self.vehicle.zones
                        if z.kind is ZoneKind.TEMPERATURE_COMPARTMENT]  # fmt: skip
        if need_low is None and need_high is None:
            return self._freezing(c, compartments)
        band: tuple[float | None, float | None]
        marking = self.vehicle.atp_class
        if compartments:
            inside = [z for z in compartments if self._inside_zone(c, z)]
            if len(inside) != 1:
                return UnplacedReason.TEMPERATURE
            band = (inside[0].temperature_min_c, inside[0].temperature_max_c)
            marking, remote = self._atp_class(inside[0])
            # A frozen band behind a bulkhead without its own class (ADR-0069 section 4).
            if remote and band[0] is not None and band[0] < 0:
                return UnplacedReason.TEMPERATURE
        else:
            band = (self.vehicle.body_temperature_min_c, self.vehicle.body_temperature_max_c)
        low, high = band
        if low is None or high is None:
            return UnplacedReason.TEMPERATURE
        if (need_low is not None and low < need_low) or (
            need_high is not None and high > need_high
        ):
            return UnplacedReason.TEMPERATURE
        if marking is not None:
            match = _ATP.match(marking.replace(" ", "").upper())
            if match is None or match.group(1) is None:
                return UnplacedReason.TEMPERATURE
            kind, _, klass = match.groups()
            lowest = 12.0 if kind == "C" else _ATP_LOWEST[kind].get(klass)
            if lowest is None or low < lowest:
                return UnplacedReason.TEMPERATURE
        return None

    def _atp_class(self, compartment: Zone) -> tuple[str | None, bool]:
        """The ATP class of a compartment and whether it is a classless remote one (ADR-0069).

        A band's own class first; the vehicle's class covers fixed compartments and the front
        compartment of a layout when the host unit cools it (no remote evaporator there) only.
        """
        layout = self.vehicle.multi_temperature
        if layout is None:
            return self.vehicle.atp_class, False
        for index, band in enumerate(layout.bands):
            if band.label == compartment.label:
                if band.atp_class is not None:
                    return band.atp_class, False
                evaporator = band.evaporator
                hosted = index == 0 and (evaporator is None or evaporator.x_cm == 0)
                return (self.vehicle.atp_class, False) if hosted else (None, True)
        return self.vehicle.atp_class, False

    def _freezing(self, c: Placed, compartments: list[Zone]) -> UnplacedReason | None:
        """Keep goods without a range out of a compartment below 0 °C (TE-02, ADR-0062).

        Freezing can destroy them (drinks, eggs, liquids). With movable bulkheads the engine
        uses a compartment above 0 °C when there is one; the validator only warns.
        """
        layout = self.vehicle.multi_temperature
        if layout is None or all(b.temperature_max_c < 0 for b in layout.bands):
            return None
        for zone in compartments:
            high = zone.temperature_max_c
            if high is not None and high < 0 and self._inside_zone(c, zone):
                return UnplacedReason.TEMPERATURE
        return None

    @staticmethod
    def _inside_zone(c: Placed, zone: Zone) -> bool:
        low, high = zone.region.origin.as_tuple(), zone.region.max_corner_cm
        return all(low[i] - TOLERANCE_CM <= c.low[i] and c.high[i] <= high[i] + TOLERANCE_CM
                   for i in range(3))  # fmt: skip

    # --- support, stacking and loads --------------------------------------------------------

    def _below(self, c: Placed) -> list[Placed]:
        """Units touching the candidate's bottom with an overlapping footprint, in build order."""
        return list(self._candidate_links(c).down)

    def _links(self, c: Placed) -> _Links:
        """How a box relates to the units on board (one scan of its neighbours)."""
        links = _Links()
        x0, x1, y0, y1 = c.footprint()
        for p in self._index.near(x0, x1):
            # footprints_overlap written out: this loop runs for every candidate (ADR-0050).
            px0, px1, py0, py1 = p.footprint()
            if (px1 if px1 < x1 else x1) - (px0 if px0 > x0 else x0) <= TOLERANCE_CM or (
                py1 if py1 < y1 else y1
            ) - (py0 if py0 > y0 else y0) <= TOLERANCE_CM:
                continue
            if c.low[2] >= p.high[2] - TOLERANCE_CM:
                links.under.append(p)
                if abs(p.high[2] - c.low[2]) <= TOLERANCE_CM:
                    links.down.append(p)
            if p.low[2] >= c.high[2] - TOLERANCE_CM:
                links.over.append(p)
                if abs(c.high[2] - p.low[2]) <= TOLERANCE_CM:
                    links.up.append(p)
        return links

    def _candidate_links(self, c: Placed) -> _Links:
        """:meth:`_links` of the candidate, computed once for all its carriers."""
        if self._candidate is None or self._candidate[0] is not c:
            self._candidate = (c, self._links(c))
        return self._candidate[1]

    def _carried_by(self, lower: Placed, c: Placed) -> list[Placed]:
        """Units above ``lower`` by footprint or resting on it through others (load path).

        The units are those on board and the candidate ``c``, in loading order. The relations
        between units on board come from the load path graph; only those of ``c`` are new.
        """
        graph, mine = self._graph, self._candidate_links(c)
        found = {p.unit_id: p for p in graph.over[lower.unit_id]}
        if any(p is lower for p in mine.under):
            found[c.unit_id] = c
        resting_on_c = {id(p) for p in mine.down}
        frontier = list(found.values())
        while frontier:
            current = frontier.pop()
            if current is c:
                above: list[Placed] = mine.up
            else:
                above = graph.up[current.unit_id]
                if id(current) in resting_on_c:
                    above = [*above, c]
            for other in above:
                if other.unit_id in found or other is lower:
                    continue
                found[other.unit_id] = other
                frontier.append(other)
        return sorted(found.values(), key=lambda p: p.rank)

    def _possible_carriers(self, c: Placed) -> list[Placed]:
        """Units on board that may carry ``c``: a superset of those whose load path holds it.

        A unit carries ``c`` when ``c`` is above it by footprint, or rests on it through a chain
        of units touching top to bottom (:meth:`_carried_by`). Walking that chain down from
        ``c`` gives every unit of it; a carrier has one of them above it. Checking only these
        units, in loading order, gives the same answer as checking every unit on board, without
        a load path per unit on board (a hot spot with hundreds of units, ADR-0006).
        """
        graph, mine = self._graph, self._candidate_links(c)
        chain = [c]
        seen = {c.unit_id}
        frontier = [c]
        while frontier:
            current = frontier.pop()
            for p in mine.down if current is c else graph.down[current.unit_id]:
                if p.unit_id not in seen:
                    seen.add(p.unit_id)
                    chain.append(p)
                    frontier.append(p)
        carriers: dict[int, Placed] = {}
        for d in chain:
            bottom = d.low[2] + TOLERANCE_CM
            for lower in mine.under if d is c else graph.under[d.unit_id]:
                # The height test of the scan this replaces, kept for identical results: in
                # floating point it is not implied by "above" at the very edge of the tolerance.
                if lower.high[2] <= bottom:
                    carriers[lower.rank] = lower
        return [carriers[rank] for rank in sorted(carriers)]

    @staticmethod
    def _tiers(carried: list[Placed]) -> int:
        ordered = sorted(carried, key=lambda u: (u.low[2], u.unit_id))
        depth: dict[str, int] = {}
        for i, unit in enumerate(ordered):
            below = [depth[o.unit_id] for o in ordered[:i] if is_above(unit, o)]
            depth[unit.unit_id] = 1 + max(below, default=0)
        return max(depth.values(), default=0)

    def _support(self, c: Placed, info: _Info) -> UnplacedReason | None:
        """Whether a unit off the floor may rest on others and is fully supported (ST-01)."""
        if c.low[2] <= TOLERANCE_CM:
            return None
        if not info.may_rest_on_others or not isinstance(c.article.shape, BoxShape):
            return UnplacedReason.STACKING
        if self._min_support is None or self._f_dyn is None:
            return UnplacedReason.SUPPORT
        below = self._below(c)
        if not below or not all(p.carries_load() for p in below):
            return UnplacedReason.SUPPORT
        if not covered(c.footprint(), [p.footprint() for p in below]):
            return UnplacedReason.SUPPORT
        return None

    def _stacking(self, c: Placed, info: _Info) -> UnplacedReason | None:
        """The loads a supported unit puts on every unit of its load path (MA-05, EM-03, ST-02)."""
        if c.low[2] <= TOLERANCE_CM:
            return None
        if self._f_dyn is None:
            return UnplacedReason.SUPPORT  # refused by _support already; narrows the type
        floor_limit = self._floor_limit()
        for lower in self._possible_carriers(c):
            carried = self._carried_by(lower, c)
            if not any(p is c for p in carried):
                continue
            if floor_limit is not None and lower.low[2] <= TOLERANCE_CM:
                # Floor pressure under this floor unit (ST-02, ADR-0059), checked here so the
                # load path is walked once per candidate (ADR-0050).
                column_kg = lower.mass_high_kg + fsum(p.mass_high_kg for p in carried)
                if column_kg / _contact_m2(lower) > floor_limit:
                    return UnplacedReason.FLOOR_LOAD
            lower_info = self._info[lower.unit_id]
            if lower_info.nothing_on_top:
                return UnplacedReason.STACKING
            if lower_info.max_levels is not None and self._tiers(carried) > (
                    lower_info.max_levels - 1):  # fmt: skip
                return UnplacedReason.STACKING
            # Every unit carried counts in full on this one: never below the real share.
            load_n = fsum(p.mass_high_kg for p in carried) * G * self._f_dyn
            limit_n = lower_info.mass_limit_kg * G if lower_info.mass_limit_kg is not None else None
            if limit_n is not None and load_n > limit_n * (1 - _CAPACITY_MARGIN):
                return UnplacedReason.STACKING
            if has_strength_model(lower.article):
                upright = lower.rotation.value[5] == "H"
                strength = lower_info.strength_n
                if not upright or strength is None or load_n > strength * (1 - _CAPACITY_MARGIN):
                    return UnplacedReason.PACKAGING_STRENGTH
        return None

    def _floor_limit(self) -> float | None:
        """The floor rating in kg/m² with the engine's margin inside it, or ``None``."""
        rating = self.vehicle.floor.max_load_kg_per_m2
        return None if rating is None else rating * (1 - _CAPACITY_MARGIN)

    def _floor(self, c: Placed, info: _Info) -> UnplacedReason | None:
        """Floor pressure of a unit placed on the floor (ST-02, FL-05, ADR-0059).

        A unit on top is checked in :meth:`_stacking`, where every floor unit of
        its load path counts its own high mass and the full mass of every unit it carries (the
        engine's conservative reading); the margin keeps the engine inside the validator.
        """
        limit = self._floor_limit()
        if limit is None or c.low[2] > TOLERANCE_CM:
            return None
        return UnplacedReason.FLOOR_LOAD if c.mass_high_kg / _contact_m2(c) > limit else None

    def too_heavy_for_the_floor(self, unit: ExpandedUnit, rotation: Rotation) -> bool:
        """Whether the unit alone, standing on the floor in this rotation, exceeds the rating.

        Used to name ``floor_load`` as the reason a unit was left out (explainability, §2.4).
        """
        limit = self._floor_limit()
        if limit is None:
            return False
        size = placed_size(unit.article, rotation)
        alone = Placed(unit.id, unit.article, rotation, (0.0, 0.0, 0.0), size, None, 0)
        return alone.mass_high_kg / _contact_m2(alone) > limit

    def capacity_on_top_kg(self, c: Placed) -> float:
        """Most mass an item with the bottom and footprint of ``c`` may add to the units below.

        The stacking part of :meth:`reason` solved for the item's mass (kg; CF-04, MA-05, EM-03,
        EM-05): 0 when ``c`` would not rest fully on boxes, or when a unit of its load path
        takes nothing on top, must stay accessible or would exceed its levels; otherwise the
        smallest remaining mass limit or carton strength along the load path, every unit of it
        counting the full mass above it (the engine's conservative reading, ADR-0018),
        and the floor rating under each floor unit of the load path (ADR-0059). On the floor
        there is no such limit (``inf``): the item's own floor pressure depends on its footprint
        and is checked when it is placed. The units on board must have their information
        cached (:meth:`info`).
        """
        if c.low[2] <= TOLERANCE_CM:
            return inf
        if self._min_support is None or self._f_dyn is None:
            return 0.0
        below = self._below(c)
        if not below or not all(p.carries_load() for p in below):
            return 0.0
        if not covered(c.footprint(), [p.footprint() for p in below]):
            return 0.0
        capacity = inf
        for lower in self._possible_carriers(c):
            carried = self._carried_by(lower, c)
            if not any(p is c for p in carried):
                continue
            info = self._info[lower.unit_id]
            if info.nothing_on_top or info.accessible or info.customer_access:
                return 0.0
            if info.max_levels is not None and self._tiers(carried) > info.max_levels - 1:
                return 0.0
            existing = fsum(p.mass_high_kg for p in carried if p is not c)
            rating = self.vehicle.floor.max_load_kg_per_m2
            if rating is not None and lower.low[2] <= TOLERANCE_CM:
                floor_kg = rating * (1 - _CAPACITY_MARGIN) * _contact_m2(lower)
                capacity = min(capacity, floor_kg - lower.mass_high_kg - existing)
            # load_n = (existing + m) x g x f_dyn must stay within each limit (EM-05).
            if info.mass_limit_kg is not None:
                limit_kg = info.mass_limit_kg * (1 - _CAPACITY_MARGIN) / self._f_dyn
                capacity = min(capacity, limit_kg - existing)
            if has_strength_model(lower.article):
                if lower.rotation.value[5] != "H" or info.strength_n is None:
                    return 0.0
                capacity = min(capacity, info.strength_n * (1 - _CAPACITY_MARGIN)
                               / (G * self._f_dyn) - existing)  # fmt: skip
        return max(0.0, capacity)

    # --- tipping (AR-04) --------------------------------------------------------------------

    def _support_rect(self, c: Placed) -> Rect | None:
        base = c.bearing_base()
        if c.low[2] <= TOLERANCE_CM:
            return base
        parts = [r for p in self._below(c) if (r := intersection(base, p.footprint())) is not None]
        if not parts:
            return None
        return (min(p[0] for p in parts), max(p[1] for p in parts),
                min(p[2] for p in parts), max(p[3] for p in parts))  # fmt: skip

    def _physical(self, c: Placed, info: _Info) -> UnplacedReason | None:
        """Support, loads on the units below, floor and tipping (ST-01, MA-05, ST-02, AR-04).

        Tipping comes last, so a full or unstackable spot keeps its reason (OP-06). With the
        stack rule many spots on top of units are refused, and every later unit tries them
        again. A refusal depends only on the article, the rotation and the spot, on the units
        around the spot and on the units linked to them through the load path relations, with
        their contacts and which of those are held: it is remembered until a placement changes
        one of these (:meth:`_memo_forget`). Only refusals are remembered, so a stale answer
        could only leave a unit out, never let one in.
        """
        if self._pending_slot is not None:
            # A strap slot candidate gets the relaxed rule: an ordinary refusal at the same
            # spot does not hold for it, and its own answer is not remembered (ADR-0080).
            return self._physical_now(c, info)
        key: _MemoKey = (id(c.article), info.may_rest_on_others, c.rotation, c.low)
        known = self._memo.get(key)
        if known is not None and known[0] is c.article:
            return known[1]
        problem = self._physical_now(c, info)
        if problem is not None:
            self._memo[key] = (c.article, problem)
            x0, x1, y0, y1 = c.footprint()
            self._memo_region[key] = (x0, x1, y0, y1)
            for cell in self._memo_cells(x0, x1):
                self._memo_by_cell.setdefault(cell, set()).add(key)
            for uid in self._memo_watch(c):
                self._memo_by_unit.setdefault(uid, set()).add(key)
        return problem

    def _physical_now(self, c: Placed, info: _Info) -> UnplacedReason | None:
        """The answer of :meth:`_physical`, computed without the memo."""
        for check in (self._support, self._stacking, self._floor, self._tipping):
            problem = check(c, info)
            if problem is not None:
                return problem
        return None

    def _memo_clear(self) -> None:
        """Forget every refusal (a new hold, or a return to a saved state)."""
        self._memo: dict[_MemoKey, tuple[Article, UnplacedReason]] = {}
        self._memo_region: dict[_MemoKey, Rect] = {}
        self._memo_by_cell: dict[int, set[_MemoKey]] = {}
        self._memo_by_unit: dict[str, set[_MemoKey]] = {}

    @staticmethod
    def _memo_cells(x0: float, x1: float) -> range:
        margin = 2 * TOLERANCE_CM
        return range(int((x0 - margin) // _MEMO_CELL_CM), int((x1 + margin) // _MEMO_CELL_CM) + 1)

    def _memo_watch(self, c: Placed) -> set[str]:
        """The units a refusal of ``c`` may have read.

        Every unit linked to the candidate's column through the load path relations (resting
        on, carrying, below or above by footprint), transitively; their contacts; and the
        candidate's own contacts. A unit placed later changes the answer only if it links to
        one of these, touches one, makes one held or comes near the spot. The walk can cover
        much of the load when long units bridge stacks: correct, only slower then.
        """
        graph, mine = self._graph, self._candidate_links(c)
        members: set[str] = set()
        frontier = [*mine.down, *mine.up, *mine.under, *mine.over]
        while frontier:
            current = frontier.pop()
            uid = current.unit_id
            if uid not in members:
                members.add(uid)
                frontier += graph.down[uid]
                frontier += graph.up[uid]
                frontier += graph.under[uid]
                frontier += graph.over[uid]
        watch = set(members)
        for uid in members:
            for found in self._touch[uid]:
                watch.update(o.unit_id for o in found)
        owner, cached = self._candidate_contacts
        if owner is c:
            for found in cached.values():
                watch.update(o.unit_id for o in found)
        return watch

    def _memo_forget(self, placed: Placed, fresh: set[str]) -> None:
        """Forget the refusals a new unit may change (it is linked and its contacts recorded).

        Those near its footprint, and those that read a unit it is linked to, touches or makes
        held (:meth:`_memo_watch` closes over the links, so the direct ones are enough).
        """
        if not self._memo:
            return
        graph, uid = self._graph, placed.unit_id
        touched = set(fresh)
        for linked in (graph.down[uid], graph.up[uid], graph.under[uid], graph.over[uid],
                       *self._touch[uid]):  # fmt: skip
            touched.update(p.unit_id for p in linked)
        drop: set[_MemoKey] = set()
        for other in touched:
            drop |= self._memo_by_unit.pop(other, set())
        x0, x1, y0, y1 = placed.footprint()
        margin = 2 * TOLERANCE_CM
        for cell in self._memo_cells(x0, x1):
            keys = self._memo_by_cell.get(cell)
            if not keys:
                continue
            for key in [k for k in keys if k not in self._memo_region]:
                keys.discard(key)
            for key in keys:
                rx0, rx1, ry0, ry1 = self._memo_region[key]
                if (rx0 - margin < x1 and x0 < rx1 + margin
                        and ry0 - margin < y1 and y0 < ry1 + margin):  # fmt: skip
                    drop.add(key)
        for key in drop:
            self._memo.pop(key, None)
            self._memo_region.pop(key, None)

    def _tipping(self, c: Placed, info: _Info) -> UnplacedReason | None:
        """Whether the candidate, or a stack it joins, tips (AR-04)."""
        forward, rearward, side = self.coefficients
        if forward is None or rearward is None or side is None:
            return UnplacedReason.MISSING_DATA
        rect = self._support_rect(c)
        if rect is None:
            return UnplacedReason.SUPPORT
        if c.rolling_axis() is not None:
            return UnplacedReason.TIPPING  # a lying cylinder rolls; chocks are not planned yet
        coefficients = (forward, rearward, side)
        mine = self._candidate_links(c)
        alone = _tip_directions(c.centre_of_gravity(), c.low[2], rect, coefficients)
        if alone and not (alone <= _SIDEWAYS and self._candidate_column(c, mine)):
            return UnplacedReason.TIPPING
        # Every unit under the candidate now carries a higher stack (AR-04): each must stand
        # with everything resting on it, about its own support, or be held where it would tip.
        if mine.up:  # units already rest on the candidate's top: the general walk
            for lower, carried, shared in self._stacks_under(c):
                if not self._stack_stands(lower, carried, shared, coefficients):
                    return UnplacedReason.TIPPING
            return None
        for lower in self._lowers(c):
            board = self._board_stack(lower, coefficients)
            if board is None:
                return UnplacedReason.TIPPING
            lower_rect, terms, members, on_top = board
            c_shared = any(q.unit_id not in members for q in mine.down)
            added = _contribution(c, c_shared, lower_rect, lower.low[2], coefficients)
            # The same exactly rounded sums as _stack_tips, whatever the order of the terms.
            tipping = [k for k in range(4) if fsum([*terms[k], added[k]]) < 0]
            if tipping:
                stack = [*on_top, c]
                centre = _highest_centre(lower, stack)
                free = {k for k in tipping if not self._stack_held(lower, stack, k, centre)}
                if free and not (free <= _SIDEWAYS and self._candidate_column(c, mine)):
                    return UnplacedReason.TIPPING
        # A stack with a block let stand for straps must stay a column (ADR-0079): a unit
        # beside that block on a wide unit would make it one no strap set may hold.
        if self._strap_banned is not None and not self._candidate_column(c, mine):
            for lower in self._lowers(c):
                if lower.low[2] <= TOLERANCE_CM and self.unheld_tips(lower):
                    return UnplacedReason.TIPPING
        return None

    # --- lashing mode (ADR-0079) -------------------------------------------------------------

    def _strappable(self, p: Placed) -> bool:
        """Whether top-over straps may hold this unit in this search (ADR-0079 rule 8).

        :meth:`may_be_strapped`, with the mode on and never a unit of a failed column.
        """
        if self._strap_banned is None or p.unit_id in self._strap_banned:
            return False
        return self.may_be_strapped(p)

    def may_be_strapped(self, p: Placed) -> bool:
        """Whether top-over straps may hold this unit (ADR-0079 rule 8, stricter).

        Requirements: AR-05 (ADR-0079 rule 8).

        Args:
            p: A unit whose information the hold has (:meth:`info`).

        Returns:
            True for a box-like shape (box, pallet, IBC, machine), packaging that
            does not give way, load accepted on top (stacking and content handling) and no
            accessibility to keep.
        """
        info = self._info.get(p.unit_id)
        if info is None or info.nothing_on_top or info.accessible or info.customer_access:
            return False
        known = self._strappable_articles.get(id(p.article))
        if known is not None and known[0] is p.article:
            return known[1]
        article = p.article
        # Stricter than the validator: no roll cages, whose castors give no friction to the
        # clamp force (domain review of P2.87).
        ok = (isinstance(article.shape, BoxShape | PalletShape | IbcShape | MachineShape)
              and article.packaging.type not in _SOFT_PACKAGING)  # fmt: skip
        self._strappable_articles[id(article)] = (article, ok)
        return ok

    def _candidate_column(self, c: Placed, mine: _Links) -> bool:
        """Whether the candidate tops a column top-over straps may hold (ADR-0079).

        A column: from the floor, each unit rests on exactly one unit and carries at most the
        next one, nothing rests on the candidate, and every unit is strappable. The candidate's
        own information is cached by :meth:`reason` before the physical checks run.
        """
        if self._strap_banned is None or mine.up or not self._strappable(c):
            return False
        below = list(mine.down)
        upper = c
        while upper.low[2] > TOLERANCE_CM:
            if len(below) != 1:
                return False
            lower = below[0]
            ups = [q for q in self._graph.up[lower.unit_id] if q is not upper]
            if ups or not self._strappable(lower):
                return False
            upper, below = lower, list(self._graph.down[lower.unit_id])
        # Only a column standing in a strap slot (ADR-0080 section 3).
        if upper is c:
            return self._pending_slot is not None
        return upper.unit_id in self._active_slots

    def column_of(self, floor_unit: Placed) -> list[Placed] | None:
        """The column standing on a floor unit, or ``None`` when its stack branches (ADR-0079).

        Requirements: AR-05 (ADR-0079 rule 5).

        Args:
            floor_unit: A unit on board standing on the floor.

        Returns:
            The units bottom first, each resting on the one before only and carrying the next
            one only; ``None`` when a unit carries two or rests on two.
        """
        column = [floor_unit]
        while True:
            ups = self._graph.up[column[-1].unit_id]
            if not ups:
                return column
            if len(ups) != 1 or len(self._graph.down[ups[0].unit_id]) != 1:
                return None
            column.append(ups[0])

    def stack_of(self, floor_unit: Placed) -> list[Placed]:
        """The floor unit and every unit resting on it, directly or through others, by rank.

        Args:
            floor_unit: A unit on board standing on the floor.

        Returns:
            The units of its stack, the floor unit included, in loading order.
        """
        found = {floor_unit.unit_id: floor_unit}
        frontier = [floor_unit]
        while frontier:
            for other in self._graph.up[frontier.pop().unit_id]:
                if other.unit_id not in found:
                    found[other.unit_id] = other
                    frontier.append(other)
        return sorted(found.values(), key=lambda p: p.rank)

    def unheld_tips(self, floor_unit: Placed) -> frozenset[int]:
        """The directions in which some block of a floor stack tips unheld (AR-04).

        The engine's own criterion (with its margin): every unit of the stack alone and with
        everything resting on it, about its own support; a blocked direction counts only
        where the hold credits the blocking. Branching stacks included, so a stack that is no
        column is never left to straps silently (ADR-0079).

        Requirements: AR-04, AR-05.

        Args:
            floor_unit: A unit on board standing on the floor.

        Returns:
            The directions (0 forward, 1 rearward, 2 left, 3 right); all four without a
            support or without the accelerations.
        """
        forward, rearward, side = self.coefficients
        if forward is None or rearward is None or side is None:
            return frozenset(range(4))
        coefficients = (forward, rearward, side)
        free: set[int] = set()
        for lower in self.stack_of(floor_unit):
            rect = self._support_on_board(lower)
            if rect is None:
                return frozenset(range(4))
            alone = _tip_directions(lower.centre_of_gravity(), lower.low[2], rect, coefficients)
            own = lower.centre_of_gravity()
            free.update(k for k in alone if not self._stack_held(lower, [], k, own))
            above = self.stack_of(lower)[1:]
            if above:
                members = {lower.unit_id, *(p.unit_id for p in above)}
                down = self._graph.down
                shared = {p.unit_id for p in above
                          if any(q.unit_id not in members for q in down[p.unit_id])}  # fmt: skip
                carried = sorted(above, key=lambda p: p.unit_id)
                centre = _highest_centre(lower, carried)
                tipping = _stack_tips(lower, carried, shared, rect, coefficients)
                free.update(k for k in tipping
                            if not self._stack_held(lower, carried, k, centre))  # fmt: skip
        return frozenset(free)

    def takes_nothing_on_top(self, p: Placed) -> bool:
        """Whether a unit on board takes nothing on top (ADR-0079 rule 9, LS-01).

        Args:
            p: A unit on board.

        Returns:
            True when its stacking or content handling forbids load on top, or the hold has
            no information on it.
        """
        info = self._info.get(p.unit_id)
        return info is None or info.nothing_on_top

    def load_path_down(self, p: Placed) -> list[str]:
        """The unit and every unit under it through the load paths (ADR-0079 rule 14).

        Args:
            p: A unit on board.

        Returns:
            Their identifiers, sorted.
        """
        found = {p.unit_id}
        frontier = [p]
        while frontier:
            for lower in self._graph.down[frontier.pop().unit_id]:
                if lower.unit_id not in found:
                    found.add(lower.unit_id)
                    frontier.append(lower)
        return sorted(found)

    def support_of(self, p: Placed) -> Rect | None:
        """The tipping rectangle of a unit on board (AR-04).

        Args:
            p: A unit on board.

        Returns:
            ``(x0, x1, y0, y1)`` in cm, ``None`` without a support.
        """
        return self._support_on_board(p)

    def clamp_fits(self, lower: Placed, extra_kg: float) -> bool:
        """Whether a unit on board takes ``extra_kg`` more on its top (ADR-0079 rule 14).

        The clamp force of the straps, as a mass: every unit counts the full mass of all units
        above it plus the extra (the engine's conservative reading, ADR-0018); its mass limit
        and carton strength with the dynamic factor, the floor rating without it (ADR-0059).

        Requirements: AR-05, EM-03 (ADR-0079 rule 14).

        Args:
            lower: A unit on board.
            extra_kg: The clamp force pressing on its top, as a mass (kg).

        Returns:
            True if every limit holds with the margin.
        """
        if extra_kg <= 0:
            return True
        found: dict[str, Placed] = {}
        frontier = [lower]
        while frontier:
            for other in self._graph.up[frontier.pop().unit_id]:
                if other.unit_id not in found:
                    found[other.unit_id] = other
                    frontier.append(other)
        return self._takes(lower, fsum(p.mass_high_kg for p in found.values()) + extra_kg)

    def clamp_fits_new(self, c: Placed, extra_kg: float) -> bool:
        """Whether a unit not on board takes ``extra_kg`` on its top (ADR-0080 section 2.5).

        The strap slot's clamp pre-check: nothing rests on the unit yet, so the clamp force is
        all it carries. The same limits and margin as :meth:`clamp_fits`.

        Requirements: AR-05, EM-03 (ADR-0079 rules 13 and 14).

        Args:
            c: A candidate whose information the hold has (:meth:`info`).
            extra_kg: The clamp force pressing on its top, as a mass (kg).

        Returns:
            True if every limit holds with the margin.
        """
        return extra_kg <= 0 or self._takes(c, extra_kg)

    def _takes(self, lower: Placed, load_kg: float) -> bool:
        """Whether a unit takes ``load_kg`` on its top: floor, mass limit and carton strength."""
        info = self._info.get(lower.unit_id)
        if info is None or info.nothing_on_top or self._f_dyn is None:
            return False
        rating = self.vehicle.floor.max_load_kg_per_m2
        if rating is not None and lower.low[2] <= TOLERANCE_CM:
            floor_kg = rating * (1 - _CAPACITY_MARGIN) * _contact_m2(lower)
            if lower.mass_high_kg + load_kg > floor_kg:
                return False
        if info.mass_limit_kg is not None and load_kg * self._f_dyn > info.mass_limit_kg * (
            1 - _CAPACITY_MARGIN
        ):
            return False
        if has_strength_model(lower.article):
            upright = lower.rotation.value[5] == "H"
            strength = info.strength_n
            if (not upright or strength is None
                    or load_kg * G * self._f_dyn > strength * (1 - _CAPACITY_MARGIN)):  # fmt: skip
                return False
        return True

    def strappable(self, p: Placed) -> bool:
        """Whether top-over straps may hold this unit in this run (ADR-0079 rule 8, ADR-0080).

        Requirements: AR-05.

        Args:
            p: A unit whose information the hold has (:meth:`info`).

        Returns:
            False with the mode off and for a unit of a column that failed before.
        """
        return self._strappable(p)

    def tips_alone(self, c: Placed) -> frozenset[int]:
        """The directions in which a unit standing alone on the floor tips (AR-04).

        The engine's own criterion with its margin, about the unit's bearing base.

        Args:
            c: A unit, anywhere (its footprint is its support).

        Returns:
            The directions (0 forward, 1 rearward, 2 left, 3 right); all four without the
            accelerations or for a lying cylinder, which rolls.
        """
        forward, rearward, side = self.coefficients
        if forward is None or rearward is None or side is None or c.rolling_axis() is not None:
            return frozenset(range(4))
        return _tip_directions(c.centre_of_gravity(), c.low[2], c.bearing_base(),
                               (forward, rearward, side))  # fmt: skip

    def strap_banned(self, unit_id: str) -> bool:
        """Whether a failed column of an earlier lashing round left this unit out of the credit.

        Requirements: AR-05 (ADR-0079 section 3).

        Args:
            unit_id: A unit's id.

        Returns:
            False with the mode off.
        """
        return self._strap_banned is not None and unit_id in self._strap_banned

    @property
    def slot_count(self) -> int:
        """The number of units on board placed in a strap slot (ADR-0080)."""
        return len(self._active_slots)

    def slot_space_taken(self, slot: StrapSlot) -> bool:
        """Whether a unit on board takes the space a new strap slot reserves (ADR-0080 §4).

        Requirements: AR-04, AR-05.

        Args:
            slot: The slot of a candidate.

        Returns:
            True when a unit on board in its x range rises above a leg line, belongs to
            another stop or lies beyond the anchors.
        """
        return any(slot.blocks(p.low, p.high, p.stop)
                   for p in self._index.scan(slot.x0, slot.x1))  # fmt: skip

    def _slot_conflict(self, low: tuple[float, float, float], high: tuple[float, float, float],
                       stop: int | None) -> bool:  # fmt: skip
        """Whether a candidate takes a slot's reserved space, or its own slot's is taken."""
        if any(s.blocks(low, high, stop) for s in self._active_slots.values()):
            return True
        pending = self._pending_slot
        return pending is not None and self.slot_space_taken(pending)

    def _slot_clamp(self, c: Placed) -> bool:
        """Whether a unit put on a slot column keeps every unit able to take the clamp force.

        ADR-0080 section 2.5: the candidate takes the clamp force of the slot's minimum number
        of straps, and every unit under it takes that force plus the candidate.
        """
        lowers = self._lowers(c)
        for lower in lowers:
            slot = self._active_slots.get(lower.unit_id)
            if slot is None or lower.low[2] > TOLERANCE_CM:
                continue
            if not self.clamp_fits_new(c, slot.clamp_kg):
                return False
            if not all(self.clamp_fits(q, c.mass_high_kg + slot.clamp_kg) for q in lowers):
                return False
        return True

    def _lowers(self, c: Placed) -> list[Placed]:
        """The units the candidate rests on, directly or through others, in loading order."""
        graph = self._graph
        lowers: dict[str, Placed] = {}
        frontier = list(self._candidate_links(c).down)
        while frontier:
            current = frontier.pop()
            if current.unit_id not in lowers:
                lowers[current.unit_id] = current
                frontier += graph.down[current.unit_id]
        return sorted(lowers.values(), key=lambda p: p.rank)

    def _board_stack(self, lower: Placed, coefficients: tuple[float, float, float]
                     ) -> _BoardStack | None:  # fmt: skip
        """A unit on board with its stack: support, terms per direction, members, units on top.

        The terms are those of :func:`_stack_tips`, one per unit, so a candidate only adds its
        own term. Kept until the next unit is placed; ``None`` without a support.
        """
        uid = lower.unit_id
        if uid in self._stack_cache:
            return self._stack_cache[uid]
        rect = self._support_on_board(lower)
        result = None
        if rect is not None:
            graph = self._graph
            found: dict[str, Placed] = {}
            frontier = [lower]
            while frontier:
                for other in graph.up[frontier.pop().unit_id]:
                    if other.unit_id not in found:
                        found[other.unit_id] = other
                        frontier.append(other)
            members = {uid, *found}
            terms: tuple[list[float], ...] = tuple(
                [t] for t in _contribution(lower, False, rect, lower.low[2], coefficients)
            )
            for other_id, other in found.items():
                shared = any(q.unit_id not in members for q in graph.down[other_id])
                term = _contribution(other, shared, rect, lower.low[2], coefficients)
                for k in range(4):
                    terms[k].append(term[k])
            carried = sorted(found.values(), key=lambda p: p.unit_id)
            result = (rect, terms, members, carried)
        self._stack_cache[uid] = result
        return result

    def _stack_stands(self, lower: Placed, carried: list[Placed], shared: set[str],
                      coefficients: tuple[float, float, float],
                      relax: bool = False) -> bool:  # fmt: skip
        """True if a unit and the units on it stand, or are held where they would tip.

        With ``relax`` (units on board only, lashing mode) a column that tips only sideways
        stands too: straps are to hold it (ADR-0079).
        """
        rect = self._support_on_board(lower)
        if rect is None:
            return False
        tipping = _stack_tips(lower, carried, shared, rect, coefficients)
        if not tipping:
            return True
        centre = _highest_centre(lower, carried)
        free = {k for k in tipping if not self._stack_held(lower, carried, k, centre)}
        if not free:
            return True
        return relax and free <= _SIDEWAYS and self._board_column(lower)

    def _board_column(self, unit: Placed) -> bool:
        """Whether a unit on board belongs to a column straps may hold (ADR-0079)."""
        if self._strap_banned is None:
            return False
        floor_unit = unit
        while floor_unit.low[2] > TOLERANCE_CM:
            down = self._graph.down[floor_unit.unit_id]
            if len(down) != 1:
                return False
            floor_unit = down[0]
        if floor_unit.unit_id not in self._active_slots:
            return False  # only a column standing in a strap slot (ADR-0080 section 3)
        column = self.column_of(floor_unit)
        return column is not None and all(self._strappable(p) for p in column)

    def stacks_stand(self) -> bool:
        """True if every stack on board stands or is held (after a unit was taken out)."""
        forward, rearward, side = self.coefficients
        if forward is None or rearward is None or side is None:
            return False
        for lower in self.placed:
            found: dict[str, Placed] = {}
            frontier = [lower]
            while frontier:
                for other in self._graph.up[frontier.pop().unit_id]:
                    if other.unit_id not in found:
                        found[other.unit_id] = other
                        frontier.append(other)
            if not found:
                continue
            members = {lower.unit_id, *found}
            shared = {uid for uid in found
                      if any(q.unit_id not in members for q in self._graph.down[uid])}  # fmt: skip
            carried = sorted(found.values(), key=lambda p: p.unit_id)
            if not self._stack_stands(lower, carried, shared, (forward, rearward, side),
                                      relax=True):  # fmt: skip
                return False
        return True

    def protect_strapped(self) -> None:
        """Keep the units a listed strap holds or presses as they are (ADR-0079).

        Every unit reaching into a strap zone and every unit under it: no new unit may rest
        on them and none is taken out, so the listed straps keep holding their columns and
        their clamp force stays within the limits. Called once the plan's units are on board.
        """
        protected: set[str] = set()
        for p in self.placed:
            if any(p.high[0] > x0 - TOLERANCE_CM and p.low[0] < x1 + TOLERANCE_CM
                   for x0, x1 in self._strap_zones):  # fmt: skip
                protected.update(self.load_path_down(p))
        self._strap_protected = frozenset(protected)

    # --- blocking of stacks (AR-04, ADR-0017 amendment) -------------------------------------

    def _rigid_wall(self, k: int) -> bool:
        """True if the wall in direction ``k`` blocks a stack (never with movable bulkheads)."""
        vehicle = self.vehicle
        if vehicle.multi_temperature is not None:
            return False
        if vehicle.body_type in _RIGID_BODIES:
            return True
        certification = vehicle.equipment.body_certification
        if k == 0:
            return certification in _FRONT_CERTIFIED
        return k >= 2 and certification is BodyCertification.EN12642_XL

    def _at_wall(self, p: Placed, k: int) -> bool:
        length, width, _ = self._limits
        gap = (p.low[0], length - p.high[0], p.low[1], width - p.high[1])[k]
        return gap <= _BLOCK_GAP_CM and self._rigid_wall(k)

    def _link_contacts(self, placed: Placed) -> set[str]:
        """Record a new unit's contacts and extend the held sets (before it joins the index).

        Contact is symmetric: a unit touching the new one towards ``k`` is touched by it from
        the opposite side. A unit becomes held when it is at a rigid wall or touches a held
        unit; a newly held unit holds, in turn, every unit touching it from behind. Returns the
        ids of the units newly held in some direction.
        """
        fresh: set[str] = set()
        mine = tuple(self._scan_contacts(placed, k) for k in range(4))
        self._touch[placed.unit_id] = mine
        for k, found in enumerate(mine):
            for o in found:
                self._touch[o.unit_id][k ^ 1].append(placed)
        for k in range(4):
            held = self._held_sets[k]
            if not self._rigid_wall(k):
                continue
            if not (self._at_wall(placed, k) or any(o.unit_id in held for o in mine[k])):
                continue
            held.add(placed.unit_id)
            fresh.add(placed.unit_id)
            frontier = [placed]
            while frontier:
                for q in self._touch[frontier.pop().unit_id][k ^ 1]:
                    if q.unit_id not in held:
                        held.add(q.unit_id)
                        fresh.add(q.unit_id)
                        frontier.append(q)
        return fresh

    def _contacts(self, p: Placed, k: int) -> list[Placed]:
        """Units on board touching ``p`` on its face towards ``k``, overlapping across and up."""
        known = self._touch.get(p.unit_id)
        if known is not None:
            return known[k]
        owner, cached = self._candidate_contacts
        if owner is not p:
            cached = {}
            self._candidate_contacts = (p, cached)
        if k not in cached:
            cached[k] = self._scan_contacts(p, k)
        return cached[k]

    def _scan_contacts(self, p: Placed, k: int) -> list[Placed]:
        """:meth:`_contacts` by a scan of the index (a candidate, or a unit being placed)."""
        axis, ahead = (0, k == 1) if k < 2 else (1, k == 3)
        across = 1 - axis
        face = p.high[axis] if ahead else p.low[axis]
        found = []
        for o in self._index.near(p.low[0] - _BLOCK_GAP_CM, p.high[0] + _BLOCK_GAP_CM):
            if o.unit_id == p.unit_id:
                continue
            gap = (o.low[axis] - face) if ahead else (face - o.high[axis])
            if not -_BLOCK_GAP_CM <= gap <= _BLOCK_GAP_CM:
                continue
            if (min(p.high[across], o.high[across]) - max(p.low[across], o.low[across])
                    <= TOLERANCE_CM or min(p.high[2], o.high[2]) - max(p.low[2], o.low[2])
                    <= TOLERANCE_CM):  # fmt: skip
                continue
            found.append(o)
        return found

    def _stack_held(self, lower: Placed, carried: list[Placed], k: int,
                    centre: tuple[float, float, float]) -> bool:  # fmt: skip
        """True if a unit of the stack is held in ``k`` over a face reaching ``centre``."""
        across = 1 if k < 2 else 0
        reach = centre[2] - _BLOCK_GAP_CM  # half the validator's allowance (rounding only)

        def covers(p: Placed) -> bool:
            return p.low[across] <= centre[across] <= p.high[across]

        held = self._held_sets[k]
        for member in (lower, *carried):
            if not covers(member):
                continue
            if self._at_wall(member, k) and member.high[2] >= reach:
                return True
            if any(o.unit_id in held and covers(o) and min(o.high[2], member.high[2]) >= reach
                   for o in self._contacts(member, k)):  # fmt: skip
                return True
        return False

    def _support_on_board(self, p: Placed) -> Rect | None:
        """The tipping rectangle of a unit on board (as :meth:`_support_rect` for a candidate)."""
        base = p.bearing_base()
        if p.low[2] <= TOLERANCE_CM:
            return base
        parts = [r for q in self._graph.down[p.unit_id]
                 if (r := intersection(base, q.footprint())) is not None]  # fmt: skip
        if not parts:
            return None
        return (min(r[0] for r in parts), max(r[1] for r in parts),
                min(r[2] for r in parts), max(r[3] for r in parts))  # fmt: skip

    def _stacks_under(self, c: Placed) -> list[tuple[Placed, list[Placed], set[str]]]:
        """Each unit the candidate rests on, directly or through others, with its new stack.

        A stack is everything resting on the unit through units touching top to bottom, the
        candidate included: the same relation as the validator's (contact, not footprint). The
        set names the units of the stack that also rest on a unit outside it.
        """
        graph, mine = self._graph, self._candidate_links(c)
        resting_on_c = {id(p) for p in mine.down}
        lowers: dict[str, Placed] = {}
        frontier = list(mine.down)
        while frontier:
            current = frontier.pop()
            if current.unit_id in lowers:
                continue
            lowers[current.unit_id] = current
            frontier += graph.down[current.unit_id]
        result = []
        for lower in sorted(lowers.values(), key=lambda p: p.rank):
            found: dict[str, Placed] = {}
            frontier = [lower]
            while frontier:
                current = frontier.pop()
                if current is c:
                    above = list(mine.up)
                else:
                    above = list(graph.up[current.unit_id])
                    if id(current) in resting_on_c:
                        above.append(c)
                for other in above:
                    if other.unit_id not in found:
                        found[other.unit_id] = other
                        frontier.append(other)
            members = {lower.unit_id, *found}
            shared = {uid for uid, p in found.items()
                      if any(q.unit_id not in members
                             for q in (mine.down if p is c else graph.down[uid]))}  # fmt: skip
            result.append((lower, sorted(found.values(), key=lambda p: p.unit_id), shared))
        return result

    # --- delivery order (spec §6.2, LI-04) and accessibility (AD-04) ------------------------

    def _corridors(
        self, p: Placed, sides: frozenset[OpeningSide], *, roof: bool = True
    ) -> list[tuple[tuple[float, float, float], tuple[float, float, float]]]:
        """The ways in and out of a unit to the openings on ``sides`` (ADR-0061, ADR-0067).

        The rear way of a unit moved with equipment needs a rear opening the unit passes and is
        free from the floor up (the forklift's mast); the unit must lie below the top of the
        opening (the raised mast passes under its frame). A unit carried by hand goes through
        the lane model instead (:meth:`_rear_doors`, ADR-0068). A side way needs the unit within
        reach of the wall: the forks' side reach, or a loader's reach (ADR-0068). The top way
        needs a roof opening around the footprint; ``roof=False`` leaves it out (AD-04: no crane
        in an incident).
        """
        length, width, height = self._limits
        (x0, y0, z0), (x1, y1, z1) = p.low, p.high
        short = min(p.size[0], p.size[1])
        result = []
        carried = self.carried_by_hand(p.article)
        if not carried and OpeningSide.REAR in sides and any(
               o.wall is Wall.REAR and p.size[2] <= o.height_cm + TOLERANCE_CM
               and short <= o.width_cm + TOLERANCE_CM
               and z1 <= o.sill_cm + o.height_cm + TOLERANCE_CM
               for o in self.vehicle.openings):  # fmt: skip
            result.append(((x1, y0, 0.0), (max(length, x1), y1, z1)))
        if carried:
            team = p.article.mass_band_kg[1] > self._team_above_kg
            reach = reach_allowance_cm(p.size[1], z0, z0 + p.size[2] / 2, self._shoulder_cm,
                                       team=team)  # fmt: skip
            reach -= TOLERANCE_CM  # the engine's safe side
            near_left, near_right = y0 <= reach, width - y1 <= reach
        else:
            fork = self.openings.fork_reach_cm - TOLERANCE_CM
            near_left, near_right = y1 <= fork, width - y0 <= fork
        right_wall = (x1, max(width, y1), z1)
        for side, wall, lo, hi, near in (
                (OpeningSide.LEFT, Wall.LEFT, (x0, 0.0, z0), (x1, y0, z1), near_left),
                (OpeningSide.RIGHT, Wall.RIGHT, (x0, y1, z0), right_wall, near_right)):  # fmt: skip
            if near and side in sides and any(o.wall is wall and x0 >= o.offset_cm - TOLERANCE_CM
                   and x1 <= o.offset_cm + o.width_cm + TOLERANCE_CM
                   and z0 >= o.sill_cm - TOLERANCE_CM
                   and z1 <= o.sill_cm + o.height_cm + TOLERANCE_CM
                   for o in self.vehicle.openings):  # fmt: skip
                result.append((lo, hi))
        if roof and OpeningSide.TOP in sides and any(x0 >= r.offset_x_cm - TOLERANCE_CM
                        and x1 <= r.offset_x_cm + r.length_cm + TOLERANCE_CM
                        and y0 >= r.offset_y_cm - TOLERANCE_CM
                        and y1 <= r.offset_y_cm + r.width_cm + TOLERANCE_CM
                        for r in self.vehicle.roof_openings):  # fmt: skip
            result.append(((x0, y0, z1), (x1, y1, max(height, z1))))
        return result

    def _rear_doors(self, p: Placed, sides: frozenset[OpeningSide]) -> list[tuple[float, float]]:
        """The y-spans of the rear openings a unit carried by hand passes, if open (ADR-0068)."""
        if OpeningSide.REAR not in sides or not self.carried_by_hand(p.article):
            return []
        short = min(p.size[0], p.size[1])
        return [(o.offset_cm, o.offset_cm + o.width_cm) for o in self.vehicle.openings
                if o.wall is Wall.REAR and p.size[2] <= o.height_cm + TOLERANCE_CM
                and short <= o.width_cm + TOLERANCE_CM]  # fmt: skip

    def _way_free(self, p: Placed, blockers: Sequence[Box], sides: frozenset[OpeningSide],
                  *, roof: bool = True) -> bool:  # fmt: skip
        """True if one way between ``p`` and an opening on ``sides`` is clear of ``blockers``.

        The box-shaped ways of :meth:`_corridors`, then the rear way by hand through a free
        lane within reach (ST-03, ST-05, ADR-0068). Monotone: more blockers never free a way.
        ``roof=False`` is the access of AD-04 and MA-08: a unit held above the floor counts
        only by a straight corridor to the doors, never held at reach with a shift (a leaking
        package is not lifted over other cargo, ADR-0068).
        """
        for lo, hi in self._corridors(p, sides, roof=roof):
            if not any(_boxes_meet(b[0], b[1], lo, hi) for b in blockers):
                return True
        doors = self._rear_doors(p, sides)
        if not doors:
            return False
        (_, y0, z0), (x1, y1, z1) = p.low, p.high
        if not roof and z0 > TOLERANCE_CM:
            straight = ((x1, y0, z0), (self._limits[0], y1, z1))
            return (any(a - TOLERANCE_CM <= y0 and y1 <= b + TOLERANCE_CM for a, b in doors)
                    and not any(_boxes_meet(b[0], b[1], *straight) for b in blockers))  # fmt: skip
        team = p.article.mass_band_kg[1] > self._team_above_kg
        standing = x1 + reach_allowance_cm(p.size[0], z0, z0 + p.size[2] / 2, self._shoulder_cm,
                                           team=team)  # fmt: skip
        return rear_way_free((p.low, p.high), blockers, self._limits, doors, standing,
                             lane_width_cm(p.size[1], team=team))  # fmt: skip

    def _boxes(self, units: Sequence[Placed]) -> list[Box]:
        """The boxes of units, and of the bulkheads set while they are on board (ADR-0062)."""
        boxes: list[Box] = [(u.low, u.high) for u in units]
        if self._slabs:
            rearmost = max((u.low[0] for u in units), default=-inf)
            boxes += [(s[0], s[1]) for s in self._set_slabs(rearmost)]
        return boxes

    def _set_slabs(self, rearmost: float) -> list[Slab]:
        """The bulkheads set when the unit of a set nearest the doors starts at ``rearmost``.

        A bulkhead is set before the first unit behind it and cannot be opened while a unit of
        the set stays behind it. The engine counts a unit as behind a little earlier than the
        validator (tolerance on the safe side).
        """
        return [s for s in self._slabs if rearmost >= s[2] - 2 * TOLERANCE_CM]

    def _blocked(self, target: Placed, blockers: Sequence[Placed],
                 sides: frozenset[OpeningSide]) -> bool:  # fmt: skip
        if any(is_above(b, target) for b in blockers):
            return True
        return not self._way_free(target, self._boxes(blockers), sides)

    def can_take_out(self, unit: Placed) -> bool:
        """True if nothing on board is above ``unit`` and one way to an opening is free.

        The same corridors as the delivery-order check (LI-04), through the sides open at
        loading: a unit is taken out to make room before departure (RP-03, ADR-0067).
        """
        if unit.unit_id in self._strap_protected:
            return False  # a listed strap holds or presses it (ADR-0079)
        return not self._blocked(unit, [p for p in self.placed if p is not unit],
                                 self.openings.loading)  # fmt: skip

    def carried_by_hand(self, article: Article) -> bool:
        """True for a manual kind light enough for a team of two (ADR-0060, ADR-0061)."""
        return moved_by_hand(article) and article.mass_band_kg[1] <= self._carried_max_kg

    def _way_in(self, c: Placed, info: _Info) -> UnplacedReason | None:
        """A free way in from an opening at the candidate's rank (ST-03, ST-05, ADR-0061).

        First at the end of the loading order: the x-index limits the scan to the units that
        can lie above the unit or in one of its corridors. Else, when sequencing, the latest
        earlier position where its way is free and every later unit keeps its own
        (:meth:`_insertion`, ADR-0068).
        """
        self._insert_at = None
        (x0, _, _), (x1, _, _) = c.low, c.high
        above = any(is_above(p, c) for p in self._index.scan(x0, x1))
        if not above:
            # Every way lies at or behind the unit's front face: the x-index gives its blockers.
            blockers: list[Box] = [
                (p.low, p.high) for p in self._index.scan(x0, max(self._limits[0], x1))
            ]
            blockers += [(s[0], s[1]) for s in self._set_slabs(self._rearmost_low_x)]
            if self._way_free(c, blockers, self.openings.loading):
                return None
        if self._sequencing:
            position = self._insertion(c)
            if position is not None:
                self._insert_at = (c.unit_id, c.low, c.rotation, position)
                return None
        return UnplacedReason.NO_WAY_IN

    def _free_way_in(self, c: Placed, before: Sequence[Placed]) -> bool:
        """True if nothing of ``before`` lies above ``c`` and one of its ways in is free."""
        if any(is_above(p, c) for p in before):
            return False
        return self._way_free(c, [(p.low, p.high) for p in before], self.openings.loading)

    def _insertion(self, c: Placed) -> int | None:
        """The latest position in the loading order where ``c`` can be loaded, or ``None``.

        ``c`` must come after every unit it lies above and before every unit above it; its way
        in must be free against the units before it, and every unit after it must keep a free
        way in with ``c`` loaded first (ST-03, ADR-0068). A way only closes when units are
        added, so the latest position with a free way is found by bisection; an earlier
        position puts more units after ``c`` and cannot help them.
        """
        order = self._placed
        count = len(order)
        high = min((i for i, p in enumerate(order) if is_above(p, c)), default=count)
        low = max((i + 1 for i, p in enumerate(order) if is_above(c, p)), default=0)
        if low > high or not self._free_way_in(c, order[:low]):
            return None
        while low < high:
            middle = (low + high + 1) // 2
            if self._free_way_in(c, order[:middle]):
                low = middle
            else:
                high = middle - 1
        for j in range(low, count):
            unit = order[j]
            # Every way of a unit lies at or behind its front face: a candidate wholly in front
            # of it cannot close one.
            if c.high[0] > unit.low[0] + TOLERANCE_CM and not self._free_way_in(
                    unit, [*order[:j], c]):  # fmt: skip
                return None
        return low

    def _delivery_order(self, c: Placed, info: _Info) -> UnplacedReason | None:
        if c.stop is None and not any(p.stop is not None for p in self.placed):
            return None
        units = [*self.placed, c]
        for target in units:
            if target.stop is None:
                continue
            later = [
                u for u in units if u is not target and (u.stop is None or u.stop > target.stop)
            ]
            # Unloaded through the sides open at its own stop (ADR-0067).
            sides = self.openings.at_stop(target.stop)
            if not self._corridors(target, sides) and not self._rear_doors(target, sides):
                # Stricter than the validator: any later unit on board, or still to come.
                if later or self._later_stops.get(target.stop, False):
                    return UnplacedReason.DELIVERY_ORDER
                continue
            if later and self._blocked(target, later, sides):
                return UnplacedReason.DELIVERY_ORDER
        return None

    def _accessible(self, c: Placed, info: _Info) -> UnplacedReason | None:
        """Units to keep accessible: dangerous goods (AD-04) and customer requirements (MA-08).

        One predicate for both (ADR-0016, ADR-0065): nothing above, and a way out to a rear or
        side opening (never the roof) free of every other unit and set bulkhead, through a side
        open at loading and at every stop (ADR-0067).
        """
        units = [*self.placed, c]
        for target in units:
            target_info = self.info_of(target)
            if not (target_info.accessible or target_info.customer_access):
                continue
            reason = (UnplacedReason.INCOMPATIBLE_GOODS if target_info.accessible
                      else UnplacedReason.CUSTOMER_ACCESS)  # fmt: skip
            others = [u for u in units if u is not target]
            if any(is_above(o, target) for o in others):
                return reason
            if not self._way_free(target, self._boxes(others), self.openings.access, roof=False):
                return reason
        return None

    @staticmethod
    def _direction(c: Placed, info: _Info) -> UnplacedReason | None:
        """The loading direction the customer requires (MA-08).

        For a rotation given from outside: a recompute keeps the rotation the user chose.
        """
        if meets_direction(c.rotation, info.unit.customer_requirements):
            return None
        return UnplacedReason.LOADING_DIRECTION

    def info_of(self, p: Placed) -> _Info:
        """The cached information of a placed unit (or the candidate)."""
        return self._info[p.unit_id]

    # --- dangerous goods (AD-01) ------------------------------------------------------------

    @staticmethod
    def _keys(goods: DangerousGoods) -> set[str]:
        labels = set(goods.labels)
        keys: set[str] = set()
        for combined in ("4.1", "5.2"):
            if goods.labels and goods.labels[0] == combined and "1" in labels:
                keys.add(f"{combined}+1")
                labels -= {combined, "1"}
        for label in labels:
            keys.add("2" if label.startswith("2.") else "7" if label.startswith("7")
                     else "9" if label in ("9", "9A") else label)  # fmt: skip
        return keys

    def _dangerous_goods(self, c: Placed, info: _Info) -> UnplacedReason | None:
        goods = c.article.dangerous_goods
        if goods is None or goods.excepted_quantity:
            return None
        others = [p.article.dangerous_goods for p in self.placed]
        others_dg = [g for g in others if g is not None and not g.excepted_quantity]
        if goods.limited_quantity:
            # Stricter than 7.5.2.4: limited quantities never travel with any explosive.
            return (
                UnplacedReason.INCOMPATIBLE_GOODS
                if any(g.adr_class is AdrClass.CLASS_1 for g in others_dg)
                else None
            )
        if not goods.labels:
            return UnplacedReason.MISSING_DATA
        if goods.adr_class is AdrClass.CLASS_1 and not self._class_1_ok(goods):
            return UnplacedReason.MISSING_DATA
        for other in others_dg:
            if other.limited_quantity:
                if goods.adr_class is AdrClass.CLASS_1:
                    return UnplacedReason.INCOMPATIBLE_GOODS
                continue
            if not self._mixable(goods, other):
                return UnplacedReason.INCOMPATIBLE_GOODS
        return None

    @staticmethod
    def _class_1_ok(goods: DangerousGoods) -> bool:
        code = goods.classification_code
        match = _CLASS_1_CODE.match(code) if code is not None else None
        if match is None:
            return False
        division = match.group(1)
        return goods.labels[0] == ("1" if division in "123" else f"1.{division}")

    def _mixable(self, first: DangerousGoods, second: DangerousGoods) -> bool:
        """Stricter than ADR 7.5.2: only cells marked X; class 1 only with the same group."""
        class_1 = {"1", "1.4", "1.5", "1.6"}
        for a in self._keys(first):
            for b in self._keys(second):
                if a in class_1 and b in class_1:
                    ga = (first.classification_code or "?")[-1]
                    gb = (second.classification_code or "?")[-1]
                    if ga != gb or self.adr.group_cell(ga, gb) != "X":
                        return False
                elif self.adr.cell(a, b) != "X":
                    return False
        return True

    # --- separation (AD-02, CO-01, CO-02) ---------------------------------------------------

    @staticmethod
    def _distance(a: Placed, b: Placed) -> float:
        dx = max(0.0, a.low[0] - b.high[0], b.low[0] - a.high[0])
        dy = max(0.0, a.low[1] - b.high[1], b.low[1] - a.high[1])
        return hypot(dx, dy)

    def _separation(self, c: Placed, info: _Info) -> UnplacedReason | None:
        minimum = self.adr.food_min_distance_cm
        for p in self.placed:
            other = self._info[p.unit_id]
            distance = self._distance(c, p)
            toxic_food = (info.toxic and other.food_like) or (info.food_like and other.toxic)
            if toxic_food and distance < minimum + TOLERANCE_CM:
                return UnplacedReason.INCOMPATIBLE_GOODS
            key = (info.tags, other.tags)
            pair = self._pairs.get(key)
            if pair is None:
                pair = self._pairs[key] = self.compatibility.between(c.article, p.article)
            if pair.relation is Relation.FORBIDDEN:
                return UnplacedReason.INCOMPATIBLE_GOODS
            if pair.relation is Relation.SEPARATED and pair.min_distance_cm is not None and (
                    distance < pair.min_distance_cm + TOLERANCE_CM):  # fmt: skip
                return UnplacedReason.INCOMPATIBLE_GOODS
            if (pair.never_above and is_above(c, p)) or (pair.never_below and is_above(p, c)):
                return UnplacedReason.INCOMPATIBLE_GOODS
        return None


def _boxes_meet(
    low_a: tuple[float, float, float],
    high_a: tuple[float, float, float],
    low_b: tuple[float, float, float],
    high_b: tuple[float, float, float],
) -> bool:
    """True if two boxes share more than the tolerance on every axis."""
    return all(min(high_a[i], high_b[i]) - max(low_a[i], low_b[i]) > TOLERANCE_CM
               for i in range(3))  # fmt: skip


def hold_for_plan(plan: LoadPlan, rules: RuleSet, compatibility: CompatibilityData,
                  adr: AdrTables, axles: AxleModel) -> Hold:  # fmt: skip
    """A hold with every unit of the plan on board, in loading order, its information cached.

    The plan's placements are trusted (the validator checks them); later checks of new units
    (:meth:`Hold.reason`) re-check the units on board as usual. The look-ahead of later stops
    is empty: no unit is still to come, and the delivery-order check re-checks every unit on
    board against each new one (LI-04). No new unit may enter the swept range of a strap the
    plan lists (ADR-0079): the straps keep holding the columns they were assigned to.
    """
    points = plan.vehicle.equipment.lashing_points
    margin = rules.lashing.strap_edge_margin_cm
    # Without the margin the whole length is a zone: conservative, nothing comes near a strap.
    pad = margin.value if margin is not None else plan.vehicle.interior.length_cm
    zones = tuple((min(points[s.left_anchor].position.x_cm, points[s.right_anchor].position.x_cm)
                   - pad,
                   max(points[s.left_anchor].position.x_cm, points[s.right_anchor].position.x_cm)
                   + pad) for s in plan.straps)  # fmt: skip
    hold = Hold(plan.vehicle, plan.tractor, rules, compatibility, adr, axles, {},
                openings=OpeningsInUse.of(plan.load_list), bulkheads=plan.bulkhead_positions_cm,
                check_positions=False, strap_zones=zones)  # fmt: skip
    for placed in placed_from_plan(plan):
        hold.info(plan.unit(placed.unit_id))
        hold.place(placed)
    hold.protect_strapped()
    return hold
