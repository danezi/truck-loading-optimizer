"""Plan computation service: the engine, the independent validator and background jobs.

Requirements CA-01, CA-07, OP-03, OP-07, QL-02 (ADR-0030).

- **Engine behind a port.** :class:`Planner` is the only place the API calls the engine. The
  application holds one (``app.state.planner``); tests inject a faulty one to prove that a bad
  plan never comes back as valid.
- **Validation.** :func:`check` runs every check of the independent validator (geometry,
  stacking, loads, axles, cargo, securing). A plan with any error-level finding is
  ``refused``: it is stored and shown with its findings, never as valid (CLAUDE.md 2.2).
- **Background jobs.** :class:`Jobs` runs computations on a fixed pool of worker threads, off
  the event loop, with a bound on the work queued. A request waits for the result up to
  ``plan_wait_s``; a longer computation answers 202 with a job to poll. The improvement search
  has a time budget; the constructive build cannot be stopped once started, so the pool size
  bounds the load.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
import uuid
from collections.abc import Callable, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from enum import StrEnum
from functools import cache
from typing import Any, Final

from tlo_domain.adr import AdrTables, load_default_adr_tables
from tlo_domain.catalog import LicenceCategory
from tlo_domain.compatibility import CompatibilityData, load_default_compatibility
from tlo_domain.load_list import LoadLine, LoadList, OpeningSide
from tlo_domain.plan import LoadPlan, Parameter, Severity, UnplacedUnit, Violation
from tlo_domain.rules import RuleSet, load_default_rule_sets, strictest
from tlo_domain.vehicle import Tractor, Vehicle
from tlo_engine import BULKHEADS_PINNED, EngineParameters, build_plan
from tlo_engine.airflow import with_airflow
from tlo_engine.compartments import admissible
from tlo_engine.fill import (
    Fit,
    Proposal,
    Suggestion,
    add_item,
    minimal_changes,
    suggest_positions,
    what_fits,
)
from tlo_engine.fleet import FleetObjective, FleetSplit, FleetVehicle, KeepTogether, split_load
from tlo_engine.openings import sides_of
from tlo_engine.recompute import recompute
from tlo_engine.rental import Candidate, RentalAnswer, recommend_vehicle
from tlo_validator import (
    check_airflow,
    check_axles,
    check_cargo,
    check_ergonomics,
    check_floor,
    check_geometry,
    check_loads,
    check_objects,
    check_securing,
    check_stacking,
)
from tlo_validator.securing import Hint

from tlo_api.errors import ApiError, FieldError

__all__ = [
    "DEFAULT_RULE_SETS",
    "RULE_SETS_PARAMETER",
    "Checked",
    "JobState",
    "Jobs",
    "PlanStatus",
    "Planner",
    "Reference",
    "check",
    "reference",
    "require_lashing_mode",
    "require_openings",
    "rules_for",
    "rules_of",
]

logger = logging.getLogger("tlo_api.planning")

#: Rule sets combined when a request names none: those of the reference scenarios.
DEFAULT_RULE_SETS: Final = ("EU-96-53", "TLO-DEFAULTS", "EN-12195-1", "VDI-2700", "EN-12642",
                            "ISO-1496")  # fmt: skip
#: The provenance parameter naming the rule sets of a plan, so that later changes use them.
RULE_SETS_PARAMETER: Final = "rule_sets"


@dataclass(frozen=True)
class Reference:
    """The shipped reference data every computation uses (read once)."""

    compatibility: CompatibilityData
    adr: AdrTables
    rule_sets: dict[str, RuleSet]


@cache
def reference() -> Reference:
    """The compatibility data, ADR tables and rule sets shipped with the domain package."""
    return Reference(load_default_compatibility(), load_default_adr_tables(),
                     load_default_rule_sets())  # fmt: skip


@cache
def rules_for(names: tuple[str, ...]) -> RuleSet:
    """The strictest combination of the named rule sets (cached per combination).

    Raises:
        KeyError: If a name is not a shipped rule set.
    """
    sets = reference().rule_sets
    return strictest([sets[name] for name in names])


def rules_of(plan: LoadPlan) -> tuple[str, ...]:
    """The rule set names a plan was computed with.

    Raises:
        ApiError: 409 if the plan does not record them (it was not computed by this API).
    """
    for parameter in plan.provenance.parameters:
        if parameter.name == RULE_SETS_PARAMETER:
            return tuple(parameter.value.split(","))
    raise ApiError(409, "conflict", "the plan does not record its rule sets: compute it again")


def with_rule_sets(plan: LoadPlan, names: tuple[str, ...]) -> LoadPlan:
    """The plan with its rule set names recorded in the provenance (parameters stay sorted)."""
    kept = [p for p in plan.provenance.parameters if p.name != RULE_SETS_PARAMETER]
    parameters = sorted([*kept, Parameter(name=RULE_SETS_PARAMETER, value=",".join(names))],
                        key=lambda p: p.name)  # fmt: skip
    provenance = plan.provenance.model_copy(update={"parameters": tuple(parameters)})
    return plan.model_copy(update={"provenance": provenance})


class PlanStatus(StrEnum):
    """The result of the independent validation (stored with the plan).

    ``incomplete``: the validator accepts the plan, but the plan itself records an error (a
    mandatory unit or line left out, CA-06); it is never shown as ``validated``.
    """

    VALIDATED = "validated"
    INCOMPLETE = "incomplete"
    REFUSED = "refused"


@dataclass(frozen=True)
class Checked:
    """A plan with the findings of the independent validator and the resulting status."""

    plan: LoadPlan
    status: PlanStatus
    findings: tuple[Violation, ...]
    #: Securing measures the validator proposes for the voids (AR-03, DO-03).
    hints: tuple[Hint, ...] = ()
    #: The rule set the plan was checked with (for the load distribution plan, DO-02).
    rules: RuleSet | None = None


def require_openings(load_list: LoadList, vehicle: Vehicle) -> None:
    """Refuse a single-vehicle plan that no opening in use could load or unload (ST-05).

    The sides open at loading, and at each stop with lines, must name at least one opening of
    the vehicle (ADR-0067): undeclared means the rear only, so a vehicle without a rear door
    needs its side or roof openings declared. The engine and the validator handle an empty set
    on their own as well (no unit passes an opening); this answer tells the caller why.

    Raises:
        ApiError: 422 when the loading set or a stop set names no opening of the vehicle.
    """
    present = sides_of(vehicle)
    has = ", ".join(s.value for s in OpeningSide if s in present) or "no opening"
    if not present & set(load_list.sides_at_loading()):
        raise ApiError(422, "validation_error", "no opening of the vehicle is open at loading: "
                       f"declare loading_openings (the vehicle has {has}; undeclared means the "
                       "rear only, ST-05)")  # fmt: skip
    used = {line.stop_id for line in load_list.lines if line.stop_id is not None}
    for stop in load_list.ordered_stops():
        if stop.id in used and not present & set(load_list.sides_at_stop(stop.id)):
            raise ApiError(422, "validation_error",
                           f"no opening of the vehicle is open at stop {stop.id}: declare its "
                           f"openings (the vehicle has {has}; undeclared means the rear only, "
                           "ST-05)")  # fmt: skip


def require_lashing_mode(load_list: LoadList, offered: bool) -> None:
    """Refuse the top-over lashing mode where the deployment does not accept it (ADR-0079 §4).

    The mode is accepted only by pilot deployments (``TLO_LASHING_MODE=pilot``) until its strap
    values are compared with EN 12195-1. The web app hides the switch in release builds, but the
    API is the boundary: a list in the mode is refused when stored, and a stored one when a plan
    would be computed or changed with it (CLAUDE.md 2.5).

    Args:
        load_list: The list to store or plan.
        offered: Whether this deployment accepts the mode (``app.state.lashing_mode``).

    Raises:
        ApiError: 422 when the list has the mode on and the deployment does not accept it.

    Requirements: AR-05, AR-07 (ADR-0079 section 4).
    """
    if load_list.lashing_mode() and not offered:
        message = ("this deployment does not accept the top-over lashing mode: turn "
                   "securing.top_over_lashing off (ADR-0079)")  # fmt: skip
        raise ApiError(422, "validation_error", message, details=[FieldError(
            path="securing.top_over_lashing", message=message, type="lashing_mode")])  # fmt: skip


def pinned_bulkheads(plan: LoadPlan) -> bool:
    """Whether the plan's bulkhead positions were pinned by the request (ADR-0062, P2.76)."""
    return any(p.name == BULKHEADS_PINNED and p.value == "true"
               for p in plan.provenance.parameters)  # fmt: skip


