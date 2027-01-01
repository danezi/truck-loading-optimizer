"""Split a stored load list over several fleet vehicles (plan step P2.27; CA-03, LO-03).

``POST /v1/splits`` asks the engine (:meth:`~tlo_api.planning.Planner.split`, ADR-0057) to
assign the list to as few of the offered vehicles as it can, or the cheapest set when a cost is
given for every one, then:

- **Bookkeeping is checked here, not trusted.** Every unit of the list must be in exactly one
  vehicle or reported unassigned, each vehicle unit must be the original item in all but its
  identifier, each vehicle list must keep the stops (delivery order), every vehicle must be one
  that was offered and be used once, and the mandatory units left over are counted here.
  When any of this fails, nothing is stored and the split is ``refused`` (the engine port is not
  trusted, ADR-0030).
- **Every vehicle plan is validated before any is stored.** Each goes through the independent
  validator; when one is refused, nothing is stored and the split is ``refused``. Otherwise each
  plan is stored with its own status, so that it opens like any other plan. A vehicle plan is
  stored without a load list: it holds part of the list, and computing it again from the whole
  list would load what other vehicles carry.
- **The split has a status.** ``refused`` as above; ``incomplete`` when a mandatory unit is in
  no vehicle, a vehicle plan is incomplete or the computation stopped at its budget or time
  limit; ``validated`` otherwise. A split is never shown as complete otherwise (ADR-0057).
- **Long computations** answer 202 with a job, as every plan computation does, and stop at
  ``TLO_PLAN_SPLIT_LIMIT_S`` (T17).
"""

from __future__ import annotations

import uuid
from collections import Counter
from math import isfinite
from typing import Annotated, Any, Final

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field, field_validator
from tlo_domain.base import Label
from tlo_domain.load_list import LoadList, Priority
from tlo_domain.plan import UnplacedReason
from tlo_domain.rules import RuleSet
from tlo_engine.fleet import (
    MAX_FLEET_VEHICLES,
    FleetObjective,
    FleetSplit,
    FleetVehicle,
    KeepTogether,
    UnassignedReason,
    VehicleLoad,
)

