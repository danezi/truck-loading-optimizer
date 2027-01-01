"""Load propagation to the floor and the crush check (EM-03, EM-04, with EM-01, EM-02, EM-05).

The validator derives the loads from the geometry of the plan alone (ADR-0004, ADR-0014).

- **Weights.** Each unit weighs its high mass (``gross_mass_kg``, the high end of an estimated
  band) times standard gravity, 9.80665 m/s² (3rd CGPM, 1901).
- **Propagation (EM-03).** Units are processed from the top down (bottom height descending,
  then label). Each unit passes its own weight plus the load it received to the units it rests
  on, in proportion to the contact with each of them (specification §4.2, "au prorata des
  surfaces d'appui"): the area of its bearing base over their footprint; for a standing
  cylinder, the share of its disc; for a lying cylinder, the length of its bottom line. The
  shares are normalised by the total contact, so a unit supported on 60 % of its base still
  sends all its load down. A unit on the floor passes everything to the floor; a unit with no
  contact (already a support error) puts its load in ``unsupported_n``. So
  ``floor_n + unsupported_n`` always equals the total weight.
- **Crush check.** For each unit carrying a load L (static, N), skipping a unit that takes
  nothing on top (already reported by the stacking check):

  - a carton with a strength model: ``L x f_dyn <= F_adm`` (:func:`admissible_load`,
    ADR-0013), else ``crush``; a rule-set gap is a ``crush`` error "cannot be checked"
    (DM-03), and a loaded McKee estimate outside its range is an ``estimated_data`` warning;
  - every item: ``L x f_dyn <= max_load_on_top_kg x g`` for a declared or defaulted mass
    limit, and for an item without a strength model that declares only levels,
    ``(max_levels - 1) x own low mass x g`` (ADR-0014), else ``load_on_top``.

- **Penalties (EM-04).** *Overhang*: the unit is not on the floor and its bearing base is not
  fully on the bearing faces below. *Misaligned* (straddling, cross stacking, concentrated
  load): a unit resting on it is not a box or a bag (pallets, cylinders, IBCs, machines and
  roll cages stand on blocks, discs, lines, feet or castors), or does not cover exactly its
  top; or it rests on something other than the floor, one coincident carton below, or flush
  rigid tops (wooden crates, plastic containers).
- **Straps (AR-05, ADR-0079 rules 13 and 14).** In the lashing mode, every unit a listed strap
  touches takes the strap's clamp force on its top, ``2 x max(strap_pretension_max_n,
  strap_stf_n)``, passed down like a weight; a strap on a unit that takes nothing on top or on a
  lying cylinder is a ``strap_placement`` error.
- **Humidity (EM-02).** Humid unless the body is a plain ``box`` without temperature control
  and the unit itself is not temperature-controlled: a reefer, any body or compartment with a
  temperature range, curtainsiders and flatbeds (rain, outside air) and containers (container
  sweat) are humid.

The loaded state is the worst case: with the loading order respected (ST-03), loading only
adds load on top and unloading at a stop only removes it.

Limits (ADR-0014): the split follows the contact areas as the specification asks; it is exact
only when the resultant lies above the centroid of the contacts, and under-loads a support of
an eccentric load (e.g. a machine with an off-centre centre of gravity). A lying cylinder on
two units is split by line length; it is a support error in any case. A unit touching units
below without measurable contact (a lying cylinder over a gap, a sliver smaller than a disc
sample) counts as unsupported, so the units below are not crush-checked for it; such a plan
already fails the support check (ST-01).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final

from tlo_domain.article import Article, BagShape, BoxShape, CylinderShape, PackagingType
from tlo_domain.compatibility import CompatibilityData, effective_handling
from tlo_domain.data_quality import conservative_stacking, has_strength_model
from tlo_domain.plan import LoadPlan, Severity, Violation, ViolationCode
from tlo_domain.rules import RuleSet
from tlo_domain.vehicle import BodyType, Vehicle, ZoneKind

from tlo_validator.compartments import with_compartments
from tlo_validator.geometry import TOLERANCE_CM, extents
from tlo_validator.stacking import Rect, _below_map, _intersection, _union_area, _Unit
from tlo_validator.strapping import clamp_loads_n, strap_paths, strap_values
from tlo_validator.strength import Strength, StrengthError, admissible_load

__all__ = ["STANDARD_GRAVITY_M_S2", "LoadCapacity", "LoadDistribution", "check_loads",
           "load_capacities", "propagate_loads"]  # fmt: skip

#: Standard gravity in m/s² (3rd CGPM, 1901; ISO 80000-3), kg to N.
STANDARD_GRAVITY_M_S2: Final = 9.80665

#: Grid used to split the disc of a standing cylinder between the units below it.
_DISC_SAMPLES: Final = 48

#: Packagings whose top is flat and rigid enough to spread a load like the floor.
_FLAT_RIGID_TOPS: Final = frozenset({PackagingType.WOODEN_CRATE, PackagingType.PLASTIC_CONTAINER})


@dataclass(frozen=True)
class LoadDistribution:
    """Static loads of a plan, in N (EM-03).

    ``on_top_n`` gives, per unit label, the static load resting on it; ``shares`` lists each
    transfer ``(upper, lower, load_n)``; ``floor_n`` reaches the floor and ``unsupported_n``
    comes from units without contact. ``floor_n + unsupported_n == total_n`` up to rounding.
    """

    on_top_n: Mapping[str, float]
    shares: tuple[tuple[str, str, float], ...]
    floor_n: float
    unsupported_n: float
    total_n: float


def _error(code: ViolationCode, message: str, unit_ids: tuple[str, ...], **values: object
           ) -> Violation:  # fmt: skip
    data = {"code": code, "severity": Severity.ERROR, "message": message, "unit_ids": unit_ids}
    return Violation.model_validate({**data, **values})


def _units(plan: LoadPlan) -> list[_Unit]:
    by_label = {p.unit_id: p for p in plan.placements}
    units = [_Unit(box, by_label[box.label], plan.unit(box.label).article) for box in extents(plan)]
    return sorted(units, key=lambda u: u.label)


def _weight_n(article: Article) -> float:
    return article.gross_mass_kg * STANDARD_GRAVITY_M_S2


def _is_lying_cylinder(unit: _Unit) -> bool:
    return isinstance(unit.article.shape, CylinderShape) and not unit.axis_vertical()


def _disc_contacts(unit: _Unit, below: list[_Unit]) -> list[float]:
    base = unit.footprint()
    cx, cy = (base[0] + base[1]) / 2, (base[2] + base[3]) / 2
    radius = min(base[1] - base[0], base[3] - base[2]) / 2
    counts = [0.0] * len(below)
    step_x, step_y = (base[1] - base[0]) / _DISC_SAMPLES, (base[3] - base[2]) / _DISC_SAMPLES
    for i in range(_DISC_SAMPLES):
        for j in range(_DISC_SAMPLES):
            x, y = base[0] + (i + 0.5) * step_x, base[2] + (j + 0.5) * step_y
            if (x - cx) ** 2 + (y - cy) ** 2 > radius**2:
                continue
            for k, other in enumerate(below):
                f = other.footprint()
                if f[0] <= x <= f[1] and f[2] <= y <= f[3]:
                    counts[k] += 1
    return counts


def _line_contacts(unit: _Unit, below: list[_Unit]) -> list[float]:
    """Length of the bottom line of a lying cylinder over each unit below (line contact)."""
    base = unit.footprint()
    # The cylinder's axis letter in its own frame: H if described standing, else L.
    along_x = unit.placement.rotation.value[1] == unit.article.shape.up_axis()
    if along_x:
        start, end, line = base[0], base[1], (base[2] + base[3]) / 2
    else:
        start, end, line = base[2], base[3], (base[0] + base[1]) / 2
    lengths = []
    for other in below:
        f = other.footprint()
        low, high, across = (f[0], f[1], f[2:]) if along_x else (f[2], f[3], f[:2])
        if across[0] - TOLERANCE_CM <= line <= across[1] + TOLERANCE_CM:
            lengths.append(max(0.0, min(end, high) - max(start, low)))
        else:
            lengths.append(0.0)
    return lengths


def _contacts(unit: _Unit, below: list[_Unit]) -> list[float]:
    if isinstance(unit.article.shape, CylinderShape):
        return (
            _line_contacts(unit, below) if _is_lying_cylinder(unit) else _disc_contacts(unit, below)
        )
    base = unit.bearing_base()
    areas = []
    for other in below:
        r = _intersection(base, other.footprint())
        areas.append(0.0 if r is None else (r[1] - r[0]) * (r[3] - r[2]))
    return areas


@dataclass(frozen=True)
class _Contacts:
    """Which units touch which, computed once per plan (O(N²))."""

    below: Mapping[str, list[_Unit]]
    above: Mapping[str, list[_Unit]]


def _adjacency(units: list[_Unit]) -> _Contacts:
    below_of = _below_map(units)
    below = {u.label: ([] if u.on_floor else below_of[u.label]) for u in units}
    above: dict[str, list[_Unit]] = {u.label: [] for u in units}
    for unit in units:
        for other in below[unit.label]:
            above[other.label].append(unit)
    return _Contacts(below=below, above=above)


def _propagate(units: list[_Unit], contacts_of: _Contacts,
               clamp_n: Mapping[str, float] | None = None) -> LoadDistribution:  # fmt: skip
    clamp = clamp_n or {}
    received = {u.label: clamp.get(u.label, 0.0) for u in units}
    shares: list[tuple[str, str, float]] = []
    floor = unsupported = 0.0
    for unit in sorted(units, key=lambda u: (-u.box.low[2], u.label)):
        load = received[unit.label] + _weight_n(unit.article)
        if unit.on_floor:
            floor += load
            continue
        below = contacts_of.below[unit.label]
        contacts = _contacts(unit, below)
        total = sum(contacts)
        if total <= 0:
            unsupported += load
            continue
        for other, contact in zip(below, contacts, strict=True):
            if contact > 0:
                share = load * contact / total
                received[other.label] += share
                shares.append((unit.label, other.label, share))
    return LoadDistribution(
        on_top_n=MappingProxyType(dict(sorted(received.items()))),
        shares=tuple(sorted(shares)),
        floor_n=floor,
        unsupported_n=unsupported,
        total_n=sum(_weight_n(u.article) for u in units)
        + sum(clamp.get(u.label, 0.0) for u in units),
    )


@with_compartments
def propagate_loads(plan: LoadPlan, clamp_n: Mapping[str, float] | None = None
                    ) -> LoadDistribution:  # fmt: skip
    """The static load on top of each unit and the load reaching the floor (EM-03).

    Args:
        plan: The plan; the engine's ``supported_by`` claims are ignored.
        clamp_n: Extra force on the top of units, in N: the clamp force of the straps
            (:func:`strap_clamps`, ADR-0079); none by default.

    Returns:
        The distribution of the static loads, in N.

    Example:
        Two 10 kg boxes stacked squarely: ``on_top_n`` of the lower one is 98.0665 N and
        ``floor_n`` is 196.133 N.
    """
    units = _units(plan)
    return _propagate(units, _adjacency(units), clamp_n)


def strap_clamps(plan: LoadPlan, rules: RuleSet, compatibility: CompatibilityData
                 ) -> tuple[dict[str, float], list[Violation]]:  # fmt: skip
    """The clamp force of the listed straps per unit (N) and the strap placement errors.

    Requirements: AR-05, MA-05 (ADR-0079 rules 13 and 14).

    Args:
        plan: The plan; a plan without straps gives no force and no error.
        rules: The rule set (``lashing.*``).
        compatibility: Content handling data ("nothing on top").

    Returns:
        The force per touched unit, and ``strap_placement`` errors for a strap that cannot be
        used as listed (van, weak anchor, several stops, loaded after it, no room to the roof,
        ...) or that presses on a unit that takes nothing on top or on a lying cylinder; a
        missing rule-set value is a
        ``load_on_top`` error, since the clamp force cannot be checked (DM-03).
    """
    if not plan.straps:
        return {}, []
    values = strap_values(plan, rules)
    credited = tuple(sorted({s.credited_to for s in plan.straps}))
    if isinstance(values, str):
        return {}, [_error(ViolationCode.LOAD_ON_TOP,
                           f"the clamp force of the listed straps cannot be checked: the rule set "
                           f"lacks {values} (AR-05, DM-03)", credited)]  # fmt: skip
    paths = strap_paths(plan, values)
    articles = {u.label: u for u in _units(plan)}
    found = []
    for path in paths:
        if path.problem is not None:
            # Every listed strap is an instruction to the user: one that cannot be used as
            # listed makes the plan invalid, credited or not (ADR-0079 rules 9 to 12, 15).
            found.append(_error(ViolationCode.STRAP_PLACEMENT,
                                f"strap {path.number} cannot be used as listed: {path.problem} "
                                "(AR-05)", path.crossed or (path.strap.credited_to,)))  # fmt: skip
        for label in path.touched:
            unit = articles[label]
            limits = conservative_stacking(unit.article)
            handling = effective_handling(unit.article, compatibility).handling
            if limits.nothing_on_top or handling.nothing_on_top or _is_lying_cylinder(unit):
                # ADR-0081: a unit the strap reaches only with its column off position.
                off = ("" if label in path.touched_planned else
                       f", when {path.strap.credited_to} stands up to "
                       f"{values.placement_tolerance_cm:g} cm off its position (placement "
                       "tolerance)")  # fmt: skip
                found.append(_error(ViolationCode.STRAP_PLACEMENT,
                                    f"strap {path.number} presses on {label}, which takes nothing "
                                    f"on top or is a lying cylinder{off}: move the strap or the "
                                    "unit (AR-05, MA-05)", (label,)))  # fmt: skip
    return clamp_loads_n(paths, values), found


def _coincident(a: Rect, b: Rect) -> bool:
    return all(abs(x - y) <= TOLERANCE_CM for x, y in zip(a, b, strict=True))


def _misaligned(unit: _Unit, contacts_of: _Contacts) -> bool:
    """Straddling, cross stacking or a concentrated load (EM-04, ADR-0014)."""
    top = unit.footprint()
    for upper in contacts_of.above[unit.label]:
        # Only a flat box or bag bottom spreads its load on the walls; pallets, cylinders,
        # IBCs, machines and roll cages stand on blocks, discs, lines, feet or castors.
        if not isinstance(upper.article.shape, BoxShape | BagShape):
            return True
        if not _coincident(upper.bearing_base(), top):
            return True
    if unit.on_floor:
        return False
    below = contacts_of.below[unit.label]
    if all(isinstance(o.article.shape, BoxShape) and o.article.packaging.type in _FLAT_RIGID_TOPS
           for o in below):  # fmt: skip
        return False
    if len(below) != 1 or not has_strength_model(below[0].article):
        return True  # only one coincident carton below keeps the walls on the walls
    return not _coincident(below[0].footprint(), unit.footprint())


def _overhang(unit: _Unit, contacts_of: _Contacts) -> bool:
    if unit.on_floor:
        return False
    base = unit.bearing_base()
    faces = [r for o in contacts_of.below[unit.label] if (f := o.bearing_face()) is not None
             if (r := _intersection(base, f)) is not None]  # fmt: skip
    area = (base[1] - base[0]) * (base[3] - base[2])
    return (_union_area(faces) if faces else 0.0) < area * (1 - 1e-9)


def _humid_vehicle(vehicle: Vehicle) -> bool:
    if vehicle.body_type is not BodyType.BOX:
        return True
    if vehicle.body_temperature_min_c is not None:
        return True
    return any(z.kind is ZoneKind.TEMPERATURE_COMPARTMENT for z in vehicle.zones)


def _humid(unit: _Unit, vehicle_humid: bool, data: CompatibilityData) -> bool:
    contents = unit.article.contents
    return (vehicle_humid
            or contents.temperature_min_c is not None or contents.temperature_max_c is not None
            or effective_handling(unit.article, data).handling.temperature_controlled)  # fmt: skip


def _mass_limit_kg(article: Article) -> tuple[float, str] | None:
    """The mass limit on top and where it comes from (flagged when not declared, DM-03)."""
    limits = conservative_stacking(article)
    if limits.max_load_on_top_kg is not None:
        origin = "default for undeclared limits, DM-03" if limits.defaulted else "declared"
        return (limits.max_load_on_top_kg, origin)
    if limits.max_levels is not None and not has_strength_model(article):
        low_kg = article.mass_band_kg[0]
        origin = f"from max_levels {limits.max_levels} x own low mass {low_kg:g} kg, ADR-0014"
        return ((limits.max_levels - 1) * low_kg, origin)
    return None


def _strength(unit: _Unit, contacts_of: _Contacts, rules: RuleSet, data: CompatibilityData,
              vehicle_humid: bool) -> Strength | None:  # fmt: skip
    """The admissible load of a carton as placed (ADR-0013); raises :class:`StrengthError`."""
    size = (unit.box.high[0] - unit.box.low[0], unit.box.high[1] - unit.box.low[1])
    return admissible_load(
        unit.article, rules, placed_base_cm=size,
        upright=unit.placement.rotation.value[5] == "H",
        humid=_humid(unit, vehicle_humid, data),
        overhang=_overhang(unit, contacts_of), misaligned=_misaligned(unit, contacts_of),
    )  # fmt: skip


def _check_unit(
    unit: _Unit,
    load_n: float,
    contacts_of: _Contacts,
    rules: RuleSet,
    data: CompatibilityData,
    vehicle_humid: bool,
) -> list[Violation]:
    found: list[Violation] = []
    article, label = unit.article, unit.label
    dynamic = rules.accelerations.vertical_dynamic_factor
    if dynamic is None:
        code = ViolationCode.CRUSH if has_strength_model(article) else ViolationCode.LOAD_ON_TOP
        return [_error(code, f"the load on {label} cannot be checked: the rule set has no "
                       "vertical_dynamic_factor", (label,))]  # fmt: skip
    f_dyn = dynamic.value
    design_n = load_n * f_dyn
    mass_limit = _mass_limit_kg(article)
    if mass_limit is not None and design_n > mass_limit[0] * STANDARD_GRAVITY_M_S2:
        limit_kg, origin = mass_limit
        limit_n = limit_kg * STANDARD_GRAVITY_M_S2
        found.append(_error(
            ViolationCode.LOAD_ON_TOP,
            f"{label} carries {load_n:.0f} N x f_dyn {f_dyn:g} = {design_n:.0f} N, above its "
            f"stacking limit of {limit_kg:g} kg ({limit_n:.0f} N; {origin})",
            (label,), measured=round(design_n, 6), limit=round(limit_n, 6), unit_of_measure="N",
        ))  # fmt: skip
    if not has_strength_model(article):
        return found
    try:
        strength = _strength(unit, contacts_of, rules, data, vehicle_humid)
    except StrengthError as error:
        return [*found, _error(ViolationCode.CRUSH,
                               f"the packaging strength of {label} cannot be checked: {error}",
                               (label,))]  # fmt: skip
    if strength is None:  # pragma: no cover - has_strength_model was checked above
        return found
    applied = ", ".join(f"{name} {value:g}" for name, value in strength.factors)
    if design_n > strength.admissible_n:
        defaulted = f"; defaulted: {', '.join(strength.defaulted_inputs)}" if (
            strength.defaulted_inputs) else ""  # fmt: skip
        found.append(_error(
            ViolationCode.CRUSH,
            f"{label} carries {load_n:.0f} N x f_dyn {f_dyn:g} = {design_n:.0f} N, above its "
            f"admissible {strength.admissible_n:.0f} N (BCT {strength.bct_n:.0f} N "
            f"{strength.source}{defaulted}; {applied})",
            (label,), measured=round(design_n, 6), limit=round(strength.admissible_n, 6),
            unit_of_measure="N",
        ))  # fmt: skip
    if strength.outside_mckee_range:
        found.append(Violation.model_validate({
            "code": ViolationCode.ESTIMATED_DATA, "severity": Severity.WARNING,
            "message": f"the strength of loaded carton {label} is a McKee estimate outside the "
                       "formula's range (very large, tall or narrow box); measure its BCT",
            "unit_ids": (label,),
        }))  # fmt: skip
    return found


@with_compartments
def check_loads(
    plan: LoadPlan, rules: RuleSet, compatibility: CompatibilityData
) -> tuple[Violation, ...]:
    """Crush and load-on-top violations of a plan (EM-01 to EM-05, MA-05, DM-03).

    Args:
        plan: The plan to check; loads come from its geometry (:func:`propagate_loads`).
        rules: The combined rule set: packaging factors, carton defaults and the vertical
            dynamic factor. A missing value is reported as "cannot be checked", never skipped.
        compatibility: Content handling data ("nothing on top", temperature control).

    Returns:
        The ``strap_placement`` errors of the listed straps, then violations by loading order,
        then label: ``load_on_top`` and ``crush`` errors and ``estimated_data`` warnings. The
        loads include the clamp force of the listed straps (ADR-0079).

    Example:
        A 10 kg box on a single-wall carton of 30 x 25 x 30 cm without board data, in a dry box
        body, gives ``()``; a 300 kg crate on it gives a ``crush`` error.
    """
    units = _units(plan)
    contacts_of = _adjacency(units)
    clamp_n, found = strap_clamps(plan, rules, compatibility)
    distribution = _propagate(units, contacts_of, clamp_n)
    vehicle_humid = _humid_vehicle(plan.vehicle)
    for unit in sorted(units, key=lambda u: (u.placement.loading_rank, u.label)):
        load = distribution.on_top_n[unit.label]
        if load <= 0:
            continue
        limits = conservative_stacking(unit.article)
        handling = effective_handling(unit.article, compatibility).handling
        if limits.nothing_on_top or handling.nothing_on_top:
            continue  # reported as nothing_on_top by the stacking check
        found.extend(_check_unit(unit, load, contacts_of, rules, compatibility, vehicle_humid))
    return tuple(found)


@dataclass(frozen=True)
class LoadCapacity:
    """The load on a unit against what it may carry, with the full load (EM-01, EM-03, EM-05).

    The figures are those the checks judge: ``design_n`` above a ``limit_n`` above 0 is a
    ``load_on_top`` or ``crush`` error of :func:`check_loads`; a load on a ``limit_n`` of 0 is a
    ``nothing_on_top`` error of the stacking check; ``limit_n`` ``None`` goes with a "cannot be
    checked" error, unless the unit carries nothing.

    Attributes:
        unit_id: The unit.
        design_n: Static load on top times the vertical dynamic factor (N); the static load
            alone when the rule set has no factor.
        limit_n: The lowest limit that applies (N): the mass limit on top and, for a carton,
            its admissible load; 0 for "nothing on top"; ``None`` when no limit can be
            determined (no factor in the rule set, a strength gap, or no stacking data).
        nothing_on_top: Whether nothing may rest on the unit.
    """

    unit_id: str
    design_n: float
    limit_n: float | None
    nothing_on_top: bool


@with_compartments
def load_capacities(
    plan: LoadPlan, rules: RuleSet, compatibility: CompatibilityData
) -> tuple[LoadCapacity, ...]:
    """The load on every placed unit against its limit, for a load-versus-capacity view (SI-04).

    Args:
        plan: The plan; loads come from its geometry (:func:`propagate_loads`).
        rules: The combined rule set (packaging factors, vertical dynamic factor).
        compatibility: Content handling data ("nothing on top").

    Returns:
        One entry per placed unit, by loading order then label. The full load is the worst
        case: loading only adds load on top and unloading only removes it.

    Example:
        A 10 kg box on a carton declared for 50 kg on top, with ``f_dyn`` 1.8, gives the carton
        ``design_n`` 176.5 N against ``limit_n`` 490.3 N.
    """
    units = _units(plan)
    contacts_of = _adjacency(units)
    distribution = _propagate(units, contacts_of, strap_clamps(plan, rules, compatibility)[0])
    vehicle_humid = _humid_vehicle(plan.vehicle)
    dynamic = rules.accelerations.vertical_dynamic_factor
    result = []
    for unit in sorted(units, key=lambda u: (u.placement.loading_rank, u.label)):
        load_n = distribution.on_top_n[unit.label]
        design_n = load_n * dynamic.value if dynamic is not None else load_n
        stacking = conservative_stacking(unit.article)
        handling = effective_handling(unit.article, compatibility).handling
        if stacking.nothing_on_top or handling.nothing_on_top:
            result.append(LoadCapacity(unit.label, design_n, 0.0, nothing_on_top=True))
            continue
        result.append(LoadCapacity(unit.label, design_n,
                                   _limit_n(unit, design_n, contacts_of, rules, compatibility,
                                            vehicle_humid) if dynamic is not None else None,
                                   nothing_on_top=False))  # fmt: skip
    return tuple(result)


def _limit_n(unit: _Unit, design_n: float, contacts_of: _Contacts, rules: RuleSet,
             data: CompatibilityData, vehicle_humid: bool) -> float | None:  # fmt: skip
    """The lowest limit that :func:`_check_unit` applies to a unit (N), ``None`` if unknown.

    A known limit that the load exceeds wins over a gap: "unknown" must never hide "over".
    """
    limits: list[float] = []
    mass_limit = _mass_limit_kg(unit.article)
    if mass_limit is not None:
        limits.append(mass_limit[0] * STANDARD_GRAVITY_M_S2)
    if has_strength_model(unit.article):
        try:
            strength = _strength(unit, contacts_of, rules, data, vehicle_humid)
        except StrengthError:
            # A "cannot be checked" crush error in check_loads.
            exceeded = [limit for limit in limits if design_n > limit]
            return min(exceeded) if exceeded else None
        if strength is not None:  # pragma: no branch - has_strength_model was checked above
            limits.append(strength.admissible_n)
    return min(limits) if limits else None
