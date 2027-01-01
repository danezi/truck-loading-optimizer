"""Load lists, common items and import under ``/v1`` (LI-01, LI-02, LI-06, SA-02, SA-05, IN-06).

- **Common items (LI-02).** Typical objects with estimated sizes and weights to start a list.
- **Completion (SA-02, SA-05).** Draft lines, typed or imported, become a load list through the
  same steps: missing weights are estimated and flagged, lines without dimensions are excluded
  with their reason, and the data-quality findings are returned (DM-01 to DM-03).
- **Import (IN-06).** A CSV or ``.xlsx`` file (``Content-Type`` names which) becomes draft lines
  (:mod:`tlo_api.imports`); a file with any error imports nothing and every error names its row
  and column. The result is shown, not stored: the user confirms it with ``POST /load-lists``.
- **Lists (LI-01, LI-06).** Create, read, replace (the list stays editable; plans are computed
  again from it, P1.30) and export as CSV in the import format. A list whose data the format
  cannot hold (shapes other than boxes, dangerous goods, stacking or orientation rules, ...)
  is refused with 409 rather than exported with that data lost. Any text a spreadsheet could
  run as a formula, also after a separator inside a cell, gets an apostrophe (CSV injection).
- **Roles.** Planners, dock managers, QHSE, data managers and administrators read; planners,
  data managers and administrators write. Lists belong to the tenant, not to one site: a role
  on any site of the tenant reaches every list (ADR-0029; site-scoped lists are planned).
"""

from __future__ import annotations

import csv
import io
import re
import uuid
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from functools import cache
from typing import Annotated, Final, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import Engine
from tlo_domain.article import DataSource
from tlo_domain.base import Label
from tlo_domain.data_quality import (
    DraftLine,
    Finding,
    FindingCode,
    FindingSeverity,
    check_load_list,
    complete_drafts,
)
from tlo_domain.items import CommonItem, load_common_items
from tlo_domain.load_list import LoadLine, LoadList, OpeningSide, Stop
from tlo_domain.plan import ExcludedLine
from tlo_domain.rules import RuleSet

from tlo_api.auth.deps import Requires
from tlo_api.auth.principal import Principal, Role, Scope, visibility
from tlo_api.db.repository import LoadListRecord, NotFoundError, Repository
from tlo_api.db.session import tenant_session
from tlo_api.errors import ApiError, ErrorResponse, FieldError
from tlo_api.imports import COLUMNS, MAX_ROWS, ImportResult, parse_csv, parse_xlsx
from tlo_api.paging import Cursor, Limit, Offset, page, start
from tlo_api.planning import DEFAULT_RULE_SETS, require_lashing_mode, rules_for

__all__ = ["READ_ROLES", "WRITE_ROLES", "router"]

READ_ROLES: Final = (Role.PLANNER, Role.DOCK_MANAGER, Role.QHSE, Role.DATA_MANAGER, Role.ADMIN)
WRITE_ROLES: Final = (Role.PLANNER, Role.DATA_MANAGER, Role.ADMIN)


_XLSX: Final = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
# A formula trigger at the start of the text or after anything a spreadsheet may split cells
# on (any list separator, a line break), optionally after blanks (OWASP CSV injection).
_FORMULA: Final = re.compile(r"(?:^|(?<=[,;\t\r\n]))(?=[ ]*[=+\-@\t\r])")
# A number such as 1.234 is refused on import as ambiguous; a trailing zero keeps its value.
_AMBIGUOUS: Final = re.compile(r"[1-9]\d{0,2}([.,]\d{3})+")

router = APIRouter(prefix="/v1")
# API keys reach these routes with the scope of their resource (ADR-0051).
Reader = Annotated[Principal, Depends(Requires(*READ_ROLES, scope=Scope.LOAD_LISTS_READ))]
Writer = Annotated[Principal, Depends(Requires(*WRITE_ROLES, scope=Scope.LOAD_LISTS_WRITE))]
# Routes that create or change records answer a repeated Idempotency-Key once (ADR-0052).
Creator = Annotated[Principal, Depends(Requires(*WRITE_ROLES, scope=Scope.LOAD_LISTS_WRITE,
                                                idempotent=True))]  # fmt: skip
ListName = Annotated[str, Query(min_length=1, max_length=120, pattern=r"\S")]


