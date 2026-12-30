"""Load distribution plan: admissible payload by the position of its centre of gravity (DO-02).

A load distribution plan (VDI 2700 sheet 4, spec §5.2) shows, for every position of the
payload's centre of gravity along the cargo space, the largest payload the vehicle may carry
there: in front, the front axle (or the kingpin and the tractor) limits it; behind, the rear
axle and the minimum load of the steering axle; everywhere, the payload and the gross weights.
A plan is admissible when its centre of gravity, with its mass, lies inside this area.

The curve is computed with the validator's own model (:mod:`tlo_validator.axles`): the payload
is taken as one mass at the position and goes through the same per-state checks as a plan
(``_check_state``). So the curve applies the same limits, the same worst case over the
operating masses and the same tare split as the check of a plan (RE-01, RE-03, RG-01).

- **Upper and lower limit.** The limits are linear in the payload, so the admissible masses at
  one position form an interval: from ``min_kg`` (usually 0; above 0 when the vehicle needs
  some load there, e.g. to reach a minimum axle load) to ``max_kg``. Both are found by
  bisection to :data:`RESOLUTION_KG`, always on the admissible side.
- **One exception, made conservative.** The minimum coupling load of a centre-axle trailer is
  ``min(share x mass, cap)``, not linear: the admissible masses can have a gap. For the curve
  the cap alone is required whenever the share can exceed it, a stricter linear limit, so the
  curve stays one interval and never shows a mass the plan check would refuse.
  :meth:`LoadDistribution.admits` keeps the exact rule.
- **Never optimistic.** A limit the data do not give (a legal limit missing from the rule
  sets, a tare split, more than two supports) makes the whole plan not computable, with the
  reason (DM-03); a semi-trailer without its tractor too, since the tractor's axles limit the
  kingpin load.
- **Not a check of the plan.** The curve is for reading; the plan itself is checked by
  :func:`tlo_validator.axles.check_axles`, over the mass ranges of its units.

Example:
    >>> from tlo_domain.rules import load_default_rule_sets, strictest
    >>> from tlo_domain.vehicle import Vehicle
    >>> sets = load_default_rule_sets()
    >>> van = Vehicle.model_validate({
    ...     "name": "Van", "kind": "van", "body_type": "box",
    ...     "interior": {"length_cm": 420, "width_cm": 175, "height_cm": 190},
    ...     "openings": [{"wall": "rear", "width_cm": 175, "height_cm": 190}],
    ...     "weights": {"gross_vehicle_weight_kg": 3500, "tare_kg": 2300, "payload_kg": 1200},
    ...     "supports": [
    ...         {"label": "front", "kind": "axle_group", "x_cm": -150, "max_load_kg": 1850,
    ...          "tare_load_kg": 1300, "steering": True, "driven": True},
    ...         {"label": "rear", "kind": "axle_group", "x_cm": 250, "max_load_kg": 2300,
    ...          "tare_load_kg": 1000}]})
    >>> plan = LoadDistribution(van, None, strictest([sets["EU-96-53"], sets["TLO-DEFAULTS"]]))
    >>> point = plan.point(0.0)  # front axle: 1300 + P x 250 / 400 <= 1850
    >>> round(point.max_kg), point.limited_by.value
    (880, 'axle_overload')
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import Final

from tlo_domain.plan import Severity, Violation, ViolationCode
from tlo_domain.rules import RuleSet
from tlo_domain.vehicle import SupportKind, Tractor, Vehicle, VehicleKind

from tlo_validator.axles import (
    Affine,
    _at_least,
    _Body,
    _bulkhead_loads,
    _check_state,
    _Context,
    _corner,
    _legal,
    _Mass,
    _NotComputableError,
    _ranges,
    _Report,
    _State,
    _Statics,
    _statics,
)

__all__ = [
    "RESOLUTION_KG",
    "SAMPLES",
    "DistributionPoint",
    "LoadDistribution",
    "NotComputableError",
    "conservative_steps",
]

#: Precision of the bisection (kg): ``max_kg`` is at most this below the exact limit, and
#: ``min_kg`` at most this above it.
RESOLUTION_KG: Final = 0.5

#: Depth of the search for a first admissible mass when an empty vehicle is not admissible at a
#: position: masses at payload x k / 2**depth, coarse first. An admissible interval narrower
#: than payload / 2**depth can be missed; the position is then reported with no admissible
#: payload (conservative).
_SEARCH_DEPTH: Final = 8

#: The example message of a limit is taken this much above it: a share of the mass, at least
#: :data:`_EXAMPLE_MIN_KG` (kg).
_EXAMPLE_SHARE: Final = 0.02
_EXAMPLE_MIN_KG: Final = 10.0

#: Default number of intervals of the curve along the cargo space.
SAMPLES: Final = 120


class NotComputableError(ValueError):
    """The vehicle data do not allow a load distribution plan (the reason is the message)."""


@dataclass(frozen=True)
class DistributionPoint:
    """The admissible payload with its centre of gravity at one position (DO-02).

    Attributes:
        x_cm: Position of the payload's centre of gravity from the headboard (cm).
        min_kg: Lowest admissible payload (kg), or ``None`` when no payload is admissible.
        max_kg: Highest admissible payload (kg), or ``None`` when no payload is admissible.
        limited_by: The check that a heavier payload fails first (``None`` if none fails); for
            a position with no admissible payload, the check the empty vehicle fails.
        detail: The validator's message for that check, a little (2 %) above ``max_kg``, for a
            hypothetical single mass at ``x_cm``.
        lower_detail: When ``min_kg`` is above 0, the validator's message for the check a
            lighter payload fails (a minimum axle load), a little below ``min_kg``.
    """

    x_cm: float
    min_kg: float | None
    max_kg: float | None
    limited_by: ViolationCode | None
    detail: str
    lower_detail: str = ""


def _search_masses(payload_kg: float) -> list[float]:
    """Masses to try for a first admissible one: payload / 2, / 4, 3 / 4, ... (coarse first)."""
    masses = []
    for depth in range(1, _SEARCH_DEPTH + 1):
        parts = 2**depth
        masses += [payload_kg * k / parts for k in range(1, parts, 2)]
    return [*masses, payload_kg]


class LoadDistribution:
    """The load distribution plan of a vehicle, with its tractor for a semi-trailer (DO-02).

    Requirements: DO-02, RE-01, RE-03, RG-01.

    Args:
        vehicle: The load carrier.
        tractor: The tractor of a semi-trailer combination, if any.
        rules: The resolved rule set (legal limits and minimum shares).
        bulkhead_positions_cm: Front face x of each movable bulkhead (cm) of the plan's layout;
            their declared masses are a fixed part of every state, so the curve holds for this
            layout only (RE-01, ADR-0071). Without positions the bulkheads' masses are left
            out: pass the plan's positions for a plan of a vehicle that declares them.

    Raises:
        NotComputableError: If the vehicle data do not allow the plan (the reason is given).
    """

    def __init__(self, vehicle: Vehicle, tractor: Tractor | None, rules: RuleSet,
                 bulkhead_positions_cm: Sequence[float] = ()) -> None:  # fmt: skip
        """Prepare the model; see the class docstring."""
        self._vehicle = vehicle
        self._bulkheads = _bulkhead_loads(vehicle, bulkhead_positions_cm)
        statics = _Statics()
        if vehicle.kind is VehicleKind.SEMI_TRAILER and tractor is None:
            raise NotComputableError("the plan names no tractor: its axles limit the kingpin load")
        if vehicle.supports:
            try:
                statics = _statics(vehicle, tractor)
            except _NotComputableError as error:
                raise NotComputableError(f"the axle loads cannot be computed: {error}") from None
        elif vehicle.load_curve is None:
            raise NotComputableError(
                "the vehicle has no supports and no load curve: its distribution depends on "
                "the vehicle carrying it"
            )
        self._ctx = _Context(vehicle, tractor, statics, rules)
        nominal = statics.nominal()
        self._coupling_cap_kg = self._coupling_cap(nominal[0] if nominal else None, rules)
        gaps = self._report(0.0, 0.0, strict=False).gaps
        if gaps:
            raise NotComputableError("; ".join(gaps))

    def _coupling_cap(self, carrier: _Body | None, rules: RuleSet) -> float | None:
        """The cap of the minimum coupling load, when the curve must require it (see module).

        ``None`` when the vehicle has no drawbar coupling, the rule set lacks the values (a gap,
        reported by the checks), or the share never exceeds the cap: then the exact rule is
        already linear in the payload.
        """
        coupled = any(s.kind is SupportKind.DRAWBAR_COUPLING for s in self._vehicle.supports)
        share = _legal(rules, "min_coupling_load_share")
        cap = _legal(rules, "min_coupling_load_cap_kg")
        if carrier is None or not coupled or share is None or cap is None:
            return None
        own = carrier.own_mass()
        heaviest = own.at(_corner(own, _ranges(carrier.operating), highest=True))
        heaviest += self._vehicle.weights.payload_kg
        return cap.value if share.value * heaviest > cap.value else None

    @property
    def supports(self) -> tuple[tuple[str, float], ...]:
        """``(label, x_cm)`` of the load carrier's supports, front first."""
        return tuple((s.label, s.x_cm) for s in self._vehicle.supports)

    @property
    def length_cm(self) -> float:
        """Length of the cargo space (cm): the curve runs from 0 to this."""
        return self._vehicle.interior.length_cm

    def _report(self, x_cm: float, mass_kg: float, *, strict: bool) -> _Report:
        """The validator's checks for one payload of ``mass_kg`` at ``x_cm``.

        ``strict`` adds the linear coupling cap of the curve (see the module docstring).
        """
        report = _Report()
        middle = (x_cm, self._vehicle.interior.width_cm / 2, 0.0)
        state = _State(f"centre of gravity at {x_cm:.0f} cm",
                       (_Mass("payload", mass_kg, mass_kg, middle),), None,
                       self._bulkheads)  # fmt: skip
        found = _check_state(report, state, self._ctx, full=True)
        cap = self._coupling_cap_kg
        if not strict or cap is None:
            return report
        for loads in found:
            for item in loads.supports:
                if item.support.kind is SupportKind.DRAWBAR_COUPLING:
                    _at_least(report, ViolationCode.AXLE_UNDERLOAD,
                              item.load + Affine(-item.under), Affine(cap), loads.ranges,
                              f"{state.label}: {item.support.label} carries only {{value}}, "
                              "below the minimum coupling load cap of {limit}")  # fmt: skip
        return report

    def _errors(self, x_cm: float, mass_kg: float, *, strict: bool = True) -> list[Violation]:
        found = self._report(x_cm, mass_kg, strict=strict).violations()
        return [v for v in found if v.severity is Severity.ERROR]

    def admits(self, x_cm: float, mass_kg: float) -> bool:
        """Whether a payload of ``mass_kg`` with its centre of gravity at ``x_cm`` is admissible.

        Exact (no bisection, the exact coupling rule): the validator's checks on that one mass
        find no error. Every mass inside the curve's interval is admitted, not conversely.

        Args:
            x_cm: Position of the centre of gravity from the headboard (cm).
            mass_kg: Payload (kg).

        Returns:
            ``True`` if every limit holds.
        """
        return not self._errors(x_cm, mass_kg, strict=False)

    def _ok(self, x_cm: float, mass_kg: float) -> bool:
        """Admissible for the curve: :meth:`admits` with the linear coupling cap."""
        return not self._errors(x_cm, mass_kg)

    def _bisect(self, x_cm: float, good: float, bad: float) -> tuple[float, float]:
        """Narrow ``good`` (admissible) and ``bad`` (not) to :data:`RESOLUTION_KG` apart."""
        while abs(bad - good) > RESOLUTION_KG:
            middle = (good + bad) / 2
            if self._ok(x_cm, middle):
                good = middle
            else:
                bad = middle
        return good, bad

    def point(self, x_cm: float) -> DistributionPoint:
        """The admissible payload with its centre of gravity at ``x_cm`` (DO-02).

        Args:
            x_cm: Position from the headboard (cm).

        Returns:
            The lowest and highest admissible payload and what limits it. Every mass between
            them is admissible (to :data:`RESOLUTION_KG`).
        """
        payload = self._vehicle.weights.payload_kg
        low = 0.0
        lower: str
        if not self._ok(x_cm, 0.0):
            found = next((m for m in _search_masses(payload) if self._ok(x_cm, m)), None)
            if found is None:
                error = self._errors(x_cm, 0.0)[0]  # why even an empty vehicle fails here
                return DistributionPoint(x_cm, None, None, error.code, error.message)
            # Masses below ``found`` that fail lie under the interval: bisect from 0.
            low, _ = self._bisect(x_cm, found, 0.0)
            below = self._errors(x_cm, max(0.0, low - max(_EXAMPLE_MIN_KG, _EXAMPLE_SHARE * low)))
            lower = below[0].message if below else ""
        else:
            lower = ""
        top = payload + RESOLUTION_KG
        high, bad = (payload, top) if self._ok(x_cm, payload) else self._bisect(
            x_cm, low, payload)  # fmt: skip
        errors = self._errors(x_cm, bad)
        if not errors:
            return DistributionPoint(x_cm, low, high, None, "", lower)
        # The check that fails first; its message quoted a little above the limit, where the
        # excess shows in whole kilograms.
        code = errors[0].code
        shown = self._errors(x_cm, bad + max(_EXAMPLE_MIN_KG, _EXAMPLE_SHARE * bad))
        detail = next((v.message for v in shown if v.code is code), errors[0].message)
        return DistributionPoint(x_cm, low, high, code, detail, lower)

    def curve(self, samples: int = SAMPLES) -> tuple[DistributionPoint, ...]:
        """The plan along the cargo space, from the headboard to the end.

        The positions are evenly spaced, plus the supports inside the cargo space and the points
        of the manufacturer's load curve, where a limit changes its course.

        Args:
            samples: Number of intervals between the headboard and the end of the cargo space.

        Returns:
            The points, by position.
        """
        length = self.length_cm
        positions = {length * i / samples for i in range(samples + 1)}
        positions |= {x for _, x in self.supports if 0 < x < length}
        positions |= {p.x_cm for p in self._vehicle.load_curve or () if 0 < p.x_cm < length}
        return tuple(self.point(x) for x in sorted(positions))


def conservative_steps(points: tuple[DistributionPoint, ...]
                       ) -> list[tuple[float, float, float, float]]:  # fmt: skip
    """The curve as steps that never overstate it between two samples (DO-02, CLAUDE.md 2.1).

    Between two neighbouring samples the true limit is not a straight line (the axle limits are
    hyperbolas). Each single limit is monotone between the samples (supports and the load
    curve's points are samples), so over a segment the admissible maximum is at least the
    smaller of its two end values and the minimum at most the larger: each segment is drawn at
    those values. A segment next to a position with no admissible payload is left out.

    Args:
        points: The curve, by position.

    Returns:
        ``(start_cm, end_cm, min_kg, max_kg)`` per segment where some payload is admissible.
    """
    steps = []
    for a, b in pairwise(points):
        if a.max_kg is None or b.max_kg is None or a.min_kg is None or b.min_kg is None:
            continue
        low, high = max(a.min_kg, b.min_kg), min(a.max_kg, b.max_kg)
        if high >= low:
            steps.append((a.x_cm, b.x_cm, low, high))
    return steps
