"""Payload, axle loads, load curve and centre of gravity (RG-01, RE-01 to RE-03, FL-03, FL-04).

The validator recomputes every load from the plan's geometry and the vehicle data alone
(ADR-0004, ADR-0015).

- **Load states (RE-01).** The full load, then the load left after each delivery stop in
  sequence order: a partial unloading can overload an axle or unload the steering axle. Units
  without a stop stay on board; a state with nothing left is not checked.
- **Masses.** Each unit weighs between its low and its high mass (ADR-0011) and acts at its
  centre of gravity: the article's declared point turned with the placement (MA-06), else the
  centre of its placed box. Each operating mass (fuel, driver, equipment) weighs between its
  minimum and maximum and acts at its own position (RG-03).
- **Lever model (spec §5.2, VDI 2700 sheet 4).** A body resting on two supports A (front) and B
  (rear) carries a mass m at x with ``m (x - x_A) / (x_B - x_A)`` on B and the rest on A; a
  mass behind B lifts A. A semi-trailer rests on its kingpin and one axle group; the kingpin
  load rests on the tractor's fifth wheel, and the tractor carries it on its two axle groups
  with the same model. More than two load-carrying supports per body are statically
  indeterminate: the vehicle declares how neighbouring axle groups share their load (RE-04,
  ADR-0064). A sharing pair is one lever point at its ratio's resultant; each end of a
  declared band and, for a liftable group of unknown or automatic control, the raised state are
  separate configurations, every one checked (automatic: all but the overload of the group left
  down beside it, which the control prevents). Without such a declaration the vehicle is not
  computable.
- **Movable bulkheads (ADR-0069 section 3, ADR-0071).** A bulkhead whose mass is declared and
  included in the tare acts as ``+m`` at the centre of its set position and ``-m`` where it stood
  at weighing: a pure moment, the gross mass unchanged. An unknown weighing position adds one
  variable in ``[0, m]`` that moves the ``-m`` from the front of the cargo space to its rear, so
  the worst corner takes the worse end. A bulkhead outside the tare counts like goods in the
  payload, the gross mass, the axle loads and the load curve; an unknown inclusion covers both.
  The load states, their centre of gravity and the RE-02 checks keep the goods only (a bulkhead
  is centred, its height is not modelled). During loading a bulkhead counts from the unit it is
  set before.
- **Worst case.** Every load and every limit is linear in the masses, so each check reaches its
  worst case at a corner of the mass ranges: each mass at its high or low value by the sign of
  its coefficient. A unit behind the rear axle counts at its low mass when the front axle's
  overload is checked and at its high mass when its underload is checked. This is exact and
  never less conservative than "high masses for maxima, low masses for minima" (ADR-0008,
  ADR-0011).
- **Limits.** The lower of the manufacturer's limit and the legal limit of the rule set
  (ADR-0008). Legal limits apply to vehicles above 3.5 t (Directive 96/53/EC); a legal limit
  that the selected rule sets do not define is a blocking gap (DM-03), never an assumption.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from itertools import pairwise, product
from math import fsum
from typing import Final

from tlo_domain.plan import LoadPlan, Placement, Severity, Violation, ViolationCode
from tlo_domain.rules import RuleSet, SourcedValue
from tlo_domain.vehicle import (
    LiftControl,
    LoadCurvePoint,
    LoadSharing,
    OperatingMass,
    Support,
    SupportKind,
    TareSource,
    Tractor,
    Vehicle,
    VehicleKind,
)

from tlo_validator.compartments import with_compartments
from tlo_validator.geometry import TOLERANCE_CM

__all__ = [
    "LEGAL_LIMITS_ABOVE_KG",
    "TOLERANCE_KG",
    "Affine",
    "LoadState",
    "LoadingStep",
    "SupportLoad",
    "check_axles",
    "load_states",
    "loading_progress",
    "support_loads",
    "unit_centre_of_gravity",
]

#: Tolerance on loads and masses in kg (rounding of the lever arithmetic).
TOLERANCE_KG: Final = 1e-6

#: Tolerance on shares (fractions), for rounding only.
SHARE_TOLERANCE: Final = 1e-9

#: Allowed gap between the weighed tare split of a sharing pair and its declared ratio (weighbridge
#: steps of 10 to 20 kg and an unlevel bay), as a share of the pair's tare.
TARE_SHARE_TOLERANCE: Final = 0.05

#: Directive 96/53/EC covers motor vehicles and trailers above 3.5 t (categories N2, N3, O3,
#: O4); vans and light trailers up to this mass are bound by their technical limits only.
LEGAL_LIMITS_ABOVE_KG: Final = 3500.0


@dataclass(frozen=True)
class Affine:
    """A load in kg as ``const + sum(coefs[name] * mass[name])`` over named masses.

    Example:
        >>> a = Affine(100.0, {"u1": 0.5})
        >>> (a + a.scaled(2.0)).at({"u1": 10.0})
        315.0
    """

    const: float = 0.0
    coefs: Mapping[str, float] = field(default_factory=dict)

    def __add__(self, other: Affine) -> Affine:
        """Sum of two loads."""
        coefs = dict(self.coefs)
        for name, value in other.coefs.items():
            coefs[name] = coefs.get(name, 0.0) + value
        return Affine(self.const + other.const, coefs)

    def scaled(self, factor: float) -> Affine:
        """This load times ``factor``."""
        return Affine(self.const * factor, {n: v * factor for n, v in self.coefs.items()})

    def at(self, masses: Mapping[str, float]) -> float:
        """Value for the given masses (kg)."""
        return self.const + sum(c * masses[n] for n, c in self.coefs.items())


Ranges = Mapping[str, tuple[float, float]]


def _corner(expression: Affine, ranges: Ranges, *, highest: bool) -> dict[str, float]:
    """The corner of the mass ranges where ``expression`` is highest (or lowest).

    A mass with a zero coefficient takes its high value, so that a message quoting a total at
    this corner never understates it.
    """
    corner = {}
    for name, (low, high) in ranges.items():
        coef = expression.coefs.get(name, 0.0)
        corner[name] = (low if coef < 0 else high) if highest else (low if coef > 0 else high)
    return corner


# --- masses and states ----------------------------------------------------------------------


@dataclass(frozen=True)
class _Mass:
    """A mass range (kg) and the point where it acts (cm, vehicle or tractor frame)."""

    name: str
    low: float
    high: float
    position: tuple[float, float, float]
    extent_x: tuple[float, float] | None = None


def unit_centre_of_gravity(plan: LoadPlan, placement: Placement) -> tuple[float, float, float]:
    """Centre of gravity of a placed unit in the vehicle frame (cm, MA-06, RE-02).

    The article's declared centre of gravity is turned with the placement's rotation matrix
    (ADR-0009): along placed axis j fed by original axis i, the offset from the placed box's
    minimum corner is ``p[i]`` for a + sign and ``size[i] - p[i]`` for a - sign. Without a
    declared point, the centre of the placed box is used. The validator applies its own
    transform rather than the domain's ``place_point`` (ADR-0004).

    Args:
        plan: The plan holding the unit.
        placement: The unit's placement.

    Returns:
        ``(x, y, z)`` in cm in the vehicle frame.
    """
    article = plan.unit(placement.unit_id).article
    size = article.bounding_box().as_tuple()
    declared = article.center_of_gravity
    point = declared.as_tuple() if declared is not None else (size[0] / 2, size[1] / 2,
                                                              size[2] / 2)  # fmt: skip
    origin = placement.position.as_tuple()
    offsets = []
    for row in placement.rotation.matrix:
        source = next(i for i, r in enumerate(row) if r != 0)
        offsets.append(point[source] if row[source] > 0 else size[source] - point[source])
    return (origin[0] + offsets[0], origin[1] + offsets[1], origin[2] + offsets[2])


@dataclass(frozen=True)
class _BulkheadLoad:
    """The mass of one set movable bulkhead as the axle checks see it (RE-01, ADR-0069).

    ``entries`` are lever entries ``(load, x)`` over named variables; ``ranges`` give each
    variable's ``(name, low, high)`` in kg; ``payload`` holds the bulkhead as a mass when it is
    outside the tare (then it counts in the payload, the gross mass and the load curve);
    ``before_unit`` is the unit it is set before during loading, ``None`` when it is set after
    loading.
    """

    label: str
    entries: tuple[tuple[Affine, float], ...]
    ranges: tuple[tuple[str, float, float], ...]
    payload: tuple[_Mass, ...]
    before_unit: str | None


@dataclass(frozen=True)
class _State:
    """The units on board at one moment of the trip, and the bulkheads set then."""

    label: str
    units: tuple[_Mass, ...]
    stop_id: str | None = None
    bulkheads: tuple[_BulkheadLoad, ...] = ()

    def cargo(self) -> tuple[_Mass, ...]:
        """The units and the bulkheads outside the tare: what the payload checks weigh."""
        return self.units + tuple(m for b in self.bulkheads for m in b.payload)


def _bulkhead_loads(vehicle: Vehicle, positions: Sequence[float],
                    placements: Sequence[Placement] = ()) -> tuple[_BulkheadLoad, ...]:  # fmt: skip
    """The declared bulkhead masses at ``positions`` (RE-01, ADR-0069 section 3, ADR-0071).

    Lever rule of spec §5.2 on each term, with ``s`` the centre of the set bulkhead:

    - outside the tare: ``+m`` at ``s``, counted in the payload;
    - in the tare, weighed at ``r``: ``+m`` at ``s`` and ``-m`` at ``r`` (a pure moment);
    - weighing position unknown: ``r`` is anywhere in the cargo space, ``-m`` at 0 plus a
      variable ``v`` in ``[0, m]`` acting ``+v`` at 0 and ``-v`` at the length ``L``;
    - inclusion unknown: as in the tare, plus a variable ``o`` in ``[0, m]`` acting ``+o`` at
      the weighing point (0 when unknown) and counted in the payload: ``o = 0`` is the bulkhead
      in the tare, ``o = m`` outside it. The box of ``(o, v)`` contains both cases, so every
      check at its worst corner is at least as strict as either case.

    A bulkhead without a declared mass is left out (flagged by the compartment check). The unit
    it is set before is the first in loading order whose front is at or behind its back face,
    as in the loading instructions. Variables are named by index (labels may hold any text).
    """
    layout = vehicle.multi_temperature
    if layout is None or not positions:
        return ()
    ordered = sorted(placements, key=lambda p: p.loading_rank)
    length, width, height = vehicle.interior.as_tuple()
    result = []
    for index, (bulkhead, x) in enumerate(zip(layout.bulkheads, positions, strict=True)):
        mass = bulkhead.mass
        if mass is None:
            continue
        back = x + bulkhead.thickness_cm
        before = next((p.unit_id for p in ordered if p.position.x_cm >= back - TOLERANCE_CM),
                      None)  # fmt: skip
        centre, m = x + bulkhead.thickness_cm / 2, mass.mass_kg
        name = f"bulkhead#{index}"
        where = (centre, width / 2, height / 2)

        def term(variable: str, x_cm: float, sign: float = 1.0) -> tuple[Affine, float]:
            return (Affine(0.0, {variable: sign}), x_cm)

        if mass.in_tare is False:
            result.append(_BulkheadLoad(
                bulkhead.label, (term(name, centre),), ((name, m, m),),
                (_Mass(name, m, m, where, (x, back)),), before))  # fmt: skip
            continue
        weighed = mass.tare_cog_x_cm if mass.tare_cog_x_cm is not None else 0.0
        entries = [term(name, centre), term(name, weighed, -1.0)]
        ranges = [(name, m, m)]
        payload: tuple[_Mass, ...] = ()
        if mass.tare_cog_x_cm is None:
            moved = f"{name}/tare position"
            entries += [term(moved, 0.0), term(moved, length, -1.0)]
            ranges.append((moved, 0.0, m))
        if mass.in_tare is None:
            outside = f"{name}/outside the tare"
            entries.append(term(outside, weighed))
            ranges.append((outside, 0.0, m))
            payload = (_Mass(outside, 0.0, m, where, (x, back)),)
        result.append(_BulkheadLoad(bulkhead.label, tuple(entries), tuple(ranges), payload,
                                    before))  # fmt: skip
    return tuple(result)


def _states(plan: LoadPlan) -> list[_State]:
    """The full load, then the load left after each stop (RE-01)."""
    units = []
    for placement in sorted(plan.placements, key=lambda p: p.loading_rank):
        unit = plan.unit(placement.unit_id)
        low, high = unit.article.mass_band_kg
        dims = unit.article.bounding_box().as_tuple()
        length = sum(abs(r) * d for r, d in zip(placement.rotation.matrix[0], dims, strict=True))
        start = placement.position.x_cm
        mass = _Mass(unit.id, low, high, unit_centre_of_gravity(plan, placement),
                     (start, start + length))  # fmt: skip
        units.append((mass, unit.stop_sequence, unit.stop_id))
    # The bulkheads stay at their set positions in every travel state (ADR-0069 section 3).
    bulkheads = _bulkhead_loads(plan.vehicle, plan.bulkhead_positions_cm, plan.placements)
    states = [_State("full load", tuple(m for m, _, _ in units), None, bulkheads)]
    stops = sorted({(seq, stop) for _, seq, stop in units if seq is not None and stop is not None})
    for sequence, stop_id in stops:
        left = tuple(m for m, seq, _ in units if seq is None or seq > sequence)
        if left:
            states.append(_State(f"after stop {stop_id}", left, stop_id, bulkheads))
    return states


def _sum(masses: Iterable[_Mass], const: float = 0.0) -> Affine:
    return Affine(const, {m.name: 1.0 for m in masses})


def _ranges(masses: Iterable[_Mass]) -> dict[str, tuple[float, float]]:
    return {m.name: (m.low, m.high) for m in masses}


# --- statics --------------------------------------------------------------------------------


class _NotComputableError(Exception):
    """The vehicle data do not allow the axle loads to be computed."""


@dataclass(frozen=True)
class _Tare:
    """Tare load on each support, the unassigned shortfall and excess, and the tare for totals.

    All in kg. ``slack`` is added to each support for the overload checks, ``excess`` taken off
    each support for the underload checks.
    """

    front: float
    rear: float
    slack: float
    total: float
    excess: float = 0.0


def _tare_split(supports: tuple[Support, Support], tare_kg: float, owner: str) -> _Tare:
    """Split the tare over two supports without ever being optimistic (ADR-0015).

    Support tares from a weighbridge may differ from ``tare_kg`` by up to max(50 kg, 5 %)
    (ADR-0008). A shortfall is added in full to each support for the overload checks
    (``slack``), an excess is taken off each support for the underload checks (``excess``), and
    totals use the larger of the two tares. With one support tare unknown, the
    other is the rest of ``tare_kg``.
    """
    front, rear = supports[0].tare_load_kg, supports[1].tare_load_kg
    if front is not None and rear is not None:
        known = front + rear
        return _Tare(front, rear, max(tare_kg - known, 0.0), max(tare_kg, known),
                     max(known - tare_kg, 0.0))  # fmt: skip
    if front is None and rear is None:
        raise _NotComputableError(f"the tare loads of the {owner}'s supports are unknown")
    one = front if front is not None else rear
    if one is None or tare_kg - one < 0:
        raise _NotComputableError(f"the {owner}'s known support tare is above its tare_kg")
    rest = tare_kg - one
    if front is not None:
        return _Tare(front, rest, 0.0, tare_kg)
    return _Tare(rest, one, 0.0, tare_kg)


def _lever(loads: Iterable[tuple[Affine, float]], front_x: float, rear_x: float
           ) -> tuple[Affine, Affine]:  # fmt: skip
    """Split loads acting at positions x (cm) between two supports (spec §5.2)."""
    span = rear_x - front_x
    front_const, rear_const = 0.0, 0.0
    front: dict[str, float] = {}
    rear: dict[str, float] = {}
    for load, x in loads:
        share = (x - front_x) / span
        rear_const += load.const * share
        front_const += load.const * (1.0 - share)
        for name, coef in load.coefs.items():
            rear[name] = rear.get(name, 0.0) + coef * share
            front[name] = front.get(name, 0.0) + coef * (1.0 - share)
    return Affine(front_const, front), Affine(rear_const, rear)


def _two_supports(supports: tuple[Support, ...], owner: str) -> tuple[Support, Support]:
    if len(supports) != 2:
        raise _NotComputableError(
            f"the {owner} rests on {len(supports)} supports; more than two are statically "
            "indeterminate: declare how each extra axle group shares the load with its "
            "neighbour (load_sharing, RE-04)"
        )
    return (supports[0], supports[1])


def _operating(masses: tuple[OperatingMass, ...], owner: str) -> tuple[_Mass, ...]:
    return tuple(
        _Mass(
            f"{owner} operating mass {i} {m.label}",
            m.mass_min_kg,
            m.mass_max_kg,
            (m.x_cm, 0.0, 0.0),
        )
        for i, m in enumerate(masses)
    )


def _add_all(loads: Iterable[Affine]) -> Affine:
    """Sum of loads (kg)."""
    total = Affine()
    for load in loads:
        total = total + load
    return total


@dataclass(frozen=True)
class _Member:
    """A support on the road in one configuration (RE-04, ADR-0064).

    ``lever`` is the lever point it belongs to (0 front, 1 rear), ``share`` its fraction of that
    point's load and ``tare`` its tare load (kg).
    """

    support: Support
    lever: int
    share: float
    tare: float


@dataclass(frozen=True)
class _Body:
    """A body in one configuration: the load carrier or the tractor on two lever points.

    A plain body rests on two supports, each a lever point of its own (spec §5.2). With load
    sharing (RE-04, ADR-0064) a lever point is a pair of axle groups at the declared ratio ``r``
    of the first: the pair's resultant acts at ``r x_1 + (1 - r) x_2``, so the lever rule between
    the two points stays exact, and each group carries its share of its point. A raised group is
    not a member: it carries nothing.

    ``slack`` and ``excess`` are the unassigned tare shortfall and excess (kg, ADR-0015),
    ``tare_total`` the tare used for totals, ``config`` names the configuration (empty for a
    plain body) and ``pairs`` gives the member indices of each lowered sharing pair.
    ``auto_raised`` are groups an automatic control raised: they still count for the legal gross
    weight, and the members in ``protected`` (left down beside them) are not checked for
    overload, as the control lowers the raised group before that.
    """

    owner: str
    members: tuple[_Member, ...]
    lever_x: tuple[float, float]
    slack: float
    excess: float
    tare_total: float
    operating: tuple[_Mass, ...]
    motor: bool
    legal: bool
    config: str = ""
    pairs: tuple[tuple[int, int], ...] = ()
    auto_raised: tuple[Support, ...] = ()
    protected: frozenset[str] = frozenset()

    def loads(self, entries: list[tuple[Affine, float]]) -> list[Affine]:
        """Load on each member (kg), tare and operating masses included, in member order."""
        own = [(_sum((m,)), m.position[0]) for m in self.operating]
        points = _lever(entries + own, self.lever_x[0], self.lever_x[1])
        return [points[m.lever].scaled(m.share) + Affine(m.tare) for m in self.members]

    def own_mass(self) -> Affine:
        """Tare and operating masses (kg)."""
        return _sum(self.operating, self.tare_total)

    def on_road(self) -> tuple[Support, ...]:
        """The supports on the road in this configuration."""
        return tuple(m.support for m in self.members)

    def counted(self) -> tuple[Support, ...]:
        """The supports counted for the legal gross weight (an automatic lift lowers in time)."""
        return self.on_road() + self.auto_raised


# Members with their shares, the configuration's name, and the group an automatic control raised.
_Option = tuple[tuple[tuple[Support, float], ...], str, Support | None]


def _points(supports: tuple[Support, ...], sharing: tuple[LoadSharing, ...]
            ) -> list[tuple[tuple[Support, ...], LoadSharing | None]]:  # fmt: skip
    """The supports grouped into lever points, front first, each pair with its sharing."""
    pairs = {pair.supports[0]: pair for pair in sharing}
    points: list[tuple[tuple[Support, ...], LoadSharing | None]] = []
    index = 0
    while index < len(supports):
        pair = pairs.get(supports[index].label)
        if pair is not None:
            points.append(((supports[index], supports[index + 1]), pair))
            index += 2
        else:
            points.append(((supports[index],), None))
            index += 1
    return points


def _options(point: tuple[Support, ...], pair: LoadSharing | None) -> list[_Option]:
    """Every way a lever point carries its load: ``((support, share), ...)``, name, auto-raised.

    A pair is checked at both ends of its declared band: each member's load is a
    linear-fractional function of the ratio with a positive denominator (the lever point moves
    with it), so it only rises or only falls over the band and its extremes are at the ends
    (ADR-0064). A liftable member is also checked raised, the other member then carrying the
    whole point (RE-04), unless the driver keeps it lowered (``manual``). An ``automatic``
    control raises it at light load, after a stop: every check applies except the overload of
    the member left down, which the control prevents by lowering the axle in time.
    """
    if pair is None:
        return [(((point[0], 1.0),), "", None)]
    first, second = point
    options: list[_Option] = []
    ratios = sorted({pair.first_share_min, pair.first_share_max})
    digits = 0 if len({f"{r:.0%}" for r in ratios}) == len(ratios) else 1
    for ratio in ratios:
        name = f"{first.label} {ratio:.{digits}%} / {second.label} {1.0 - ratio:.{digits}%}"
        options.append((((first, ratio), (second, 1.0 - ratio)), name, None))
    if pair.lift_control is not LiftControl.MANUAL:
        automatic = pair.lift_control is LiftControl.AUTOMATIC
        for raised, kept in ((first, second), (second, first)):
            if raised.liftable:
                options.append((((kept, 1.0),), f"{raised.label} raised",
                                raised if automatic else None))  # fmt: skip
    return options


def _bodies(supports: tuple[Support, ...], sharing: tuple[LoadSharing, ...], tare_kg: float,
            owner: str, operating: tuple[_Mass, ...], motor: bool, legal: bool
            ) -> tuple[_Body, ...]:  # fmt: skip
    """Every configuration of a body (RE-04, ADR-0064); a single one for a plain body.

    With load sharing every support's tare load must be known (a measured split; an estimate
    of one support from the total would hide where the rest goes). The unassigned tare shortfall
    and excess are treated as for two supports (ADR-0015). A raised group's tare load still
    acts at its own position: it is levered onto the two lever points like any mass.

    Raises:
        _NotComputableError: If the data do not allow the loads.
    """
    if not sharing:
        pair = _two_supports(supports, owner)
        tare = _tare_split(pair, tare_kg, owner)
        plain = (_Member(pair[0], 0, 1.0, tare.front), _Member(pair[1], 1, 1.0, tare.rear))
        return (_Body(owner, plain, (pair[0].x_cm, pair[1].x_cm), tare.slack, tare.excess,
                      tare.total, operating, motor, legal),)  # fmt: skip
    measured: dict[str, float] = {}
    for support in supports:
        if support.tare_load_kg is None:
            raise _NotComputableError(f"with load sharing every support of the {owner} needs "
                                      f"its tare load; {support.label} has none")  # fmt: skip
        measured[support.label] = support.tare_load_kg
    points = _points(supports, sharing)
    if len(points) != 2:
        raise _NotComputableError(f"the {owner}'s load sharing leaves {len(points)} lever "
                                  "points; the lever model needs two (RE-04)")  # fmt: skip
    known = fsum(measured.values())
    slack, excess, total = max(tare_kg - known, 0.0), max(known - tare_kg, 0.0), max(tare_kg, known)
    result = []
    choices = [_options(point, pair) for point, pair in points]
    for front, rear in product(*choices):
        lever_x = (fsum(s.x_cm * r for s, r in front[0]), fsum(s.x_cm * r for s, r in rear[0]))
        kept = {s.label for option in (front, rear) for s, _ in option[0]}
        moved = [0.0, 0.0]
        for support in supports:
            if support.label not in kept:
                weight = measured[support.label]
                to_rear = weight * (support.x_cm - lever_x[0]) / (lever_x[1] - lever_x[0])
                moved[0] += weight - to_rear
                moved[1] += to_rear
        members = tuple(
            _Member(s, lever, r, measured[s.label] + moved[lever] * r)
            for lever, option in enumerate((front, rear))
            for s, r in option[0]
        )
        name = ", ".join(option[1] for option in (front, rear) if option[1])
        auto = tuple(option[2] for option in (front, rear) if option[2] is not None)
        protected = frozenset(s.label for option in (front, rear) if option[2] is not None
                              for s, _ in option[0])  # fmt: skip
        sizes = [len(option[0]) for option in (front, rear)]
        pairs = tuple((start, start + 1) for start, size in zip((0, sizes[0]), sizes, strict=True)
                      if size == 2)  # fmt: skip
        result.append(_Body(owner, members, lever_x, slack, excess, total, operating, motor,
                            legal, name, pairs, auto, protected))  # fmt: skip
    return tuple(result)


def _carriers(vehicle: Vehicle) -> tuple[_Body, ...]:
    """The load carrier in every configuration, the nominal one (all lowered) first."""
    return _bodies(vehicle.supports, vehicle.load_sharing, vehicle.weights.tare_kg, "vehicle",
                   _operating(vehicle.operating_masses, "vehicle"),
                   vehicle.kind in (VehicleKind.VAN, VehicleKind.RIGID_TRUCK),
                   vehicle.weights.gross_vehicle_weight_kg > LEGAL_LIMITS_ABOVE_KG)  # fmt: skip


def _tractors(tractor: Tractor | None) -> tuple[_Body | None, ...]:
    """The tractor in every configuration, ``(None,)`` without a tractor."""
    if tractor is None:
        return (None,)
    return _bodies(tractor.supports, tractor.load_sharing, tractor.tare_kg, "tractor",
                   _operating(tractor.operating_masses, "tractor"), True,
                   tractor.gross_vehicle_weight_kg > LEGAL_LIMITS_ABOVE_KG)  # fmt: skip


@dataclass(frozen=True)
class _Statics:
    """Every configuration of the load carrier and of its tractor (empty: not computed)."""

    carriers: tuple[_Body, ...] = ()
    tractors: tuple[_Body | None, ...] = (None,)

    def pairs(self) -> list[tuple[_Body, _Body | None, str]]:
        """Each carrier with each tractor configuration and the name of the combination."""
        result = []
        for carrier, tractor in product(self.carriers, self.tractors):
            parts = [carrier.config, tractor.config if tractor is not None else ""]
            result.append((carrier, tractor, ", ".join(p for p in parts if p)))
        return result

    def nominal(self) -> tuple[_Body, _Body | None] | None:
        """The configuration with every support lowered at its first ratio, if computed."""
        return (self.carriers[0], self.tractors[0]) if self.carriers else None


def _statics(vehicle: Vehicle, tractor: Tractor | None) -> _Statics:
    """The statics of a vehicle and its tractor.

    Raises:
        _NotComputableError: If the data do not allow the axle loads.
    """
    return _Statics(_carriers(vehicle), _tractors(tractor))


@dataclass(frozen=True)
class _Support:
    """One support with its load and the masses its minimum shares refer to (kg)."""

    body: _Body
    support: Support
    load: Affine
    own_total: Affine
    total: Affine
    over: float
    under: float


@dataclass(frozen=True)
class _Loads:
    """Every load of one state as a linear function of the masses (kg)."""

    ranges: Ranges
    payload: Affine
    vehicle_total: Affine
    combination_total: Affine | None
    tractor_total: Affine | None
    supports: tuple[_Support, ...]
    carrier: _Body
    tractor_body: _Body | None = None


def _state_loads(state: _State, carrier: _Body, tractor: Tractor | None,
                 tractor_body: _Body | None) -> _Loads:  # fmt: skip
    ranges = _ranges(state.units + carrier.operating)
    ranges.update({name: (low, high) for b in state.bulkheads for name, low, high in b.ranges})
    payload = _sum(state.cargo())
    vehicle_total = carrier.own_mass() + payload
    entries = [(_sum((m,)), m.position[0]) for m in state.units]
    member_loads = carrier.loads(entries + [e for b in state.bulkheads for e in b.entries])
    slack, excess = carrier.slack, carrier.excess
    supports = [_Support(carrier, m.support, load, vehicle_total, vehicle_total, slack, excess)
                for m, load in zip(carrier.members, member_loads, strict=True)]  # fmt: skip
    if tractor is None or tractor_body is None:
        return _Loads(ranges, payload, vehicle_total, None, None, tuple(supports), carrier)
    # The kingpin is a lever point on its own (load sharing joins axle groups only).
    front = _add_all(load for m, load in zip(carrier.members, member_loads, strict=True)
                        if m.lever == 0)  # fmt: skip
    ranges.update(_ranges(tractor_body.operating))
    # The kingpin is the trailer's front support; its load rests on the fifth wheel. The
    # trailer's unassigned tare may sit on the kingpin, so it reaches the tractor too.
    t_loads = tractor_body.loads([(front, tractor.fifth_wheel_x_cm)])
    tractor_total = tractor_body.own_mass() + front + Affine(slack)
    combination_total = vehicle_total + tractor_body.own_mass()
    first_x, last_x = tractor_body.lever_x
    rear_share = (tractor.fifth_wheel_x_cm - first_x) / (last_x - first_x)
    for member, load in zip(tractor_body.members, t_loads, strict=True):
        share = rear_share if member.lever == 1 else 1.0 - rear_share
        on = max(share, 0.0)
        supports.append(_Support(tractor_body, member.support, load, tractor_total,
                                 combination_total, tractor_body.slack + slack * on,
                                 tractor_body.excess + excess * on))  # fmt: skip
    return _Loads(ranges, payload, vehicle_total, combination_total, tractor_total,
                  tuple(supports), carrier, tractor_body)  # fmt: skip


# --- legal limits ---------------------------------------------------------------------------


def _tandem_band(spacing_cm: float) -> str:
    if spacing_cm < 100:
        return "under_100"
    if spacing_cm < 130:
        return "100_130"
    if spacing_cm < 180:
        return "130_180"
    return "180_plus"


def _air_twin(support: Support) -> bool:
    """Twin tyres and air suspension, both declared (unknown counts as no)."""
    return support.twin_tyres is True and support.air_suspension is True


def _legal_axle_field(support: Support, motor: bool) -> tuple[str | None, str]:
    """Name of the legal limit of an axle group, or ``None`` with the reason (RG-01).

    Directive 96/53/EC, Annex I points 3.1 to 3.5 (secondary source): single axles by drive,
    trailer tandems and tridems and motor-vehicle tandems by axle spacing. A configuration no
    band covers (a motor-vehicle tandem 1.8 m or more apart, a tridem over 1.4 m, a
    motor-vehicle tridem, four axles or more) has no limit: a blocking gap.
    """
    count, spacing = support.axle_count, support.axle_spacing_cm
    if count == 1:
        return ("max_drive_axle_kg" if support.driven else "max_single_axle_kg", "")
    if spacing is None:
        return (None, f"the axle spacing of {support.label} is unknown")
    band = _tandem_band(spacing)
    if count == 2 and not motor:
        return (f"max_trailer_tandem_spacing_{band}_kg", "")
    if count == 2 and band != "180_plus":
        suffix = "_air_twin" if band == "130_180" and _air_twin(support) else ""
        return (f"max_motor_tandem_spacing_{band}{suffix}_kg", "")
    if count == 3 and not motor and spacing <= 140:
        band = "up_to_130" if spacing <= 130 else "130_140"
        return (f"max_trailer_tridem_spacing_{band}_kg", "")
    return (None, f"no legal limit covers {support.label} ({count} axles {spacing:g} cm apart)")


def _legal_pair_field(first: Support, second: Support, motor: bool) -> tuple[str | None, str]:
    """Name of the legal limit of a lowered sharing pair, ``(None, "")`` if none applies.

    Two single axles sharing a lever form a tandem in Directive 96/53/EC (Annex I points 3.2 and
    3.5, secondary source): their sum has the tandem limit, by spacing, on top of each axle's
    own. A trailer tandem has a limit in every band, 1.8 m and more included; a motor vehicle's
    axles 1.8 m or more apart are single axles. A pair with more than two axles is not covered:
    a blocking gap (DM-03, ADR-0064).
    """
    count = first.axle_count + second.axle_count
    if count != 2:
        return (None, f"no legal limit covers {first.label} and {second.label} sharing a lever "
                      f"({count} axles)")  # fmt: skip
    band = _tandem_band(second.x_cm - first.x_cm)
    if not motor:
        return (f"max_trailer_tandem_spacing_{band}_kg", "")
    if band == "180_plus":
        return (None, "")
    twin = band == "130_180" and any(_air_twin(s) for s in (first, second) if s.driven)
    return (f"max_motor_tandem_spacing_{band}{'_air_twin' if twin else ''}_kg", "")


def _legal(rules: RuleSet, name: str) -> SourcedValue | None:
    value = getattr(rules.weights, name, None)
    return value if isinstance(value, SourcedValue) else None


# --- report ---------------------------------------------------------------------------------


class _Report:
    """Violations in the order found, each message once."""

    def __init__(self) -> None:
        self._found: dict[tuple[ViolationCode, str], Violation] = {}
        self.gaps: list[str] = []

    def add(self, code: ViolationCode, message: str, *, severity: Severity = Severity.ERROR,
            measured: float | None = None, limit: float | None = None, unit: str = "kg"
            ) -> None:  # fmt: skip
        values: dict[str, object] = {}
        if measured is not None:
            values = {"measured": measured, "limit": limit, "unit_of_measure": unit}
        if (code, message) not in self._found:
            self._found[(code, message)] = Violation.model_validate(
                {"code": code, "severity": severity, "message": message, **values}
            )

    def gap(self, code: ViolationCode, message: str) -> None:
        """Report a check that the data do not allow (DM-03): an error, never a pass."""
        self.add(code, message)
        if message not in self.gaps:
            self.gaps.append(message)

    def violations(self) -> tuple[Violation, ...]:
        return tuple(self._found.values())


def _kg(value: float) -> str:
    return f"{value:.0f} kg"


def _fill(message: str, value: float, limit: float) -> str:
    """Put the values in a message template (labels in it are escaped with :func:`_esc`)."""
    return message.format(value=_kg(value), limit=_kg(limit))


def _esc(text: str) -> str:
    """A free-text label made safe for a message template."""
    return text.replace("{", "{{").replace("}", "}}")


def _at_most(report: _Report, code: ViolationCode, what: Affine, limit: float, ranges: Ranges,
             message: str) -> None:  # fmt: skip
    """Report ``message`` (formatted with the worst value) if ``what`` can exceed ``limit``."""
    worst = what.at(_corner(what, ranges, highest=True))
    if worst > limit + TOLERANCE_KG:
        text = _fill(message, worst, limit)
        report.add(code, text, measured=worst, limit=limit)


def _lowest(what: Affine, required: Affine, ranges: Ranges) -> tuple[float, float]:
    """``what`` and ``required`` at the corner where ``what - required`` is lowest."""
    corner = _corner(what + required.scaled(-1.0), ranges, highest=False)
    return what.at(corner), required.at(corner)


def _at_least(report: _Report, code: ViolationCode, what: Affine, required: Affine,
              ranges: Ranges, message: str) -> None:  # fmt: skip
    """Report ``message`` if ``what`` can fall below ``required`` (both linear in the masses)."""
    value, needed = _lowest(what, required, ranges)
    if value < needed - TOLERANCE_KG:
        text = _fill(message, value, needed)
        report.add(code, text, measured=value, limit=needed)


# --- checks ---------------------------------------------------------------------------------


def _overload_limit(report: _Report, item: _Support, rules: RuleSet, tractor: Tractor | None
                    ) -> tuple[float, str]:  # fmt: skip
    body, support = item.body, item.support
    limit, origin = support.max_load_kg, "manufacturer"
    kingpin = support.kind is SupportKind.KINGPIN
    if kingpin and tractor is not None and tractor.fifth_wheel_max_load_kg < limit:
        limit, origin = tractor.fifth_wheel_max_load_kg, "fifth wheel"
    if body.legal and support.kind is SupportKind.AXLE_GROUP:
        name, reason = _legal_axle_field(support, body.motor)
        legal = _legal(rules, name) if name is not None else None
        if legal is None:
            gap = reason or f"the rule set defines no {name}"
            report.gap(ViolationCode.AXLE_OVERLOAD,
                       f"{body.owner} {support.label}: the legal axle load cannot be checked: "
                       f"{gap} (DM-03)")  # fmt: skip
        elif legal.value < limit:
            limit, origin = legal.value, f"legal, {name}"
    return limit, origin


def _check_overload(report: _Report, loads: _Loads, state: str, rules: RuleSet,
                    tractor: Tractor | None) -> None:  # fmt: skip
    for item in loads.supports:
        if item.support.label in item.body.protected:
            continue
        limit, origin = _overload_limit(report, item, rules, tractor)
        load = item.load + Affine(item.over)
        _at_most(report, ViolationCode.AXLE_OVERLOAD, load, limit, loads.ranges,
                 f"{_esc(state)}: {item.body.owner} {_esc(item.support.label)} carries up to "
                 f"{{value}}, above its limit of {{limit}} ({origin})")  # fmt: skip


def _check_pairs(report: _Report, loads: _Loads, state: str, rules: RuleSet) -> None:
    """The legal limit of each lowered sharing pair as a tandem (RG-01, RE-04, ADR-0064)."""
    for body in (loads.carrier, loads.tractor_body):
        if body is None or not body.legal:
            continue
        items = [item for item in loads.supports if item.body is body]
        for a, b in body.pairs:
            first, second = items[a], items[b]
            names = f"{_esc(first.support.label)} and {_esc(second.support.label)}"
            name, reason = _legal_pair_field(first.support, second.support, body.motor)
            legal = _legal(rules, name) if name is not None else None
            if legal is None:
                if name is not None or reason:
                    gap = reason or f"the rule set defines no {name}"
                    pair = f"{first.support.label} and {second.support.label}"
                    report.gap(ViolationCode.AXLE_OVERLOAD,
                               f"{body.owner} {pair}: the legal load of the pair cannot be "
                               f"checked: {gap} (DM-03)")  # fmt: skip
                continue
            load = first.load + second.load + Affine(first.over)
            _at_most(report, ViolationCode.AXLE_OVERLOAD, load, legal.value, loads.ranges,
                     f"{_esc(state)}: {body.owner} {names} carry up to {{value}} together, above "
                     f"their legal limit of {{limit}} (legal, {name})")  # fmt: skip


def _check_underload(report: _Report, loads: _Loads, state: str, rules: RuleSet) -> None:
    """Uplift, manufacturer minimum loads and the coupling minimum (RE-01, FL-03)."""
    for item in loads.supports:
        support, load, ranges = item.support, item.load + Affine(-item.under), loads.ranges
        where = f"{_esc(state)}: {item.body.owner} {_esc(support.label)} carries only {{value}}"
        _at_least(report, ViolationCode.AXLE_UNDERLOAD, load, Affine(0.0), ranges,
                  where + " and lifts off (load below {limit})")  # fmt: skip
        if support.min_load_kg > 0:
            _at_least(report, ViolationCode.AXLE_UNDERLOAD, load, Affine(support.min_load_kg),
                      ranges, where + ", below its minimum of {limit}")  # fmt: skip
        if support.min_load_fraction is not None:
            share = support.min_load_fraction
            base = item.own_total if support.steering else item.total
            _at_least(
                report,
                ViolationCode.AXLE_UNDERLOAD,
                load,
                base.scaled(share),
                ranges,
                where + f", below {share:.0%} of the mass it refers to ({{limit}})",
            )
        if support.kind is SupportKind.DRAWBAR_COUPLING:
            _check_coupling(report, item, ranges, rules, where)


def _check_coupling(report: _Report, item: _Support, ranges: Ranges, rules: RuleSet,
                    where: str) -> None:  # fmt: skip
    """Minimum coupling load of a centre-axle trailer: min(share x mass, cap) (StVZO §44(3)).

    The requirement is the smaller of two terms, so it is checked at the corner where the
    coupling load is lowest against the cap and the share of the highest trailer mass:
    conservative, never optimistic.
    """
    share = _legal(rules, "min_coupling_load_share")
    cap = _legal(rules, "min_coupling_load_cap_kg")
    if share is None or cap is None:
        report.gap(ViolationCode.AXLE_UNDERLOAD,
                   f"{item.body.owner} {item.support.label}: the minimum coupling load cannot "
                   "be checked: the rule set defines no min_coupling_load_share or "
                   "min_coupling_load_cap_kg (DM-03)")  # fmt: skip
        return
    load = item.load + Affine(-item.under)
    lowest = load.at(_corner(load, ranges, highest=False))
    heaviest = item.total.at(_corner(item.total, ranges, highest=True))
    needed = min(share.value * heaviest, cap.value)
    if lowest < needed - TOLERANCE_KG:
        text = _fill(where, lowest, needed) + f", below the minimum coupling load {_kg(needed)}"
        report.add(ViolationCode.AXLE_UNDERLOAD, text, measured=lowest, limit=needed)


def _check_shares(report: _Report, loads: _Loads, state: str, rules: RuleSet) -> None:
    """Minimum shares of the steering and drive axles of a motor vehicle (RG-01, FL-03).

    Steering share: of the motor vehicle's own actual mass (for a tractor: tare, operating
    masses and kingpin load), after body builder guidelines. Drive share: of the laden vehicle
    or the whole combination (96/53/EC), for vehicles above 3.5 t.
    """
    bodies: dict[str, list[_Support]] = {}
    for item in loads.supports:
        if item.body.motor:
            bodies.setdefault(item.body.owner, []).append(item)
    for owner, items in bodies.items():
        body = items[0].body
        rules_to_apply = [("steering", "min_steering_axle_share", items[0].own_total)]
        if body.legal:
            rules_to_apply.append(("drive", "min_drive_axle_share", items[0].total))
        for kind, name, base in rules_to_apply:
            value = _legal(rules, name)
            if value is None:
                report.gap(ViolationCode.AXLE_UNDERLOAD,
                           f"{owner}: the minimum {kind} axle load cannot be checked: the rule "
                           f"set defines no {name} (DM-03)")  # fmt: skip
                continue
            on = [i.load + Affine(-i.under) for i in items
                  if (_driver_steered(i.support, items) if kind == "steering"
                      else i.support.driven)]  # fmt: skip
            if not on:
                report.gap(
                    ViolationCode.AXLE_UNDERLOAD,
                    f"{_esc(state)}: the {owner} has no {kind} axle on the road (RE-04)",
                )
                continue
            load_on = sum(on[1:], on[0])
            _at_least(report, ViolationCode.AXLE_UNDERLOAD, load_on, base.scaled(value.value),
                      loads.ranges,
                      f"{_esc(state)}: the {kind} axles of the {owner} carry only {{value}}, below "
                      f"{value.value:.0%} of the mass they refer to ({{limit}})")  # fmt: skip


def _driver_steered(support: Support, items: list[_Support]) -> bool:
    """A steering axle at or ahead of the first driven axle (ADR-0064).

    The minimum steering share of body-builder guidelines refers to the driver-steered front
    axles; a self-steering tag or pusher axle behind the drive must not count towards it.
    """
    driven = [i.support.x_cm for i in items if i.support.driven]
    return support.steering and (not driven or support.x_cm <= min(driven))


def _axle_count(supports: Iterable[Support]) -> int:
    return sum(s.axle_count for s in supports if s.kind is SupportKind.AXLE_GROUP)


def _rigid_gross_field(on_road: tuple[Support, ...]) -> str | None:
    """The legal gross weight of a rigid vehicle by the axles on the road (a raised one not)."""
    axles = _axle_count(on_road)
    if axles == 2:
        return "max_rigid_2_axles_kg"
    if axles == 3:
        driven = [s for s in on_road if s.driven]
        air_twin = any(_air_twin(s) and s.axle_count == 2 for s in driven)
        return "max_rigid_3_axles_air_twin_kg" if air_twin else "max_rigid_3_axles_kg"
    return None


def _articulated_gross_field(trailer: tuple[Support, ...], tractor: tuple[Support, ...]
                            ) -> tuple[str | None, str]:  # fmt: skip
    """The legal gross weight of an articulated vehicle by the axles on the road."""
    axles = _axle_count(trailer) + _axle_count(tractor)
    if axles in (5, 6):
        return ("max_articulated_5_6_axles_kg", "")
    trailer_groups = [s for s in trailer if s.kind is SupportKind.AXLE_GROUP]
    spacing = trailer_groups[0].axle_spacing_cm if len(trailer_groups) == 1 else None
    if axles == 4 and spacing is not None and spacing >= 130:
        return ("max_articulated_4_axles_kg", "")
    return (None, f"no legal limit covers an articulated vehicle with {axles} axles and this "
                  "semi-trailer axle spacing")  # fmt: skip


def _check_weights(report: _Report, loads: _Loads, vehicle: Vehicle, tractor: Tractor | None,
                   rules: RuleSet, config: str = "") -> None:  # fmt: skip
    """Payload and gross weights of the full load, which only fall at each stop (RG-01, FL-03).

    The tractor's own gross weight carries the kingpin load, which can grow when units behind
    the axles leave: it is checked in every state by :func:`_check_tractor_weight`.
    """
    weights, ranges = vehicle.weights, loads.ranges
    _at_most(report, ViolationCode.PAYLOAD, loads.payload, weights.payload_kg, ranges,
             "the load weighs up to {value}, above the payload of {limit}")  # fmt: skip
    _at_most(report, ViolationCode.PAYLOAD, loads.vehicle_total, weights.gross_vehicle_weight_kg,
             ranges, "the loaded vehicle weighs up to {value}, above its gross vehicle weight "
             "of {limit}")  # fmt: skip
    legal = weights.gross_vehicle_weight_kg > LEGAL_LIMITS_ABOVE_KG
    if vehicle.kind in (VehicleKind.VAN, VehicleKind.RIGID_TRUCK) and legal:
        name = _rigid_gross_field(loads.carrier.counted())
        reason = "" if name else "no legal limit covers a rigid vehicle with this number of axles"
        _gross(report, rules, name, reason,
               f"the {vehicle.kind.value.replace('_', ' ')}{_named(config)}",
               loads.vehicle_total, ranges)  # fmt: skip
    if (tractor is None or loads.tractor_total is None or loads.combination_total is None
            or loads.tractor_body is None):  # fmt: skip
        return
    _at_most(report, ViolationCode.PAYLOAD, loads.combination_total,
             tractor.gross_combination_weight_kg, ranges,
             "the combination weighs up to {value}, above the tractor's gross combination "
             "weight of {limit}")  # fmt: skip
    if tractor.gross_vehicle_weight_kg <= LEGAL_LIMITS_ABOVE_KG:
        return
    name, reason = _articulated_gross_field(loads.carrier.counted(),
                                            loads.tractor_body.counted())  # fmt: skip
    _gross(report, rules, name, reason, f"the articulated vehicle{_named(config)}",
           loads.combination_total,
           ranges)  # fmt: skip


def _named(config: str) -> str:
    """`` (configuration)`` for a message, empty without one (RE-04, ADR-0064)."""
    return f" ({_esc(config)})" if config else ""


def _check_unsupported_weights(report: _Report, vehicle: Vehicle, state: _State) -> None:
    """Payload and maximum gross mass when the axle loads are not computed (container, gaps)."""
    operating = _operating(vehicle.operating_masses, "vehicle")
    cargo = state.cargo()
    payload = _sum(cargo)
    total = _sum(cargo + operating, vehicle.weights.tare_kg)
    ranges = _ranges(cargo + operating)
    _at_most(report, ViolationCode.PAYLOAD, payload, vehicle.weights.payload_kg, ranges,
             "the load weighs up to {value}, above the payload of {limit}")  # fmt: skip
    _at_most(report, ViolationCode.PAYLOAD, total, vehicle.weights.gross_vehicle_weight_kg,
             ranges, "the loaded unit weighs up to {value}, above its maximum gross mass of "
             "{limit}")  # fmt: skip


def _check_tractor_weight(report: _Report, loads: _Loads, state: str, tractor: Tractor | None
                          ) -> None:  # fmt: skip
    """The tractor with the kingpin load against its gross vehicle weight, in every state."""
    if tractor is None or loads.tractor_total is None:
        return
    _at_most(report, ViolationCode.PAYLOAD, loads.tractor_total, tractor.gross_vehicle_weight_kg,
             loads.ranges, f"{_esc(state)}: the tractor weighs up to {{value}} with the kingpin "
             "load, above its gross vehicle weight of {limit}")  # fmt: skip


def _gross(report: _Report, rules: RuleSet, name: str | None, reason: str, what: str,
           total: Affine, ranges: Ranges) -> None:  # fmt: skip
    value = _legal(rules, name) if name is not None else None
    if value is None:
        gap = reason or f"the rule set defines no {name}"
        report.gap(
            ViolationCode.PAYLOAD,
            f"the legal gross weight of {what} cannot be checked: {gap} (DM-03)",
        )
        return
    _at_most(
        report,
        ViolationCode.PAYLOAD,
        total,
        value.value,
        ranges,
        f"{what} weighs up to {{value}}, above its legal maximum of {{limit}} ({name})",
    )


# --- load curve and centre of gravity -------------------------------------------------------


def _centroid_range(masses: tuple[_Mass, ...], axis: int) -> tuple[float, float]:
    """Lowest and highest centre of gravity along ``axis`` over all masses in their ranges.

    The weighted mean is lowest when every mass before some position takes its high value and
    every mass after it its low value, and highest the other way round (a ratio of linear
    functions over a box is extreme at a corner ordered by position): every split of the masses
    sorted along the axis is tried, with running sums.
    """
    ordered = sorted(masses, key=lambda m: m.position[axis])
    coords = [m.position[axis] for m in ordered]
    result = []
    for first, rest in (("high", "low"), ("low", "high")):
        head = [getattr(m, first) for m in ordered]
        tail = [getattr(m, rest) for m in ordered]
        weight = sum(tail)
        moment = sum(w * c for w, c in zip(tail, coords, strict=True))
        means = [moment / weight]
        for i, c in enumerate(coords):
            weight += head[i] - tail[i]
            moment += (head[i] - tail[i]) * c
            means.append(moment / weight)
        result.append(min(means) if first == "high" else max(means))
    return result[0], result[1]


def _curve_at(curve: tuple[LoadCurvePoint, ...], x: float) -> float:
    for a, b in pairwise(curve):
        if a.x_cm <= x <= b.x_cm:
            t = (x - a.x_cm) / (b.x_cm - a.x_cm)
            return a.max_payload_kg + t * (b.max_payload_kg - a.max_payload_kg)
    raise ValueError(f"{x} cm lies outside the load curve")  # pragma: no cover - range checked


def _check_curve(report: _Report, vehicle: Vehicle, state: _State) -> None:
    """The payload against the manufacturer's load curve at its centre of gravity (RE-03).

    The heaviest payload is compared with the lowest point of the curve over the whole range
    the centre of gravity can take: conservative when masses are estimated.
    """
    curve = vehicle.load_curve
    if curve is None:
        return
    # A bulkhead outside the tare is payload: in the sum and its centre of gravity (RE-03).
    cargo = state.cargo()
    low, high = _centroid_range(cargo, 0)
    payload = sum(m.high for m in cargo)
    first, last = curve[0].x_cm, curve[-1].x_cm
    if low < first - TOLERANCE_CM or high > last + TOLERANCE_CM:
        before = low < first - TOLERANCE_CM
        report.add(ViolationCode.LOAD_CURVE,
                   f"{state.label}: the load's centre of gravity ({low:.0f} to {high:.0f} cm) "
                   f"lies outside the load curve ({first:g} to {last:g} cm)",
                   measured=low if before else high, limit=first if before else last,
                   unit="cm")  # fmt: skip
        return
    points = [min(max(low, first), last), min(max(high, first), last)]
    points += [p.x_cm for p in curve if low < p.x_cm < high]
    allowed = min(_curve_at(curve, x) for x in points)
    if payload > allowed + TOLERANCE_KG:
        report.add(ViolationCode.LOAD_CURVE,
                   f"{state.label}: the load weighs up to {_kg(payload)} with its centre of "
                   f"gravity at {low:.0f} to {high:.0f} cm, above the load curve "
                   f"({_kg(allowed)})", measured=payload, limit=allowed)  # fmt: skip


def _missing(report: _Report, name: str) -> None:
    report.add(ViolationCode.CENTRE_OF_GRAVITY,
               f"the load's centre of gravity cannot be checked: the rule set defines no {name} "
               "(DM-03)", severity=Severity.WARNING)  # fmt: skip


def _check_centre(report: _Report, vehicle: Vehicle, state: _State, rules: RuleSet) -> None:
    """Lateral offset and height of the load's centre of gravity (RE-02); warnings."""
    offset_share = rules.stowage.max_lateral_cog_offset_share
    height_share = rules.stowage.max_cog_height_share
    if offset_share is None:
        _missing(report, "max_lateral_cog_offset_share")
    else:
        low, high = _centroid_range(state.units, 1)
        middle = vehicle.interior.width_cm / 2
        offset = max(abs(low - middle), abs(high - middle))
        limit = offset_share.value * vehicle.interior.width_cm
        if offset > limit + TOLERANCE_CM:
            report.add(ViolationCode.CENTRE_OF_GRAVITY,
                       f"{state.label}: the load's centre of gravity lies up to {offset:.1f} cm "
                       f"off the centre line, more than {offset_share.value:.0%} of the width "
                       f"({limit:.1f} cm)", severity=Severity.WARNING, measured=offset,
                       limit=limit, unit="cm")  # fmt: skip
    if height_share is None:
        _missing(report, "max_cog_height_share")
    else:
        _, top = _centroid_range(state.units, 2)
        limit = height_share.value * vehicle.interior.height_cm
        if top > limit + TOLERANCE_CM:
            report.add(ViolationCode.CENTRE_OF_GRAVITY,
                       f"{state.label}: the load's centre of gravity lies up to {top:.0f} cm "
                       f"above the floor, higher than {height_share.value:.0%} of the interior "
                       f"height ({limit:.0f} cm)", severity=Severity.WARNING, measured=top,
                       limit=limit, unit="cm")  # fmt: skip


