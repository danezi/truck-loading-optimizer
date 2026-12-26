"""Payload, axle loads and load curve for the engine (RG-01, RE-01, RE-03, FL-03, FL-04).

The engine's own implementation of the rules of ADR-0015 (ADR-0004, ADR-0018). Each load is
linear in the masses (units between their low and high mass, operating masses between their
minimum and maximum), so every check is evaluated at its exact worst corner. The model refuses
a vehicle it cannot compute (missing tare split or legal limit, more than two supports, a
semi-trailer without tractor): the engine then places nothing, so no plan claims a check that
was not made.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import Final

from tlo_domain.rules import RuleSet, SourcedValue
from tlo_domain.vehicle import (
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
class _Body:
    supports: tuple[Support, Support]
    tare: tuple[float, float, float, float]
    operating: tuple[tuple[float, float, float], ...]  # (min, max, x)
    motor: bool
    legal: bool
    limits: tuple[float, float]


class AxleModel:
    """The engine's check of payload, weights, axle loads and load curve for every state."""

    def __init__(self, vehicle: Vehicle, tractor: Tractor | None, rules: RuleSet) -> None:
        """Build the model.

        Raises:
            NotComputableError: If the vehicle data do not allow the checks.
        """
        self.vehicle, self.tractor, self.rules = vehicle, tractor, rules
        if vehicle.kind is VehicleKind.SEMI_TRAILER and tractor is None:
            raise NotComputableError("semi-trailer without tractor")
        self.carrier = self._body_of(vehicle.supports, vehicle.weights.tare_kg,
                                     vehicle.operating_masses,
                                     vehicle.kind in (VehicleKind.VAN, VehicleKind.RIGID_TRUCK),
                                     vehicle.weights.gross_vehicle_weight_kg) if vehicle.supports \
            else None  # fmt: skip
        self.tractor_body = (self._body_of(tractor.supports, tractor.tare_kg,
                                           tractor.operating_masses, True,
                                           tractor.gross_vehicle_weight_kg)
                             if tractor is not None else None)  # fmt: skip
        self._gross = self._gross_limits()
        w = rules.weights
        self._steering_share = _v(w.min_steering_axle_share)
        self._drive_share = _v(w.min_drive_axle_share)
        self._coupling = (_v(w.min_coupling_load_share), _v(w.min_coupling_load_cap_kg))
        for body in (self.carrier, self.tractor_body):
            if body is not None and body.motor and self._steering_share is None:
                raise NotComputableError("no minimum steering share")
            if body is not None and body.motor and body.legal and self._drive_share is None:
                raise NotComputableError("no minimum drive share")
        couplings = [s for s in vehicle.supports if s.kind is SupportKind.DRAWBAR_COUPLING]
        if couplings and None in self._coupling:
            raise NotComputableError("no minimum coupling load")

    def _body_of(self, supports: tuple[Support, ...], tare_kg: float,
                 operating: tuple[OperatingMass, ...],
                 motor: bool, gvw: float) -> _Body:  # fmt: skip
        if len(supports) != 2:
            raise NotComputableError("more than two supports")
        pair = (supports[0], supports[1])
        legal = gvw > _LEGAL_ABOVE_KG
        limits = []
        for s in pair:
            limit = s.max_load_kg
            if legal and s.kind is SupportKind.AXLE_GROUP:
                limit = min(limit, _legal_axle(self.rules, s, motor))
            if s.kind is SupportKind.KINGPIN and self.tractor is not None:
                limit = min(limit, self.tractor.fifth_wheel_max_load_kg)
            limits.append(limit)
        return _Body(pair, _tare(pair, tare_kg),
                     tuple((m.mass_min_kg, m.mass_max_kg, m.x_cm) for m in operating),
                     motor, legal, (limits[0], limits[1]))  # fmt: skip

    def _gross_limits(self) -> list[float]:
        vehicle, tractor, w = self.vehicle, self.tractor, self.rules.weights
        limits = []
        if vehicle.weights.gross_vehicle_weight_kg > _LEGAL_ABOVE_KG and vehicle.kind in (
            VehicleKind.VAN,
            VehicleKind.RIGID_TRUCK,
        ):
            axles = sum(s.axle_count for s in vehicle.supports)
            twin = any(s.driven and s.axle_count == 2 and s.twin_tyres is True
                       and s.air_suspension is True for s in vehicle.supports)  # fmt: skip
            names = {
                2: "max_rigid_2_axles_kg",
                3: "max_rigid_3_axles_air_twin_kg" if twin else "max_rigid_3_axles_kg",
            }
            name = names.get(axles)  # fmt: skip
            value = _v(getattr(w, name)) if name else None
            if value is None:
                raise NotComputableError("no legal gross weight")
            limits.append(value)
        if tractor is not None and tractor.gross_vehicle_weight_kg > _LEGAL_ABOVE_KG:
            axles = (sum(s.axle_count for s in vehicle.supports if s.kind is SupportKind.AXLE_GROUP)
                     + sum(s.axle_count for s in tractor.supports))  # fmt: skip
            groups = [s for s in vehicle.supports if s.kind is SupportKind.AXLE_GROUP]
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
        for index, state in enumerate(self._states(list(units))):
            problem = self._check_state(state, full=index == 0)
            if problem is not None:
                return problem
        return None

    def _check_state(self, units: list[Placed], *, full: bool) -> str | None:
        vehicle = self.vehicle
        carrier, tractor_body = self.carrier, self.tractor_body
        ops_c = carrier.operating if carrier is not None else ()
        ops_t = tractor_body.operating if tractor_body is not None else ()
        n_u, n_c = len(units), len(ops_c)
        low = [u.mass_low_kg for u in units] + [m[0] for m in ops_c] + [m[0] for m in ops_t]
        high = [u.mass_high_kg for u in units] + [m[1] for m in ops_c] + [m[1] for m in ops_t]
        size = len(low)
        xs = [u.centre_of_gravity()[0] for u in units] + [m[2] for m in ops_c]

        def unit_vec(indices: range, k: float = 1.0) -> tuple[float, ...]:
            return tuple(k if i in indices else 0.0 for i in range(size))

        payload = _Lin(0.0, unit_vec(range(n_u)))
        if full and _worst(payload, low, high, highest=True) > vehicle.weights.payload_kg - _SLACK:
            return "payload"
        if carrier is None:
            # A container or swap body: its own operating masses count in the gross mass.
            ops = vehicle.operating_masses
            low = low + [m.mass_min_kg for m in ops]
            high = high + [m.mass_max_kg for m in ops]
            coef = tuple(1.0 if i < n_u or i >= size else 0.0 for i in range(len(low)))
            total = _Lin(vehicle.weights.tare_kg, coef)
            if full and _worst(total, low, high, highest=True) > (
                    vehicle.weights.gross_vehicle_weight_kg - _SLACK):  # fmt: skip
                return "gross vehicle weight"
            return self._curve(units, low, high)
        tare_c = max(vehicle.weights.tare_kg, carrier.tare[0] + carrier.tare[1])
        vehicle_total = _Lin(tare_c, unit_vec(range(n_u + n_c)))
        front, rear = self._lever(carrier, xs, size)
        c_over, c_under = carrier.tare[2], carrier.tare[3]
        loads = [
            (carrier, 0, front, vehicle_total, vehicle_total, c_over, c_under),
            (carrier, 1, rear, vehicle_total, vehicle_total, c_over, c_under),
        ]
        checks_max = []
        if full:
            checks_max.append((vehicle_total, vehicle.weights.gross_vehicle_weight_kg))
            if self._gross and self.tractor is None:
                checks_max.append((vehicle_total, self._gross[0]))
        if self.tractor is not None and tractor_body is not None:
            kingpin = front
            t_front, t_rear, t_total, share = self._tractor_loads(
                tractor_body, kingpin, n_u + n_c, size, carrier.tare[2])  # fmt: skip
            combination = vehicle_total.plus(_Lin(
                max(self.tractor.tare_kg, tractor_body.tare[0] + tractor_body.tare[1]),
                unit_vec(range(n_u + n_c, size))))  # fmt: skip
            # The trailer's unassigned tare reaches the tractor through the kingpin.
            t_over, t_under = tractor_body.tare[2], tractor_body.tare[3]
            loads += [
                (tractor_body, 0, t_front, t_total, combination,
                 t_over + c_over * (1 - share), t_under + c_under * (1 - share)),
                (tractor_body, 1, t_rear, t_total, combination,
                 t_over + c_over * share, t_under + c_under * share),
            ]  # fmt: skip
            checks_max.append((t_total, self.tractor.gross_vehicle_weight_kg))
            if full:
                checks_max.append((combination, self.tractor.gross_combination_weight_kg))
                checks_max += [(combination, g) for g in self._gross]
        for expr, limit in checks_max:
            if _worst(expr, low, high, highest=True) > limit - _SLACK:
                return "gross weight"
        problem = self._support_checks(loads, low, high)
        return problem or self._curve(units, low, high)

    def _lever(self, body: _Body, xs: list[float], size: int) -> tuple[_Lin, _Lin]:
        xa, xb = body.supports[0].x_cm, body.supports[1].x_cm
        rear = [(x - xa) / (xb - xa) for x in xs] + [0.0] * (size - len(xs))
        front = [(1.0 - r) if i < len(xs) else 0.0 for i, r in enumerate(rear)]
        return (_Lin(body.tare[0], tuple(front)), _Lin(body.tare[1], tuple(rear)))

    def _tractor_loads(self, body: _Body, kingpin: _Lin, start: int, size: int, slack: float
                       ) -> tuple[_Lin, _Lin, _Lin, float]:  # fmt: skip
        if self.tractor is None:  # pragma: no cover - called with a tractor only
            raise NotComputableError("no tractor")
        xa, xb = body.supports[0].x_cm, body.supports[1].x_cm
        share = (self.tractor.fifth_wheel_x_cm - xa) / (xb - xa)
        own = [0.0] * size
        own_rear = [0.0] * size
        for i, (_, _, x) in enumerate(body.operating):
            r = (x - xa) / (xb - xa)
            own_rear[start + i] = r
            own[start + i] = 1.0 - r
        t_front = kingpin.times(1.0 - share).plus(_Lin(body.tare[0], tuple(own)))
        t_rear = kingpin.times(share).plus(_Lin(body.tare[1], tuple(own_rear)))
        # For the tractor's weight the trailer's unassigned tare counts in full (conservative).
        pin = kingpin.plus(_Lin(slack, (0.0,) * size))
        total_coef = tuple(1.0 if start <= i < start + len(body.operating) else 0.0
                           for i in range(size))  # fmt: skip
        t_total = pin.plus(_Lin(max(self.tractor.tare_kg, body.tare[0] + body.tare[1]),
                                total_coef))  # fmt: skip
        return t_front, t_rear, t_total, share

    def _support_checks(self, loads: list[tuple[_Body, int, _Lin, _Lin, _Lin, float, float]],
                        low: list[float], high: list[float]) -> str | None:  # fmt: skip
        excess: dict[tuple[int, int], float] = {}
        for body, index, load, own_total, total, extra_over, extra_under in loads:
            support = body.supports[index]
            excess[(id(body), index)] = extra_under
            over = load.plus(_Lin(extra_over, (0.0,) * len(load.coef)))
            if _worst(over, low, high, highest=True) > body.limits[index] - _SLACK:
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
                chosen = [it for it in items if (body.supports[it[0]].steering if kind == "steering"
                                                 else body.supports[it[0]].driven)]  # fmt: skip
                if not chosen:
                    continue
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

    def _curve(self, units: list[Placed], low: list[float], high: list[float]) -> str | None:
        curve = self.vehicle.load_curve
        if curve is None:
            return None
        n = len(units)
        xs = [u.centre_of_gravity()[0] for u in units]
        lo_m, hi_m = low[:n], high[:n]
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
