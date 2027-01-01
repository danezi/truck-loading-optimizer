"""Plan routes under ``/v1``: compute, validate, recompute, fill and rental (ADR-0030).

Requirements CA-01, CA-07, OP-03, OP-07, QL-02, LI-06, RP-01 to RP-03, LO-02.

- **Every plan is validated.** A plan comes from the engine (:class:`~tlo_api.planning.Planner`)
  and goes through the independent validator before anything is stored or shown. A plan with
  an error is stored and answered as ``refused`` with the findings, never as ``validated``.
  Fill suggestions, what-still-fits answers, proposals and rental options whose plan the
  validator refuses are left out and counted (CLAUDE.md 2.2).
- **Long computations.** Each computation runs on the worker pool (:class:`~tlo_api.planning.Jobs`).
  The request waits up to ``plan_wait_s``; a longer one answers 202 with a job to poll at
  ``GET /v1/plan-jobs/{id}``.
- **Recalculation (CA-07, LI-06).** After the list changed, ``recompute`` keeps every placement
  that still holds and places the rest (``incremental``, the default), or computes anew
  (``full``). Either gives a new stored plan; the old one stays for history.
- **Roles and sites.** Planners and administrators compute; dock managers, loaders, QHSE and
  drivers read too. A plan is reached through its vehicle's site: a role on that site or on
  every site. A plan the caller cannot read answers 404; a readable one it may not change, 403.
  The fill routes need the right to change the plan (they cost a computation). A job is read
  by the account that started it only.
"""

from __future__ import annotations

import dataclasses
import uuid
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Annotated, Any, Final, Literal

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy import Engine
from tlo_domain.base import Label
from tlo_domain.catalog import LicenceCategory
from tlo_domain.load_list import LoadLine, LoadList, Priority
from tlo_domain.plan import LoadPlan, UnplacedUnit, Violation
from tlo_domain.rotation import Rotation
from tlo_domain.vehicle import Vehicle
from tlo_engine import EngineParameters, Objective
from tlo_engine.fill import Suggestion
from tlo_engine.rental import Candidate, RentalOption

from tlo_api.auth.deps import Requires
from tlo_api.auth.principal import ANY_CUSTOMER, Principal, Role, Scope, visibility
from tlo_api.control import FinalIndicatorsOut, FreeSpacesOut, final_indicators, free_spaces
from tlo_api.db.repository import (
    LoadListRecord,
    NotFoundError,
    PlanRecord,
    Repository,
    VehicleRecord,
)
from tlo_api.db.session import tenant_session
from tlo_api.documents.content import NotDocumentableError, plan_document
from tlo_api.documents.pdf import DocumentLayoutError, render_pdf
from tlo_api.documents.texts import Language
from tlo_api.errors import ApiError, ErrorBody
from tlo_api.figures import PlanFigures, plan_figures
from tlo_api.instructions import InstructionsOut, loading_instructions
from tlo_api.paging import Cursor, Limit, Offset, page, start
from tlo_api.planning import (
    DEFAULT_RULE_SETS,
    Checked,
    Jobs,
    JobState,
    Planner,
    PlanStatus,
    bulkhead_problem,
    check,
    pinned_bulkheads,
    reference,
    require_bulkheads,
    require_lashing_mode,
    require_openings,
    rules_for,
    rules_of,
    with_rule_sets,
)
from tlo_api.webhooks.events import EventType, emit

__all__ = ["READ_ROLES", "WRITE_ROLES", "router"]

#: Roles that read plans (to load, check, drive).
READ_ROLES: Final = frozenset({Role.PLANNER, Role.DOCK_MANAGER, Role.LOADER, Role.QHSE,
                               Role.DRIVER, Role.ADMIN})  # fmt: skip
#: Roles that compute and change plans.
WRITE_ROLES: Final = frozenset({Role.PLANNER, Role.ADMIN})

router = APIRouter(prefix="/v1")
# API keys reach these routes with the scope of their resource (ADR-0051).
Reader = Annotated[Principal, Depends(Requires(*READ_ROLES, scope=Scope.PLANS_READ))]
Writer = Annotated[Principal, Depends(Requires(*WRITE_ROLES, scope=Scope.PLANS_WRITE))]
# Routes that store a plan answer a repeated Idempotency-Key once (ADR-0052).
Creator = Annotated[Principal, Depends(Requires(*WRITE_ROLES, scope=Scope.PLANS_WRITE,
                                                idempotent=True))]  # fmt: skip
RuleSetName = Annotated[str, Field(min_length=1, max_length=64)]
#: A bulkhead's front face x (cm); the vehicle's own range is checked against the vehicle.
BulkheadX = Annotated[float, Field(ge=0, le=100_000, allow_inf_nan=False)]

_JOB: Final = {"description": "Still computing: poll the job"}
#: A suggested position and the one in the plan the validator checked must agree (cm).
_POSITION_TOLERANCE_CM: Final = 1e-6


# --- bodies and answers ------------------------------------------------------------------------


class PlanRequest(BaseModel):
    """A plan to compute for a stored load list in a fleet vehicle (CA-01)."""

    model_config = ConfigDict(extra="forbid")

    name: Label
    load_list_id: uuid.UUID
    vehicle_id: uuid.UUID
    seed: Annotated[int, Field(ge=0, le=2**63 - 1)] = 0
    objective: Objective = Objective.VOLUME
    search_iterations: Annotated[int, Field(ge=0, le=100_000)] = 0
    rule_sets: Annotated[list[RuleSetName], Field(min_length=1, max_length=20)] = list(
        DEFAULT_RULE_SETS
    )
    # Front face x of each movable bulkhead (cm), front to back, when the dispatcher has
    # already set them (TE-02, ADR-0062 option L1); None lets the engine choose.
    # An empty list is refused by the schema: leave the field out to let the engine choose.
    bulkhead_positions_cm: Annotated[list[BulkheadX], Field(min_length=1, max_length=20)] | None = (
        None
    )