def _check_halves(report: _Report, vehicle: Vehicle, state: _State, rules: RuleSet) -> None:
    """Share of the cargo mass in one half of a container or swap body (CTU Code 60/40).

    A unit straddling the middle is split by its length on each side (uniform density along
    its length, an approximation); the share is taken at its worst case: the masses in the
    half at their high value, the others at their low value.
    """
    limit = rules.stowage.max_half_length_cargo_share
    if limit is None:
        _missing(report, "max_half_length_cargo_share")
        return
    middle = vehicle.interior.length_cm / 2
    for half in ("front", "rear"):
        inside = outside = 0.0
        # A bulkhead outside the tare is cargo too (ADR-0071).
        for m in state.cargo():
            start, end = m.extent_x if m.extent_x is not None else (m.position[0],) * 2
            length = end - start
            front = min(max(middle - start, 0.0), length) / length if length > 0 else float(
                m.position[0] < middle)  # fmt: skip
            part = front if half == "front" else 1.0 - front
            inside += part * m.high
            outside += (1.0 - part) * m.low
        share = inside / (inside + outside)
        if share > limit.value + SHARE_TOLERANCE:
            report.add(ViolationCode.CENTRE_OF_GRAVITY,
                       f"{state.label}: up to {share:.0%} of the cargo mass lies in the {half} "
                       f"half, more than {limit.value:.0%}", severity=Severity.WARNING,
                       measured=share * 100, limit=limit.value * 100, unit="%")  # fmt: skip


