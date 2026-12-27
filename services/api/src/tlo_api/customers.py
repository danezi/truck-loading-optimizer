"""Customer routes under ``/v1`` (SE-02, LI-04; ADR-0056).

A customer is a shipper the tenant loads for. Load lists and plans may belong to one, and a
person's roles may be limited to some customers: they then see and change only the lists and
plans of those customers, never those of another customer or without a customer.

- **Data.** A name and an optional reference (the code in the customer's ERP, unique in the
  tenant). No address, contact or person data (PD-01). Audited: an earlier name stays in the
  audit trail, so a customer is named by its company name or a pseudonymous reference, never
  by a private person's name.
- **Reading.** The roles that read load lists; a person limited to some customers sees only
  those, others answer 404.
- **Writing.** Data managers and administrators whose roles cover every site and every
  customer: a person limited to one customer cannot create or rename customers. A customer is
  never deleted, only archived (lists, plans and the audit trail name it); an archived
  customer takes no new load list.
- **API keys.** ``customers:read`` and ``customers:write`` (ADR-0051), so that an ERP can
  create a customer before sending its lists.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated, Final

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Engine
from sqlalchemy.exc import IntegrityError

from tlo_api.auth.deps import Requires
from tlo_api.auth.principal import Principal, Role, Scope, visibility
from tlo_api.db.repository import CustomerRecord, NotFoundError, Repository
from tlo_api.db.session import tenant_session
from tlo_api.errors import ApiError, FieldError
from tlo_api.paging import Cursor, Limit, Offset, page, start

__all__ = ["READ_ROLES", "WRITE_ROLES", "router"]

#: Roles that read customers: those that read load lists.
READ_ROLES: Final = frozenset({Role.PLANNER, Role.DOCK_MANAGER, Role.QHSE, Role.DATA_MANAGER,
                               Role.ADMIN})  # fmt: skip
#: Roles that create and change customers (on every site and customer).
WRITE_ROLES: Final = (Role.DATA_MANAGER, Role.ADMIN)

router = APIRouter(prefix="/v1")
Reader = Annotated[Principal, Depends(Requires(*READ_ROLES, scope=Scope.CUSTOMERS_READ))]
Writer = Annotated[Principal, Depends(Requires(*WRITE_ROLES, tenant_wide=True,
                                               scope=Scope.CUSTOMERS_WRITE))]  # fmt: skip
Creator = Annotated[Principal, Depends(Requires(*WRITE_ROLES, tenant_wide=True,
                                                scope=Scope.CUSTOMERS_WRITE,
                                                idempotent=True))]  # fmt: skip


class CustomerIn(BaseModel):
    """A customer to create or the new values of one.

    Use the company name or a pseudonymous reference, never a private person's name: every
    name is kept in the audit trail (PD-01).
    """

    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, Field(min_length=1, max_length=120, pattern=r"\S")]
    reference: Annotated[str, Field(min_length=1, max_length=64, pattern=r"\S")] | None = None
    archived: bool = False


class CustomerOut(BaseModel):
    """A customer of the tenant."""

    id: uuid.UUID
    name: str
    reference: str | None
    archived: bool


class Created(BaseModel):
    """The identifier of a created record."""

    id: uuid.UUID


@contextmanager
def _repository(request: Request, principal: Principal) -> Iterator[Repository]:
    """A repository in a tenant session of the principal; commits on success."""
    engine: Engine | None = getattr(request.app.state, "engine", None)
    if engine is None:
        raise ApiError(503, "service_unavailable", "the database is not configured")
    with tenant_session(engine, principal.tenant_id, principal.actor) as session:
        yield Repository(session, principal.tenant_id)


def _out(record: CustomerRecord) -> CustomerOut:
    return CustomerOut(id=record.id, name=record.name, reference=record.reference,
                       archived=record.archived)  # fmt: skip


def _not_found() -> ApiError:
    return ApiError(404, "not_found", "no such customer")


def _taken() -> ApiError:
    detail = FieldError(path="reference", message="this reference is taken", type="conflict")
    return ApiError(409, "conflict", "this reference is taken", [detail])


@router.get("/customers", tags=["customers"], summary="List the customers")
def customers(request: Request, response: Response, principal: Reader, limit: Limit = 100,
              cursor: Cursor = None, offset: Offset = None) -> list[CustomerOut]:  # fmt: skip
    """The customers the caller's roles cover, by name, paged with a cursor (ADR-0052)."""
    after, skip = start(cursor, offset)
    visible = visibility(principal, READ_ROLES)
    with _repository(request, principal) as repo:
        found = repo.customers(visible=visible, limit=limit + 1, offset=skip, after=after)
    return [_out(r) for r in page(request, response, found, limit, lambda r: (r.name, r.id),
                                  offset=offset)]  # fmt: skip


@router.get("/customers/{customer_id}", tags=["customers"], summary="Read a customer")
def read_customer(customer_id: uuid.UUID, request: Request, principal: Reader) -> CustomerOut:
    """A customer the caller's roles cover (404 otherwise)."""
    if not principal.has(READ_ROLES, None, customer_id):
        raise _not_found()
    with _repository(request, principal) as repo:
        try:
            return _out(repo.customer(customer_id))
        except NotFoundError:
            raise _not_found() from None


@router.post("/customers", tags=["customers"], summary="Create a customer", status_code=201)
def create_customer(body: CustomerIn, request: Request, principal: Creator) -> Created:
    """Create a customer (audited); a reference already used in the tenant answers 409."""
    if body.archived:
        raise ApiError(
            422,
            "validation_error",
            "the request is invalid",
            [
                FieldError(
                    path="archived", message="a new customer is not archived", type="value_error"
                )
            ],
        )
    try:
        with _repository(request, principal) as repo:
            return Created(id=repo.add_customer(body.name, body.reference))
    except IntegrityError:  # the unique reference (also when two requests race)
        raise _taken() from None


@router.put("/customers/{customer_id}", tags=["customers"], summary="Change a customer",
            status_code=204)  # fmt: skip
def replace_customer(customer_id: uuid.UUID, body: CustomerIn, request: Request,
                     principal: Writer) -> Response:  # fmt: skip
    """Rename, re-reference, archive or restore a customer (audited; never deleted)."""
    try:
        with _repository(request, principal) as repo:
            try:
                repo.update_customer(customer_id, name=body.name, reference=body.reference,
                                     archived=body.archived)  # fmt: skip
            except NotFoundError:
                raise _not_found() from None
    except IntegrityError:
        raise _taken() from None
    return Response(status_code=204)