class Drafts(BaseModel):
    """Draft lines to complete into a load list."""

    model_config = ConfigDict(extra="forbid")

    name: Label
    drafts: Annotated[list[DraftLine], Field(min_length=1, max_length=MAX_ROWS)]
    stops: Annotated[list[Stop], Field(max_length=1000)] | None = None
    #: The sides open at loading (ST-05, ADR-0067); ``null``: the rear only.
    loading_openings: (
        Annotated[tuple[OpeningSide, ...], Field(min_length=1, max_length=4)] | None
    ) = None
    #: How far from a side wall the forks set a unit down, in cm (ST-03, ADR-0068); ``null``:
    #: a standard 120 cm fork arm is assumed.
    fork_side_reach_cm: Annotated[float, Field(gt=0, le=400, allow_inf_nan=False)] | None = None


class Completion(BaseModel):
    """A completed list (none when every line was excluded), excluded lines and findings.

    ``incomplete`` holds the excluded lines as they were given, so that a client can offer them
    for correction with every value the user already typed or imported (DM-01).
    """

    load_list: LoadList | None
    excluded: list[ExcludedLine]
    incomplete: list[DraftLine]
    findings: list[Finding]


class Item(CommonItem):
    """A common item as served: its typical values are estimates, never measurements."""

    dimensions_source: Literal[DataSource.ESTIMATED] = DataSource.ESTIMATED
    mass_source: Literal[DataSource.ESTIMATED] = DataSource.ESTIMATED


class StoredList(BaseModel):
    """A stored load list, its customer (``null``: none) and its data-quality findings."""

    id: uuid.UUID
    load_list: LoadList
    findings: list[Finding]
    customer_id: uuid.UUID | None = None


class ListSummary(BaseModel):
    """A load list in a listing."""

    id: uuid.UUID
    name: str
    lines: int
    units: int
    customer_id: uuid.UUID | None = None


class ListCustomer(BaseModel):
    """The customer a load list is for; ``null`` for none (ADR-0056)."""

    model_config = ConfigDict(extra="forbid")

    customer_id: uuid.UUID | None


class Saved(BaseModel):
    """The identifier of a saved list and its data-quality findings."""

    id: uuid.UUID
    findings: list[Finding]


@cache
def default_rules() -> RuleSet:
    """The combined default rule set, which estimates missing weights (read once)."""
    return rules_for(DEFAULT_RULE_SETS)


@contextmanager
def _repository(request: Request, principal: Principal) -> Iterator[Repository]:
    """A repository in a tenant session of the principal; commits on success."""
    engine: Engine | None = getattr(request.app.state, "engine", None)
    if engine is None:
        raise ApiError(503, "service_unavailable", "the database is not configured")
    with tenant_session(engine, principal.tenant_id, principal.actor) as session:
        yield Repository(session, principal.tenant_id)


def _not_found() -> ApiError:
    return ApiError(404, "not_found", "no such load list")


def _forbidden() -> ApiError:
    return ApiError(403, "forbidden", "your role does not cover this customer")


def _readable(repo: Repository, principal: Principal, list_id: uuid.UUID) -> LoadListRecord:
    """A load list of a customer one of the principal's grants covers (404 otherwise).

    A grant for one customer never covers a list without a customer (SE-02, ADR-0056).
    """
    try:
        record = repo.load_list_record(list_id)
    except NotFoundError:
        raise _not_found() from None
    if not principal.has(frozenset(READ_ROLES), None, record.customer_id):
        raise _not_found()
    return record


def _writable(repo: Repository, principal: Principal, list_id: uuid.UUID) -> uuid.UUID | None:
    """The customer of a load list the principal may change (404 if unreadable, 403)."""
    try:
        customer_id = repo.load_list_customer(list_id)
    except NotFoundError:
        raise _not_found() from None
    if not principal.has(frozenset(READ_ROLES), None, customer_id):
        raise _not_found()
    if not principal.has(frozenset(WRITE_ROLES), None, customer_id):
        raise _forbidden()
    return customer_id


def _may_give(repo: Repository, principal: Principal, customer_id: uuid.UUID | None) -> None:
    """Refuse a customer the principal may not write for (403), unknown (422) or archived (409).

    Checked before storing, so nobody stores a list they could not change afterwards.
    """
    if not principal.has(frozenset(WRITE_ROLES), None, customer_id):
        raise _forbidden()
    if customer_id is None:
        return
    try:
        customer = repo.customer(customer_id)
    except NotFoundError:
        detail = FieldError(path="customer_id", message="unknown customer",
                            type="unknown_customer")  # fmt: skip
        raise ApiError(422, "validation_error", "the request is invalid", [detail]) from None
    if customer.archived:
        raise ApiError(409, "conflict", "the customer is archived")