class PlanOut(BaseModel):
    """A stored plan, its validation status, key figures and the validator's findings.

    ``outdated`` is true when a fresh check no longer gives the stored status: the plan is then
    ``refused``, possibly without an error finding, until it is computed again.
    ``instructions`` holds the loading steps (SI-03); it is ``None`` for a refused plan, which is
    never a loading instruction (CLAUDE.md 2.2). ``indicators`` holds the final indicators of
    the control view (CF-06): ``None`` for a refused plan, without a rule set, or when the
    validator does not confirm them.
    """

    id: uuid.UUID
    status: PlanStatus
    outdated: bool = False
    plan: LoadPlan
    figures: PlanFigures
    validation: list[Violation]
    instructions: InstructionsOut | None
    indicators: FinalIndicatorsOut | None = None


class PlanSummaryOut(BaseModel):
    """A plan in a listing.

    ``unplaced`` counts the units left out and the pieces of lines that could not be planned, so
    ``placed + unplaced`` is ``figures.units_total`` of the plan.
    """

    id: uuid.UUID
    name: str
    status: str
    vehicle_id: uuid.UUID | None
    load_list_id: uuid.UUID | None
    placed: int
    unplaced: int
    #: The customer the plan was computed for (copied from its load list; ADR-0056).
    customer_id: uuid.UUID | None = None


class JobOut(BaseModel):
    """A computation running in the background, or its result."""

    id: uuid.UUID
    state: JobState
    result: dict[str, Any] | list[Any] | None = None
    error: ErrorBody | None = None


class Recompute(BaseModel):
    """How to recompute after the load list changed (CA-07)."""

    model_config = ConfigDict(extra="forbid")

    mode: Literal["incremental", "full"] = "incremental"


class ItemRef(BaseModel):
    """An unplaced unit of the plan, or a new line of quantity 1."""

    model_config = ConfigDict(extra="forbid")

    unit_id: Annotated[str, Field(min_length=3, max_length=300)] | None = None
    line: LoadLine | None = None

    @model_validator(mode="after")
    def _one(self) -> ItemRef:
        if (self.unit_id is None) == (self.line is None):
            raise ValueError("give either unit_id or line")
        return self

    def item(self) -> LoadLine | str:
        """The engine's item."""
        return self.line if self.line is not None else str(self.unit_id)


class SuggestionsRequest(BaseModel):
    """Where can one more item go (RP-01)."""

    model_config = ConfigDict(extra="forbid")

    item: ItemRef
    limit: Annotated[int, Field(ge=1, le=5)] = 3


class SuggestionOut(BaseModel):
    """A position the engine checked and the validator accepted (cm)."""

    rank: int
    x_cm: float
    y_cm: float
    z_cm: float
    rotation: Rotation
    size_cm: tuple[float, float, float]
    hops: int


class SuggestionsOut(BaseModel):
    """Validated positions; ``refused`` counts those the validator turned down."""

    suggestions: list[SuggestionOut]
    reason: str | None
    refused: int


class AddRequest(BaseModel):
    """Load the item at the suggestion of this rank (computed again, never trusted)."""

    model_config = ConfigDict(extra="forbid")

    item: ItemRef
    rank: Annotated[int, Field(ge=1, le=5)] = 1


class WhatFitsRequest(BaseModel):
    """Which of these items still fit, each on its own (RP-02)."""

    model_config = ConfigDict(extra="forbid")

    items: Annotated[list[ItemRef], Field(min_length=1, max_length=20)]


class FitOut(BaseModel):
    """An item's best validated position, or why it has none."""

    item: str
    suggestion: SuggestionOut | None
    reason: str | None


class ChangesRequest(BaseModel):
    """Small changes that make room for an item (RP-03)."""

    model_config = ConfigDict(extra="forbid")

    item: ItemRef
    vehicle_ids: Annotated[list[uuid.UUID], Field(max_length=10)] = []


class ProposalOut(BaseModel):
    """A validated proposal, stored as a new plan."""

    kind: str
    plan_id: uuid.UUID
    moved_units: list[str]
    vehicle_id: uuid.UUID | None


class ChangesOut(BaseModel):
    """Validated proposals; ``refused`` counts those the validator turned down."""

    proposals: list[ProposalOut]
    reason: str | None
    refused: int


class RentalRequest(BaseModel):
    """Which of these vehicles takes the list, smallest first (LO-02)."""

    model_config = ConfigDict(extra="forbid")

    load_list_id: uuid.UUID
    vehicle_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=20)]
    licences: Annotated[list[LicenceCategory], Field(max_length=10)] = [LicenceCategory.B]
    seed: Annotated[int, Field(ge=0, le=2**63 - 1)] = 0
    rule_sets: Annotated[list[RuleSetName], Field(min_length=1, max_length=20)] = list(
        DEFAULT_RULE_SETS
    )


class CheckedPlanOut(BaseModel):
    """A plan of a rental option with its validation (not stored)."""

    status: PlanStatus
    plan: LoadPlan
    validation: list[Violation]


class OptionOut(BaseModel):
    """A vehicle and its plans, one per trip."""

    vehicle_id: uuid.UUID
    plans: list[CheckedPlanOut]
    fill_rates: list[float]
    licence: LicenceCategory | None
    licence_warning: bool


class DoorCheckOut(BaseModel):
    """A unit that does not simply pass a vehicle's doors."""

    vehicle_id: uuid.UUID
    unit_id: str
    status: str


class RefusedOut(BaseModel):
    """A vehicle whose plan the validator refused: left out of the answer."""

    vehicle_id: uuid.UUID
    validation: list[Violation]