# --- entry point ----------------------------------------------------------------------------


def _check_vehicle_notes(report: _Report, plan: LoadPlan) -> None:
    """What the check cannot cover for this vehicle, said explicitly (no silent pass)."""
    vehicle, tractor = plan.vehicle, plan.tractor
    kind = vehicle.kind
    if kind is VehicleKind.SEMI_TRAILER and tractor is None:
        report.add(
            ViolationCode.COMBINATION_NOT_CHECKED,
            "the plan names no tractor: the tractor's axle loads, the fifth-wheel load "
            "and the combination's gross weight are not checked (ADR-0008)",
        )
    elif kind in (VehicleKind.DRAWBAR_TRAILER, VehicleKind.CENTRE_AXLE_TRAILER):
        report.add(
            ViolationCode.COMBINATION_NOT_CHECKED,
            "the towing vehicle, the gross weight of the road train and the drive axle "
            "share of the combination are not checked",
            severity=Severity.WARNING,
        )
    elif not vehicle.supports:
        report.add(ViolationCode.COMBINATION_NOT_CHECKED,
                   f"the axle loads of the vehicle carrying this {kind} are not checked",
                   severity=Severity.WARNING)  # fmt: skip
    _check_lift_notes(report, vehicle.supports, vehicle.load_sharing)
    if tractor is not None:
        _check_lift_notes(report, tractor.supports, tractor.load_sharing)
    sources = [("vehicle", vehicle.weights.tare_source)]
    if tractor is not None:
        sources.append(("tractor", tractor.tare_source))
    for owner, source in sources:
        if source is TareSource.ESTIMATED:
            report.add(ViolationCode.ESTIMATED_DATA,
                       f"the {owner}'s tare is estimated: its axle loads and weights rest on "
                       "an estimate (DM-02)", severity=Severity.WARNING)  # fmt: skip


