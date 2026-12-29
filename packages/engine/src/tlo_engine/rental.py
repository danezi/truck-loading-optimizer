"""Rental mode: which vehicle does it all fit into? (LO-02, LO-04, LO-05, CA-02; ADR-0025).

For private users and small firms choosing a rental vehicle, and for a planner choosing from
the fleet (CA-02):

- **Recommended vehicle (LO-02, CA-02).** Candidates are tried smallest first (cargo volume,
  then payload, then identifier); a candidate whose cargo volume or payload is below the
  load's total is skipped without planning. The first whose plan loads every unit is
  recommended, with its fill rate; when the user's licences do not cover it, the smallest
  feasible one they may drive is given too. Plans come from :func:`build_plan`, so every hard
  constraint holds; the engine may not import the validator (ADR-0004), so the service that
  shows the answer re-checks every plan with it and never shows a refused one.
- **Two trips (LO-02).** The smallest candidate smaller than the recommended one (any
  candidate when none fits in one trip) where the units left out of the first plan all fit in
  a second plan. Trips are planned one after the other, the first as full as the engine makes
  it. This greedy split can miss a feasible one: it errs on the cautious side. Stop order
  across the two trips is not considered.
- **Doors and ceiling (LO-04).** Per unit: too large for the body (no allowed rotation fits the
  cargo space, height included), too large for every door (no axis orientation passes any
  opening; diagonal passing is ignored, which is conservative), or tilting needed: only a
  tilted orientation passes the door, the item may be tilted (it is not upright-only), and it
  can be stood up again inside (its diagonal in the tilt plane, height and the thinner side,
  stays under the ceiling). The engine never plans a unit that only passes tilted: "tilting
  needed" is advice for a person to check, not a placement.
- **Licence (LO-05).** The category a vehicle needs comes from its catalogue entry when known,
  else from its maximum authorised mass (Directive 2006/126/EC, Article 4: up to 3,500 kg B,
  up to 7,500 kg C1, above C; a semi-trailer combination CE). It uses the maximum authorised
  mass, never the laden mass. For a drawbar or centre-axle trailer the category depends on the
  towing vehicle: no category, and the answer asks to verify the licence. The user declares the
  categories held; a warning is raised unless one of them covers the vehicle (equivalences of
  Article 6; secondary reading, risk R1). National acquired rights are not inferred.

Example:
    >>> # see packages/engine/tests/test_rental.py for worked examples
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from math import fsum, hypot
from typing import Final

from tlo_domain.adr import AdrTables
from tlo_domain.catalog import LicenceCategory
from tlo_domain.compatibility import CompatibilityData
from tlo_domain.load_list import ExpandedUnit, LoadLine, LoadList, OpeningSide
from tlo_domain.plan import LoadPlan, Severity, ViolationCode
from tlo_domain.rules import RuleSet
from tlo_domain.vehicle import Opening, Tractor, Vehicle, VehicleKind

from tlo_engine.construct import EngineParameters, build_plan
from tlo_engine.geometry import TOLERANCE_CM, allowed_rotations, placed_size
from tlo_engine.openings import in_use

__all__ = [
    "Candidate",
    "DoorCheck",
    "DoorStatus",
    "RentalAnswer",
    "RentalOption",
    "check_doors",
    "covers",
    "recommend_vehicle",
    "required_licence",
]

#: Highest maximum authorised mass of each category (kg), Directive 2006/126/EC, Article 4.
_MASS_LIMITS_KG: Final = ((3500.0, LicenceCategory.B), (7500.0, LicenceCategory.C1))

#: Which categories a licence covers (Directive 2006/126/EC, Article 6; secondary reading).
_COVERS: Final = {
    LicenceCategory.B: {LicenceCategory.B},
    LicenceCategory.BE: {LicenceCategory.B, LicenceCategory.BE},
    LicenceCategory.C1: {LicenceCategory.B, LicenceCategory.C1},
    LicenceCategory.C1E: {LicenceCategory.B, LicenceCategory.BE, LicenceCategory.C1,
                          LicenceCategory.C1E},
    LicenceCategory.C: {LicenceCategory.B, LicenceCategory.C1, LicenceCategory.C},
    LicenceCategory.CE: {LicenceCategory.B, LicenceCategory.BE, LicenceCategory.C1,
                         LicenceCategory.C1E, LicenceCategory.C, LicenceCategory.CE},
}  # fmt: skip


@dataclass(frozen=True)
class Candidate:
    """A vehicle the user could take.

    Attributes:
        id: Catalogue entry or fleet identifier.
        vehicle: The complete vehicle (with its supports, so that axle loads are checked).
        licence: The category from the catalogue, or ``None`` to derive it from the mass.
        tractor: The tractor, for a semi-trailer.
    """

    id: str
    vehicle: Vehicle
    licence: LicenceCategory | None = None
    tractor: Tractor | None = None


@dataclass(frozen=True)
class RentalOption:
    """A vehicle and the plans of its trips.

    Attributes:
        candidate_id: The candidate.
        plans: One plan per trip.
        fill_rates: Loaded volume over cargo volume, per trip (0 to 1).
        licence: The category the vehicle needs, or ``None`` when it depends on a towing
            vehicle (verify the licence).
        licence_warning: True when no category held covers it, or it is unknown (LO-05).
    """

    candidate_id: str
    plans: tuple[LoadPlan, ...]
    fill_rates: tuple[float, ...]
    licence: LicenceCategory | None
    licence_warning: bool


class DoorStatus(StrEnum):
    """How a unit gets into a vehicle (LO-04)."""

    PASSES = "passes"
    NEEDS_TILTING = "needs_tilting"
    TOO_LARGE_FOR_DOOR = "too_large_for_door"
    TOO_LARGE_FOR_BODY = "too_large_for_body"


@dataclass(frozen=True)
class DoorCheck:
    """The door and ceiling check of one unit in one vehicle (LO-04).

    Attributes:
        unit_id: The unit.
        status: How it gets in.
    """

    unit_id: str
    status: DoorStatus


@dataclass(frozen=True)
class RentalAnswer:
    """What the user gets back (LO-02, LO-04, LO-05).

    Attributes:
        recommended: The smallest candidate loading everything in one trip, or ``None``.
        drivable: The smallest candidate loading everything in one trip that the user's
            licences cover: the recommended one when it raises no licence warning, else a
            larger one, or ``None`` (LO-05).
        two_trips: A smaller candidate (or any, when none fits at once) doing it in two trips.
            The second plan numbers its units from 1 again per line (``line/1`` ...), and stop
            order across the two trips is not considered.
        door_checks: Per candidate identifier, the units that do not simply pass (empty when all
            pass), so that the user sees why a vehicle was not chosen.
    """

    recommended: RentalOption | None
    drivable: RentalOption | None
    two_trips: RentalOption | None
    door_checks: tuple[tuple[str, tuple[DoorCheck, ...]], ...]


def required_licence(candidate: Candidate) -> LicenceCategory | None:
    """The licence category a candidate needs, or ``None`` when it cannot be told (LO-05).

    Args:
        candidate: The vehicle and its catalogue licence, if any.

    Returns:
        The catalogue category, else the one for its maximum authorised mass; ``None`` for a
        trailer, whose category depends on the towing vehicle.

    Example:
        >>> # a 3.5 t van needs B, a 7.49 t truck C1 (see the tests)
    """
    if candidate.licence is not None:
        return candidate.licence
    kind = candidate.vehicle.kind
    if kind is VehicleKind.SEMI_TRAILER:
        return LicenceCategory.CE
    if kind in (VehicleKind.DRAWBAR_TRAILER, VehicleKind.CENTRE_AXLE_TRAILER):
        return None
    mass = candidate.vehicle.weights.gross_vehicle_weight_kg
    for limit, category in _MASS_LIMITS_KG:
        if mass <= limit:
            return category
    return LicenceCategory.C


def covers(held: frozenset[LicenceCategory], needed: LicenceCategory | None) -> bool:
    """True if one category held allows driving a vehicle needing ``needed``.

    An unknown requirement (``None``) is never covered: the licence must be verified.

    Args:
        held: The categories the user holds.
        needed: The category the vehicle needs.

    Returns:
        Whether the user may drive it.
    """
    return needed is not None and any(needed in _COVERS[h] for h in held)


def _passes_door(size: tuple[float, float, float], doors: Iterable[Opening]) -> bool:
    """True if a box of this size goes through one of the doors, any way round (no diagonal)."""
    a, b, _ = sorted(size)
    return any(
        (a <= o.width_cm + TOLERANCE_CM and b <= o.height_cm + TOLERANCE_CM)
        or (a <= o.height_cm + TOLERANCE_CM and b <= o.width_cm + TOLERANCE_CM)
        for o in doors
    )


def _door_status(unit: ExpandedUnit, vehicle: Vehicle, compatibility: CompatibilityData,
                 sides: Collection[OpeningSide]) -> DoorStatus:  # fmt: skip
    # Only the doors open at loading count (ADR-0067); roof openings need a crane, which a
    # private move does not have.
    doors = in_use(vehicle, sides)[0]
    interior = vehicle.interior.as_tuple()
    # Only the rotations the customer's loading direction allows pass as placed (MA-08); tilting
    # while loading, below, may still turn the item.
    directed = allowed_rotations(unit.article, compatibility, unit.customer_requirements)
    sized = [placed_size(unit.article, r) for r in directed]
    inside = [s for s in sized if all(s[i] <= interior[i] + TOLERANCE_CM for i in range(3))]
    if not inside:
        return DoorStatus.TOO_LARGE_FOR_BODY
    # Loaded as placed: the placed height under the door, the narrower side across it.
    if any(s[2] <= o.height_cm + TOLERANCE_CM and min(s[0], s[1]) <= o.width_cm + TOLERANCE_CM
           for s in inside for o in doors):  # fmt: skip
        return DoorStatus.PASSES
    # Tilting is advice only for an item that may be tilted and can be stood up again inside:
    # its diagonal in the tilt plane (placed height and thinner side) under the ceiling.
    up = unit.article.shape.up_axis()  # "L" for a drum described lying (ADR-0009)
    upright_only = all(r.stands_on(up) for r in allowed_rotations(unit.article, compatibility))
    if upright_only:
        return DoorStatus.TOO_LARGE_FOR_DOOR
    height = interior[2] + TOLERANCE_CM
    # Room along the cargo length to stand it up is not checked: advice for a person.
    stands_up = any(hypot(s[2], min(s[0], s[1])) <= height for s in inside)
    if stands_up and _passes_door(unit.article.bounding_box().as_tuple(), doors):
        return DoorStatus.NEEDS_TILTING
    return DoorStatus.TOO_LARGE_FOR_DOOR


def check_doors(load_list: LoadList, vehicle: Vehicle, compatibility: CompatibilityData
                ) -> tuple[DoorCheck, ...]:  # fmt: skip
    """The door and ceiling check of every unit that does not simply pass (LO-04).

    Only the doors on the sides open at loading count (ADR-0067).

    Returns:
        One check per unit with a status other than ``passes``, in list order.
    """
    sides = load_list.sides_at_loading()
    checks = (DoorCheck(u.id, _door_status(u, vehicle, compatibility, sides))
              for u in load_list.expand())  # fmt: skip
    return tuple(c for c in checks if c.status is not DoorStatus.PASSES)


def _fill_rate(plan: LoadPlan) -> float:
    volume = plan.vehicle.interior.volume_cm3
    loaded = fsum(plan.placed_box(p).size.volume_cm3 for p in plan.placements)
    return loaded / volume


def _plan(load_list: LoadList, candidate: Candidate, rules: RuleSet,
          compatibility: CompatibilityData, adr: AdrTables, seed: int,
          parameters: EngineParameters) -> LoadPlan:  # fmt: skip
    return build_plan(load_list, candidate.vehicle, rules, compatibility, adr, seed=seed,
                      tractor=candidate.tractor, parameters=parameters,
                      name=f"{load_list.name} - {candidate.id}")  # fmt: skip


def _left_over(load_list: LoadList, plan: LoadPlan) -> LoadList | None:
    """The units the plan left out, as a load list (same lines, smaller quantities)."""
    left = Counter(plan.unit(u.unit_id).line_id for u in plan.unplaced)
    if not left:
        return None
    lines: list[LoadLine] = [line.model_copy(update={"quantity": left[line.id]})
                             for line in load_list.lines if left[line.id]]  # fmt: skip
    return LoadList.model_validate(
        {
            "name": load_list.name,
            "stops": load_list.stops,
            "lines": [dict(line) for line in lines],
            "currency": load_list.currency,
            "loading_openings": load_list.loading_openings,
            "fork_side_reach_cm": load_list.fork_side_reach_cm,
        }
    )


def _errors_besides_left_out(plan: LoadPlan) -> bool:
    """True if the plan has an error other than its units left out (a first trip has those)."""
    return any(v.severity is Severity.ERROR and v.code is not ViolationCode.MANDATORY_NOT_LOADED
               for v in plan.violations)  # fmt: skip


def _option(candidate: Candidate, plans: tuple[LoadPlan, ...],
            held: frozenset[LicenceCategory]) -> RentalOption:  # fmt: skip
    needed = required_licence(candidate)
    return RentalOption(candidate.id, plans, tuple(_fill_rate(p) for p in plans), needed,
                        not covers(held, needed))  # fmt: skip


def recommend_vehicle(
    load_list: LoadList,
    candidates: Sequence[Candidate],
    rules: RuleSet,
    compatibility: CompatibilityData,
    adr: AdrTables,
    *,
    licences: frozenset[LicenceCategory] = frozenset({LicenceCategory.B}),
    seed: int = 0,
    parameters: EngineParameters | None = None,
) -> RentalAnswer:
    """The smallest vehicle everything fits into, and a smaller one in two trips (LO-02).

    Args:
        load_list: What the user wants to move.
        candidates: Complete vehicles to choose from (catalogue copies or fleet vehicles).
        rules: Rule set for the plans.
        compatibility: Compatibility data.
        adr: ADR tables.
        licences: The licence categories the user holds (LO-05).
        seed: Seed of every plan (OP-05).
        parameters: Engine parameters (defaults when ``None``).

    Returns:
        The recommendation, the two-trip alternative and the door checks.

    Raises:
        ValueError: If two candidates share an identifier.
    """
    ids = [c.id for c in candidates]
    if len(set(ids)) != len(ids):
        raise ValueError("candidate identifiers must be unique")
    settings = parameters or EngineParameters()
    ordered = sorted(candidates, key=lambda c: (c.vehicle.interior.volume_cm3,
                                                c.vehicle.weights.payload_kg, c.id))  # fmt: skip
    doors = tuple((c.id, check_doors(load_list, c.vehicle, compatibility)) for c in ordered)
    units = load_list.expand()
    volume = fsum(u.article.bounding_box().volume_cm3 for u in units)
    mass = fsum(u.article.mass_band_kg[1] for u in units)

    def plan_for(candidate: Candidate, units_of: LoadList) -> LoadPlan:
        return _plan(units_of, candidate, rules, compatibility, adr, seed, settings)

    def loads_all(plan: LoadPlan) -> bool:
        # Defensive: a plan with an error-level violation never counts as loading everything.
        return not plan.unplaced and not plan.has_errors

    recommended: RentalOption | None = None
    drivable: RentalOption | None = None
    position = len(ordered)
    first_trips: dict[str, LoadPlan] = {}
    for index, candidate in enumerate(ordered):
        weights = candidate.vehicle.weights
        if volume > candidate.vehicle.interior.volume_cm3 or mass > weights.payload_kg:
            continue  # cannot hold everything at once: no plan needed
        plan = plan_for(candidate, load_list)
        first_trips[candidate.id] = plan
        if not loads_all(plan):
            continue
        option = _option(candidate, (plan,), licences)
        if recommended is None:
            recommended, position = option, index
        if not option.licence_warning:
            drivable = option
            break
    two_trips: RentalOption | None = None
    for candidate in ordered[:position]:
        first = first_trips.get(candidate.id) or plan_for(candidate, load_list)
        rest = _left_over(load_list, first)
        if rest is None or not first.placements:
            continue
        second = plan_for(candidate, rest)
        if loads_all(second) and not _errors_besides_left_out(first):
            two_trips = _option(candidate, (first, second), licences)
            break
    return RentalAnswer(recommended, drivable, two_trips, doors)