class RentalOut(BaseModel):
    """The rental answer; the validator accepted every plan in it (P1.30 acceptance criterion).

    A trip of ``two_trips`` is ``incomplete`` (it leaves the other trip's units out); both
    trips together load every mandatory unit.
    """

    recommended: OptionOut | None
    drivable: OptionOut | None
    two_trips: OptionOut | None
    door_checks: list[DoorCheckOut]
    refused: list[RefusedOut]


# --- helpers -----------------------------------------------------------------------------------


def _engine(request: Request) -> Engine:
    engine: Engine | None = getattr(request.app.state, "engine", None)
    if engine is None:
        raise ApiError(503, "service_unavailable", "the database is not configured")
    return engine


@contextmanager
def _repository(engine: Engine, principal: Principal) -> Iterator[Repository]:
    """A repository in a tenant session of the principal; commits on success."""
    with tenant_session(engine, principal.tenant_id, principal.actor) as session:
        yield Repository(session, principal.tenant_id)


def _not_found(what: str) -> ApiError:
    return ApiError(404, "not_found", f"no such {what}")


def _forbidden() -> ApiError:
    return ApiError(403, "forbidden", "your role does not cover this site or customer")


def _plan(repo: Repository, principal: Principal, plan_id: uuid.UUID, *,
          write: bool) -> PlanRecord:  # fmt: skip
    """A plan the principal may read (404 otherwise) and, with ``write``, change (403).

    One grant must cover both the vehicle's site and the plan's customer (SE-02, ADR-0056).
    """
    try:
        record = repo.plan_record(plan_id)
    except NotFoundError:
        raise _not_found("plan") from None
    if not principal.has(READ_ROLES, record.site_id, record.customer_id):
        raise _not_found("plan")
    if write and not principal.has(WRITE_ROLES, record.site_id, record.customer_id):
        raise _forbidden()
    return record


def _may_store(principal: Principal, site_id: uuid.UUID | None,
               customer_id: uuid.UUID | None) -> None:  # fmt: skip
    """Refuse (403) to store a plan the principal could not change afterwards.

    Checked before the work starts and again when storing: a person restricted to a customer
    never stores a plan of another customer or of none (ADR-0056).
    """
    if not principal.has(WRITE_ROLES, site_id, customer_id):
        raise _forbidden()


def _load_plan(engine: Engine, principal: Principal, plan_id: uuid.UUID) -> PlanRecord:
    """A plan the principal may change (every fill route runs work at its cost: T17)."""
    with _repository(engine, principal) as repo:
        return _plan(repo, principal, plan_id, write=True)


def _vehicle(repo: Repository, principal: Principal, vehicle_id: uuid.UUID) -> VehicleRecord:
    """An active vehicle the principal may plan with (404 if unreadable, 403, 409 archived)."""
    try:
        record = repo.vehicle_record(vehicle_id)
    except NotFoundError:
        raise _not_found("vehicle") from None
    # A vehicle is the tenant's, not a customer's: any grant on its site counts here; the
    # customer of the plan is checked with the site in one grant by _may_store.
    if not principal.has(READ_ROLES | {Role.DATA_MANAGER}, record.site_id, ANY_CUSTOMER):
        raise _not_found("vehicle")
    if not principal.has(WRITE_ROLES, record.site_id, ANY_CUSTOMER):
        raise _forbidden()
    if record.vehicle.archived:
        raise ApiError(409, "conflict", "the vehicle is archived")
    return record


def _load_list(repo: Repository, principal: Principal, load_list_id: uuid.UUID
               ) -> LoadListRecord:  # fmt: skip
    """A load list the principal may plan with (404 otherwise).

    Only a grant of a planning role counts, with the list's customer in the same grant: a
    loader's grant for another customer never opens that customer's lists (ADR-0056).
    """
    try:
        record = repo.load_list_record(load_list_id)
    except NotFoundError:
        raise _not_found("load list") from None
    if not principal.has(WRITE_ROLES, None, record.customer_id):
        raise _not_found("load list")
    return record


def _rule_names(names: list[str]) -> tuple[str, ...]:
    """Validated rule set names, sorted and unique (the combination does not depend on order)."""
    known = reference().rule_sets
    unknown = sorted({n for n in names if n not in known})
    if unknown:
        raise ApiError(422, "validation_error", f"unknown rule sets: {', '.join(unknown)}")
    return tuple(sorted(set(names)))


def _store(engine: Engine, principal: Principal, checked: Checked, *,
           vehicle: VehicleRecord | PlanRecord, load_list_id: uuid.UUID | None,
           customer_id: uuid.UUID | None) -> PlanOut:  # fmt: skip
    """Store a validated or refused plan with its status (audited) and answer it.

    ``vehicle`` is the fleet vehicle (or the plan whose vehicle is kept); ``customer_id`` the
    customer of the load list or of the plan it derives from (ADR-0056). The principal must be
    able to change the stored plan (403 otherwise).

    The ``plan.ready`` webhook event is written in the same transaction (ADR-0053): it is
    sent if and only if the plan is stored. It names the plan and its verdict, nothing more.
    """
    _may_store(principal, vehicle.site_id, customer_id)
    vehicle_id = vehicle.id if isinstance(vehicle, VehicleRecord) else vehicle.vehicle_id
    with _repository(engine, principal) as repo:
        plan_id = repo.add_plan(checked.plan, vehicle_id=vehicle_id, load_list_id=load_list_id,
                                customer_id=customer_id)  # fmt: skip
        repo.set_plan_status(plan_id, checked.status.value)
        emit(repo.session, principal.tenant_id, EventType.PLAN_READY, {
            "plan_id": str(plan_id), "status": checked.status.value,
            "vehicle_id": str(vehicle_id) if vehicle_id else None,
            "load_list_id": str(load_list_id) if load_list_id else None})  # fmt: skip
    return PlanOut(id=plan_id, status=checked.status, plan=checked.plan,
                   figures=plan_figures(checked), validation=list(checked.findings),
                   instructions=loading_instructions(checked),
                   indicators=final_indicators(checked))  # fmt: skip


