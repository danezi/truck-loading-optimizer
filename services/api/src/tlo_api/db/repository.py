"""Repositories: the only way the API reads and writes business data (SE-05; ADR-0027).

A :class:`Repository` works inside a tenant session (:func:`tlo_api.db.session.tenant_session`)
and adds ``tenant_id = <its tenant>`` to every query: with row-level security that makes two
independent barriers between tenants. Data goes in and out as validated domain models; what is
stored is their JSON, so a stored record always validates again.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from typing import Any, Final, TypeVar

from sqlalchemy import (
    ColumnElement,
    Integer,
    Select,
    Uuid,
    and_,
    column,
    delete,
    false,
    func,
    literal,
    or_,
    select,
    true,
    tuple_,
    update,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Session
from tlo_domain.article import Article
from tlo_domain.load_list import LoadList
from tlo_domain.plan import LoadPlan
from tlo_domain.vehicle import Vehicle

from tlo_api.auth.principal import Visibility
from tlo_api.db.models import (
    ArticleRow,
    CustomerRow,
    LoadListRow,
    PlacementRow,
    PlanRow,
    SiteRow,
    VehicleRow,
)

#: A sort key of a listing: a name (or reference), then the identifier (cursor pagination).
SortKey = tuple[str, uuid.UUID]


def _after(name: Any, record_id: Any, after: SortKey) -> ColumnElement[bool]:
    """``(name, id) > after``: a row-value comparison, in the same order as ``ORDER BY``."""
    return tuple_(name, record_id) > tuple_(literal(after[0]), literal(after[1], Uuid))


__all__ = [
    "PLAN_STATUSES",
    "ArticleRecord",
    "CustomerRecord",
    "LoadListRecord",
    "LoadListSummary",
    "NotFoundError",
    "PlanRecord",
    "PlanSummary",
    "Repository",
    "VehicleRecord",
]

#: Review status of a stored plan: computed, re-checked by the validator, accepted by it but
#: leaving a mandatory unit out, or refused by it (ADR-0030).
PLAN_STATUSES: Final = ("draft", "validated", "incomplete", "refused")

_Row = TypeVar("_Row", VehicleRow, ArticleRow, LoadListRow, PlanRow, CustomerRow)


def _visible(visible: Visibility, customer: Any, site: Any = None) -> ColumnElement[bool]:
    """The SQL form of :func:`tlo_api.auth.principal.visibility` (SE-02, ADR-0056).

    A row is kept when one ``(site, customer)`` pair covers it, both in the same pair: a site
    pair keeps rows of that site and rows without a site; a customer pair keeps only rows of
    that customer, never rows without one. Without a ``site`` column (load lists, customers)
    only the customer counts. ``None`` keeps everything; an empty set nothing.
    """
    if visible is None:
        return true()
    clauses: list[ColumnElement[bool]] = []
    for site_id, customer_id in sorted(visible, key=str):
        parts: list[ColumnElement[bool]] = []
        if site is not None and site_id is not None:
            parts.append(or_(site.is_(None), site == site_id))
        if customer_id is not None:
            parts.append(customer == customer_id)
        clauses.append(and_(true(), *parts))
    return or_(false(), *clauses)


@dataclass(frozen=True)
class VehicleRecord:
    """A stored vehicle with its identifier, site and catalogue origin (FL-01, FL-08)."""

    id: uuid.UUID
    vehicle: Vehicle
    site_id: uuid.UUID | None
    catalogue_entry: str | None
    #: The stored ``name`` column the listings are ordered by (the cursor key, ADR-0052).
    sort_name: str


@dataclass(frozen=True)
class PlanRecord:
    """A stored plan with its status, vehicle (and the vehicle's site) and load list."""

    id: uuid.UUID
    plan: LoadPlan
    status: str
    vehicle_id: uuid.UUID | None
    site_id: uuid.UUID | None
    load_list_id: uuid.UUID | None
    customer_id: uuid.UUID | None = None


@dataclass(frozen=True)
class PlanSummary:
    """A stored plan in a listing: counted in SQL, never loaded (threat T17).

    ``unplaced`` counts the units left out and the pieces of the lines that were not planned.
    """

    id: uuid.UUID
    name: str
    status: str
    vehicle_id: uuid.UUID | None
    load_list_id: uuid.UUID | None
    placed: int
    unplaced: int
    customer_id: uuid.UUID | None = None


@dataclass(frozen=True)
class LoadListRecord:
    """A stored load list with its customer (``None``: no customer)."""

    id: uuid.UUID
    load_list: LoadList
    customer_id: uuid.UUID | None


@dataclass(frozen=True)
class LoadListSummary:
    """A stored load list in a listing: counted in SQL, never loaded (threat T17)."""

    id: uuid.UUID
    name: str
    lines: int
    units: int
    customer_id: uuid.UUID | None


@dataclass(frozen=True)
class CustomerRecord:
    """A customer of the tenant (SE-02, ADR-0056): a name and an ERP reference, nothing more."""

    id: uuid.UUID
    name: str
    reference: str | None
    archived: bool


@dataclass(frozen=True)
class ArticleRecord:
    """A stored article with its identifier and archive flag (MA-01)."""

    id: uuid.UUID
    article: Article
    archived: bool
    #: The stored ``reference`` column the listings are ordered by (the cursor key, ADR-0052).
    sort_name: str


class NotFoundError(LookupError):
    """Raised when a record does not exist for this tenant (another tenant's never does)."""


class Repository:
    """Business data of one tenant, as domain models."""

    def __init__(self, session: Session, tenant_id: uuid.UUID) -> None:
        """Work in ``session`` for ``tenant_id`` (the session's own tenant)."""
        self.session, self.tenant_id = session, tenant_id

    def _scoped(self, model: type[_Row]) -> Select[_Row]:
        return select(model).where(model.tenant_id == self.tenant_id)

    def _get(self, model: type[_Row], record_id: uuid.UUID) -> _Row:
        row = self.session.scalars(self._scoped(model).where(model.id == record_id)).first()
        if row is None:
            raise NotFoundError(f"no {model.__tablename__} record {record_id}")
        return row

    def _add(self, row: _Row) -> uuid.UUID:
        row.id = uuid.uuid4()
        row.tenant_id = self.tenant_id
        self.session.add(row)
        self.session.flush()
        return row.id

    @staticmethod
    def _json(model: Vehicle | Article | LoadList) -> dict[str, Any]:
        return model.model_dump(mode="json")

    # --- vehicles (FL-01, FL-08) ---------------------------------------------------------------

    def add_vehicle(self, vehicle: Vehicle, *, site_id: uuid.UUID | None = None,
                    catalogue_entry: str | None = None) -> uuid.UUID:  # fmt: skip
        """Store a vehicle and return its identifier."""
        row = VehicleRow(name=vehicle.name, site_id=site_id, archived=vehicle.archived,
                         catalogue_entry=catalogue_entry, data=self._json(vehicle))  # fmt: skip
        return self._add(row)

    def vehicle(self, vehicle_id: uuid.UUID) -> Vehicle:
        """A stored vehicle.

        Raises:
            NotFoundError: If the tenant has no such vehicle.
        """
        return Vehicle.model_validate(self._get(VehicleRow, vehicle_id).data)

    def vehicles(self, *, include_archived: bool = False) -> list[tuple[uuid.UUID, Vehicle]]:
        """The tenant's vehicles by name; archived ones only on request (kept for history)."""
        query = self._scoped(VehicleRow).order_by(VehicleRow.name, VehicleRow.id)
        if not include_archived:
            query = query.where(VehicleRow.archived.is_(False))
        return [(row.id, Vehicle.model_validate(row.data)) for row in self.session.scalars(query)]

    def archive_vehicle(self, vehicle_id: uuid.UUID) -> None:
        """Hide a vehicle from planning without deleting it (FL-01)."""
        row = self._get(VehicleRow, vehicle_id)
        archived = Vehicle.model_validate(row.data).model_copy(update={"archived": True})
        row.archived = True
        row.data = self._json(Vehicle.model_validate(archived.model_dump()))
        self.session.flush()

    @staticmethod
    def _vehicle_record(row: VehicleRow) -> VehicleRecord:
        return VehicleRecord(row.id, Vehicle.model_validate(row.data), row.site_id,
                             row.catalogue_entry, row.name)  # fmt: skip

    def vehicle_record(self, vehicle_id: uuid.UUID) -> VehicleRecord:
        """A stored vehicle with its site and catalogue origin.

        Raises:
            NotFoundError: If the tenant has no such vehicle.
        """
        return self._vehicle_record(self._get(VehicleRow, vehicle_id))

    def vehicle_records(self, *, include_archived: bool = False,
                        sites: frozenset[uuid.UUID] | None = None, limit: int = 100,
                        offset: int = 0, after: SortKey | None = None
                        ) -> list[VehicleRecord]:  # fmt: skip
        """The tenant's vehicles by name; archived ones only on request (kept for history).

        Args:
            include_archived: Also list archived vehicles.
            sites: Only vehicles of these sites and those for every site; ``None`` for all.
            limit: Most records returned.
            offset: Records skipped first (pagination, deprecated).
            after: Only vehicles after this ``(name, id)`` (cursor pagination).
        """
        query = self._scoped(VehicleRow).order_by(VehicleRow.name, VehicleRow.id)
        if after is not None:
            query = query.where(_after(VehicleRow.name, VehicleRow.id, after))
        if not include_archived:
            query = query.where(VehicleRow.archived.is_(False))
        if sites is not None:
            query = query.where(or_(VehicleRow.site_id.is_(None), VehicleRow.site_id.in_(sites)))
        query = query.limit(limit).offset(offset)
        return [self._vehicle_record(row) for row in self.session.scalars(query)]

    def update_vehicle(self, vehicle_id: uuid.UUID, vehicle: Vehicle, *,
                       site_id: uuid.UUID | None) -> None:  # fmt: skip
        """Replace a stored vehicle (audited); its catalogue origin and archive flag are kept.

        Raises:
            NotFoundError: If the tenant has no such vehicle.
        """
        row = self._get(VehicleRow, vehicle_id)
        # The archive flag is changed only by archive_vehicle: a replacement keeps it.
        kept = Vehicle.model_validate({**self._json(vehicle), "archived": row.archived})
        row.name, row.site_id, row.data = kept.name, site_id, self._json(kept)
        self.session.flush()

    def has_site(self, site_id: uuid.UUID) -> bool:
        """True if the tenant has this site."""
        query = select(SiteRow.id).where(SiteRow.tenant_id == self.tenant_id, SiteRow.id == site_id)
        return self.session.scalars(query).first() is not None

    def sites(self, only: frozenset[uuid.UUID] | None = None, *, limit: int = 100,
              offset: int = 0, after: SortKey | None = None
              ) -> list[tuple[uuid.UUID, str]]:  # fmt: skip
        """``(id, name)`` of the tenant's sites by name; ``only`` limits them.

        ``after`` keeps only the sites after that ``(name, id)`` (cursor pagination).
        """
        query = select(SiteRow.id, SiteRow.name).where(SiteRow.tenant_id == self.tenant_id)
        if after is not None:
            query = query.where(_after(SiteRow.name, SiteRow.id, after))
        if only is not None:
            query = query.where(SiteRow.id.in_(only))
        query = query.order_by(SiteRow.name, SiteRow.id).limit(limit).offset(offset)
        return [(i, n) for i, n in self.session.execute(query)]

    # --- articles (MA-01) ------------------------------------------------------------------------

    def add_article(self, article: Article) -> uuid.UUID:
        """Store an article and return its identifier."""
        return self._add(ArticleRow(reference=article.reference, data=self._json(article)))

    def article_records(self, *, include_archived: bool = False, limit: int = 100,
                        offset: int = 0, after: SortKey | None = None
                        ) -> list[ArticleRecord]:  # fmt: skip
        """The tenant's articles by reference; archived ones only on request.

        References may repeat (variants of one product); the identifier is the key. ``after``
        keeps only the articles after that ``(reference, id)`` (cursor pagination).
        """
        query = self._scoped(ArticleRow).order_by(ArticleRow.reference, ArticleRow.id)
        if after is not None:
            query = query.where(_after(ArticleRow.reference, ArticleRow.id, after))
        if not include_archived:
            query = query.where(ArticleRow.archived.is_(False))
        query = query.limit(limit).offset(offset)
        return [ArticleRecord(row.id, Article.model_validate(row.data), row.archived, row.reference)
                for row in self.session.scalars(query)]  # fmt: skip

    def article_record(self, article_id: uuid.UUID) -> ArticleRecord:
        """A stored article with its archive flag.

        Raises:
            NotFoundError: If the tenant has no such article.
        """
        row = self._get(ArticleRow, article_id)
        return ArticleRecord(row.id, Article.model_validate(row.data), row.archived, row.reference)

    def update_article(self, article_id: uuid.UUID, article: Article) -> None:
        """Replace a stored article (audited); the archive flag is kept.

        Raises:
            NotFoundError: If the tenant has no such article.
        """
        row = self._get(ArticleRow, article_id)
        row.reference, row.data = article.reference, self._json(article)
        self.session.flush()

    def archive_article(self, article_id: uuid.UUID) -> None:
        """Hide an article from planning without deleting it (MA-01).

        Raises:
            NotFoundError: If the tenant has no such article.
        """
        self._get(ArticleRow, article_id).archived = True
        self.session.flush()

    def article(self, article_id: uuid.UUID) -> Article:
        """A stored article.

        Raises:
            NotFoundError: If the tenant has no such article.
        """
        return Article.model_validate(self._get(ArticleRow, article_id).data)

    # --- load lists (LI-01) ----------------------------------------------------------------------

    def add_load_list(self, load_list: LoadList, *,
                      customer_id: uuid.UUID | None = None) -> uuid.UUID:  # fmt: skip
        """Store a load list, for a customer or none, and return its identifier."""
        return self._add(LoadListRow(name=load_list.name, customer_id=customer_id,
                                     data=self._json(load_list)))  # fmt: skip

    def load_list_summaries(self, *, visible: Visibility = None, limit: int = 100,
                            offset: int = 0, after: SortKey | None = None
                            ) -> list[LoadListSummary]:  # fmt: skip
        """The tenant's load lists by name, then identifier, paginated.

        Counted in SQL: a listing never loads nor validates the lists themselves (threat T17).
        ``visible`` keeps only the lists of those customers (:func:`_visible`); ``after`` keeps
        only the lists after that ``(name, id)`` (cursor pagination).
        """
        lines = LoadListRow.data["lines"]
        element = func.jsonb_array_elements(lines).table_valued(
            column("value", JSONB)).render_derived()  # fmt: skip
        units = (select(func.coalesce(func.sum(element.c.value["quantity"].astext.cast(Integer)),
                                      0))
                 .select_from(element).scalar_subquery())  # fmt: skip
        query = (select(LoadListRow.id, LoadListRow.name, func.jsonb_array_length(lines), units,
                        LoadListRow.customer_id)
                 .where(LoadListRow.tenant_id == self.tenant_id,
                        _visible(visible, LoadListRow.customer_id))
                 .order_by(LoadListRow.name, LoadListRow.id)
                 .limit(limit).offset(offset))  # fmt: skip
        if after is not None:
            query = query.where(_after(LoadListRow.name, LoadListRow.id, after))
        return [LoadListSummary(i, name, int(count), int(total), customer)
                for i, name, count, total, customer in self.session.execute(query)]  # fmt: skip

    def update_load_list(self, load_list_id: uuid.UUID, load_list: LoadList) -> None:
        """Replace a stored load list (audited; LI-06: the list stays editable).

        Raises:
            NotFoundError: If the tenant has no such load list.
        """
        row = self._get(LoadListRow, load_list_id)
        row.name, row.data = load_list.name, self._json(load_list)
        self.session.flush()

    def load_list(self, load_list_id: uuid.UUID) -> LoadList:
        """A stored load list.

        Raises:
            NotFoundError: If the tenant has no such load list.
        """
        return LoadList.model_validate(self._get(LoadListRow, load_list_id).data)

    def load_list_record(self, load_list_id: uuid.UUID) -> LoadListRecord:
        """A stored load list with its customer.

        Raises:
            NotFoundError: If the tenant has no such load list.
        """
        row = self._get(LoadListRow, load_list_id)
        return LoadListRecord(row.id, LoadList.model_validate(row.data), row.customer_id)

    def load_list_customer(self, load_list_id: uuid.UUID) -> uuid.UUID | None:
        """The customer of a stored load list, without loading the list.

        Raises:
            NotFoundError: If the tenant has no such load list.
        """
        query = select(LoadListRow.id, LoadListRow.customer_id).where(
            LoadListRow.tenant_id == self.tenant_id, LoadListRow.id == load_list_id)  # fmt: skip
        found = self.session.execute(query).first()
        if found is None:
            raise NotFoundError(f"no load_lists record {load_list_id}")
        return found[1]

    def set_load_list_customer(self, load_list_id: uuid.UUID,
                               customer_id: uuid.UUID | None) -> None:  # fmt: skip
        """Give a stored load list another customer, or none (audited).

        Plans already computed keep the customer they were stored with (ADR-0056).

        Raises:
            NotFoundError: If the tenant has no such load list.
        """
        row = self._get(LoadListRow, load_list_id)
        row.customer_id = customer_id
        self.session.flush()

    # --- customers (SE-02, ADR-0056) --------------------------------------------------------------

    def add_customer(self, name: str, reference: str | None) -> uuid.UUID:
        """Store a customer and return its identifier (the reference is unique per tenant)."""
        return self._add(CustomerRow(name=name, reference=reference))

    def customers(self, *, visible: Visibility = None, limit: int = 100, offset: int = 0,
                  after: SortKey | None = None) -> list[CustomerRecord]:  # fmt: skip
        """The tenant's customers by name, then identifier; ``visible`` as for load lists."""
        query = (self._scoped(CustomerRow).where(_visible(visible, CustomerRow.id))
                 .order_by(CustomerRow.name, CustomerRow.id)
                 .limit(limit).offset(offset))  # fmt: skip
        if after is not None:
            query = query.where(_after(CustomerRow.name, CustomerRow.id, after))
        return [self._customer(row) for row in self.session.scalars(query)]

    def customer(self, customer_id: uuid.UUID) -> CustomerRecord:
        """A stored customer.

        Raises:
            NotFoundError: If the tenant has no such customer.
        """
        return self._customer(self._get(CustomerRow, customer_id))

    def update_customer(self, customer_id: uuid.UUID, *, name: str, reference: str | None,
                        archived: bool) -> None:  # fmt: skip
        """Change a customer (audited).

        Raises:
            NotFoundError: If the tenant has no such customer.
        """
        row = self._get(CustomerRow, customer_id)
        row.name, row.reference, row.archived = name, reference, archived
        self.session.flush()

    def known_customers(self, customer_ids: set[uuid.UUID]) -> set[uuid.UUID]:
        """Those of ``customer_ids`` the tenant has (archived ones included)."""
        if not customer_ids:
            return set()
        query = select(CustomerRow.id).where(CustomerRow.tenant_id == self.tenant_id,
                                             CustomerRow.id.in_(customer_ids))  # fmt: skip
        return set(self.session.scalars(query))

    @staticmethod
    def _customer(row: CustomerRow) -> CustomerRecord:
        return CustomerRecord(row.id, row.name, row.reference, row.archived)

    # --- plans (CA-06, DO-05) --------------------------------------------------------------------

    def add_plan(self, plan: LoadPlan, *, vehicle_id: uuid.UUID | None = None,
                 load_list_id: uuid.UUID | None = None,
                 customer_id: uuid.UUID | None = None) -> uuid.UUID:  # fmt: skip
        """Store a plan as a draft, with its placements; the audit trigger records the change.

        ``customer_id`` is the customer of the load list (or of the plan it derives from) at
        this moment; it is never changed afterwards (ADR-0056).

        A plan becomes ``validated`` or ``refused`` only through :meth:`set_plan_status`, once
        the independent validator has checked it (CLAUDE.md section 2.2, P1.30).
        """
        row = PlanRow(name=plan.name, status="draft", vehicle_id=vehicle_id,
                      load_list_id=load_list_id, customer_id=customer_id,
                      data=json.loads(plan.to_json()))  # fmt: skip
        plan_id = self._add(row)
        for p in plan.placements:
            x, y, z = p.position.as_tuple()
            self.session.add(PlacementRow(
                id=uuid.uuid4(), tenant_id=self.tenant_id, plan_id=plan_id, unit_id=p.unit_id,
                loading_rank=p.loading_rank, x_cm=x, y_cm=y, z_cm=z,
                rotation=p.rotation.value))  # fmt: skip
        self.session.flush()
        return plan_id

    def plan(self, plan_id: uuid.UUID) -> tuple[LoadPlan, str]:
        """A stored plan and its status.

        Raises:
            NotFoundError: If the tenant has no such plan.
        """
        row = self._get(PlanRow, plan_id)
        return LoadPlan.model_validate(row.data), row.status

    def plan_record(self, plan_id: uuid.UUID) -> PlanRecord:
        """A stored plan with its status, vehicle site and load list.

        Raises:
            NotFoundError: If the tenant has no such plan.
        """
        row = self._get(PlanRow, plan_id)
        site_id = None
        if row.vehicle_id is not None:
            query = select(VehicleRow.site_id).where(VehicleRow.tenant_id == self.tenant_id,
                                                     VehicleRow.id == row.vehicle_id)  # fmt: skip
            site_id = self.session.scalar(query)
        return PlanRecord(row.id, LoadPlan.model_validate(row.data), row.status, row.vehicle_id,
                          site_id, row.load_list_id, row.customer_id)  # fmt: skip

    def plan_summaries(self, *, visible: Visibility = None, limit: int = 100,
                       offset: int = 0, after: SortKey | None = None
                       ) -> list[PlanSummary]:  # fmt: skip
        """The tenant's plans by name, then identifier, paginated.

        Args:
            visible: Only the plans one ``(site, customer)`` pair covers, the site being the
                vehicle's (:func:`_visible`); ``None`` for all plans.
            limit: Most records returned.
            offset: Records skipped first (pagination, deprecated).
            after: Only plans after this ``(name, id)`` (cursor pagination).
        """
        line = func.jsonb_array_elements(
            func.coalesce(PlanRow.data["excluded_lines"], func.jsonb_build_array())
        ).table_valued(column("value", JSONB), name="excluded_line")
        excluded = (select(func.coalesce(func.sum(line.c.value["quantity"].as_integer()), 0))
                    .select_from(line).correlate(PlanRow).scalar_subquery())  # fmt: skip
        query = (select(PlanRow.id, PlanRow.name, PlanRow.status, PlanRow.vehicle_id,
                        PlanRow.load_list_id,
                        func.jsonb_array_length(PlanRow.data["placements"]),
                        func.jsonb_array_length(PlanRow.data["unplaced"]) + excluded,
                        PlanRow.customer_id)
                 .outerjoin(VehicleRow, (VehicleRow.id == PlanRow.vehicle_id)
                            & (VehicleRow.tenant_id == PlanRow.tenant_id))
                 .where(PlanRow.tenant_id == self.tenant_id))  # fmt: skip
        query = query.where(_visible(visible, PlanRow.customer_id, VehicleRow.site_id))
        if after is not None:
            query = query.where(_after(PlanRow.name, PlanRow.id, after))
        query = query.order_by(PlanRow.name, PlanRow.id).limit(limit).offset(offset)
        return [PlanSummary(i, name, status, vehicle, load_list, int(placed), int(unplaced),
                            customer)
                for i, name, status, vehicle, load_list, placed, unplaced, customer
                in self.session.execute(query)]  # fmt: skip

    def set_plan_status(self, plan_id: uuid.UUID, status: str) -> None:
        """Change a plan's review status (audited).

        Raises:
            ValueError: If the status is unknown.
            NotFoundError: If the tenant has no such plan.
        """
        _check_status(status)
        result = self.session.execute(
            update(PlanRow).where(PlanRow.tenant_id == self.tenant_id, PlanRow.id == plan_id)
            .values(status=status))  # fmt: skip
        if result.rowcount == 0:  # type: ignore[attr-defined]
            raise NotFoundError(f"no plans record {plan_id}")

    def delete_plan(self, plan_id: uuid.UUID) -> None:
        """Delete a plan and its placements (audited; the audit entries stay).

        Raises:
            NotFoundError: If the tenant has no such plan.
        """
        result = self.session.execute(
            delete(PlanRow).where(PlanRow.tenant_id == self.tenant_id, PlanRow.id == plan_id)
        )
        if result.rowcount == 0:  # type: ignore[attr-defined]
            raise NotFoundError(f"no plans record {plan_id}")

    def placements(self, plan_id: uuid.UUID) -> list[PlacementRow]:
        """The placement rows of a plan, in loading order."""
        query = (select(PlacementRow)
                 .where(PlacementRow.tenant_id == self.tenant_id, PlacementRow.plan_id == plan_id)
                 .order_by(PlacementRow.loading_rank))  # fmt: skip
        return list(self.session.scalars(query))


def _check_status(status: str) -> None:
    """Refuse an unknown plan status (the database checks it too)."""
    if status not in PLAN_STATUSES:
        raise ValueError(f"plan status must be one of {', '.join(PLAN_STATUSES)}")