def _check_lift_notes(report: _Report, supports: tuple[Support, ...],
                      sharing: tuple[LoadSharing, ...]) -> None:  # fmt: skip
    """Say how each liftable axle group is checked (RE-04, ADR-0064).

    Without a load sharing the group is checked lowered only. In a sharing pair with unknown
    lift control both states are checked: no note. An automatic control is checked lowered and
    raised, the overload beside the raised group left to the control; a manual one is the
    driver's task: checked lowered. Both are said. The weighed tare loads of a pair should
    split as declared (weighed with every group lowered): a clear mismatch is a warning (RG-03).
    """
    by_label = {s.label: s for s in supports}
    for pair in sharing:
        first, second = (by_label[label] for label in pair.supports)
        t1, t2 = first.tare_load_kg or 0.0, second.tare_load_kg or 0.0
        share = t1 / (t1 + t2) if t1 + t2 > 0 else 0.0
        low, high = pair.first_share_min, pair.first_share_max
        if not low - TARE_SHARE_TOLERANCE <= share <= high + TARE_SHARE_TOLERANCE:
            report.add(ViolationCode.ESTIMATED_DATA,
                       f"the tare loads of {first.label} and {second.label} split "
                       f"{share:.0%} / {1 - share:.0%}, not as their declared sharing "
                       f"({low:.0%} to {high:.0%}): weigh them with every axle lowered (RG-03)",
                       severity=Severity.WARNING)  # fmt: skip
    controls = {label: pair.lift_control for pair in sharing for label in pair.supports}
    for support in supports:
        if not support.liftable:
            continue
        control = controls.get(support.label)
        label = support.label
        if control is None:
            text = (f"{label} is liftable: checked lowered; the lifted state is not checked "
                    "(declare its load sharing, RE-04)")  # fmt: skip
        elif control is LiftControl.AUTOMATIC:
            text = (f"{label} is lifted by an automatic control: checked lowered and raised; "
                    "raised, the control must lower it before the axle beside it is "
                    "overloaded (RE-04)")  # fmt: skip
        elif control is LiftControl.MANUAL:
            text = (f"{label} is lifted by hand: checked lowered; keep it lowered while the "
                    "vehicle is loaded (RE-04)")  # fmt: skip
        else:
            continue
        report.add(ViolationCode.COMBINATION_NOT_CHECKED, text, severity=Severity.WARNING)


