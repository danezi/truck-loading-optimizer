"""SQLAlchemy 2 models of the API database (DO-05, SE-05; ADR-0027).

Business data is stored as the JSON of its validated domain model (``data``), the single
source of truth, with a few columns for lookups. Every business table carries ``tenant_id``;
PostgreSQL row-level security and the repositories both filter on it. The audit trail is
written by a database trigger (:mod:`tlo_api.db.audit`), never by application code.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Final

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Integer,
    MetaData,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

__all__ = [
    "AUDITED_TABLES",
    "ROLES",
    "TENANT_TABLES",
    "ArticleRow",
    "AuditEntry",
    "Base",
    "LoadListRow",
    "LoginAttemptRow",
    "PlacementRow",
    "PlanRow",
    "RoleAssignmentRow",
    "RuleSetRow",
    "SessionRow",
    "SiteRow",
    "Tenant",
    "UserRow",
    "VehicleRow",
]

#: Constraint names follow one pattern, so that migrations stay reviewable.
NAMING: Final = {
    "ix": "ix_%(table_name)s_%(column_0_name)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Declarative base with the naming convention."""

    metadata = MetaData(naming_convention=NAMING)


class Tenant(Base):
    """A customer: every business row belongs to exactly one (SE-05)."""

    __tablename__ = "tenants"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())  # fmt: skip


class _TenantOwned:
    """Columns every business row has; ``updated_at`` is kept by a database trigger."""

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())  # fmt: skip
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())  # fmt: skip


def _owned(table: str, *refs: tuple[str, str, bool]) -> tuple[object, ...]:
    """Table arguments: (tenant_id, id) unique, and references that stay inside the tenant."""
    args: list[object] = [UniqueConstraint("tenant_id", "id", name=f"uq_{table}_tenant_id")]
    for column, parent, cascade in refs:
        args.append(ForeignKeyConstraint(
            ["tenant_id", column], [f"{parent}.tenant_id", f"{parent}.id"],
            name=f"fk_{table}_{column}_{parent}",
            ondelete="CASCADE" if cascade else None))  # fmt: skip
    return tuple(args)


class SiteRow(_TenantOwned, Base):
    """A site of a tenant (depot, warehouse)."""

    __tablename__ = "sites"
    __table_args__ = _owned("sites")

    name: Mapped[str] = mapped_column(String(120))


class VehicleRow(_TenantOwned, Base):
    """A fleet vehicle: the JSON of a domain ``Vehicle``; archived ones stay for history."""

    __tablename__ = "vehicles"
    __table_args__ = _owned("vehicles", ("site_id", "sites", False))

    site_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    name: Mapped[str] = mapped_column(String(120))
    catalogue_entry: Mapped[str | None] = mapped_column(String(64))
    archived: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    data: Mapped[dict[str, Any]] = mapped_column(JSONB)


class ArticleRow(_TenantOwned, Base):
    """An article: the JSON of a domain ``Article``; archived ones stay for history."""

    __tablename__ = "articles"
    __table_args__ = _owned("articles")

    reference: Mapped[str] = mapped_column(String(64), index=True)
    archived: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    data: Mapped[dict[str, Any]] = mapped_column(JSONB)


class LoadListRow(_TenantOwned, Base):
    """A load list: the JSON of a domain ``LoadList``."""

    __tablename__ = "load_lists"
    __table_args__ = _owned("load_lists")

    name: Mapped[str] = mapped_column(String(120))
    data: Mapped[dict[str, Any]] = mapped_column(JSONB)


class RuleSetRow(_TenantOwned, Base):
    """A tenant's rule set: the JSON of a domain ``RuleSet`` with its identifier and version."""

    __tablename__ = "rule_sets"
    __table_args__ = _owned("rule_sets")

    rule_set_id: Mapped[str] = mapped_column(String(64))
    version: Mapped[str] = mapped_column(String(40))
    data: Mapped[dict[str, Any]] = mapped_column(JSONB)


