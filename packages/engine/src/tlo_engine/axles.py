"""Payload, axle loads and load curve for the engine (RG-01, RE-01, RE-03, FL-03, FL-04).

The engine's own implementation of the rules of ADR-0015 (ADR-0004, ADR-0018). Each load is
linear in the masses (units between their low and high mass, operating masses between their
minimum and maximum), so every check is evaluated at its exact worst corner. The model refuses
a vehicle it cannot compute (missing tare split or legal limit, more than two supports
without a declared load sharing, a semi-trailer without tractor): the engine then places
nothing, so no plan claims a check that was not made.

Load sharing (RE-04, ADR-0064): two neighbouring axle groups sharing their load at a declared
ratio form one lever point at the ratio's resultant, each group carrying its share. Each end of
a declared band and, for a liftable group whose control is unknown or automatic, the raised
state are separate configurations; a plan must pass every one (automatic: all but the overload
of the group left down beside the raised one).

Movable bulkheads (ADR-0069 section 3, ADR-0071): a bulkhead with a declared mass at its set
position adds variables. Included in the tare, it is a pure moment, ``+m`` at its centre and
``-m`` where it was weighed; an unknown weighing position is a second variable in ``[0, m]``
moving that ``-m`` from the front of the cargo space to its rear. Outside the tare it is
payload; an unknown inclusion covers both. Each bulkhead layout has its own model
(:meth:`AxleModel.at_bulkheads`); a model without positions refuses units when a bulkhead mass
is declared.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise, product
from typing import Final

from tlo_domain.rules import RuleSet, SourcedValue
from tlo_domain.vehicle import (
    LiftControl,
    LoadSharing,
    OperatingMass,
    Support,
    SupportKind,
    Tractor,
    Vehicle,
    VehicleKind,
)

from tlo_engine.geometry import Placed

__all__ = ["AxleModel", "NotComputableError"]

_LEGAL_ABOVE_KG: Final = 3500.0
_SLACK: Final = 1e-6  # kg; the engine stays this much inside every limit


class NotComputableError(Exception):
    """The vehicle data do not let the engine check axle loads or weights."""


@dataclass(frozen=True)
class _Lin:
    """``const + sum(coef[i] * m[i])`` over the masses of one state (kg)."""

    const: float
    coef: tuple[float, ...]

    def plus(self, other: _Lin) -> _Lin:
        return _Lin(self.const + other.const,
                    tuple(a + b for a, b in zip(self.coef, other.coef, strict=True)))  # fmt: skip

    def times(self, k: float) -> _Lin:
        return _Lin(self.const * k, tuple(c * k for c in self.coef))


def _worst(expr: _Lin, low: list[float], high: list[float], *, highest: bool) -> float:
    total = expr.const
    for c, lo, hi in zip(expr.coef, low, high, strict=True):
        total += c * ((hi if c >= 0 else lo) if highest else (lo if c > 0 else hi))
    return total


def _v(value: SourcedValue | None) -> float | None:
    return value.value if value is not None else None


def _tare(supports: tuple[Support, Support], tare_kg: float) -> tuple[float, float, float, float]:
    """Front and rear tare, shortfall added for overload, excess taken off for underload."""
    a, b = supports[0].tare_load_kg, supports[1].tare_load_kg
    if a is not None and b is not None:
        return (a, b, max(tare_kg - a - b, 0.0), max(a + b - tare_kg, 0.0))
    if a is None and b is None:
        raise NotComputableError("support tares unknown")
    known = a if a is not None else b
    if known is None or tare_kg - known < 0:
        raise NotComputableError("support tare above tare")
    return (a, tare_kg - known, 0.0, 0.0) if a is not None else (tare_kg - known, known, 0.0, 0.0)


def _band(spacing: float) -> str:
    return ("under_100" if spacing < 100 else "100_130" if spacing < 130
            else "130_180" if spacing < 180 else "180_plus")  # fmt: skip


def _legal_axle(rules: RuleSet, support: Support, motor: bool) -> float:
    """The legal limit of an axle group (Directive 96/53/EC bands), or an error if none."""
    count, spacing = support.axle_count, support.axle_spacing_cm
    name: str | None
    if count == 1:
        name = "max_drive_axle_kg" if support.driven else "max_single_axle_kg"
    elif spacing is None:
        name = None
    elif count == 2 and not motor:
        name = f"max_trailer_tandem_spacing_{_band(spacing)}_kg"
    elif count == 2 and _band(spacing) != "180_plus":
        twin = support.twin_tyres is True and support.air_suspension is True
        suffix = "_air_twin" if _band(spacing) == "130_180" and twin else ""
        name = f"max_motor_tandem_spacing_{_band(spacing)}{suffix}_kg"
    elif count == 3 and not motor and spacing <= 140:
        name = ("max_trailer_tridem_spacing_up_to_130_kg" if spacing <= 130
                else "max_trailer_tridem_spacing_130_140_kg")  # fmt: skip
    else:
        name = None
    value = _v(getattr(rules.weights, name, None)) if name is not None else None
    if value is None:
        raise NotComputableError(f"no legal limit for {support.label}")
    return value


@dataclass(frozen=True)
class _Member:
    """A support on the road: lever point (0 front, 1 rear), share of it, tare and limit (kg)."""

    support: Support
    lever: int
    share: float
    tare: float
    limit: float


@dataclass(frozen=True)
class _Body:
    """A body in one configuration, on two lever points (spec §5.2, RE-04)."""

    members: tuple[_Member, ...]
    lever_x: tuple[float, float]
    over: float  # unassigned tare shortfall, added for overload (kg)
    under: float  # unassigned tare excess, taken off for underload (kg)
    tare_total: float
    operating: tuple[tuple[float, float, float], ...]  # (min, max, x)
    motor: bool
    legal: bool
    pairs: tuple[tuple[int, int, float], ...] = ()  # lowered sharing pairs: members, legal limit
    # Groups an automatic control raised (they count for the gross weight) and the members left
    # down beside them, whose overload the control prevents (ADR-0064).
    auto_raised: tuple[Support, ...] = ()
    protected: frozenset[str] = frozenset()


_Way = tuple[tuple[Support, float], ...]


@dataclass(frozen=True)
class _Extra:
    """A bulkhead variable: mass range (kg), lever points ``(weight, x cm)``, payload or not.

    ``at_cm`` is where the payload part acts for the load curve (the bulkhead's centre).
    """

    low: float
    high: float
    points: tuple[tuple[float, float], ...]
    payload: bool
    at_cm: float

    def weight(self) -> float:
        """Its coefficient in the gross mass: 1 for payload, 0 for a moment pair."""
        return sum(w for w, _ in self.points)


def _bulkhead_extras(vehicle: Vehicle, positions: Sequence[float]) -> tuple[_Extra, ...]:
    """The declared bulkhead masses at ``positions`` (RE-01, ADR-0069 section 3, ADR-0071).

    Lever rule (spec §5.2) on each point. Outside the tare: ``+m`` at the centre ``s``, payload.
    In the tare: ``+m`` at ``s`` and ``-m`` where it was weighed; unknown there, anywhere in the
    cargo space: ``-m`` at 0 and a variable in ``[0, m]`` moving it to the length ``L``.
    Inclusion unknown: also a payload variable in ``[0, m]`` giving the ``-m`` back at the
    weighing point; its box holds both cases, so the worst corner is never laxer than either.
    """
    layout = vehicle.multi_temperature
    if layout is None or not positions:
        return ()
    length = vehicle.interior.length_cm
    extras: list[_Extra] = []
    for bulkhead, x in zip(layout.bulkheads, positions, strict=True):
        mass = bulkhead.mass
        if mass is None:
            continue  # taken to be in the tare where it was weighed; flagged by the validator
        s = x + bulkhead.thickness_cm / 2
        m = mass.mass_kg
        if mass.in_tare is False:
            extras.append(_Extra(m, m, ((1.0, s),), True, s))
            continue
        weighed = mass.tare_cog_x_cm if mass.tare_cog_x_cm is not None else 0.0
        extras.append(_Extra(m, m, ((1.0, s), (-1.0, weighed)), False, s))
        if mass.tare_cog_x_cm is None:
            extras.append(_Extra(0.0, m, ((1.0, 0.0), (-1.0, length)), False, s))
        if mass.in_tare is None:
            extras.append(_Extra(0.0, m, ((1.0, weighed),), True, s))
    return tuple(extras)


def _needs_positions(vehicle: Vehicle) -> bool:
    """Whether the vehicle declares a bulkhead mass, which only acts at known positions."""
    layout = vehicle.multi_temperature
    return layout is not None and any(b.mass is not None for b in layout.bulkheads)


def _legal_pair(rules: RuleSet, first: Support, second: Support, motor: bool) -> float | None:
    """The tandem limit of two single axles sharing a lever (96/53/EC 3.2, 3.5), if any."""
    if first.axle_count + second.axle_count != 2:
        raise NotComputableError(f"no legal limit for {first.label} and {second.label} together")
    band = _band(second.x_cm - first.x_cm)
    if motor and band == "180_plus":
        return None
    if motor:
        twin = band == "130_180" and any(
            s.driven and s.twin_tyres is True and s.air_suspension is True for s in (first, second)
        )
        name = f"max_motor_tandem_spacing_{band}{'_air_twin' if twin else ''}_kg"
    else:
        name = f"max_trailer_tandem_spacing_{band}_kg"
    value = _v(getattr(rules.weights, name, None))
    if value is None:
        raise NotComputableError(f"no legal limit for {first.label} and {second.label} together")
    return value


def _ways(point: tuple[Support, ...], pair: LoadSharing | None
          ) -> list[tuple[_Way, Support | None]]:  # fmt: skip
    """How a lever point carries its load, with the group an automatic control raised.

    Each band end; raised too unless the driver keeps the group down (manual control).
    """
    if pair is None:
        return [(((point[0], 1.0),), None)]
    first, second = point
    ways: list[tuple[_Way, Support | None]] = [
        (((first, r), (second, 1.0 - r)), None)
        for r in sorted({pair.first_share_min, pair.first_share_max})
    ]
    if pair.lift_control is not LiftControl.MANUAL:
        auto = pair.lift_control is LiftControl.AUTOMATIC
        if first.liftable:
            ways.append((((second, 1.0),), first if auto else None))
        if second.liftable:
            ways.append((((first, 1.0),), second if auto else None))
    return ways


def _counts(support: Support, kind: str, front_of: float) -> bool:
    """Whether a support counts for the steering or the drive share.

    Steering means driver-steered, at or ahead of the first driven axle: a self-steering tag or
    pusher axle behind the drive does not count (ADR-0064).
    """
    if kind == "steering":
        return support.steering and support.x_cm <= front_of
    return support.driven


class AxleModel:
    """The engine's check of payload, weights, axle loads and load curve for every state."""

    def __init__(self, vehicle: Vehicle, tractor: Tractor | None, rules: RuleSet,
                 bulkhead_positions_cm: Sequence[float] = ()) -> None:  # fmt: skip
        """Build the model.

        Args:
            vehicle: The load carrier.
            tractor: Its tractor, for a semi-trailer.
            rules: The resolved rule set.
            bulkhead_positions_cm: Front face x of each movable bulkhead (cm), front to back;
                empty without bulkheads or before a layout is chosen.

        Raises:
            NotComputableError: If the vehicle data do not allow the checks.
        """
        self.vehicle, self.tractor, self.rules = vehicle, tractor, rules
        self._extras = _bulkhead_extras(vehicle, bulkhead_positions_cm)
        # Without positions a declared bulkhead mass acts nowhere: refuse to check units then.
        self._blind = not bulkhead_positions_cm and _needs_positions(vehicle)
        if vehicle.kind is VehicleKind.SEMI_TRAILER and tractor is None:
            raise NotComputableError("semi-trailer without tractor")
        carriers = self._bodies_of(vehicle.supports, vehicle.load_sharing,
                                   vehicle.weights.tare_kg, vehicle.operating_masses,
                                   vehicle.kind in (VehicleKind.VAN, VehicleKind.RIGID_TRUCK),
                                   vehicle.weights.gross_vehicle_weight_kg
                                   ) if vehicle.supports else []  # fmt: skip
        tractors: list[_Body | None] = [None]
        if tractor is not None:
            tractors = list(self._bodies_of(tractor.supports, tractor.load_sharing,
                                            tractor.tare_kg, tractor.operating_masses, True,
                                            tractor.gross_vehicle_weight_kg))  # fmt: skip
        self._configs = [(c, t, self._gross_limits(c, t)) for c, t in product(carriers, tractors)]
        self._unsupported = not carriers
        w = rules.weights
        self._steering_share = _v(w.min_steering_axle_share)
        self._drive_share = _v(w.min_drive_axle_share)
        self._coupling = (_v(w.min_coupling_load_share), _v(w.min_coupling_load_cap_kg))
        for body in [*carriers, *tractors]:
            if body is not None and body.motor and self._steering_share is None:
                raise NotComputableError("no minimum steering share")
            if body is not None and body.motor and body.legal and self._drive_share is None:
                raise NotComputableError("no minimum drive share")
        couplings = [s for s in vehicle.supports if s.kind is SupportKind.DRAWBAR_COUPLING]
        if couplings and None in self._coupling:
            raise NotComputableError("no minimum coupling load")

    def at_bulkheads(self, positions: Sequence[float]) -> AxleModel:
        """The same model with the movable bulkheads at ``positions`` (ADR-0069 section 3)."""
        return AxleModel(self.vehicle, self.tractor, self.rules, positions)

    def _limit(self, support: Support, motor: bool, legal: bool) -> float:
        limit = support.max_load_kg
        if legal and support.kind is SupportKind.AXLE_GROUP:
            limit = min(limit, _legal_axle(self.rules, support, motor))
        if support.kind is SupportKind.KINGPIN and self.tractor is not None:
            limit = min(limit, self.tractor.fifth_wheel_max_load_kg)
        return limit

    def _bodies_of(self, supports: tuple[Support, ...], sharing: tuple[LoadSharing, ...],
                   tare_kg: float, operating: tuple[OperatingMass, ...], motor: bool,
                   gvw: float) -> list[_Body]:  # fmt: skip
        legal = gvw > _LEGAL_ABOVE_KG
        ops = tuple((m.mass_min_kg, m.mass_max_kg, m.x_cm) for m in operating)
        if not sharing:
            if len(supports) != 2:
                raise NotComputableError("more than two supports without load sharing")
            pair = (supports[0], supports[1])
            a, b, over, under = _tare(pair, tare_kg)
            members = tuple(_Member(s, i, 1.0, t, self._limit(s, motor, legal))
                            for i, (s, t) in enumerate(((pair[0], a), (pair[1], b))))  # fmt: skip
            return [_Body(members, (pair[0].x_cm, pair[1].x_cm), over, under,
                          max(tare_kg, a + b), ops, motor, legal)]  # fmt: skip
        tares = {s.label: s.tare_load_kg for s in supports}
        if any(t is None for t in tares.values()):
            raise NotComputableError("load sharing without every support tare")
        known_tares = {k: t for k, t in tares.items() if t is not None}
        known = sum(known_tares.values())
        firsts = {p.supports[0]: p for p in sharing}
        points: list[tuple[tuple[Support, ...], LoadSharing | None]] = []
        i = 0
        while i < len(supports):
            pair_of = firsts.get(supports[i].label)
            width = 2 if pair_of is not None else 1
            points.append((supports[i : i + width], pair_of))
            i += width
        if len(points) != 2:
            raise NotComputableError("load sharing does not leave two lever points")
        bodies = []
        for (front, auto_f), (rear, auto_r) in product(*(_ways(p, pair) for p, pair in points)):
            auto = tuple(a for a in (auto_f, auto_r) if a is not None)
            protected = frozenset(s.label for way, a in ((front, auto_f), (rear, auto_r))
                                  if a is not None for s, _ in way)  # fmt: skip
            xs = (sum(s.x_cm * r for s, r in front), sum(s.x_cm * r for s, r in rear))
            on = {s.label for way in (front, rear) for s, _ in way}
            # A raised group's own tare still acts at its position, on the two lever points.
            moved = [0.0, 0.0]
            for s in supports:
                if s.label not in on:
                    to_rear = known_tares[s.label] * (s.x_cm - xs[0]) / (xs[1] - xs[0])
                    moved[0] += known_tares[s.label] - to_rear
                    moved[1] += to_rear
            members = tuple(_Member(s, lever, r, known_tares[s.label] + moved[lever] * r,
                                    self._limit(s, motor, legal))
                            for lever, way in enumerate((front, rear))
                            for s, r in way)  # fmt: skip
            pairs = []
            start = 0
            for way in (front, rear):
                if len(way) == 2 and legal:
                    limit = _legal_pair(self.rules, way[0][0], way[1][0], motor)
                    if limit is not None:
                        pairs.append((start, start + 1, limit))
                start += len(way)
            bodies.append(_Body(members, xs, max(tare_kg - known, 0.0), max(known - tare_kg, 0.0),
                                max(tare_kg, known), ops, motor, legal, tuple(pairs), auto,
                                protected))  # fmt: skip
        return bodies

    def _gross_limits(self, carrier: _Body, tractor_body: _Body | None) -> list[float]:
        """Legal gross weights by the axles on the road in this configuration (RG-01)."""
        vehicle, tractor, w = self.vehicle, self.tractor, self.rules.weights
        on_road = [m.support for m in carrier.members] + list(carrier.auto_raised)
        limits = []
        if vehicle.weights.gross_vehicle_weight_kg > _LEGAL_ABOVE_KG and vehicle.kind in (
            VehicleKind.VAN,
            VehicleKind.RIGID_TRUCK,
        ):
            axles = sum(s.axle_count for s in on_road)
            twin = any(s.driven and s.axle_count == 2 and s.twin_tyres is True
                       and s.air_suspension is True for s in on_road)  # fmt: skip
            names = {
                2: "max_rigid_2_axles_kg",
                3: "max_rigid_3_axles_air_twin_kg" if twin else "max_rigid_3_axles_kg",
            }
            name = names.get(axles)  # fmt: skip
            value = _v(getattr(w, name)) if name else None
            if value is None:
                raise NotComputableError("no legal gross weight")
            limits.append(value)
        if (tractor is not None and tractor_body is not None
                and tractor.gross_vehicle_weight_kg > _LEGAL_ABOVE_KG):  # fmt: skip
            axles = (sum(s.axle_count for s in on_road if s.kind is SupportKind.AXLE_GROUP)
                     + sum(m.support.axle_count for m in tractor_body.members)
                     + sum(s.axle_count for s in tractor_body.auto_raised))  # fmt: skip
            groups = [s for s in on_road if s.kind is SupportKind.AXLE_GROUP]
            spacing = groups[0].axle_spacing_cm if len(groups) == 1 else None
            if axles in (5, 6):
                value = _v(w.max_articulated_5_6_axles_kg)
            elif axles == 4 and spacing is not None and spacing >= 130:
                value = _v(w.max_articulated_4_axles_kg)
            else:
                value = None
            if value is None:
                raise NotComputableError("no legal articulated weight")
            limits.append(value)
        return limits

    # --- evaluation -------------------------------------------------------------------------

    def _states(self, units: list[Placed]) -> list[list[Placed]]:
        states = [units]
        for seq in sorted({u.stop for u in units if u.stop is not None}):
            left = [u for u in units if u.stop is None or u.stop > seq]
            if left:
                states.append(left)
        return states

    def check(self, units: Sequence[Placed]) -> str | None:
        """Why the units break a weight or axle rule in some state, or ``None``."""
        if not units:
            return None
        if self._blind:
            return "bulkhead positions unknown"
        for index, state in enumerate(self._states(list(units))):
            problem = self._check_state(state, full=index == 0)
            if problem is not None:
                return problem
        return None

    def _check_state(self, units: list[Placed], *, full: bool) -> str | None:
        if self._unsupported:
            return self._check_unsupported(units, full=full)
        # The masses do not depend on the configuration: the operating masses are the body's.
        first = self._configs[0]
        masses = self._masses(units, first[0], first[1])
        for carrier, tractor_body, gross in self._configs:
            problem = self._check_config(units, masses, carrier, tractor_body, gross, full=full)
            if problem is not None:
                return problem
        return None

    def _masses(self, units: list[Placed], carrier: _Body | None, tractor_body: _Body | None
                ) -> tuple[list[float], list[float]]:  # fmt: skip
        ops_c = carrier.operating if carrier is not None else ()
        ops_t = tractor_body.operating if tractor_body is not None else ()
        # Layout: units, carrier operating masses, tractor operating masses, bulkhead variables.
        low = [u.mass_low_kg for u in units] + [m[0] for m in ops_c] + [m[0] for m in ops_t]
        high = [u.mass_high_kg for u in units] + [m[1] for m in ops_c] + [m[1] for m in ops_t]
        return low + [e.low for e in self._extras], high + [e.high for e in self._extras]

    def _cargo(self, units: list[Placed], low: list[float], high: list[float], start: int
               ) -> tuple[list[float], list[float], list[float]]:  # fmt: skip
        """Centre x, low and high mass of the units and the payload bulkheads (load curve)."""
        n = len(units)
        xs = [u.centre_of_gravity()[0] for u in units]
        lo_m, hi_m = low[:n], high[:n]
        for i, extra in enumerate(self._extras):
            if extra.payload:
                xs.append(extra.at_cm)
                lo_m.append(low[start + i])
                hi_m.append(high[start + i])
        return xs, lo_m, hi_m

    def _check_unsupported(self, units: list[Placed], *, full: bool) -> str | None:
        vehicle = self.vehicle
        low, high = self._masses(units, None, None)
        n_u = len(units)
        cargo = (1.0,) * n_u + tuple(1.0 if e.payload else 0.0 for e in self._extras)
        payload = _Lin(0.0, cargo)
        if full and _worst(payload, low, high, highest=True) > vehicle.weights.payload_kg - _SLACK:
            return "payload"
        # A container or swap body: its own operating masses count in the gross mass.
        ops = vehicle.operating_masses
        curve = self._cargo(units, low, high, n_u)
        low = low + [m.mass_min_kg for m in ops]
        high = high + [m.mass_max_kg for m in ops]
        total = _Lin(vehicle.weights.tare_kg, cargo + (1.0,) * len(ops))
        if full and _worst(total, low, high, highest=True) > (
                vehicle.weights.gross_vehicle_weight_kg - _SLACK):  # fmt: skip
            return "gross vehicle weight"
        return self._curve(*curve)

    def _check_config(self, units: list[Placed], masses: tuple[list[float], list[float]],
                      carrier: _Body, tractor_body: _Body | None, gross: list[float], *,
                      full: bool) -> str | None:  # fmt: skip
        vehicle = self.vehicle
        low, high = masses
        n_u, n_c = len(units), len(carrier.operating)
        size = len(low)
        start = size - len(self._extras)  # the bulkhead variables come last
        xs = [u.centre_of_gravity()[0] for u in units] + [m[2] for m in carrier.operating]

        def unit_vec(indices: range, k: float = 1.0) -> tuple[float, ...]:
            return tuple(k if i in indices else 0.0 for i in range(size))

        def with_extras(base: tuple[float, ...], payload_only: bool) -> _Lin:
            coef = list(base)
            for i, extra in enumerate(self._extras):
                payload = 1.0 if extra.payload else 0.0
                coef[start + i] = payload if payload_only else extra.weight()
            return _Lin(0.0, tuple(coef))

        payload = with_extras(unit_vec(range(n_u)), True)
        if full and _worst(payload, low, high, highest=True) > vehicle.weights.payload_kg - _SLACK:
            return "payload"
        vehicle_total = with_extras(unit_vec(range(n_u + n_c)), False).plus(
            _Lin(carrier.tare_total, (0.0,) * size))  # fmt: skip
        member_loads = self._lever(carrier, xs, size)
        c_over, c_under = carrier.over, carrier.under
        loads = [(carrier, i, load, vehicle_total, vehicle_total, c_over, c_under)
                 for i, load in enumerate(member_loads)]  # fmt: skip
        checks_max = []
        if full:
            checks_max.append((vehicle_total, vehicle.weights.gross_vehicle_weight_kg))
            if gross and self.tractor is None:
                checks_max.append((vehicle_total, gross[0]))
        if self.tractor is not None and tractor_body is not None:
            # The kingpin is a lever point on its own: load sharing joins axle groups only.
            kingpin = _Lin(0.0, (0.0,) * size)
            for member, load in zip(carrier.members, member_loads, strict=True):
                if member.lever == 0:
                    kingpin = kingpin.plus(load)
            t_loads, t_total, share = self._tractor_loads(
                tractor_body, kingpin, n_u + n_c, size, c_over)  # fmt: skip
            combination = vehicle_total.plus(_Lin(tractor_body.tare_total,
                                                  unit_vec(range(n_u + n_c, start))))  # fmt: skip
            # The trailer's unassigned tare reaches the tractor through the kingpin.
            for i, load in enumerate(t_loads):
                # Clamped as in the validator: a lever point never gets a negative tare share.
                part = max(share if tractor_body.members[i].lever == 1 else 1 - share, 0.0)
                loads.append((tractor_body, i, load, t_total, combination,
                              tractor_body.over + c_over * part,
                              tractor_body.under + c_under * part))  # fmt: skip
            checks_max.append((t_total, self.tractor.gross_vehicle_weight_kg))
            if full:
                checks_max.append((combination, self.tractor.gross_combination_weight_kg))
                checks_max += [(combination, g) for g in gross]
        for expr, limit in checks_max:
            if _worst(expr, low, high, highest=True) > limit - _SLACK:
                return "gross weight"
        problem = self._support_checks(loads, low, high)
        return problem or self._curve(*self._cargo(units, low, high, start))

    def _lever(self, body: _Body, xs: list[float], size: int) -> list[_Lin]:
        """Load on each member (kg): its share of its lever point plus its tare."""
        xa, xb = body.lever_x
        rear = [(x - xa) / (xb - xa) for x in xs] + [0.0] * (size - len(xs))
        front = [(1.0 - r) if i < len(xs) else 0.0 for i, r in enumerate(rear)]
        # A bulkhead variable acts at each of its points with its weight (+1 or -1).
        start = size - len(self._extras)
        for i, extra in enumerate(self._extras):
            on_rear = sum(w * (x - xa) / (xb - xa) for w, x in extra.points)
            rear[start + i] = on_rear
            front[start + i] = extra.weight() - on_rear
        points = (front, rear)
        return [_Lin(m.tare, tuple(c * m.share for c in points[m.lever])) for m in body.members]

    def _tractor_loads(self, body: _Body, kingpin: _Lin, start: int, size: int, slack: float
                       ) -> tuple[list[_Lin], _Lin, float]:  # fmt: skip
        if self.tractor is None:  # pragma: no cover - called with a tractor only
            raise NotComputableError("no tractor")
        xa, xb = body.lever_x
        share = (self.tractor.fifth_wheel_x_cm - xa) / (xb - xa)
        own = [0.0] * size
        own_rear = [0.0] * size
        for i, (_, _, x) in enumerate(body.operating):
            r = (x - xa) / (xb - xa)
            own_rear[start + i] = r
            own[start + i] = 1.0 - r
        points = (
            kingpin.times(1.0 - share).plus(_Lin(0.0, tuple(own))),
            kingpin.times(share).plus(_Lin(0.0, tuple(own_rear))),
        )
        loads = [points[m.lever].times(m.share).plus(_Lin(m.tare, (0.0,) * size))
                 for m in body.members]  # fmt: skip
        # For the tractor's weight the trailer's unassigned tare counts in full (conservative).
        pin = kingpin.plus(_Lin(slack, (0.0,) * size))
        total_coef = tuple(1.0 if start <= i < start + len(body.operating) else 0.0
                           for i in range(size))  # fmt: skip
        t_total = pin.plus(_Lin(body.tare_total, total_coef))
        return loads, t_total, share

    def _support_checks(self, loads: list[tuple[_Body, int, _Lin, _Lin, _Lin, float, float]],
                        low: list[float], high: list[float]) -> str | None:  # fmt: skip
        excess: dict[tuple[int, int], float] = {}
        if self._pair_overload(loads, low, high):
            return "axle overload"
        for body, index, load, own_total, total, extra_over, extra_under in loads:
            member = body.members[index]
            support = member.support
            excess[(id(body), index)] = extra_under
            over = load.plus(_Lin(extra_over, (0.0,) * len(load.coef)))
            if (support.label not in body.protected
                    and _worst(over, low, high, highest=True) > member.limit - _SLACK):  # fmt: skip
                return "axle overload"
            under = load.plus(_Lin(-extra_under, (0.0,) * len(load.coef)))
            requirements = [
                _Lin(0.0, (0.0,) * len(load.coef)),
                _Lin(support.min_load_kg, (0.0,) * len(load.coef)),
            ]
            if support.min_load_fraction is not None:
                base = own_total if support.steering else total
                requirements.append(base.times(support.min_load_fraction))
            if support.kind is SupportKind.DRAWBAR_COUPLING:
                share, cap = self._coupling
                if share is None or cap is None:  # pragma: no cover - checked in __init__
                    return "coupling"
                heaviest = _worst(total, low, high, highest=True)
                requirements.append(_Lin(min(share * heaviest, cap), (0.0,) * len(load.coef)))
            for required in requirements:
                margin = under.plus(required.times(-1.0))
                if _worst(margin, low, high, highest=False) < _SLACK:
                    return "axle underload"
        for body in {id(entry[0]): entry[0] for entry in loads}.values():
            if not body.motor:
                continue
            items = [(e[1], e[2], e[3], e[4]) for e in loads if e[0] is body]
            for kind, share, base_index in (("steering", self._steering_share, 2),
                                            ("drive", self._drive_share, 3)):  # fmt: skip
                if share is None or (kind == "drive" and not body.legal):
                    continue
                # Only driver-steered axles (at or ahead of the first driven) count for steering.
                drives = [m.support.x_cm for m in body.members if m.support.driven]
                front_of = min(drives) if drives else float("inf")

                chosen = [
                    it for it in items if _counts(body.members[it[0]].support, kind, front_of)
                ]
                if not chosen:
                    return f"no {kind} axle"
                total_load = chosen[0][1]
                for extra in chosen[1:]:
                    total_load = total_load.plus(extra[1])
                taken = sum(excess[(id(body), it[0])] for it in chosen)
                total_load = total_load.plus(_Lin(-taken, (0.0,) * len(total_load.coef)))
                base = chosen[0][2] if base_index == 2 else chosen[0][3]
                margin = total_load.plus(base.times(-share))
                if _worst(margin, low, high, highest=False) < _SLACK:
                    return f"{kind} axle share"
        return None

    @staticmethod
    def _pair_overload(loads: list[tuple[_Body, int, _Lin, _Lin, _Lin, float, float]],
                       low: list[float], high: list[float]) -> bool:  # fmt: skip
        """Whether a lowered sharing pair can exceed its tandem limit (RE-04, ADR-0064)."""
        found = {(id(entry[0]), entry[1]): entry for entry in loads}
        for body in {id(entry[0]): entry[0] for entry in loads}.values():
            for a, b, limit in body.pairs:
                first, second = found[(id(body), a)], found[(id(body), b)]
                total = first[2].plus(second[2]).plus(_Lin(first[5], (0.0,) * len(first[2].coef)))
                if _worst(total, low, high, highest=True) > limit - _SLACK:
                    return True
        return False

    def _curve(self, xs: list[float], lo_m: list[float], hi_m: list[float]) -> str | None:
        """The payload against the load curve at its centre of gravity (RE-03)."""
        curve = self.vehicle.load_curve
        if curve is None:
            return None
        n = len(xs)
        # Lowest and highest centre of gravity over the mass box: try every split.
        order = sorted(range(n), key=lambda i: xs[i])
        extremes = []
        for k in range(n + 1):
            for first, rest in ((hi_m, lo_m), (lo_m, hi_m)):
                masses = [first[i] if pos < k else rest[i] for pos, i in enumerate(order)]
                extremes.append(sum(m * xs[i] for m, i in zip(masses, order, strict=True))
                                / sum(masses))  # fmt: skip
        x_low, x_high = min(extremes), max(extremes)
        if x_low < curve[0].x_cm or x_high > curve[-1].x_cm:
            return "load curve"
        points = [x_low, x_high] + [p.x_cm for p in curve if x_low < p.x_cm < x_high]
        allowed = min(
            a.max_payload_kg + (x - a.x_cm) / (b.x_cm - a.x_cm) * (b.max_payload_kg
                                                                   - a.max_payload_kg)
            for x in points for a, b in pairwise(curve) if a.x_cm <= x <= b.x_cm
        )  # fmt: skip
        if sum(hi_m) > allowed - _SLACK:
            return "load curve"
        return None