from tlo_api.db.repository import LoadListRecord, VehicleRecord
from tlo_api.errors import ApiError
from tlo_api.figures import PlanFigures, plan_figures
from tlo_api.planning import (
    DEFAULT_RULE_SETS,
    Checked,
    PlanStatus,
    check,
    require_lashing_mode,
    rules_for,
    with_rule_sets,
)
from tlo_api.plans import (
    _JOB,
    Creator,
    JobOut,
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

__all__ = [
    "SplitOut",
    "SplitRequest",
    "check_split",
    "mandatory_left",
    "plan_name",
    "router",
    "split_problems",
    "split_status",
]

router = APIRouter(prefix="/v1")

#: Longest plan name (the domain's label length).
_NAME_LENGTH: Final = 120

#: Largest cost of one vehicle use (any currency): a bound for the input, not a business rule.
_MAX_COST: Final = 1e9


# --- bodies and answers ------------------------------------------------------------------------


class SplitVehicleIn(BaseModel):
    """A fleet vehicle offered to the split, with its cost of use if known."""

    model_config = ConfigDict(extra="forbid")

    vehicle_id: uuid.UUID
    cost: Annotated[float, Field(ge=0, le=_MAX_COST)] | None = None

    @field_validator("cost")
    @classmethod
    def _finite(cls, value: float | None) -> float | None:
        if value is not None and not isfinite(value):
            raise ValueError("the cost must be a finite number")
        return value


class SplitRequest(BaseModel):
    """A stored load list to split over some fleet vehicles (CA-03).

    ``objective`` ``null`` means the cost when every vehicle has one, else the vehicle count; a
    cost for some vehicles but not all is refused (never guessed).
    """

    model_config = ConfigDict(extra="forbid")

    name: Label
    load_list_id: uuid.UUID
    vehicles: Annotated[list[SplitVehicleIn], Field(min_length=1, max_length=MAX_FLEET_VEHICLES)]
    seed: Annotated[int, Field(ge=0, le=2**63 - 1)] = 0
    objective: FleetObjective | None = None
    keep_together: KeepTogether = KeepTogether.STOP_AND_GROUP
    rule_sets: Annotated[list[RuleSetName], Field(min_length=1, max_length=20)] = list(
        DEFAULT_RULE_SETS
    )


class SplitVehicleOut(BaseModel):
    """One vehicle of the split: its stored plan, status and figures.

    The figures say what it takes and the room left: ``1 - figures.volume_share`` of the space,
    ``payload_kg - mass_kg`` of the payload.
    """

    plan_id: uuid.UUID
    vehicle_id: uuid.UUID
    vehicle_name: str
    status: PlanStatus
    figures: PlanFigures
    cost: float | None


class UnassignedOut(BaseModel):
    """A unit no vehicle carries, with why (OP-06)."""

    unit_id: str
    line_id: str
    designation: str
    priority: Priority
    reason: UnassignedReason
    engine_reason: UnplacedReason | None
    detail: str | None


class BlockSplitOut(BaseModel):
    """A stop, group or line carried by more than one vehicle (delivered more than once)."""

    stop_id: str | None
    group: str | None
    line_id: str | None
    vehicle_ids: list[uuid.UUID]


class SplitOut(BaseModel):
    """The split: the vehicles side by side, what is left and what was cut (CA-03, LO-03).

    ``problems`` names the checks the engine's answer failed (``vehicle_plan_refused`` when the
    validator refused a vehicle plan); the split is then ``refused``, nothing is stored and
    nothing else of the answer is passed on.
    """

    status: PlanStatus
    objective: FleetObjective
    keep_together: KeepTogether
    vehicles: list[SplitVehicleOut]
    unassigned: list[UnassignedOut]
    splits: list[BlockSplitOut]
    mandatory_unassigned: int
    budget_reached: bool
    total_cost: float | None
    problems: list[str]


# --- the independent bookkeeping check ---------------------------------------------------------


#: The checked vehicle plans of a split: the engine's load, the fleet vehicle and the verdict.
_Checks = list[tuple[VehicleLoad, VehicleRecord, Checked]]


def mandatory_left(load_list: LoadList, split: FleetSplit) -> int:
    """Mandatory units of the list the split leaves in no vehicle, counted here (not trusted)."""
    original = {u.id: u for u in load_list.expand()}
    left = [original[u.unit_id] for u in split.unassigned if u.unit_id in original]
    return sum(1 for unit in left if unit.priority is Priority.MANDATORY)


def split_problems(load_list: LoadList, split: FleetSplit,
                   offered: dict[str, VehicleRecord]) -> list[str]:  # fmt: skip
    """What is wrong with the bookkeeping of an engine's split (empty when it holds).

    Written here, apart from the engine, so that a faulty engine cannot hide a lost, doubled or
    mixed-up unit, nor change what the validator checks a vehicle plan against (CLAUDE.md 2.2,
    ADR-0057).

    Returns:
        Sorted codes: ``unit_partition`` (a unit not exactly once in a vehicle or unassigned),
        ``unit_identity`` (a vehicle unit that differs from the original item in anything but
        its identifier), ``vehicle_list_changed`` (a vehicle list with other stops, e.g. another
        delivery order), ``vehicle_plan_incomplete`` (a vehicle plan leaving a unit or a line
        out, or a map of another length), ``vehicle_not_offered`` (a vehicle, also in a cut
        block, not offered or not the stored one), ``vehicle_used_twice``, ``mandatory_count``
        (the engine's count of mandatory units left over is not the real one).
    """
    found: set[str] = set()
    original = {u.id: u for u in load_list.expand()}
    seen = Counter(u for load in split.loads for u in load.source_unit_ids)
    seen.update(u.unit_id for u in split.unassigned)
    if seen != Counter(list(original)):
        found.add("unit_partition")
    used = [load.fleet_id for load in split.loads]
    if len(set(used)) != len(used):
        found.add("vehicle_used_twice")
    if split.mandatory_unassigned != mandatory_left(load_list, split):
        found.add("mandatory_count")
    for block in split.splits:
        if any(v.split("#")[0] not in offered for v in block.vehicle_ids):
            found.add("vehicle_not_offered")
    for load in split.loads:
        record = offered.get(load.fleet_id)
        if record is None or load.plan.vehicle != record.vehicle or load.plan.tractor is not None:
            found.add("vehicle_not_offered")
        # The stops, the openings in use and the fork reach are validator inputs (ADR-0067,
        # ADR-0068): an engine must not widen them for one vehicle.
        if (load.plan.load_list.stops != load_list.stops
                or load.plan.load_list.loading_openings != load_list.loading_openings
                or load.plan.load_list.fork_side_reach_cm
                != load_list.fork_side_reach_cm):  # fmt: skip
            found.add("vehicle_list_changed")
        own = load.plan.load_list.expand()
        if (load.plan.unplaced or load.plan.excluded_lines
                or len(own) != len(load.source_unit_ids)):  # fmt: skip
            found.add("vehicle_plan_incomplete")
        for unit, source in zip(own, load.source_unit_ids, strict=False):
            first = original.get(source)
            if first is None or unit.model_dump(exclude={"id"}) != first.model_dump(exclude={"id"}):
                found.add("unit_identity")
    return sorted(found)


def plan_name(split_name: str, vehicle_name: str) -> str:
    """``"<split> - <vehicle>"``, shortened to the 120 characters of a plan name."""
    suffix = f" - {vehicle_name}"
    room = _NAME_LENGTH - len(suffix)
    if room < 1:
        return vehicle_name[:_NAME_LENGTH]
    return split_name[:room].rstrip() + suffix


def check_split(
    load_list: LoadList,
    answer: FleetSplit,
    offered: dict[str, VehicleRecord],
    *,
    name: str,
    names: tuple[str, ...],
    rules: RuleSet,
) -> tuple[list[str], _Checks]:
    """Check an engine's split and validate every vehicle plan, storing nothing (ADR-0057).

    Args:
        load_list: The list that was split.
        answer: The engine's split.
        offered: The offered fleet vehicles by their identifier in the split.
        name: The name of the split; each plan is named ``"<name> - <vehicle>"``.
        names: The rule sets the plans are checked with.
        rules: Those rule sets, merged.

    Returns:
        The problem codes (see :func:`split_problems`, plus ``vehicle_plan_refused`` when the
        validator refused a vehicle plan) and the checked vehicle plans. The caller stores
        nothing when there is a problem: every plan is checked before any is stored.
    """
    problems = split_problems(load_list, answer, offered)
    checked: _Checks = []
    if problems:
        return problems, checked
    for load in answer.loads:
        record = offered[load.fleet_id]
        named = load.plan.model_copy(update={"name": plan_name(name, record.vehicle.name)})
        checked.append((load, record, check(with_rule_sets(named, names), rules)))
    if any(plan.status is PlanStatus.REFUSED for _, _, plan in checked):
        return ["vehicle_plan_refused"], checked
    return [], checked


def split_status(statuses: list[PlanStatus], split: FleetSplit, missing: int) -> PlanStatus:
    """``incomplete`` when a plan is, a mandatory unit is left over or the split was stopped."""
    if PlanStatus.INCOMPLETE in statuses or missing or split.budget_reached or not split.loads:
        return PlanStatus.INCOMPLETE
    return PlanStatus.VALIDATED


def _unassigned(load_list: LoadList, split: FleetSplit) -> list[UnassignedOut]:
    by_id = {u.id: u for u in load_list.expand()}
    return [UnassignedOut(unit_id=u.unit_id, line_id=by_id[u.unit_id].line_id,
                          designation=by_id[u.unit_id].article.designation,
                          priority=by_id[u.unit_id].priority, reason=u.reason,
                          engine_reason=u.engine_reason, detail=u.detail)
            for u in split.unassigned if u.unit_id in by_id]  # fmt: skip


# --- the route ---------------------------------------------------------------------------------


@router.post("/splits", tags=["plans"], status_code=201, response_model=SplitOut,
             summary="Split a load list over several vehicles",
             responses={202: {"model": JobOut, **_JOB}})  # fmt: skip
async def split(body: SplitRequest, request: Request, principal: Creator) -> Any:
    """Assign a stored list to the fewest (or cheapest) offered vehicles and plan each (CA-03).

    Every vehicle plan is validated and stored with its status; the answer lists them side by
    side with what no vehicle takes and the stops or groups cut over several vehicles.
    """
    engine, planner = _engine(request), _planner(request)
    time_limit_s: float = request.app.state.split_limit_s
    names = _rule_names(body.rule_sets)
    ids = [v.vehicle_id for v in body.vehicles]
    if len(set(ids)) != len(ids):
        raise ApiError(422, "validation_error", "each vehicle may be offered once")
    costs = [v.cost is not None for v in body.vehicles]
    if any(costs) and not all(costs):
        raise ApiError(422, "validation_error", "give a cost for every vehicle or for none")
    if body.objective is FleetObjective.COST and not all(costs):
        raise ApiError(422, "validation_error", "the cost objective needs a cost for every vehicle")

    def load() -> tuple[list[VehicleRecord], LoadListRecord]:
        with _repository(engine, principal) as repo:
            vehicles = [_vehicle(repo, principal, v) for v in ids]
            stored = _load_list(repo, principal, body.load_list_id)
        for record in vehicles:
            _may_store(principal, record.site_id, stored.customer_id)
        return vehicles, stored

    records, stored = await run_in_threadpool(load)
    load_list = stored.load_list.model_copy(update={"name": body.name})
    require_lashing_mode(load_list, request.app.state.lashing_mode)
    offered = {str(r.id): r for r in records}
    fleet = [FleetVehicle(id=str(r.id), vehicle=r.vehicle, cost=v.cost)
             for r, v in zip(records, body.vehicles, strict=True)]  # fmt: skip

    def work() -> SplitOut:
        rules = rules_for(names)
        try:
            answer = planner.split(load_list, fleet, rules, seed=body.seed,
                                   objective=body.objective, keep_together=body.keep_together,
                                   time_limit_s=time_limit_s)  # fmt: skip
        except ValueError as error:
            raise _engine_refused(error) from None
        # Every plan is checked before any is stored: a refused plan stores nothing.
        problems, checked = check_split(load_list, answer, offered, name=body.name, names=names,
                                        rules=rules)  # fmt: skip
        if problems:
            # Nothing of an answer that failed its check is passed on (CLAUDE.md 2.2).
            return SplitOut(status=PlanStatus.REFUSED, objective=answer.objective,
                            keep_together=answer.keep_together, vehicles=[], unassigned=[],
                            splits=[], mandatory_unassigned=0, budget_reached=False,
                            total_cost=None, problems=problems)  # fmt: skip
        vehicles: list[SplitVehicleOut] = []
        for load, record, plan in checked:
            stored_plan = _store(engine, principal, plan, vehicle=record, load_list_id=None,
                                 customer_id=stored.customer_id)  # fmt: skip
            vehicles.append(SplitVehicleOut(
                plan_id=stored_plan.id, vehicle_id=record.id, vehicle_name=record.vehicle.name,
                status=plan.status, figures=plan_figures(plan), cost=load.cost))  # fmt: skip
        missing = mandatory_left(load_list, answer)
        return SplitOut(
            status=split_status([v.status for v in vehicles], answer, missing),
            objective=answer.objective,
            keep_together=answer.keep_together,
            vehicles=vehicles,
            unassigned=_unassigned(load_list, answer),
            splits=[BlockSplitOut(stop_id=s.stop_id, group=s.group, line_id=s.line_id,
                                  vehicle_ids=[offered[v.split("#")[0]].id for v in s.vehicle_ids])
                    for s in answer.splits],
            mandatory_unassigned=missing,
            budget_reached=answer.budget_reached,
            total_cost=answer.total_cost,
            problems=[],
        )  # fmt: skip

    return await _answer(request, principal, work, 201)