def suggestion_out(s: Suggestion) -> SuggestionOut:
    """The answer form of an engine suggestion (also used by the web fixture tool)."""
    x, y, z = s.position
    return SuggestionOut(rank=s.rank, x_cm=x, y_cm=y, z_cm=z, rotation=s.rotation,
                         size_cm=s.size, hops=s.hops)  # fmt: skip


def _engine_refused(error: ValueError) -> ApiError:
    """An engine refusal of the request (an invalid item, a vehicle without axle data).

    The engine's own messages name the item or the missing data; a validation error inside the
    engine is not passed on (it carries input values and library links).
    """
    if isinstance(error, ValidationError):
        return ApiError(409, "conflict", "the engine cannot use these data")
    return ApiError(409, "conflict", str(error)[:500])


async def _answer(request: Request, principal: Principal,
                  work: Callable[[], BaseModel | list[FitOut]],
                  status_code: int = 200) -> Any:  # fmt: skip
    """Run ``work`` on the worker pool; its result, or 202 with the job if it takes longer."""
    jobs: Jobs = request.app.state.jobs
    wait_s: float = request.app.state.plan_wait_s

    def run() -> dict[str, Any] | list[Any]:
        result = work()
        if isinstance(result, list):
            return [r.model_dump(mode="json") for r in result]
        return result.model_dump(mode="json")

    job_id, result = await jobs.run(principal.tenant_id, principal.subject_id, run, wait_s)
    if result is None:
        return JSONResponse(status_code=202, content=JobOut(id=job_id, state=JobState.RUNNING)
                            .model_dump(mode="json"))  # fmt: skip
    return JSONResponse(status_code=status_code, content=result)


def _planner(request: Request) -> Planner:
    planner: Planner = request.app.state.planner
    return planner


# --- plans -------------------------------------------------------------------------------------


@router.post("/plans", tags=["plans"], summary="Compute a plan", status_code=201,
             response_model=PlanOut, responses={202: {"model": JobOut, **_JOB}})  # fmt: skip
async def compute(body: PlanRequest, request: Request, principal: Creator) -> Any:
    """Compute a plan for a stored load list in a fleet vehicle, then validate it (CA-01, OP-07).

    The plan is stored with its status: ``validated`` or ``refused`` (never shown as valid).
    """
    engine, planner = _engine(request), _planner(request)
    names = _rule_names(body.rule_sets)

    def load() -> tuple[VehicleRecord, LoadListRecord]:
        with _repository(engine, principal) as repo:
            vehicle = _vehicle(repo, principal, body.vehicle_id)
            stored = _load_list(repo, principal, body.load_list_id)
        _may_store(principal, vehicle.site_id, stored.customer_id)
        return vehicle, stored

    # Database reads and parsing off the event loop (a large list blocks it otherwise).
    vehicle, stored = await run_in_threadpool(load)
    load_list = stored.load_list
    require_openings(load_list, vehicle.vehicle)
    require_lashing_mode(load_list, request.app.state.lashing_mode)
    pinned = None if body.bulkhead_positions_cm is None else tuple(body.bulkhead_positions_cm)
    require_bulkheads(pinned, vehicle.vehicle, rules_for(names))
    budget: float = request.app.state.search_budget_s
    parameters = EngineParameters(
        objective=body.objective,
        iterations=body.search_iterations,
        time_budget_s=budget if body.search_iterations else None,
    )

    def work() -> PlanOut:
        rules = rules_for(names)
        try:
            plan = planner.build(load_list, vehicle.vehicle, rules, seed=body.seed, tractor=None,
                                 parameters=parameters, name=body.name,
                                 bulkhead_positions_cm=pinned)  # fmt: skip
        except ValueError as error:
            # Like a recomputation: a refusal of the data is the caller's to fix, not a 500.
            raise _engine_refused(error) from None
        checked = check(with_rule_sets(plan, names), rules)
        return _store(engine, principal, checked, vehicle=vehicle, load_list_id=body.load_list_id,
                      customer_id=stored.customer_id)  # fmt: skip

    return await _answer(request, principal, work, 201)


@router.get("/plans", tags=["plans"], summary="List the plans")
def plans(request: Request, response: Response, principal: Reader, limit: Limit = 100,
          cursor: Cursor = None, offset: Offset = None) -> list[PlanSummaryOut]:  # fmt: skip
    """The plans of the vehicles of the caller's sites (and of every site).

    Paged by name with a cursor (``Link: rel="next"``, ADR-0052).
    """
    after, skip = start(cursor, offset)
    visible = visibility(principal, READ_ROLES)
    with _repository(_engine(request), principal) as repo:
        found = repo.plan_summaries(visible=visible, limit=limit + 1, offset=skip, after=after)
    shown = page(request, response, found, limit, lambda s: (s.name, s.id), offset=offset)
    return [PlanSummaryOut(id=s.id, name=s.name, status=s.status, vehicle_id=s.vehicle_id,
                           load_list_id=s.load_list_id, placed=s.placed, unplaced=s.unplaced,
                           customer_id=s.customer_id)
            for s in shown]  # fmt: skip


@router.get("/plans/{plan_id}", tags=["plans"], summary="Read a plan", response_model=PlanOut,
            responses={202: {"model": JobOut, **_JOB}})  # fmt: skip