class PlanRow(_TenantOwned, Base):
    """A load plan: the canonical JSON of a domain ``LoadPlan`` and its review status."""

    __tablename__ = "plans"
    __table_args__ = (
        *_owned("plans", ("vehicle_id", "vehicles", False), ("load_list_id", "load_lists", False)),
        CheckConstraint(
            "status IN ('draft', 'validated', 'incomplete', 'refused')", name="ck_plans_status"
        ),
    )

    name: Mapped[str] = mapped_column(String(120))
    vehicle_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    load_list_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    status: Mapped[str] = mapped_column(String(20))
    data: Mapped[dict[str, Any]] = mapped_column(JSONB)


class PlacementRow(_TenantOwned, Base):
    """One placement of a plan, as columns for queries (the plan JSON stays authoritative)."""

    __tablename__ = "placements"
    __table_args__ = _owned("placements", ("plan_id", "plans", True))

    plan_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    unit_id: Mapped[str] = mapped_column(String(300))
    loading_rank: Mapped[int] = mapped_column(Integer)
    x_cm: Mapped[float] = mapped_column(Float)
    y_cm: Mapped[float] = mapped_column(Float)
    z_cm: Mapped[float] = mapped_column(Float)
    rotation: Mapped[str] = mapped_column(String(8))


#: Roles of the application (P1.27, ADR-0028); the database checks them too.
ROLES: Final = ("loader", "dock_manager", "planner", "qhse", "data_manager", "admin", "driver")


class UserRow(_TenantOwned, Base):
    """A local account: a login identifier and a password hash, nothing more (PD-01)."""

    __tablename__ = "users"
    __table_args__ = (
        *_owned("users"),
        UniqueConstraint("tenant_id", "login", name="uq_users_tenant_id_login"),
    )

    login: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(200))
    active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))


class LoginAttemptRow(_TenantOwned, Base):
    """Failed logins in a row and the lock of an account (not audited: guessing is no change)."""

    __tablename__ = "login_attempts"
    __table_args__ = (
        *_owned("login_attempts", ("user_id", "users", True)),
        UniqueConstraint("user_id", name="uq_login_attempts_user_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    failed_logins: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RoleAssignmentRow(_TenantOwned, Base):
    """A role of a user on one site, or on every site of the tenant when ``site_id`` is null."""

    __tablename__ = "role_assignments"
    __table_args__ = (
        *_owned("role_assignments", ("user_id", "users", True), ("site_id", "sites", True)),
        CheckConstraint("role IN ('loader', 'dock_manager', 'planner', 'qhse', 'data_manager', "
                        "'admin', 'driver')", name="ck_role_assignments_role"),
    )  # fmt: skip

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    role: Mapped[str] = mapped_column(String(20))
    site_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)


class SessionRow(_TenantOwned, Base):
    """A bearer token, stored as its SHA-256 only, valid until ``expires_at``."""

    __tablename__ = "sessions"
    __table_args__ = (*_owned("sessions", ("user_id", "users", True)),
                      UniqueConstraint("token_hash", name="uq_sessions_token_hash"))  # fmt: skip

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    token_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AuditEntry(Base):
    """One change of a business row, written by a trigger, never updated or deleted (SE-02).

    ``hash`` is the SHA-256 of the previous entry's hash and this entry's content
    (:mod:`tlo_api.db.audit`), so that a removed or edited entry breaks the chain.
    """

    __tablename__ = "audit_entries"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"), index=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    actor: Mapped[str] = mapped_column(String(120))
    action: Mapped[str] = mapped_column(String(10))
    table_name: Mapped[str] = mapped_column(String(64))
    row_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    old_data: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    new_data: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64))


#: Tables whose rows belong to a tenant (row-level security applies to all of them).
TENANT_TABLES: Final = ("sites", "vehicles", "articles", "load_lists", "rule_sets", "plans",
                        "placements", "users", "role_assignments", "sessions",
                        "login_attempts")  # fmt: skip

#: Tables whose changes are audited (sessions and login attempts are not: logins are logged).
AUDITED_TABLES: Final = tuple(t for t in TENANT_TABLES if t not in ("sessions", "login_attempts"))