def _assumed_stops(lines: tuple[LoadLine, ...], findings: list[Finding]) -> list[Stop]:
    """Stops in the order they first appear, reported as an assumption (CLAUDE.md 2.5)."""
    order: list[str] = []
    for line in lines:
        if line.stop_id is not None and line.stop_id not in order:
            order.append(line.stop_id)
    first = next((line for line in lines if line.stop_id is not None), None)
    if first is not None:
        findings.append(Finding(
            code=FindingCode.STOP_ORDER_ASSUMED, severity=FindingSeverity.WARNING,
            line_id=first.id, message="no stop sequence given: stops are unloaded in the order "
            "they first appear in the list; check the order",
        ))  # fmt: skip
    return [Stop(id=s, sequence=i) for i, s in enumerate(order, start=1)]


def _complete(name: str, drafts: tuple[DraftLine, ...], stops: Sequence[Stop] | None = None,
              loading_openings: Sequence[OpeningSide] | None = None,
              fork_side_reach_cm: float | None = None) -> Completion:  # fmt: skip
    """Estimate, exclude and check drafts exactly as for manual entry (SA-02, SA-05).

    ``stops`` gives the unloading sequence; without it the order of first appearance is used
    and reported (``stop_order_assumed``).
    """
    done = complete_drafts(drafts, default_rules())
    findings = list(done.findings)
    left_out = {line.line_id for line in done.excluded}
    incomplete = [draft for draft in drafts if draft.id in left_out]
    if not done.lines:
        return Completion(load_list=None, excluded=list(done.excluded), incomplete=incomplete,
                          findings=findings)  # fmt: skip
    if stops is None:
        stops = _assumed_stops(done.lines, findings)
    else:  # only stops of computed lines: an excluded line's stop may stay unused
        used = {line.stop_id for line in done.lines}
        stops = [stop for stop in stops if stop.id in used]
    try:
        load_list = LoadList.model_validate({
            "name": name, "lines": [line.model_dump() for line in done.lines],
            "stops": [stop.model_dump() for stop in stops],
            "loading_openings": None if loading_openings is None else tuple(loading_openings),
            "fork_side_reach_cm": fork_side_reach_cm,
        })  # fmt: skip
    except ValidationError as error:
        details = [FieldError(path=".".join(str(p) for p in e["loc"]) or "lines",
                              message=str(e["msg"]), type=str(e["type"]))
                   for e in error.errors()]  # fmt: skip
        raise ApiError(422, "validation_error", "the lines do not form a load list",
                       details) from None  # fmt: skip
    findings.extend(check_load_list(load_list))
    return Completion(load_list=load_list, excluded=list(done.excluded), incomplete=incomplete,
                      findings=findings)  # fmt: skip


# --- common items ------------------------------------------------------------------------------


@router.get("/items", tags=["load lists"], summary="List the common items")
def items(_: Reader) -> list[Item]:
    """Typical objects with estimated sizes and weights, to start a list quickly (LI-02).

    Every item says its values are ``estimated``: a line made from it keeps that source
    (``tlo_domain.items.to_draft``), so the plan flags it (DM-02).
    """
    return [Item.model_validate(item.model_dump()) for item in load_common_items().items]


# --- completion and import ---------------------------------------------------------------------


@router.post("/load-lists/complete", tags=["load lists"],
             summary="Complete draft lines into a load list")  # fmt: skip
def complete(body: Drafts, _: Writer) -> Completion:
    """Estimate missing weights, exclude lines without dimensions, report findings (SA-05)."""
    return _complete(body.name, tuple(body.drafts), body.stops, body.loading_openings,
                     body.fork_side_reach_cm)  # fmt: skip