@with_compartments
def check_axles(plan: LoadPlan, rules: RuleSet) -> tuple[Violation, ...]:
    """Check payload, gross weights, axle loads, load curve and centre of gravity.

    Requirements: RG-01, RE-01, RE-02, RE-03, FL-03, FL-04 (ADR-0015).

    The axle loads, the load curve and the centre of gravity are checked on the full load and
    again after each delivery stop; the payload and gross weights on the full load, which is
    the heaviest. Errors: ``payload``, ``axle_overload``, ``axle_underload`` (also a support
    that lifts off), ``load_curve``, and ``combination_not_checked`` for a semi-trailer without
    its tractor. Warnings: ``centre_of_gravity``, ``estimated_data`` for an estimated tare, and
    ``combination_not_checked`` for what the model leaves out (towing vehicle, container
    carrier, lifted axles). Missing data (tare split, legal limit, more than two supports) give
    an error "cannot be checked", never a pass.

    Args:
        plan: The plan to check.
        rules: The resolved rule set (legal weights, centre-of-gravity thresholds).

    Returns:
        The violations found, in a deterministic order.
    """
    states = _states(plan)
    if not states[0].units:
        return ()
    report = _Report()
    _check_vehicle_notes(report, plan)
    vehicle, tractor = plan.vehicle, plan.tractor
    statics = _Statics()
    if vehicle.supports:
        try:
            statics = _statics(vehicle, tractor)
        except _NotComputableError as error:
            report.add(ViolationCode.AXLE_OVERLOAD, f"the axle loads cannot be checked: {error}")
    for index, state in enumerate(states):
        _check_state(report, state, _Context(vehicle, tractor, statics, rules),
                     full=index == 0)  # fmt: skip
    return report.violations()