async def read_plan(plan_id: uuid.UUID, request: Request, principal: Reader) -> Any:
    """A stored plan with its status; the validator checks it again on every read.

    The check runs on the worker pool like a computation (it costs as much as one).
    """
    engine = _engine(request)

    def work() -> PlanOut:
        with _repository(engine, principal) as repo:
            record = _plan(repo, principal, plan_id, write=False)
        checked = check(record.plan, rules_for(rules_of(record.plan)))
        outdated = checked.status.value != record.status or _withdrawn(record, request)
        if outdated:
            # The stored status is never trusted over a fresh check (CLAUDE.md 2.2), nor a plan
            # in a lashing mode the deployment no longer accepts (ADR-0079 section 4).
            checked = dataclasses.replace(checked, status=PlanStatus.REFUSED, hints=())
        return PlanOut(id=plan_id, status=checked.status, outdated=outdated, plan=checked.plan,
                       figures=plan_figures(checked),
                       validation=list(checked.findings),
                       instructions=loading_instructions(checked),
                       indicators=final_indicators(checked))  # fmt: skip

    return await _answer(request, principal, work)


@router.get("/plans/{plan_id}/free-spaces", tags=["plans"], response_model=FreeSpacesOut,
            summary="List the free spaces of a plan",
            responses={202: {"model": JobOut, **_JOB},
                       409: {"model": ErrorBody,
                             "description": "Refused plan, or spaces not confirmed"}})  # fmt: skip
async def read_free_spaces(plan_id: uuid.UUID, request: Request, principal: Reader) -> Any:
    """The usable free spaces, ranked, with the load each may take (CF-04, CF-05, ADR-0043).

    The plan is checked again first, as on every read; the validator confirms every space. The
    admissible loads are the optimizer's estimate: an item placed into a space is checked in
    full (``POST /plans/{plan_id}/items``).
    """
    engine = _engine(request)

    def work() -> FreeSpacesOut:
        with _repository(engine, principal) as repo:
            record = _plan(repo, principal, plan_id, write=False)
        checked = check(record.plan, rules_for(rules_of(record.plan)))
        if (
            checked.status is PlanStatus.REFUSED
            or checked.status.value != record.status
            or _withdrawn(record, request)
        ):
            raise ApiError(409, "conflict", "a refused or changed plan has no free spaces to use")
        found = free_spaces(checked)
        if found is None:
            raise ApiError(409, "conflict", "the free spaces could not be confirmed")
        return found

    return await _answer(request, principal, work)


_PDF: Final[dict[int | str, dict[str, Any]]] = {
    200: {"content": {"application/pdf": {}}, "description": "The load plan document"},
    409: {"model": ErrorBody, "description": "The validator refused the plan: no document"},
    503: {"model": ErrorBody, "description": "Busy or not ready in time: retry later"},
}


@router.get("/plans/{plan_id}/document.pdf", tags=["plans"], summary="Print a plan as PDF",
            response_class=Response, responses=_PDF)  # fmt: skip
async def plan_pdf(plan_id: uuid.UUID, request: Request, principal: Reader,
                   language: Language = Language.EN) -> Response:  # fmt: skip
    """The load plan document as a PDF (DO-01, SI-03, DO-03, AR-07).

    The validator checks the plan again first: a refused plan is never printed (409); an
    incomplete one says so on the first page. Every page carries the decision-support notice.
    The document is rendered on the worker pool; if it is not ready within the wait, the answer
    is 503 with ``Retry-After`` (a document is not kept for polling).
    """
    engine = _engine(request)

    def work() -> bytes:
        with _repository(engine, principal) as repo:
            record = _plan(repo, principal, plan_id, write=False)
        checked = check(record.plan, rules_for(rules_of(record.plan)))
        if checked.status.value != record.status:
            # The stored status is never trusted over a fresh check (CLAUDE.md 2.2).
            raise ApiError(409, "conflict", "the plan's stored status is out of date: "
                           "compute it again")  # fmt: skip
        if _withdrawn(record, request):
            raise ApiError(409, "conflict", _WITHDRAWN)
        try:
            return render_pdf(plan_document(checked, language))
        except NotDocumentableError:
            raise _not_printable() from None
        except DocumentLayoutError:
            raise ApiError(409, "conflict", "the plan cannot be laid out as a document") from None

    jobs: Jobs = request.app.state.jobs
    wait_s: float = request.app.state.plan_wait_s
    _, pdf = await jobs.run(principal.tenant_id, principal.subject_id, work, wait_s, keep=False)
    if pdf is None:
        raise ApiError(503, "service_unavailable", "the document is not ready yet; retry later",
                       headers={"Retry-After": "5"})  # fmt: skip
    return Response(content=pdf, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="load-plan-{plan_id}.pdf"',
        "Cache-Control": "no-store",
    })  # fmt: skip


#: Why a plan computed in the top-over lashing mode is no longer served (ADR-0079 section 4).
_WITHDRAWN: Final = ("this deployment no longer accepts the top-over lashing mode: turn it off "
                     "in the load list and compute the plan again")  # fmt: skip


def _withdrawn(record: PlanRecord, request: Request) -> bool:
    """Whether the plan was computed in the lashing mode this deployment no longer accepts.

    Turning ``TLO_LASHING_MODE`` off must also stop plans stored while it was on: a plan valid
    only with unverified straps is then refused on every read, never printed or used for more
    items (ADR-0079 section 4, threat T46).
    """
    return record.plan.load_list.lashing_mode() and not request.app.state.lashing_mode


def _not_printable() -> ApiError:
    return ApiError(409, "conflict", "the validator refused this plan: it cannot be printed")


@router.post("/plans/{plan_id}/recompute", tags=["plans"], status_code=201,
             summary="Recompute a plan after its load list changed", response_model=PlanOut,
             responses={202: {"model": JobOut, **_JOB}})  # fmt: skip