def bulkhead_problem(positions: Sequence[float], vehicle: Vehicle, rules: RuleSet) -> str | None:
    """Why the engine could not use pinned bulkhead positions, or ``None`` (ADR-0062, ADR-0070).

    The check is the engine's own, on the vehicle with its air gaps (ADR-0069).
    """
    if vehicle.multi_temperature is None:
        return "the vehicle has no movable bulkheads"
    return admissible(with_airflow(vehicle, rules), tuple(positions))


def require_bulkheads(positions: Sequence[float] | None, vehicle: Vehicle, rules: RuleSet
                      ) -> None:  # fmt: skip
    """Refuse pinned bulkhead positions the engine could not use (TE-02, FL-07, ADR-0062).

    A dispatcher who has already set the movable bulkheads pins their front faces in the
    request; the plan then keeps them exactly. The check is the engine's own (positions on
    their grids and ranges, each compartment holding its evaporator, no slab in an air gap,
    ADR-0069), so a position that passes here is the one the plan records (ADR-0070).

    Args:
        positions: Front face x of each bulkhead (cm from the headboard), front to back, or
            ``None`` to let the engine choose.
        vehicle: The vehicle of the plan.
        rules: The rule set of the plan (its air gaps).

    Raises:
        ApiError: 422 with the reason when the vehicle has no movable bulkheads, the count
            differs or a position is not admissible.
    """
    if positions is None:
        return
    problem = bulkhead_problem(positions, vehicle, rules)
    if problem is not None:
        raise ApiError(422, "validation_error", f"bulkhead_positions_cm: {problem}")