@dataclass(frozen=True)
class _Context:
    """The vehicle, its tractor, their statics and the rule set of one check."""

    vehicle: Vehicle
    tractor: Tractor | None
    statics: _Statics
    rules: RuleSet


def _check_state(report: _Report, state: _State, ctx: _Context, *, full: bool
                 ) -> tuple[_Loads, ...]:  # fmt: skip
    """Every check of one load state (RE-01), for the plan check and the distribution plan.

    The single path of both (ADR-0033): a new axle or weight check belongs here.

    ``full`` marks the full load, where the payload and gross weights are checked. A state
    without mass (the empty vehicle of the distribution plan) has no centre of gravity: the
    load curve and the centre-of-gravity checks need one, so they are skipped for it.

    With load sharing (RE-04, ADR-0064) the axle checks run in every configuration (each end of
    a sharing band, a liftable group raised), the configuration named after the state.

    Returns:
        The state's loads in every configuration, the nominal one first; empty when the axle
        loads are not computed.
    """
    vehicle, tractor, rules = ctx.vehicle, ctx.tractor, ctx.rules
    pairs = ctx.statics.pairs()
    found = []
    for carrier, tractor_body, config in pairs:
        loads = _state_loads(state, carrier, tractor, tractor_body)
        label = f"{state.label} ({config})" if len(pairs) > 1 else state.label
        if full:
            _check_weights(report, loads, vehicle, tractor, rules,
                           config if len(pairs) > 1 else "")  # fmt: skip
        _check_tractor_weight(report, loads, label, tractor)
        _check_overload(report, loads, label, rules, tractor)
        _check_pairs(report, loads, label, rules)
        _check_underload(report, loads, label, rules)
        _check_shares(report, loads, label, rules)
        found.append(loads)
    if not pairs and full:
        _check_unsupported_weights(report, vehicle, state)
    if sum(m.high for m in state.units) > 0:
        if not vehicle.supports:
            _check_halves(report, vehicle, state, rules)
        _check_curve(report, vehicle, state)
        _check_centre(report, vehicle, state, rules)
    return tuple(found)


