"""Compute and compare variants of one plan (plan step P2.28; CA-05, LO-03, ADR-0058).

``POST /v1/variants`` runs fixed engine presets for one stored load list, in this order:

- ``max_fill``: the most volume loaded in the chosen vehicle (objective volume, builder
  ``best``, the request's search iterations);
- ``fast_loading``: runs of identical units built as walls and layers (builder ``walls``, no
  search), which the specification names as the basis of fast loading (sections 6.1 and 6.3);
- ``fewest_vehicles``: the list over the fewest of the offered vehicles (ADR-0057, the engine's
  default settings: objective volume, builder ``best``, no search), only when at least one
  vehicle besides the main one is offered.

Rules (ADR-0058):

- **Check before store.** Every variant is computed and checked by the independent validator
  (the split also by its bookkeeping check) before any variant is stored. A refused variant
  stores nothing and passes on nothing but its problem codes; the others are still stored, since
  each is an independent alternative. A refused variant is never shown as an option.
- **The same indicators for every variant**, computed here from the checked plans
  (:class:`VariantFiguresOut`, ADR-0037), whatever the number of vehicles.
- **Identical variants** (same vehicles, placements and unplaced units) are stored once; the
  later one names the earlier with ``same_as``.
- **One time limit** for the whole request, ``TLO_PLAN_SPLIT_LIMIT_S`` (T17), checked before
  each variant starts; a variant not started is listed in ``skipped``.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from enum import StrEnum
from math import fsum
from typing import Annotated, Any, Final

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field
from tlo_domain.base import Label
from tlo_domain.load_list import ExpandedUnit, Priority
from tlo_domain.plan import ExcludedLine, LoadPlan, Parameter
from tlo_engine.construct import Builder, EngineParameters, Objective
from tlo_engine.fleet import MAX_FLEET_VEHICLES, FleetObjective, FleetVehicle, KeepTogether

from tlo_api.db.repository import LoadListRecord, VehicleRecord
from tlo_api.errors import ApiError
from tlo_api.figures import PlanFigures, floor_share, handling_runs
from tlo_api.planning import (
    DEFAULT_RULE_SETS,
    Checked,
    PlanStatus,
    check,
    require_lashing_mode,
    require_openings,
    rules_for,
    with_rule_sets,
)
from tlo_api.plans import (
    _JOB,
    Creator,
    JobOut,
    PlanOut,
    RuleSetName,
    _answer,
    _engine,
    _engine_refused,
    _load_list,
    _may_store,
    _planner,
    _repository,
    _rule_names,
    _store,
    _vehicle,
)
from tlo_api.splits import check_split, mandatory_left, plan_name, split_status

__all__ = ["VariantKind", "VariantsOut", "VariantsRequest", "router", "variant_figures"]

router = APIRouter(prefix="/v1")


class VariantKind(StrEnum):
    """The variants, in the order they are computed and shown (ADR-0058)."""

    MAX_FILL = "max_fill"
    FAST_LOADING = "fast_loading"
    FEWEST_VEHICLES = "fewest_vehicles"


class SkipReason(StrEnum):
    """Why a variant was not computed."""

    NEEDS_TWO_VEHICLES = "needs_two_vehicles"
    TIME_LIMIT = "time_limit"


Count = Annotated[int, Field(ge=0)]
NonNegative = Annotated[float, Field(ge=0)]

#: The suffix of the stored plans of each variant (plan names are free text).
_SUFFIX: Final = {
    VariantKind.MAX_FILL: "max fill",
    VariantKind.FAST_LOADING: "fast loading",
    VariantKind.FEWEST_VEHICLES: "fewest vehicles",
}


# --- bodies and answers ------------------------------------------------------------------------


class VariantsRequest(BaseModel):
    """A stored load list to plan in several ways and compare (CA-05).

    ``vehicle_id`` is the vehicle of the single-vehicle variants; ``extra_vehicle_ids`` are
    offered, with it, to ``fewest_vehicles``. ``search_iterations`` applies to ``max_fill`` only.
    """

    model_config = ConfigDict(extra="forbid")

    name: Label
    load_list_id: uuid.UUID
    vehicle_id: uuid.UUID
    extra_vehicle_ids: Annotated[list[uuid.UUID], Field(max_length=MAX_FLEET_VEHICLES - 1)] = []
    seed: Annotated[int, Field(ge=0, le=2**63 - 1)] = 0
    search_iterations: Annotated[int, Field(ge=0, le=100_000)] = 0
    keep_together: KeepTogether = KeepTogether.STOP_AND_GROUP
    rule_sets: Annotated[list[RuleSetName], Field(min_length=1, max_length=20)] = list(
        DEFAULT_RULE_SETS
    )


class VariantPlanOut(BaseModel):
    """One stored plan of a variant, with its own status and figures."""

    plan_id: uuid.UUID
    vehicle_id: uuid.UUID
    vehicle_name: str
    status: PlanStatus
    figures: PlanFigures


class VariantFiguresOut(BaseModel):
    """The indicators of a variant: the same fields for every variant (CA-05, LO-03).

    Computed here from the checked plans, summed over the vehicles used.

    Attributes:
        vehicles_used: Vehicles with a plan.
        units_loaded: Units in a plan.
        units_total: Units of the whole list, pieces of lines never planned included.
        mandatory_left: Mandatory units in no plan.
        mass_kg: Loaded mass, upper ends of mass ranges (kg).
        payload_kg: Payload of the vehicles used (kg).
        volume_share: Loaded bounding boxes over the cargo space of the vehicles used (0 to 1).
        floor_share: Footprint of the units on the floor over the floor area (0 to 1).
        remaining_volume_cm3: Usable empty space reachable from an opening, summed over the
            vehicles (cm³); ``None`` when the validator does not confirm it for every vehicle.
            Space left in one vehicle cannot take goods of another.
        unusable_volume_cm3: Empty space that cannot be used, summed (cm³); ``None`` as above.
        remaining_weight_kg: Payload minus loaded mass, upper ends of mass ranges, and minus the
            movable bulkheads that take payload, summed (kg).
        axle_highest_share: Highest load over limit of any axle group, kingpin or coupling with
            the full load (departure state only); ``None`` when no support has a limit. The
            validator checks every state and the minimum loads.
        handling_runs: Article or orientation changes along the loading sequences, a proxy for
            the loading effort and never a time (see :func:`tlo_api.figures.handling_runs`).
    """

    vehicles_used: Count
    units_loaded: Count
    units_total: Count
    mandatory_left: Count
    mass_kg: NonNegative
    payload_kg: NonNegative
    volume_share: NonNegative
    floor_share: NonNegative
    remaining_volume_cm3: NonNegative | None
    unusable_volume_cm3: NonNegative | None
    remaining_weight_kg: float
    axle_highest_share: float | None
    handling_runs: Count


class LeftOverOut(BaseModel):
    """Units of one line and priority in no plan of the variant."""

    line_id: str
    designation: str
    priority: Priority
    pieces: int


class SkippedOut(BaseModel):
    """A variant that was not computed, and why."""

    kind: VariantKind
    reason: SkipReason


class VariantOut(BaseModel):
    """One variant: how it was computed, its stored plans and its indicators.

    A refused variant has no plans, figures or left-over units, only its ``problems``
    (``plan_refused``, ``plan_list_changed``, ``engine_refused``, ``vehicle_plan_refused`` or a
    split bookkeeping code); nothing of it was stored. ``same_as`` names an earlier variant with
    the same plans on the same fleet vehicles, which are stored once: the plans then record the
    earlier variant's settings, while ``parameters`` are this variant's own.
    """

    kind: VariantKind
    status: PlanStatus
    same_as: VariantKind | None
    parameters: list[Parameter]
    plans: list[VariantPlanOut]
    figures: VariantFiguresOut | None
    left_over: list[LeftOverOut]
    problems: list[str]


class VariantsOut(BaseModel):
    """The variants side by side, in the fixed order, and those not computed."""

    variants: list[VariantOut]
    skipped: list[SkippedOut]


# --- computing the figures ---------------------------------------------------------------------


@dataclass
class _Variant:
    """A computed variant before it is stored."""

    kind: VariantKind
    status: PlanStatus
    parameters: list[Parameter]
    checked: list[tuple[Checked, VehicleRecord]] = field(default_factory=list)
    left: list[ExpandedUnit] = field(default_factory=list)
    excluded: list[ExcludedLine] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


def _left_over(left: list[ExpandedUnit], excluded: list[ExcludedLine],
               order: dict[str, int]) -> list[LeftOverOut]:  # fmt: skip
    """Units in no plan per line in list order, then the lines never planned.

    ``order`` gives the position of each unit identifier in the stored list.
    """
    pieces: dict[str, LeftOverOut] = {}
    for unit in sorted(left, key=lambda u: order.get(u.id, len(order))):
        known = pieces.get(unit.line_id)
        if known is None:
            pieces[unit.line_id] = LeftOverOut(line_id=unit.line_id,
                                               designation=unit.article.designation,
                                               priority=unit.priority, pieces=1)  # fmt: skip
        else:
            known.pieces += 1
    out = list(pieces.values())
    out += [LeftOverOut(line_id=e.line_id, designation=e.designation, priority=e.priority,
                        pieces=e.quantity) for e in excluded]  # fmt: skip
    return out


def variant_figures(stored: list[PlanOut], left: list[LeftOverOut]) -> VariantFiguresOut:
    """The common indicators of a variant from its stored, checked plans (CA-05, ADR-0058).

    Args:
        stored: The plans of the variant as stored (figures and final indicators of each).
        left: The units of the list in no plan of the variant.

    Returns:
        The indicators, the same fields whatever the number of vehicles.
    """
    plans = [s.plan for s in stored]
    volumes = [_interior(p)[0] * _interior(p)[1] * _interior(p)[2] for p in plans]
    floors = [_interior(p)[0] * _interior(p)[1] for p in plans]
    indicators = [s.indicators for s in stored]
    confirmed = [i for i in indicators if i is not None]
    complete = len(confirmed) == len(indicators) and bool(indicators)
    shares = [a.load_kg / a.limit_kg for s in stored for a in s.figures.axles
              if a.limit_kg is not None and a.limit_kg > 0]  # fmt: skip
    mass = fsum(s.figures.mass_kg for s in stored)
    payload = fsum(s.figures.payload_kg for s in stored)
    loaded = sum(s.figures.units_loaded for s in stored)
    return VariantFiguresOut(
        vehicles_used=len(stored),
        units_loaded=loaded,
        units_total=loaded + sum(item.pieces for item in left),
        mandatory_left=sum(i.pieces for i in left if i.priority is Priority.MANDATORY),
        mass_kg=mass,
        payload_kg=payload,
        volume_share=(fsum(s.figures.volume_share * v for s, v in zip(stored, volumes, strict=True))
                      / fsum(volumes)) if volumes else 0.0,
        floor_share=(fsum(floor_share(p) * f for p, f in zip(plans, floors, strict=True))
                     / fsum(floors)) if floors else 0.0,
        remaining_volume_cm3=fsum(i.remaining_volume_cm3 for i in confirmed) if complete else None,
        unusable_volume_cm3=fsum(i.unusable_volume_cm3 for i in confirmed) if complete else None,
        remaining_weight_kg=payload - fsum(s.figures.payload_used_kg for s in stored),
        axle_highest_share=max(shares) if shares else None,
        handling_runs=sum(handling_runs(p) for p in plans),
    )  # fmt: skip


def _interior(plan: LoadPlan) -> tuple[float, float, float]:
    return plan.vehicle.interior.as_tuple()


def _same_plans(first: _Variant, second: _Variant) -> bool:
    """True when both variants hold the same fleet vehicles, placements and unplaced units.

    The fleet record is part of the key: two records with the same specification are different
    trucks, and a stored plan stays linked to its own (ADR-0058).
    """

    def key(variant: _Variant) -> list[tuple[str, str]]:
        return [(str(record.id),
                 c.plan.model_dump_json(include={"vehicle", "placements", "unplaced",
                                                 "excluded_lines"}))
                for c, record in variant.checked]  # fmt: skip

    return key(first) == key(second)


# --- the route ---------------------------------------------------------------------------------


@router.post("/variants", tags=["plans"], status_code=201, response_model=VariantsOut,
             summary="Compute and compare plan variants",
             responses={202: {"model": JobOut, **_JOB}})  # fmt: skip
async def variants(body: VariantsRequest, request: Request, principal: Creator) -> Any:
    """Plan a stored list for maximum fill, fast loading and fewest vehicles (CA-05, LO-03).

    Every variant is validated before any is stored; each accepted one is stored with its
    status and opens like any other plan. The answer gives the same indicators for each.
    """
    engine, planner = _engine(request), _planner(request)
    time_limit_s: float = request.app.state.split_limit_s
    budget_s: float = request.app.state.search_budget_s
    names = _rule_names(body.rule_sets)
    ids = [body.vehicle_id, *body.extra_vehicle_ids]
    if len(set(ids)) != len(ids):
        raise ApiError(422, "validation_error", "each vehicle may be offered once")

    def load() -> tuple[list[VehicleRecord], LoadListRecord]:
        with _repository(engine, principal) as repo:
            vehicles = [_vehicle(repo, principal, v) for v in ids]
            stored = _load_list(repo, principal, body.load_list_id)
        for record in vehicles:
            _may_store(principal, record.site_id, stored.customer_id)
        return vehicles, stored

    records, stored = await run_in_threadpool(load)
    load_list = stored.load_list
    main = records[0]
    # The main vehicle must have an opening in use; an extra vehicle without one only yields a
    # variant that loads nothing, like a fleet vehicle (ADR-0067).
    require_openings(load_list, main.vehicle)
    require_lashing_mode(load_list, request.app.state.lashing_mode)

    def single(kind: VariantKind, parameters: EngineParameters) -> _Variant:
        try:
            plan = planner.build(load_list, main.vehicle, rules, seed=body.seed, tractor=None,
                                 parameters=parameters,
                                 name=plan_name(body.name, _SUFFIX[kind]))  # fmt: skip
        except ValueError as error:
            refusals.append(error)
            return _Variant(kind, PlanStatus.REFUSED, [], problems=["engine_refused"])
        checked = check(with_rule_sets(plan, names), rules)
        # The left-over units are read from the plan's own list: it must be the stored one.
        if plan.load_list != load_list:
            return _Variant(kind, PlanStatus.REFUSED, [], problems=["plan_list_changed"])
        if checked.status is PlanStatus.REFUSED:
            return _Variant(kind, PlanStatus.REFUSED, [], problems=["plan_refused"])
        return _Variant(kind, checked.status, list(plan.provenance.parameters),
                        checked=[(checked, main)],
                        left=[plan.unit(u.unit_id) for u in plan.unplaced],
                        excluded=list(plan.excluded_lines))  # fmt: skip

    def fewest(left_s: float) -> _Variant:
        kind = VariantKind.FEWEST_VEHICLES
        named = load_list.model_copy(update={"name": plan_name(body.name, _SUFFIX[kind])})
        fleet = [FleetVehicle(id=str(r.id), vehicle=r.vehicle) for r in records]
        offered = {str(r.id): r for r in records}
        try:
            answer = planner.split(named, fleet, rules, seed=body.seed,
                                   objective=FleetObjective.VEHICLE_COUNT,
                                   keep_together=body.keep_together,
                                   time_limit_s=left_s)  # fmt: skip
        except ValueError as error:
            refusals.append(error)
            return _Variant(kind, PlanStatus.REFUSED, [], problems=["engine_refused"])
        problems, checked = check_split(named, answer, offered, name=named.name, names=names,
                                        rules=rules)  # fmt: skip
        if problems:
            return _Variant(kind, PlanStatus.REFUSED, [], problems=problems)
        missing = mandatory_left(named, answer)
        original = {u.id: u for u in named.expand()}
        parameters = [Parameter(name="keep_together", value=answer.keep_together.value),
                      Parameter(name="objective", value=answer.objective.value)]  # fmt: skip
        return _Variant(kind, split_status([c.status for _, _, c in checked], answer, missing),
                        parameters, checked=[(c, r) for _, r, c in checked],
                        left=[original[u.unit_id] for u in answer.unassigned])  # fmt: skip

    rules = rules_for(names)
    order = {u.id: i for i, u in enumerate(load_list.expand())}
    #: The engine's refusals of the data: when it refuses every variant, the caller has data to
    #: fix (409), as for a single plan.
    refusals: list[ValueError] = []

    def work() -> VariantsOut:
        deadline = time.monotonic() + time_limit_s
        computed: list[_Variant] = []
        skipped: list[SkippedOut] = []
        for kind in VariantKind:
            left_s = deadline - time.monotonic()
            if kind is VariantKind.FEWEST_VEHICLES and len(records) < 2:
                skipped.append(SkippedOut(kind=kind, reason=SkipReason.NEEDS_TWO_VEHICLES))
            elif left_s <= 0:
                skipped.append(SkippedOut(kind=kind, reason=SkipReason.TIME_LIMIT))
            elif kind is VariantKind.MAX_FILL:
                searched = body.search_iterations > 0
                computed.append(single(kind, EngineParameters(
                    objective=Objective.VOLUME, builder=Builder.BEST,
                    iterations=body.search_iterations,
                    time_budget_s=min(budget_s, left_s) if searched else None)))  # fmt: skip
            elif kind is VariantKind.FAST_LOADING:
                computed.append(single(kind, EngineParameters(
                    objective=Objective.VOLUME, builder=Builder.WALLS)))  # fmt: skip
            else:
                computed.append(fewest(left_s))
        if refusals and len(refusals) == len(computed):
            raise _engine_refused(refusals[0])
        # Everything was checked above; only now is anything stored.
        out: list[VariantOut] = []
        done: list[tuple[_Variant, list[PlanOut]]] = []
        for variant in computed:
            if variant.status is PlanStatus.REFUSED:
                out.append(VariantOut(kind=variant.kind, status=variant.status, same_as=None,
                                      parameters=[], plans=[], figures=None, left_over=[],
                                      problems=variant.problems))  # fmt: skip
                continue
            earlier = next(((v, s) for v, s in done if _same_plans(v, variant)), None)
            if earlier is None:
                plans = [_store(engine, principal, checked, vehicle=record,
                                load_list_id=body.load_list_id
                                if variant.kind is not VariantKind.FEWEST_VEHICLES else None,
                                customer_id=stored.customer_id)
                         for checked, record in variant.checked]  # fmt: skip
                done.append((variant, plans))
            else:
                plans = earlier[1]
            left = _left_over(variant.left, variant.excluded, order)
            out.append(VariantOut(
                kind=variant.kind, status=variant.status,
                same_as=earlier[0].kind if earlier is not None else None,
                parameters=variant.parameters,
                plans=[VariantPlanOut(plan_id=p.id, vehicle_id=record.id,
                                      vehicle_name=record.vehicle.name, status=p.status,
                                      figures=p.figures)
                       for p, (_, record) in zip(plans, variant.checked, strict=True)],
                figures=variant_figures(plans, left), left_over=left, problems=[]))  # fmt: skip
        return VariantsOut(variants=out, skipped=skipped)

    return await _answer(request, principal, work, 201)