def check(plan: LoadPlan, rules: RuleSet) -> Checked:
    """Re-check a plan with every check of the independent validator (OP-07, QL-02).

    Returns:
        ``refused`` when any finding is an error; else ``incomplete`` when the plan records an
        error of its own (a mandatory unit left out: the validator has no rule for it), else
        ``validated``; the findings in check order (warnings such as voids included).
    """
    data = reference()
    securing = check_securing(plan, rules)
    found = (
        *check_geometry(plan),
        *check_stacking(plan, rules, data.compatibility),
        *check_loads(plan, rules, data.compatibility),
        *check_floor(plan, rules),
        *check_ergonomics(plan, rules),
        *check_airflow(plan, rules),
        *check_axles(plan, rules),
        *check_cargo(plan, data.compatibility, data.adr, rules),
        *securing.violations,
        *check_objects(plan, data.compatibility),
    )
    if any(v.severity is Severity.ERROR for v in found):
        status = PlanStatus.REFUSED
    elif any(v.severity is Severity.ERROR for v in plan.violations):
        status = PlanStatus.INCOMPLETE
    else:
        status = PlanStatus.VALIDATED
    return Checked(plan, status, tuple(found), securing.hints, rules)


class Planner:
    """The engine as the API uses it: one method per operation, nothing else (ADR-0030).

    A subclass can stand in for the engine in tests; whatever it returns is validated.
    """

    def build(self, load_list: LoadList, vehicle: Vehicle, rules: RuleSet, *, seed: int,
              tractor: Tractor | None, parameters: EngineParameters, name: str,
              bulkhead_positions_cm: tuple[float, ...] | None = None) -> LoadPlan:  # fmt: skip
        """A new plan (CA-01); the search stops at its time budget.

        Objects that can only travel taken apart are taken apart (LI-05, ADR-0066). Pinned
        bulkhead positions are kept as given (ADR-0062); ``None`` lets the engine choose.
        """
        data = reference()
        return build_plan(load_list, vehicle, rules, data.compatibility, data.adr, seed=seed,
                          tractor=tractor, parameters=parameters, name=name,
                          clock=time.monotonic, dismantle=True,
                          bulkhead_positions_cm=bulkhead_positions_cm)  # fmt: skip

    def recompute(self, previous: LoadPlan, load_list: LoadList, rules: RuleSet) -> LoadPlan:
        """The plan after a change of the list, keeping what still holds (CA-07)."""
        data = reference()
        return recompute(previous, load_list, rules, data.compatibility, data.adr)

    def suggest(self, plan: LoadPlan, item: LoadLine | str, rules: RuleSet, limit: int
                ) -> tuple[Suggestion, ...] | UnplacedUnit:  # fmt: skip
        """Ranked positions for one more unit (RP-01)."""
        data = reference()
        return suggest_positions(plan, item, rules, data.compatibility, data.adr, limit=limit)

    def add(self, plan: LoadPlan, item: LoadLine | str, suggestion: Suggestion,
            rules: RuleSet) -> LoadPlan:  # fmt: skip
        """The plan with the item at the position (checked again by the engine)."""
        data = reference()
        return add_item(plan, item, suggestion, rules, data.compatibility, data.adr)

    def what_fits(self, plan: LoadPlan, items: Sequence[LoadLine | str], rules: RuleSet
                  ) -> tuple[Fit, ...]:  # fmt: skip
        """For each item on its own, its best position or why none (RP-02)."""
        data = reference()
        return what_fits(plan, items, rules, data.compatibility, data.adr)

    def minimal_changes(self, plan: LoadPlan, item: LoadLine | str, rules: RuleSet,
                        vehicles: Sequence[Vehicle]
                        ) -> tuple[Proposal, ...] | UnplacedUnit:  # fmt: skip
        """Small changes that make room for an item that fits nowhere (RP-03)."""
        data = reference()
        return minimal_changes(plan, item, rules, data.compatibility, data.adr,
                               vehicles=vehicles)  # fmt: skip

    def rental(self, load_list: LoadList, candidates: Sequence[Candidate], rules: RuleSet, *,
               licences: frozenset[LicenceCategory], seed: int) -> RentalAnswer:  # fmt: skip
        """The smallest vehicle that takes everything, and two trips in a smaller one (LO-02)."""
        data = reference()
        return recommend_vehicle(load_list, candidates, rules, data.compatibility, data.adr,
                                 licences=licences, seed=seed)  # fmt: skip

    def split(self, load_list: LoadList, fleet: Sequence[FleetVehicle], rules: RuleSet, *,
              seed: int, objective: FleetObjective | None, keep_together: KeepTogether,
              time_limit_s: float | None = None) -> FleetSplit:  # fmt: skip
        """The list over the fewest (or cheapest) vehicles of the fleet, one plan each (CA-03).

        ``time_limit_s`` bounds the whole split (T17); a split stopped by it says so.
        """
        data = reference()
        return split_load(load_list, fleet, rules, data.compatibility, data.adr, seed=seed,
                          objective=objective, keep_together=keep_together,
                          clock=time.monotonic, time_limit_s=time_limit_s)  # fmt: skip