@dataclass(frozen=True)
class LoadState:
    """The load on board at one moment of the trip, for the explanation (RE-01, RE-02).

    Attributes:
        label: ``full load`` or ``after stop <id>``.
        stop_id: The stop after which this load is left, ``None`` for the full load.
        unit_ids: The units on board, in loading order.
        mass_kg: Their total high mass (kg).
        centre_of_gravity_cm: Centre of gravity of the load with high masses, vehicle frame.
        support_loads_kg: ``(owner support, load)`` for every support with high unit masses and
            maximum operating masses (tractor supports after the trailer's); empty when the
            vehicle has no supports or its axle loads cannot be computed.
    """

    label: str
    unit_ids: tuple[str, ...]
    mass_kg: float
    centre_of_gravity_cm: tuple[float, float, float]
    support_loads_kg: tuple[tuple[str, float], ...]
    stop_id: str | None = None


@with_compartments
def load_states(plan: LoadPlan) -> tuple[LoadState, ...]:
    """The full load and the load left after each stop, with centre of gravity and axle loads.

    Requirements: RE-01, RE-02. The values are nominal (high masses, every axle group lowered,
    each load sharing at its first ratio); the checks of :func:`check_axles` use the worst case
    over the mass ranges and the configurations.

    Args:
        plan: The plan.

    Returns:
        One state per moment with load on board; empty for a plan without placements.
    """
    vehicle, tractor = plan.vehicle, plan.tractor
    nominal = None
    if vehicle.supports:
        try:
            nominal = _statics(vehicle, tractor).nominal()
        except _NotComputableError:
            nominal = None
    result = []
    for state in _states(plan):
        if not state.units:
            continue
        mass = fsum(m.high for m in state.units)
        cog = [fsum(m.high * m.position[i] for m in state.units) / mass for i in range(3)]
        supports: tuple[tuple[str, float], ...] = ()
        if nominal is not None:
            loads = _state_loads(state, nominal[0], tractor, nominal[1])
            heavy = {name: high for name, (_, high) in loads.ranges.items()}
            supports = tuple((f"{i.body.owner} {i.support.label}", i.load.at(heavy))
                             for i in loads.supports)  # fmt: skip
        result.append(LoadState(state.label, tuple(m.name for m in state.units), mass,
                                (cog[0], cog[1], cog[2]), supports, state.stop_id))  # fmt: skip
    return tuple(result)


