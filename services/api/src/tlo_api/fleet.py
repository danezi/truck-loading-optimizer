"""Fleet, article and catalogue routes under ``/v1`` (FL-01, FL-08, MA-01, MA-03, MA-07).

- **Vehicles.** Create, read, replace and archive; copy from a catalogue model with the user's
  values (FL-08, ADR-0024). A vehicle belongs to one site or to every site of the tenant.
- **Articles.** Create, read, replace and archive (packaging strength MA-03 and dangerous
  goods MA-07 are part of the article model). References may repeat; the identifier is the key.
- **Archive.** Only the archive routes archive: a create or a replacement never changes the
  flag. Archived records are left out of lists unless asked for, so planning never picks them,
  and stay readable by identifier for history (plans that used them).
- **Validation.** Bodies are the domain models: every breach comes back as a 422 with the
  field path of each problem (ADR-0026), also when a catalogue copy breaks a vehicle rule.
- **Roles and sites.** Planners, dock managers, QHSE, data managers and administrators read;
  data managers and administrators write. A role on one site reaches that site's vehicles and
  those for every site (lists filter in SQL); writing a vehicle for every site, and any article
  (shared master data), needs the role on every site. A record the caller cannot read answers
  404, also to a writer of another site, so identifiers reveal nothing; a readable record the
  caller may not change answers 403.
- **Lists.** Paginated with ``limit`` (at most 500) and ``offset``.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from functools import cache
from typing import Annotated, Final

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import Engine
from tlo_domain.article import Article
from tlo_domain.base import Label
from tlo_domain.catalog import (
    Catalog,
    CatalogEntry,
    CatalogField,
    IncompleteEntryError,
    LicenceCategory,
    adjust,
    load_default_catalog,
    to_vehicle,
)
from tlo_domain.vehicle import Support, Vehicle

from tlo_api.auth.deps import Requires
from tlo_api.auth.principal import ANY_CUSTOMER, Principal, Role, Scope
from tlo_api.db.repository import NotFoundError, Repository, VehicleRecord
from tlo_api.db.session import tenant_session
from tlo_api.errors import ApiError, FieldError
from tlo_api.paging import Cursor, Limit, Offset, page, start

__all__ = ["READ_ROLES", "WRITE_ROLES", "router"]

#: Roles that read the fleet and articles (to plan, load, check).
READ_ROLES: Final = frozenset({Role.PLANNER, Role.DOCK_MANAGER, Role.QHSE, Role.DATA_MANAGER,
                               Role.ADMIN})  # fmt: skip
#: Roles that create, change and archive master data.
WRITE_ROLES: Final = frozenset({Role.DATA_MANAGER, Role.ADMIN})


router = APIRouter(prefix="/v1")
# API keys reach these routes with the scope of their resource (ADR-0051).
Reader = Annotated[Principal, Depends(Requires(*READ_ROLES, scope=Scope.FLEET_READ))]
Writer = Annotated[Principal, Depends(Requires(*WRITE_ROLES, scope=Scope.FLEET_WRITE))]
ArticleReader = Annotated[Principal, Depends(Requires(*READ_ROLES, scope=Scope.ARTICLES_READ))]
ArticleWriter = Annotated[Principal, Depends(Requires(*WRITE_ROLES, scope=Scope.ARTICLES_WRITE))]
# Routes that create or change records answer a repeated Idempotency-Key once (ADR-0052).
Creator = Annotated[Principal, Depends(Requires(*WRITE_ROLES, scope=Scope.FLEET_WRITE,
                                                idempotent=True))]  # fmt: skip
ArticleCreator = Annotated[Principal, Depends(Requires(*WRITE_ROLES, scope=Scope.ARTICLES_WRITE,
                                                       idempotent=True))]  # fmt: skip
Archived = Annotated[bool, Query()]


class VehicleIn(BaseModel):
    """A vehicle and the site it belongs to (none: every site of the tenant)."""

    model_config = ConfigDict(extra="forbid")

    vehicle: Vehicle
    site_id: uuid.UUID | None = None


class VehicleOut(BaseModel):
    """A stored vehicle."""

    id: uuid.UUID
    archived: bool
    site_id: uuid.UUID | None
    catalogue_entry: str | None
    vehicle: Vehicle


class CatalogueCopy(BaseModel):
    """A copy of a catalogue model with the user's values (FL-08, LO-09).

    ``changes`` fill or replace catalogue values (cm, kg); ``accept_unverified`` confirms the
    unverified values shown with their sources; ``supports`` are the axle groups and kingpin
    of the actual vehicle, from its papers. ``make`` and ``registration`` identify it (FL-01).
    """

    model_config = ConfigDict(extra="forbid")

    entry_id: Annotated[str, Field(min_length=1, max_length=64)]
    name: Label
    make: Label | None = None
    registration: Label | None = None
    changes: dict[CatalogField, Annotated[float, Field(gt=0, le=1_000_000)]] = {}
    licence: LicenceCategory | None = None
    accept_unverified: bool = False
    supports: Annotated[list[Support], Field(max_length=8)] = []
    site_id: uuid.UUID | None = None


class SiteOut(BaseModel):
    """A site (depot, warehouse) of the tenant."""

    id: uuid.UUID
    name: str


class ArticleOut(BaseModel):
    """A stored article."""

    id: uuid.UUID
    archived: bool
    article: Article


class Created(BaseModel):
    """The identifier of a created record."""

    id: uuid.UUID


@cache
def _catalogue() -> Catalog:
    """The shipped catalogue, read once (it never changes while the API runs)."""
    return load_default_catalog()


@contextmanager
def _repository(request: Request, principal: Principal) -> Iterator[Repository]:
    """A repository in a tenant session of the principal; commits on success."""
    engine: Engine | None = getattr(request.app.state, "engine", None)
    if engine is None:
        raise ApiError(503, "service_unavailable", "the database is not configured")
    with tenant_session(engine, principal.tenant_id, principal.actor) as session:
        yield Repository(session, principal.tenant_id)


def _may(principal: Principal, roles: frozenset[Role], site_id: uuid.UUID | None) -> bool:
    """A change: a role on the site, or on every site when the record is for every site.

    Vehicles and articles are the tenant's own resources, not a customer's: only a grant on
    every customer changes them (ADR-0056).
    """
    if site_id is None:
        return principal.has(roles, tenant_wide=True)
    return principal.has(roles, site_id)


def _sites(principal: Principal, roles: frozenset[Role]) -> frozenset[uuid.UUID] | None:
    """The sites whose vehicles the principal reads with ``roles``; ``None`` for every site.

    Any grant counts, whatever its customer: a person working for one customer plans with the
    vehicles of their sites (ADR-0056).
    """
    held = [grant for grant in principal.grants if grant.role in roles]
    if any(grant.site_id is None for grant in held):
        return None
    return frozenset(grant.site_id for grant in held if grant.site_id is not None)


def _invalid(path: str, message: str, kind: str) -> ApiError:
    return ApiError(422, "validation_error", "the request is invalid",
                    [FieldError(path=path, message=message, type=kind)])  # fmt: skip


def _not_found(what: str) -> ApiError:
    return ApiError(404, "not_found", f"no such {what}")


def _forbidden() -> ApiError:
    return ApiError(403, "forbidden", "your role does not cover this site")


def _out(record: VehicleRecord) -> VehicleOut:
    return VehicleOut(id=record.id, archived=record.vehicle.archived, site_id=record.site_id,
                      catalogue_entry=record.catalogue_entry, vehicle=record.vehicle)  # fmt: skip


# --- catalogue ---------------------------------------------------------------------------------


@router.get("/catalogue", tags=["fleet"], summary="List the vehicle catalogue")
def catalogue(_: Reader) -> list[CatalogEntry]:
    """Standard models and rental categories, each value with its source or flag (FL-08)."""
    return list(_catalogue().entries)


# --- sites -------------------------------------------------------------------------------------


@router.get("/sites", tags=["fleet"], summary="List the sites")
def sites(request: Request, response: Response, principal: Reader, limit: Limit = 100,
          cursor: Cursor = None, offset: Offset = None) -> list[SiteOut]:  # fmt: skip
    """The sites the reader's roles cover, to say where a vehicle belongs (FL-01).

    Paged by name with a cursor (``Link: rel="next"``, ADR-0052).
    """
    after, skip = start(cursor, offset)
    with _repository(request, principal) as repo:
        found = repo.sites(_sites(principal, READ_ROLES), limit=limit + 1, offset=skip,
                           after=after)  # fmt: skip
    shown = page(request, response, found, limit, lambda s: (s[1], s[0]), offset=offset)
    return [SiteOut(id=i, name=n) for i, n in shown]


# --- vehicles ----------------------------------------------------------------------------------


@router.get("/vehicles", tags=["fleet"], summary="List the vehicles")
def vehicles(request: Request, response: Response, principal: Reader,
             include_archived: Archived = False, limit: Limit = 100, cursor: Cursor = None,
             offset: Offset = None) -> list[VehicleOut]:  # fmt: skip
    """The vehicles of the reader's sites; archived ones only on request (FL-01).

    Paged by name with a cursor (``Link: rel="next"``, ADR-0052).
    """
    after, skip = start(cursor, offset)
    with _repository(request, principal) as repo:
        records = repo.vehicle_records(include_archived=include_archived,
                                       sites=_sites(principal, READ_ROLES), limit=limit + 1,
                                       offset=skip, after=after)  # fmt: skip
    shown = page(request, response, records, limit, lambda r: (r.sort_name, r.id),
                 offset=offset)  # fmt: skip
    return [_out(r) for r in shown]


def _check_new(repo: Repository, vehicle: Vehicle, site_id: uuid.UUID | None) -> None:
    """A new or replacing vehicle: a known site, and no archive flag (archive routes only)."""
    if vehicle.archived:
        raise _invalid("vehicle.archived", "archive with the archive route", "value_error")
    if site_id is not None and not repo.has_site(site_id):
        raise _invalid("site_id", "unknown site", "unknown_site")


@router.post("/vehicles", tags=["fleet"], summary="Create a vehicle", status_code=201)
def create_vehicle(body: VehicleIn, request: Request, principal: Creator) -> Created:
    """Store a vehicle validated by the domain model (FL-01, audited)."""
    if not _may(principal, WRITE_ROLES, body.site_id):
        raise _forbidden()
    with _repository(request, principal) as repo:
        _check_new(repo, body.vehicle, body.site_id)
        return Created(id=repo.add_vehicle(body.vehicle, site_id=body.site_id))


def _copy_errors(error: ValidationError) -> list[FieldError]:
    """Field paths of a completed catalogue vehicle that breaks a domain rule."""
    details = []
    for problem in error.errors():
        location = ".".join(str(p) for p in problem.get("loc", ()))
        details.append(FieldError(path=f"vehicle.{location}" if location else "vehicle",
                                  message=str(problem.get("msg", "")),
                                  type=str(problem.get("type", ""))))  # fmt: skip
    return details


@router.post("/vehicles/from-catalogue", tags=["fleet"], status_code=201,
             summary="Create a vehicle from a catalogue model")  # fmt: skip
def copy_vehicle(body: CatalogueCopy, request: Request, principal: Creator) -> Created:
    """Copy a catalogue model, apply the user's values and store the vehicle (FL-08).

    A missing value, or an unverified one not accepted, is a 422 naming each field; a completed
    vehicle that breaks a rule of the domain model is a 422 with the vehicle's field paths.
    """
    if not _may(principal, WRITE_ROLES, body.site_id):
        raise _forbidden()
    try:
        entry = _catalogue().entry(body.entry_id)
    except KeyError:
        raise _invalid("entry_id", "no such catalogue entry", "unknown") from None
    try:
        copy = adjust(entry, body.changes, new_id=f"copy-{uuid.uuid4().hex[:12]}",
                      name=body.name, licence=body.licence)  # fmt: skip
        vehicle = to_vehicle(copy, accept_unverified=body.accept_unverified,
                             supports=tuple(body.supports))  # fmt: skip
        vehicle = vehicle.model_copy(update={"make": body.make,
                                             "registration": body.registration})  # fmt: skip
    except IncompleteEntryError as error:
        details = [FieldError(path=f"changes.{f}", message="missing", type="missing")
                   for f in error.missing] + [
                  FieldError(path=f"changes.{f}", message="unverified: confirm or replace it",
                             type="unverified") for f in error.unverified]  # fmt: skip
        if error.layout_unverified:
            # The multi-temperature layout of the model is unverified (LO-09, ADR-0069).
            details.append(FieldError(path="multi_temperature", message="unverified: confirm it",
                                      type="unverified"))  # fmt: skip
        raise ApiError(422, "validation_error", "the catalogue model is incomplete",
                       details) from None  # fmt: skip
    except ValidationError as error:
        raise ApiError(422, "validation_error", "the completed vehicle is invalid",
                       _copy_errors(error)) from None  # fmt: skip
    with _repository(request, principal) as repo:
        _check_new(repo, vehicle, body.site_id)
        return Created(id=repo.add_vehicle(vehicle, site_id=body.site_id,
                                           catalogue_entry=entry.id))  # fmt: skip


def _readable_vehicle(repo: Repository, principal: Principal,
                      vehicle_id: uuid.UUID) -> VehicleRecord:  # fmt: skip
    """The vehicle, when the principal may read it (404 otherwise, whatever the reason)."""
    try:
        record = repo.vehicle_record(vehicle_id)
    except NotFoundError:
        raise _not_found("vehicle") from None
    if not principal.has(READ_ROLES, record.site_id, ANY_CUSTOMER):
        raise _not_found("vehicle")
    return record


@router.get("/vehicles/{vehicle_id}", tags=["fleet"], summary="Read a vehicle")
def read_vehicle(vehicle_id: uuid.UUID, request: Request, principal: Reader) -> VehicleOut:
    """A vehicle, archived or not (history)."""
    with _repository(request, principal) as repo:
        return _out(_readable_vehicle(repo, principal, vehicle_id))


@router.put("/vehicles/{vehicle_id}", tags=["fleet"], summary="Replace a vehicle",
            status_code=204)  # fmt: skip
def replace_vehicle(vehicle_id: uuid.UUID, body: VehicleIn, request: Request,
                    principal: Writer) -> Response:  # fmt: skip
    """Replace a vehicle (audited; the archive flag stays). Moving it needs both sites."""
    with _repository(request, principal) as repo:
        record = _readable_vehicle(repo, principal, vehicle_id)
        if not (_may(principal, WRITE_ROLES, record.site_id)
                and _may(principal, WRITE_ROLES, body.site_id)):  # fmt: skip
            raise _forbidden()
        _check_new(repo, body.vehicle, body.site_id)
        repo.update_vehicle(vehicle_id, body.vehicle, site_id=body.site_id)
    return Response(status_code=204)


@router.post("/vehicles/{vehicle_id}/archive", tags=["fleet"], summary="Archive a vehicle",
             status_code=204)  # fmt: skip
def archive_vehicle(vehicle_id: uuid.UUID, request: Request, principal: Creator) -> Response:
    """Hide a vehicle from planning; it stays for the plans that used it (FL-01)."""
    with _repository(request, principal) as repo:
        record = _readable_vehicle(repo, principal, vehicle_id)
        if not _may(principal, WRITE_ROLES, record.site_id):
            raise _forbidden()
        repo.archive_vehicle(vehicle_id)
    return Response(status_code=204)


# --- articles ----------------------------------------------------------------------------------


@router.get("/articles", tags=["articles"], summary="List the articles")
def articles(request: Request, response: Response, principal: ArticleReader,
             include_archived: Archived = False, limit: Limit = 100, cursor: Cursor = None,
             offset: Offset = None) -> list[ArticleOut]:  # fmt: skip
    """The tenant's articles; archived ones only on request (MA-01).

    Paged by reference with a cursor (``Link: rel="next"``, ADR-0052).
    """
    after, skip = start(cursor, offset)
    with _repository(request, principal) as repo:
        records = repo.article_records(include_archived=include_archived, limit=limit + 1,
                                       offset=skip, after=after)  # fmt: skip
    shown = page(request, response, records, limit, lambda r: (r.sort_name, r.id),
                 offset=offset)  # fmt: skip
    return [ArticleOut(id=r.id, archived=r.archived, article=r.article) for r in shown]


@router.post("/articles", tags=["articles"], summary="Create an article", status_code=201)
def create_article(article: Article, request: Request, principal: ArticleCreator) -> Created:
    """Store an article validated by the domain model (MA-01, MA-03, MA-07; audited)."""
    if not _may(principal, WRITE_ROLES, None):
        raise _forbidden()
    with _repository(request, principal) as repo:
        return Created(id=repo.add_article(article))


@router.get("/articles/{article_id}", tags=["articles"], summary="Read an article")
def read_article(article_id: uuid.UUID, request: Request, principal: ArticleReader) -> ArticleOut:
    """An article, archived or not (history)."""
    with _repository(request, principal) as repo:
        try:
            r = repo.article_record(article_id)
        except NotFoundError:
            raise _not_found("article") from None
    return ArticleOut(id=r.id, archived=r.archived, article=r.article)


@router.put("/articles/{article_id}", tags=["articles"], summary="Replace an article",
            status_code=204)  # fmt: skip
def replace_article(article_id: uuid.UUID, article: Article, request: Request,
                    principal: ArticleWriter) -> Response:  # fmt: skip
    """Replace an article (audited; the archive flag stays); articles serve every site."""
    if not _may(principal, WRITE_ROLES, None):
        raise _forbidden()
    with _repository(request, principal) as repo:
        try:
            repo.update_article(article_id, article)
        except NotFoundError:
            raise _not_found("article") from None
    return Response(status_code=204)


@router.post("/articles/{article_id}/archive", tags=["articles"], summary="Archive an article",
             status_code=204)  # fmt: skip
def archive_article(article_id: uuid.UUID, request: Request,
                    principal: ArticleCreator) -> Response:  # fmt: skip
    """Hide an article from planning; it stays for the lists and plans that used it."""
    if not _may(principal, WRITE_ROLES, None):
        raise _forbidden()
    with _repository(request, principal) as repo:
        try:
            repo.archive_article(article_id)
        except NotFoundError:
            raise _not_found("article") from None
    return Response(status_code=204)