# --- background jobs ---------------------------------------------------------------------------


class JobState(StrEnum):
    """Where a job is."""

    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


@dataclass
class _Job:
    id: uuid.UUID
    tenant_id: uuid.UUID
    owner: uuid.UUID
    future: Future[Any]
    created: float
    finished: float | None = None
    error: ApiError | None = field(default=None)
    #: Nobody will poll the result: the job is forgotten as soon as it ends.
    discard: bool = False


class Jobs:
    """A fixed pool of worker threads for computations, with bounded queues (OP-01, T17).

    - At most ``max_pending`` jobs queued or running, and at most a quarter of them (at least
      one) for one tenant, so that a tenant cannot block the others.
    - A job is visible to the account that started it only (its result may be a plan of a site
      another account of the tenant cannot read).
    - A result answered within the request is forgotten at once; a result to poll is kept for
      ``keep_s`` seconds, and at most ``max_finished`` of them (oldest dropped first). The
      plans they stored stay.
    """

    def __init__(self, workers: int, max_pending: int, *, keep_s: float = 900.0,
                 max_finished: int = 64) -> None:  # fmt: skip
        """Start the pool (threads start on first use)."""
        self._pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="tlo-plan")
        self._max_pending = max_pending
        self._per_tenant = max(1, max_pending // 4)
        self._keep_s, self._max_finished = keep_s, max_finished
        self._jobs: dict[uuid.UUID, _Job] = {}
        self._lock = threading.Lock()

    def _forget_old(self, now: float) -> None:
        finished = sorted((j for j in self._jobs.values() if j.finished is not None),
                          key=lambda j: j.finished or 0.0)  # fmt: skip
        excess = len(finished) - self._max_finished
        for index, job in enumerate(finished):
            if index < excess or now - (job.finished or now) > self._keep_s:
                del self._jobs[job.id]

    def submit(self, tenant_id: uuid.UUID, owner: uuid.UUID, work: Callable[[], Any]) -> uuid.UUID:
        """Queue ``work``; its result (or its :class:`ApiError`) is kept with the job.

        Raises:
            ApiError: 503 when too many computations are queued or running, in all or for
                this tenant.
        """
        now = time.monotonic()
        with self._lock:
            self._forget_old(now)
            pending = [j for j in self._jobs.values() if not j.future.done()]
            mine = sum(1 for j in pending if j.tenant_id == tenant_id)
            if len(pending) >= self._max_pending or mine >= self._per_tenant:
                raise ApiError(503, "service_unavailable", "too many computations at once; "
                               "retry later", headers={"Retry-After": "10"})  # fmt: skip
            job_id = uuid.uuid4()
            future = self._pool.submit(self._run, job_id, work)
            self._jobs[job_id] = _Job(job_id, tenant_id, owner, future, now)
        return job_id

    def _run(self, job_id: uuid.UUID, work: Callable[[], Any]) -> Any:
        try:
            return work()
        except ApiError as error:
            with self._lock:
                job = self._jobs.get(job_id)
                if job is not None:
                    job.error = error
            raise
        except Exception:
            # Logged without the data (it may hold customer content); the job says "failed".
            logger.exception("plan job failed", extra={"job_id": str(job_id)})
            raise
        finally:
            # Atomic with ``run``'s discard; the job may be gone already (its client left).
            with self._lock:
                job = self._jobs.get(job_id)
                if job is not None:
                    job.finished = time.monotonic()
                    if job.discard:
                        del self._jobs[job_id]

    def _job(self, job_id: uuid.UUID) -> _Job:
        with self._lock:
            return self._jobs[job_id]

    def _forget(self, job_id: uuid.UUID) -> None:
        with self._lock:
            self._jobs.pop(job_id, None)

    def state(self, tenant_id: uuid.UUID, owner: uuid.UUID, job_id: uuid.UUID
              ) -> tuple[JobState, Any, ApiError | None] | None:  # fmt: skip
        """``(state, result, error)`` of a job of this account, ``None`` if there is none."""
        with self._lock:
            job = self._jobs.get(job_id)
        if job is None or job.tenant_id != tenant_id or job.owner != owner:
            return None
        if not job.future.done():
            return JobState.RUNNING, None, None
        if job.future.cancelled():
            return (
                JobState.FAILED,
                None,
                ApiError(503, "service_unavailable", "the computation was stopped; start it again"),
            )
        if job.future.exception() is not None:
            return JobState.FAILED, None, job.error
        return JobState.DONE, job.future.result(), None

    async def run(self, tenant_id: uuid.UUID, owner: uuid.UUID, work: Callable[[], Any],
                  wait_s: float, *, keep: bool = True) -> tuple[uuid.UUID, Any | None]:  # fmt: skip
        """Submit ``work`` and wait up to ``wait_s`` for it.

        With ``keep=False`` a job still running after the wait is forgotten when it ends (its
        result cannot be polled, e.g. a document).

        Returns:
            ``(job_id, result)``; the result is ``None`` when the job is still running.

        Raises:
            ApiError: The job's own error when it failed within the wait.
        """
        job_id = self.submit(tenant_id, owner, work)
        future = self._job(job_id).future
        try:
            # Shielded: the wait may end, the computation goes on and its job stays pollable.
            result = await asyncio.wait_for(asyncio.shield(asyncio.wrap_future(future)), wait_s)
        except TimeoutError:
            if not keep:
                self._discard(job_id)
            return job_id, None  # still running: pollable unless discarded
        except BaseException:
            if future.done():
                self._forget(job_id)  # failed: its error is the answer
            else:
                # The client left: the work goes on and still counts against the quotas
                # until it ends, then nobody needs it (T17).
                self._discard(job_id)
            raise
        self._forget(job_id)  # answered within the request: nothing to poll
        return job_id, result

    def _discard(self, job_id: uuid.UUID) -> None:
        """Forget a job as soon as it ends (now if it already has)."""
        with self._lock:
            job = self._jobs.get(job_id)
            if job is not None:
                job.discard = True
                if job.finished is not None:  # ended in between
                    del self._jobs[job_id]

    def shutdown(self) -> None:
        """Stop accepting work; running computations finish."""
        self._pool.shutdown(wait=False, cancel_futures=True)