@dataclass(frozen=True)
class SupportLoad:
    """The highest load on one support with the full load, against its limit (RE-02).

    Attributes:
        tractor: True for a support of the tractor, False for one of the load carrier.
        label: The support's label in the vehicle data, e.g. ``rear axle``.
        load_kg: The highest load the mass ranges allow (kg), as :func:`check_axles` judges it.
        limit_kg: The lower of the manufacturer's, the fifth wheel's and the legal limit (kg);
            ``None`` when the legal limit cannot be determined (a blocking gap, DM-03).
    """

    tractor: bool
    label: str
    load_kg: float
    limit_kg: float | None


@with_compartments
def support_loads(plan: LoadPlan, rules: RuleSet) -> tuple[SupportLoad, ...]:
    """The loads of the full vehicle with the limits they are checked against (RE-01, RE-02).

    The figures are those of the overload check of :func:`check_axles`: a load above its limit
    here is an ``axle_overload`` error there. With load sharing each support gets its highest
    load over the configurations (RE-04); the tandem limit of a sharing pair is not listed here:
    read the violations for it. The load left after a stop and the minimum loads
    are not covered: read the violations for them.

    Args:
        plan: The plan.
        rules: The resolved rule set (legal axle loads).

    Returns:
        One entry per support, the load carrier's first; empty for a plan without placements
        and for a vehicle whose axle loads cannot be computed.
    """
    state = _states(plan)[0]
    vehicle, tractor = plan.vehicle, plan.tractor
    if not state.units or not vehicle.supports:
        return ()
    try:
        statics = _statics(vehicle, tractor)
    except _NotComputableError:
        return ()
    found: dict[tuple[bool, str], SupportLoad] = {}
    for carrier, tractor_body, _ in statics.pairs():
        loads = _state_loads(state, carrier, tractor, tractor_body)
        for item in loads.supports:
            if item.support.label in item.body.protected:
                continue  # its overload is the automatic control's, as in the check
            report = _Report()
            limit, _ = _overload_limit(report, item, rules, tractor)
            load = item.load + Affine(item.over)
            key = (item.body is tractor_body, item.support.label)
            value = load.at(_corner(load, loads.ranges, highest=True))
            if key not in found or value > found[key].load_kg:
                found[key] = SupportLoad(key[0], key[1], value, None if report.gaps else limit)
    return tuple(found.values())


@dataclass(frozen=True)
class LoadingStep:
    """The load on board once a unit is loaded, during loading (SI-05, RE-01, RE-02).

    Attributes:
        unit_id: The unit just loaded.
        mass_kg: Total high mass of the units on board (kg).
        centre_of_gravity_cm: Their centre of gravity with high masses, vehicle frame (cm).
        supports: The highest load on every support against its limit, as
            :func:`support_loads` gives it for the units on board; empty when the vehicle has no
            supports or its axle loads cannot be computed.
        lowest_kg: The lowest load on each of those supports over the mass ranges (kg), as the
            lift-off check of :func:`check_axles` judges it (unassigned tare excess taken off).
            Below zero the support lifts off at this step.
    """

    unit_id: str
    mass_kg: float
    centre_of_gravity_cm: tuple[float, float, float]
    supports: tuple[SupportLoad, ...]
    lowest_kg: tuple[float, ...] = ()


@with_compartments
def loading_progress(plan: LoadPlan, rules: RuleSet | None) -> tuple[LoadingStep, ...]:
    """Mass, centre of gravity and support loads after each unit, in loading order (SI-05).

    Each step equals :func:`load_states` (full load) and :func:`support_loads` for the plan cut
    after that unit, up to rounding, with the movable bulkheads set so far (ADR-0069 section 3): a
    bulkhead counts from the unit it is set before, so one set after loading appears in no step and
    the last step then differs from the full load by that bulkhead. The loads are linear in the
    masses and each unit's share of a support does not depend on the other units (lever rule, spec
    §5.2), so the highest load over the mass ranges is a running sum: each unit adds its coefficient
    times its low or high mass, whichever is larger. The lowest load, for lift-off, is the same sum
    with the smaller of the two. This keeps a 500-unit plan linear instead of quadratic. With load
    sharing the sums run in every configuration and each support shows its highest and lowest
    (RE-04); a raised group, which carries nothing, does not count towards its lowest.

    Args:
        plan: The plan.
        rules: The resolved rule set (legal axle loads); without one, no support loads are
            given, as their limits would be unknown.

    Returns:
        One step per placed unit, by loading rank; empty for a plan without placements.

    Example:
        Two 500 kg units on a van, the first midway between its axles and the second above its
        rear axle: the first step adds 250 kg to each axle, the second 500 kg to the rear axle.
    """
    state = _states(plan)[0]
    if not state.units:
        return ()
    configs = _progress_supports(plan, state, rules) if rules is not None else []
    highest = [[item.highest for item in supports] for supports in configs]
    lowest = [[item.lowest for item in supports] for supports in configs]
    # Each bulkhead joins the sums when it is set, just before the unit it is set before.
    joining: dict[str, list[tuple[str, float, float]]] = {}
    for bulkhead in state.bulkheads:
        if bulkhead.before_unit is not None:
            joining.setdefault(bulkhead.before_unit, []).extend(bulkhead.ranges)
    mass, moments = 0.0, [0.0, 0.0, 0.0]
    result = []
    for unit in state.units:
        mass += unit.high
        moments = [moments[i] + unit.high * unit.position[i] for i in range(3)]
        added = [*joining.get(unit.name, []), (unit.name, unit.low, unit.high)]
        top: dict[tuple[bool, str], SupportLoad] = {}
        bottom: dict[tuple[bool, str], float] = {}
        for config, supports in enumerate(configs):
            for index, item in enumerate(supports):
                for name, low, high in added:
                    coef = item.coefs.get(name, 0.0)
                    highest[config][index] += max(coef * low, coef * high)
                    lowest[config][index] += min(coef * low, coef * high)
                key = (item.tractor, item.label)
                if key not in top:
                    top[key] = SupportLoad(item.tractor, item.label, -float("inf"), item.limit_kg)
                # Beside a group an automatic control raised, the overload is the control's.
                if not item.protected and highest[config][index] > top[key].load_kg:
                    top[key] = SupportLoad(item.tractor, item.label, highest[config][index],
                                           item.limit_kg)  # fmt: skip
                bottom[key] = min(bottom.get(key, lowest[config][index]), lowest[config][index])
        result.append(LoadingStep(unit.name, mass,
                                  (moments[0] / mass, moments[1] / mass, moments[2] / mass),
                                  tuple(top.values()), tuple(bottom.values())))  # fmt: skip
    return tuple(result)


@dataclass(frozen=True)
class _ProgressSupport:
    """One support for :func:`loading_progress`: its loads without units and each unit's share."""

    tractor: bool
    label: str
    limit_kg: float | None
    highest: float
    lowest: float
    coefs: Mapping[str, float]
    protected: bool = False


def _progress_supports(plan: LoadPlan, state: _State, rules: RuleSet
                       ) -> list[list[_ProgressSupport]]:  # fmt: skip
    """Per configuration and support: label, limit, loads without units (kg), unit coefficients."""
    vehicle, tractor = plan.vehicle, plan.tractor
    if not vehicle.supports:
        return []
    try:
        statics = _statics(vehicle, tractor)
    except _NotComputableError:
        return []
    return [_progress_config(state, carrier, tractor, tractor_body, rules)
            for carrier, tractor_body, _ in statics.pairs()]  # fmt: skip


def _progress_config(state: _State, carrier: _Body, tractor: Tractor | None,
                     tractor_body: _Body | None, rules: RuleSet
                     ) -> list[_ProgressSupport]:  # fmt: skip
    loads = _state_loads(state, carrier, tractor, tractor_body)
    # Units and bulkheads join the sums at their step; the base holds the rest.
    units = {m.name for m in state.units} | {n for b in state.bulkheads for n, _, _ in b.ranges}
    result = []
    for item in loads.supports:
        report = _Report()
        limit, _ = _overload_limit(report, item, rules, tractor)
        # As the checks: the overload adds the unassigned tare shortfall, the lift-off check
        # takes the unassigned excess off (ADR-0015).
        high = item.load + Affine(item.over)
        low = item.load + Affine(-item.under)
        top = _corner(high, loads.ranges, highest=True)
        bottom = _corner(low, loads.ranges, highest=False)
        result.append(_ProgressSupport(
            tractor=item.body is tractor_body, label=item.support.label,
            limit_kg=None if report.gaps else limit,
            highest=high.const + fsum(c * top[n] for n, c in high.coefs.items() if n not in units),
            lowest=low.const + fsum(c * bottom[n] for n, c in low.coefs.items() if n not in units),
            coefs=item.load.coefs,
            protected=item.support.label in item.body.protected,
        ))  # fmt: skip
    return result