async def recompute_plan(plan_id: uuid.UUID, body: Recompute, request: Request,
                         principal: Creator) -> Any:  # fmt: skip
    """A new plan from the current load list: placements that still hold are kept (CA-07)."""
    engine, planner = _engine(request), _planner(request)

    def load() -> tuple[PlanRecord, VehicleRecord, LoadListRecord]:
        with _repository(engine, principal) as repo:
            record = _plan(repo, principal, plan_id, write=True)
            if record.load_list_id is None or record.vehicle_id is None:
                raise ApiError(409, "conflict", "the plan has no stored load list or vehicle "
                               "to follow")  # fmt: skip
            current = _vehicle(repo, principal, record.vehicle_id)
            stored = _load_list(repo, principal, record.load_list_id)
        # The new plan holds the list as it is now: it is for the list's current customer.
        _may_store(principal, current.site_id, stored.customer_id)
        return record, current, stored

    record, current, stored = await run_in_threadpool(load)
    load_list = stored.load_list
    names = rules_of(record.plan)
    # The fleet record may have been corrected since (tare, axle limits): the plan is checked
    # against the current data, never the copy in the old plan (no silent stale data, RG-03).
    # Every kept unit is checked again in the current vehicle.
    previous = record.plan.model_copy(update={"vehicle": current.vehicle})
    require_openings(load_list, current.vehicle)
    require_lashing_mode(load_list, request.app.state.lashing_mode)

    def work() -> PlanOut:
        rules = rules_for(names)
        try:
            if body.mode == "incremental":
                plan = planner.recompute(previous, load_list, rules)
            else:
                parameters = EngineParameters(
                    objective=Objective(previous.provenance.objective or Objective.VOLUME.value)
                )
                # Bulkheads the dispatcher set stay where they are (ADR-0062, P2.76).
                pinned = previous.bulkhead_positions_cm if pinned_bulkheads(previous) else None
                problem = None if pinned is None else bulkhead_problem(pinned, previous.vehicle,
                                                                       rules)  # fmt: skip
                if problem is not None:
                    # The vehicle changed since, not the request: a conflict (ADR-0070).
                    raise ApiError(409, "conflict", "the bulkheads pinned in this plan no longer "
                                   f"fit the vehicle: {problem}")  # fmt: skip
                plan = planner.build(load_list, previous.vehicle, rules,
                                     seed=previous.provenance.seed, tractor=previous.tractor,
                                     parameters=parameters, name=previous.name,
                                     bulkhead_positions_cm=pinned)  # fmt: skip
        except ValueError as error:
            raise _engine_refused(error) from None
        checked = check(with_rule_sets(plan, names), rules)
        return _store(engine, principal, checked, vehicle=current, load_list_id=record.load_list_id,
                      customer_id=stored.customer_id)  # fmt: skip

    return await _answer(request, principal, work, 201)


# --- fill (RP-01 to RP-03) ---------------------------------------------------------------------


def _holds(plan: LoadPlan, added: LoadPlan, found: Suggestion) -> bool:
    """True when ``added`` is ``plan`` plus one unit exactly at ``found``.

    The engine port is not trusted (ADR-0030): the position shown must be the one the
    validator checked, and nothing else may have moved.
    """
    before = {p.unit_id: (p.position.as_tuple(), p.rotation) for p in plan.placements}
    after = {p.unit_id: (p.position.as_tuple(), p.rotation) for p in added.placements}
    new = [after[u] for u in after.keys() - before.keys()]
    if len(after) != len(before) + 1 or len(new) != 1:
        return False
    if any(after.get(u) != where for u, where in before.items()):
        return False
    position, rotation = new[0]
    return rotation is found.rotation and all(
        abs(a - b) <= _POSITION_TOLERANCE_CM for a, b in zip(position, found.position, strict=True)
    )


def validated_with(planner: Planner, plan: LoadPlan, item: LoadLine | str, found: Suggestion,
               rules_names: tuple[str, ...]) -> Checked | None:  # fmt: skip
    """The plan with the item at ``found``, if the engine and then the validator accept it.

    A plan already ``incomplete`` (a mandatory unit left out) stays so with the item: that is
    accepted; a refusal by the validator or a plan that does not hold the position is not.
    """
    rules = rules_for(rules_names)
    try:
        added = planner.add(plan, item, found, rules)
    except ValueError:
        return None
    if not _holds(plan, added, found):
        return None
    checked = check(added, rules)
    return None if checked.status is PlanStatus.REFUSED else checked


@router.post("/plans/{plan_id}/suggestions", tags=["plans"], response_model=SuggestionsOut,
             summary="Suggest positions for one more item",
             responses={202: {"model": JobOut, **_JOB}})  # fmt: skip
async def suggestions(plan_id: uuid.UUID, body: SuggestionsRequest, request: Request,
                      principal: Writer) -> Any:  # fmt: skip
    """Ranked positions without moving what is loaded (RP-01), each validated with the item."""
    engine, planner = _engine(request), _planner(request)
    record = await run_in_threadpool(_load_plan, engine, principal, plan_id)
    require_lashing_mode(record.plan.load_list, request.app.state.lashing_mode)
    names, item = rules_of(record.plan), body.item.item()

    def work() -> SuggestionsOut:
        try:
            found = planner.suggest(record.plan, item, rules_for(names), body.limit)
        except ValueError as error:
            raise _engine_refused(error) from None
        if isinstance(found, UnplacedUnit):
            return SuggestionsOut(suggestions=[], reason=found.reason.value, refused=0)
        kept = [s for s in found if validated_with(planner, record.plan, item, s, names)]
        return SuggestionsOut(suggestions=[suggestion_out(s) for s in kept], reason=None,
                              refused=len(found) - len(kept))  # fmt: skip

    return await _answer(request, principal, work)


@router.post("/plans/{plan_id}/items", tags=["plans"], status_code=201, response_model=PlanOut,
             summary="Load one more item at a suggested position",
             responses={202: {"model": JobOut, **_JOB},
                        409: {"model": ErrorBody,
                              "description": "No position of this rank, or the place is no "
                                             "longer free (something would move)"}})  # fmt: skip