@router.post("/load-lists/import", tags=["load lists"], summary="Import a CSV or Excel file")
async def import_file(request: Request, _: Writer, name: ListName = "Imported list") -> Completion:
    """Read a CSV or ``.xlsx`` body; any error stops the import and names row and column."""
    kind = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if kind in ("text/csv", "text/plain"):
        parser = parse_csv
    elif kind == _XLSX:
        parser = parse_xlsx
    else:
        raise ApiError(415, "unsupported_media_type",
                       f"send text/csv or {_XLSX}")  # fmt: skip
    body = await request.body()
    # Parsing and completion are CPU work: off the event loop, in the thread pool.
    result: ImportResult = await run_in_threadpool(parser, body)
    if result.errors:
        details = [FieldError(path=f"rows.{e.row}.{e.column}", message=e.message, type="import")
                   for e in result.errors[:200]]  # fmt: skip
        raise ApiError(422, "validation_error", "the file cannot be imported", details)
    stops = (None if result.stops is None
             else [Stop(id=s, sequence=n) for s, n in result.stops])  # fmt: skip
    return await run_in_threadpool(_complete, name, result.drafts, stops)


# --- load lists --------------------------------------------------------------------------------


@router.post("/load-lists", tags=["load lists"], summary="Save a load list", status_code=201)
def create_list(load_list: LoadList, request: Request, principal: Creator,
                customer_id: uuid.UUID | None = None) -> Saved:  # fmt: skip
    """Store a load list validated by the domain model, with its findings (LI-01, audited).

    ``customer_id`` names the customer the list is for (ADR-0056). A person whose roles are
    limited to some customers must name one of them. A list in the top-over lashing mode is
    refused where the deployment does not accept the mode (ADR-0079 section 4).
    """
    require_lashing_mode(load_list, request.app.state.lashing_mode)
    with _repository(request, principal) as repo:
        _may_give(repo, principal, customer_id)
        list_id = repo.add_load_list(load_list, customer_id=customer_id)
    return Saved(id=list_id, findings=list(check_load_list(load_list)))


@router.get("/load-lists", tags=["load lists"], summary="List the load lists")
def lists(request: Request, response: Response, principal: Reader, limit: Limit = 100,
          cursor: Cursor = None, offset: Offset = None) -> list[ListSummary]:  # fmt: skip
    """The load lists of the caller's customers, paged by name with a cursor (ADR-0052).

    A person whose roles cover every customer sees every list of the tenant (ADR-0056).
    """
    after, skip = start(cursor, offset)
    visible = visibility(principal, frozenset(READ_ROLES))
    with _repository(request, principal) as repo:
        records = repo.load_list_summaries(visible=visible, limit=limit + 1, offset=skip,
                                           after=after)  # fmt: skip
    shown = page(request, response, records, limit, lambda r: (r.name, r.id), offset=offset)
    return [ListSummary(id=r.id, name=r.name, lines=r.lines, units=r.units,
                        customer_id=r.customer_id) for r in shown]  # fmt: skip


@router.get("/load-lists/{list_id}", tags=["load lists"], summary="Read a load list")
def read_list(list_id: uuid.UUID, request: Request, principal: Reader) -> StoredList:
    """A stored load list with its current data-quality findings."""
    with _repository(request, principal) as repo:
        record = _readable(repo, principal, list_id)
    return StoredList(id=list_id, load_list=record.load_list, customer_id=record.customer_id,
                      findings=list(check_load_list(record.load_list)))  # fmt: skip


@router.put("/load-lists/{list_id}", tags=["load lists"], summary="Replace a load list")
def replace_list(list_id: uuid.UUID, load_list: LoadList, request: Request,
                 principal: Writer) -> Saved:  # fmt: skip
    """Replace a load list (LI-06: it stays editable at any time; audited).

    A list in the top-over lashing mode is refused where the deployment does not accept the
    mode (ADR-0079 section 4); turning the mode off is always accepted.
    """
    require_lashing_mode(load_list, request.app.state.lashing_mode)
    with _repository(request, principal) as repo:
        _writable(repo, principal, list_id)
        repo.update_load_list(list_id, load_list)
    return Saved(id=list_id, findings=list(check_load_list(load_list)))


@router.put("/load-lists/{list_id}/customer", tags=["load lists"],
            summary="Give a load list another customer", status_code=204)  # fmt: skip
def set_customer(list_id: uuid.UUID, body: ListCustomer, request: Request,
                 principal: Writer) -> Response:  # fmt: skip
    """Change the customer of a load list, or remove it (audited; ADR-0056).

    The caller must be able to change lists of both the old and the new customer. Plans
    computed before keep the customer they were computed for.
    """
    with _repository(request, principal) as repo:
        _writable(repo, principal, list_id)
        _may_give(repo, principal, body.customer_id)
        repo.set_load_list_customer(list_id, body.customer_id)
    return Response(status_code=204)


