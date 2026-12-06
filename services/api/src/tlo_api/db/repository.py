"""Repositories: the only way the API reads and writes business data (SE-05; ADR-0027).

A :class:`Repository` works inside a tenant session (:func:`tlo_api.db.session.tenant_session`)
and adds ``tenant_id = <its tenant>`` to every query: with row-level security that makes two
independent barriers between tenants. Data goes in and out as validated domain models; what is
stored is their JSON, so a stored record always validates again.
"""

from __future__ import annotations

import json
import uuid
from typing import Any, Final, TypeVar

from sqlalchemy import Select, delete, select, update
from sqlalchemy.orm import Session
from tlo_domain.article import Article
from tlo_domain.load_list import LoadList
from tlo_domain.plan import LoadPlan
from tlo_domain.vehicle import Vehicle

from tlo_api.db.models import ArticleRow, LoadListRow, PlacementRow, PlanRow, VehicleRow

__all__ = ["PLAN_STATUSES", "NotFoundError", "Repository"]

#: Review status of a stored plan: computed, re-checked by the validator, or refused by it.
PLAN_STATUSES: Final = ("draft", "validated", "refused")

_Row = TypeVar("_Row", VehicleRow, ArticleRow, LoadListRow, PlanRow)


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

    # --- articles (MA-01) ------------------------------------------------------------------------

    def add_article(self, article: Article) -> uuid.UUID:
        """Store an article and return its identifier."""
        return self._add(ArticleRow(reference=article.reference, data=self._json(article)))

    def article(self, article_id: uuid.UUID) -> Article:
        """A stored article.

        Raises:
            NotFoundError: If the tenant has no such article.
        """
        return Article.model_validate(self._get(ArticleRow, article_id).data)

    # --- load lists (LI-01) ----------------------------------------------------------------------

    def add_load_list(self, load_list: LoadList) -> uuid.UUID:
        """Store a load list and return its identifier."""
        return self._add(LoadListRow(name=load_list.name, data=self._json(load_list)))

    def load_list(self, load_list_id: uuid.UUID) -> LoadList:
        """A stored load list.

        Raises:
            NotFoundError: If the tenant has no such load list.
        """
        return LoadList.model_validate(self._get(LoadListRow, load_list_id).data)

    # --- plans (CA-06, DO-05) --------------------------------------------------------------------

    def add_plan(self, plan: LoadPlan, *, vehicle_id: uuid.UUID | None = None,
                 load_list_id: uuid.UUID | None = None) -> uuid.UUID:  # fmt: skip
        """Store a plan as a draft, with its placements; the audit trigger records the change.

        A plan becomes ``validated`` or ``refused`` only through :meth:`set_plan_status`, once
        the independent validator has checked it (CLAUDE.md section 2.2, P1.30).
        """
        row = PlanRow(name=plan.name, status="draft", vehicle_id=vehicle_id,
                      load_list_id=load_list_id, data=json.loads(plan.to_json()))  # fmt: skip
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