async def add(plan_id: uuid.UUID, body: AddRequest, request: Request, principal: Creator) -> Any:
    """A new plan with the item at the suggestion of ``rank``, every other unit unchanged (RP-01).

    The engine's result is checked here: if any loaded unit moved or the item is not where it
    was suggested, nothing is stored (409). A plan the validator refuses is stored as refused.
    """
    engine, planner = _engine(request), _planner(request)
    record = await run_in_threadpool(_load_plan, engine, principal, plan_id)
    require_lashing_mode(record.plan.load_list, request.app.state.lashing_mode)
    names, item = rules_of(record.plan), body.item.item()

    def work() -> PlanOut:
        rules = rules_for(names)
        try:
            found = planner.suggest(record.plan, item, rules, body.rank)
            if isinstance(found, UnplacedUnit) or len(found) < body.rank:
                raise ApiError(409, "conflict", "no position of this rank for the item")
            plan = planner.add(record.plan, item, found[body.rank - 1], rules)
        except ValueError as error:
            raise _engine_refused(error) from None
        # RP-01: nothing loaded may move and the item must sit where it was suggested; the
        # engine port is not trusted (ADR-0030), so this is checked here, not assumed.
        if not _holds(record.plan, plan, found[body.rank - 1]):
            raise ApiError(409, "conflict", "the place is no longer free: find places again")
        checked = check(with_rule_sets(plan, names), rules)
        return _store(engine, principal, checked, vehicle=record, load_list_id=None,
                      customer_id=record.customer_id)  # fmt: skip

    return await _answer(request, principal, work, 201)


@router.post(
    "/plans/{plan_id}/what-fits",
    tags=["plans"],
    response_model=list[FitOut],
    summary="Tell which items still fit",
    responses={202: {"model": JobOut, **_JOB}},
)
async def fits(plan_id: uuid.UUID, body: WhatFitsRequest, request: Request,
               principal: Writer) -> Any:  # fmt: skip
    """For each item on its own, its best validated position or why none (RP-02)."""
    engine, planner = _engine(request), _planner(request)
    record = await run_in_threadpool(_load_plan, engine, principal, plan_id)
    require_lashing_mode(record.plan.load_list, request.app.state.lashing_mode)
    names = rules_of(record.plan)
    items = [i.item() for i in body.items]

    def work() -> list[FitOut]:
        try:
            answers = planner.what_fits(record.plan, items, rules_for(names))
        except ValueError as error:
            raise _engine_refused(error) from None
        out = []
        for item, answer in zip(items, answers, strict=True):
            if answer.suggestion is None:
                reason = answer.reason.value if answer.reason is not None else None
                out.append(FitOut(item=answer.item, suggestion=None, reason=reason))
            elif validated_with(planner, record.plan, item, answer.suggestion, names) is None:
                out.append(FitOut(item=answer.item, suggestion=None,
                                  reason="refused_by_validator"))  # fmt: skip
            else:
                out.append(FitOut(item=answer.item, suggestion=suggestion_out(answer.suggestion),
                                  reason=None))  # fmt: skip
        return out

    return await _answer(request, principal, work)


@router.post("/plans/{plan_id}/minimal-changes", tags=["plans"], response_model=ChangesOut,
             summary="Propose small changes that make room for an item",
             responses={202: {"model": JobOut, **_JOB}})  # fmt: skip
async def changes(plan_id: uuid.UUID, body: ChangesRequest, request: Request,
                  principal: Writer) -> Any:  # fmt: skip
    """At most one proposal per kind (RP-03); validated ones are stored as new plans."""
    engine, planner = _engine(request), _planner(request)

    def load() -> tuple[PlanRecord, list[VehicleRecord]]:
        with _repository(engine, principal) as repo:
            record = _plan(repo, principal, plan_id, write=True)
            ids = dict.fromkeys(body.vehicle_ids)
            vehicles = [_vehicle(repo, principal, v) for v in ids]
        for vehicle in vehicles:  # a proposal in this vehicle is stored for the plan's customer
            _may_store(principal, vehicle.site_id, record.customer_id)
        return record, vehicles

    record, vehicles = await run_in_threadpool(load)
    require_lashing_mode(record.plan.load_list, request.app.state.lashing_mode)
    names, item = rules_of(record.plan), body.item.item()

    def work() -> ChangesOut:
        rules = rules_for(names)
        try:
            found = planner.minimal_changes(record.plan, item, rules,
                                            [v.vehicle for v in vehicles])  # fmt: skip
        except ValueError as error:
            raise _engine_refused(error) from None
        if isinstance(found, UnplacedUnit):
            return ChangesOut(proposals=[], reason=found.reason.value, refused=0)
        out, refused = [], 0
        for proposal in found:
            checked = check(with_rule_sets(proposal.plan, names), rules)
            # A larger vehicle is identified by its data, never by its name (two fleet
            # vehicles may share one); a plan in a vehicle that was not offered is refused.
            target: VehicleRecord | PlanRecord | None = record
            if proposal.vehicle is not None:
                target = next((v for v in vehicles if v.vehicle == proposal.plan.vehicle), None)
            if checked.status is PlanStatus.REFUSED or target is None:
                refused += 1
                continue
            vehicle_id = target.id if isinstance(target, VehicleRecord) else target.vehicle_id
            stored = _store(engine, principal, checked, vehicle=target, load_list_id=None,
                            customer_id=record.customer_id)  # fmt: skip
            out.append(
                ProposalOut(
                    kind=proposal.kind.value,
                    plan_id=stored.id,
                    moved_units=list(proposal.moved_units),
                    vehicle_id=vehicle_id,
                )
            )
        return ChangesOut(proposals=out, reason=None, refused=refused)

    return await _answer(request, principal, work)


# --- rental (LO-02) ----------------------------------------------------------------------------