def _cell(value: object) -> str:
    """A CSV cell that no spreadsheet runs as a formula (OWASP CSV injection, threat T08).

    A spreadsheet may split a cell on any list separator, so every trigger that starts the
    text or follows a separator or line break gets an apostrophe, not only the first one.
    """
    if value is None:
        return ""
    if isinstance(value, float):
        text = repr(value)
        text = text.removesuffix(".0") if text.endswith(".0") else text
        return f"{text}0" if _AMBIGUOUS.fullmatch(text) else text
    return _FORMULA.sub("'", str(value))


def _draft(line: LoadLine) -> DraftLine:
    """The draft line the export writes for a line (an estimated band is estimated again)."""
    article, size = line.article, line.article.bounding_box()
    band = article.mass_source is DataSource.ESTIMATED and article.mass_low_kg is not None
    return DraftLine(
        id=line.id, designation=article.designation, reference=article.reference,
        quantity=line.quantity, length_cm=size.length_cm, width_cm=size.width_cm,
        height_cm=size.height_cm, dimensions_source=article.dimensions_source,
        gross_mass_kg=None if band else article.gross_mass_kg, mass_source=article.mass_source,
        categories=article.contents.categories, fragility=article.contents.fragility,
        stop_id=line.stop_id, group=line.group, priority=line.priority, remarks=line.remarks,
    )  # fmt: skip


def _not_exportable(load_list: LoadList) -> list[FieldError]:
    """What the CSV format cannot hold: lines that would not import back identically."""
    problems = []
    for index, line in enumerate(load_list.lines):
        again = complete_drafts((_draft(line),), default_rules()).lines
        if again != (line,):
            problems.append(FieldError(
                path=f"lines.{index}", type="export",
                message=f"line {line.id} holds data the CSV format cannot carry (shape, "
                "dangerous goods, stacking, orientation, packaging, parts or value)",
            ))  # fmt: skip
    used = {line.stop_id for line in load_list.lines}
    for index, stop in enumerate(load_list.stops):
        if stop.name is not None or stop.id not in used:
            problems.append(FieldError(path=f"stops.{index}", type="export",
                                       message=f"stop {stop.id}: a name or an unused stop "
                                       "cannot be exported"))  # fmt: skip
    return problems


_NOT_EXPORTABLE: Final = {
    "model": ErrorResponse,
    "description": "The list holds data the CSV format cannot carry",
}


@router.get("/load-lists/{list_id}/export.csv", tags=["load lists"],
            summary="Export a load list as CSV", response_class=Response,
            responses={200: {"content": {"text/csv": {}}}, 409: _NOT_EXPORTABLE})  # fmt: skip
def export_list(list_id: uuid.UUID, request: Request, principal: Reader) -> Response:
    """The list as CSV in the import format (IN-06); importing it gives the same list.

    Raises:
        ApiError: 409 if a line or stop holds data the format cannot carry; nothing is
            dropped silently.
    """
    with _repository(request, principal) as repo:
        load_list = _readable(repo, principal, list_id).load_list
    problems = _not_exportable(load_list)
    if problems:
        raise ApiError(409, "not_exportable",
                       "this list cannot be exported as CSV without losing data",
                       problems[:200])  # fmt: skip
    sequence = {stop.id: stop.sequence for stop in load_list.stops}
    out = io.StringIO()
    writer = csv.writer(out, delimiter=";", lineterminator="\n")
    writer.writerow(list(COLUMNS))
    for line in load_list.lines:
        draft = _draft(line)
        values: dict[str, object] = {
            "designation": draft.designation, "quantity": draft.quantity,
            "length_cm": draft.length_cm, "width_cm": draft.width_cm,
            "height_cm": draft.height_cm, "gross_mass_kg": draft.gross_mass_kg,
            "reference": draft.reference,
            "categories": ";".join(c.value for c in draft.categories),
            "fragility": draft.fragility, "stop": draft.stop_id,
            "stop_sequence": sequence.get(draft.stop_id or ""), "group": draft.group,
            "priority": draft.priority.value, "remarks": draft.remarks,
            "dimensions_source": draft.dimensions_source.value,
            "mass_source": draft.mass_source.value,
        }  # fmt: skip
        writer.writerow([_cell(values[column]) for column in COLUMNS])
    disposition = {"Content-Disposition": 'attachment; filename="load-list.csv"'}
    return Response(content=out.getvalue(), media_type="text/csv; charset=utf-8",
                    headers=disposition)  # fmt: skip