def _accepted(checked: list[Checked], load_list: LoadList) -> bool:
    """True when every plan passes the validator and together they load the mandatory units.

    One plan must be ``validated``. Two trips split the list: each trip leaves the other's
    units out (``incomplete``), so together they must load every mandatory unit. Units are
    counted per line (each trip numbers the units of its own list).
    """
    if len(checked) == 1:
        return checked[0].status is PlanStatus.VALIDATED
    if any(c.status is PlanStatus.REFUSED for c in checked):
        return False
    loaded = Counter(c.plan.unit(p.unit_id).line_id for c in checked for p in c.plan.placements
                     if c.plan.unit(p.unit_id).priority is Priority.MANDATORY)  # fmt: skip
    needed = Counter(u.line_id for u in load_list.expand() if u.priority is Priority.MANDATORY)
    return all(loaded[line] >= count for line, count in needed.items())


def _option(option: RentalOption | None, names: tuple[str, ...], offered: dict[str, Vehicle],
            load_list: LoadList) -> tuple[OptionOut | None, RefusedOut | None]:  # fmt: skip
    """An option whose plans the validator accepts, or the refusal of its vehicle.

    An option for a vehicle that was not offered, or whose plans are in another vehicle, is
    refused with no finding (the engine port is not trusted, ADR-0030).
    """
    if option is None:
        return None, None
    rules = rules_for(names)
    vehicle = offered.get(option.candidate_id)
    if vehicle is None or any(p.vehicle != vehicle for p in option.plans):
        try:
            unknown = uuid.UUID(option.candidate_id)
        except ValueError:
            unknown = uuid.UUID(int=0)
        return None, RefusedOut(vehicle_id=unknown, validation=[])
    vehicle_id = uuid.UUID(option.candidate_id)
    checked = [check(with_rule_sets(p, names), rules) for p in option.plans]
    if not _accepted(checked, load_list):
        bad = [c for c in checked if c.status is not PlanStatus.VALIDATED]
        return None, RefusedOut(vehicle_id=vehicle_id,
                                validation=[v for c in bad for v in c.findings])  # fmt: skip
    plans_out = [CheckedPlanOut(status=c.status, plan=c.plan, validation=list(c.findings))
                 for c in checked]  # fmt: skip
    return OptionOut(
        vehicle_id=vehicle_id,
        plans=plans_out,
        fill_rates=list(option.fill_rates),
        licence=option.licence,
        licence_warning=option.licence_warning,
    ), None


@router.post("/rental", tags=["plans"], response_model=RentalOut,
             summary="Find the smallest vehicle that takes a load list",
             responses={202: {"model": JobOut, **_JOB}})  # fmt: skip
async def rental(body: RentalRequest, request: Request, principal: Writer) -> Any:
    """The smallest vehicle, a drivable one and two trips in a smaller one (LO-02, LO-05).

    Every plan of the answer is validated; a vehicle whose plan the validator refuses is
    left out, reported in ``refused``, and the question asked again without it.
    """
    engine, planner = _engine(request), _planner(request)
    names = _rule_names(body.rule_sets)

    def load() -> tuple[list[VehicleRecord], LoadList]:
        with _repository(engine, principal) as repo:
            return ([_vehicle(repo, principal, v) for v in dict.fromkeys(body.vehicle_ids)],
                    _load_list(repo, principal, body.load_list_id).load_list)  # fmt: skip

    records, load_list = await run_in_threadpool(load)
    require_lashing_mode(load_list, request.app.state.lashing_mode)
    candidates = [Candidate(id=str(r.id), vehicle=r.vehicle) for r in records]
    offered = {c.id: c.vehicle for c in candidates}
    licences = frozenset(body.licences)

    def work() -> RentalOut:
        rules = rules_for(names)
        refused: dict[uuid.UUID, RefusedOut] = {}
        left = list(candidates)
        while True:
            try:
                answer = planner.rental(load_list, left, rules, licences=licences,
                                        seed=body.seed)  # fmt: skip
            except ValueError as error:
                raise _engine_refused(error) from None
            options, newly = [], []
            for option in (answer.recommended, answer.drivable, answer.two_trips):
                out, refusal = _option(option, names, offered, load_list)
                options.append(out)
                if refusal is not None:
                    newly.append(refusal)
            for refusal in newly:
                # One entry per vehicle (the same one may be both recommended and drivable).
                known = refused.setdefault(refusal.vehicle_id, refusal)
                if known is not refusal:
                    known.validation.extend(v for v in refusal.validation
                                            if v not in known.validation)  # fmt: skip
            gone = {str(r.vehicle_id) for r in newly}
            remaining = [c for c in left if c.id not in gone]
            # Done when nothing was refused, or when no offered vehicle is left to drop (the
            # refused options are already left out of the answer).
            if not newly or len(remaining) == len(left):
                break
            left = remaining
        doors = [DoorCheckOut(vehicle_id=uuid.UUID(cid), unit_id=d.unit_id, status=d.status.value)
                 for cid, checks in answer.door_checks for d in checks]  # fmt: skip
        return RentalOut(recommended=options[0], drivable=options[1], two_trips=options[2],
                         door_checks=doors, refused=list(refused.values()))  # fmt: skip

    return await _answer(request, principal, work)


# --- jobs --------------------------------------------------------------------------------------


@router.get("/plan-jobs/{job_id}", tags=["plans"], summary="Read a background computation")
def job(job_id: uuid.UUID, request: Request, principal: Reader) -> JobOut:
    """The state of a computation the caller started, with its result once done."""
    jobs: Jobs = request.app.state.jobs
    found = jobs.state(principal.tenant_id, principal.subject_id, job_id)
    if found is None:
        raise _not_found("job")
    state, result, error = found
    body = None
    if state is JobState.FAILED:
        body = (ErrorBody(code=error.code, message=error.message, details=list(error.details))
                if error is not None else
                ErrorBody(code="internal_error", message="the computation failed"))  # fmt: skip
    return JobOut(id=job_id, state=state, result=result,
                  error=body)  # fmt: skip
