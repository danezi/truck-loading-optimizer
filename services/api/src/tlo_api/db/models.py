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
    Index,
    Integer,
    LargeBinary,
    MetaData,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

__all__ = [
    "AUDITED_TABLES",
    "DELIVERY_STATES",
    "ROLES",
    "SCOPES",
    "TENANT_TABLES",
    "WEBHOOK_EVENTS",
    "ApiKeyRow",
    "ApiKeyUsageRow",
    "ArticleRow",
    "AuditEntry",
    "Base",
    "CustomerRow",
    "IdempotencyRow",
    "LoadListRow",
    "LoginAttemptRow",
    "OidcLoginRow",
    "OidcProviderRow",
    "PlacementRow",
    "PlanRow",
    "RoleAssignmentRow",
    "RuleSetRow",
    "SessionRow",
    "SiteRow",
    "Tenant",
    "UserRow",
    "VehicleRow",
    "WebhookDeliveryRow",
    "WebhookSubscriptionRow",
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


class CustomerRow(_TenantOwned, Base):
    """A customer of the tenant (a shipper): rights can be limited to it (SE-02, ADR-0056).

    A name and the code in the customer's ERP, no contact or person data (PD-01). Never deleted,
    only archived: load lists, plans and the audit trail name it. Audited.
    """

    __tablename__ = "customers"
    __table_args__ = (
        *_owned("customers"),
        UniqueConstraint("tenant_id", "reference", name="uq_customers_tenant_id_reference"),
    )

    name: Mapped[str] = mapped_column(String(120))
    reference: Mapped[str | None] = mapped_column(String(64))
    archived: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))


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
    """A load list: the JSON of a domain ``LoadList``, and its customer if it has one."""

    __tablename__ = "load_lists"
    __table_args__ = (
        *_owned("load_lists", ("customer_id", "customers", False)),
        Index("ix_load_lists_tenant_id_customer_id", "tenant_id", "customer_id"),
    )

    name: Mapped[str] = mapped_column(String(120))
    customer_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    data: Mapped[dict[str, Any]] = mapped_column(JSONB)


class RuleSetRow(_TenantOwned, Base):
    """A tenant's rule set: the JSON of a domain ``RuleSet`` with its identifier and version."""

    __tablename__ = "rule_sets"
    __table_args__ = _owned("rule_sets")

    rule_set_id: Mapped[str] = mapped_column(String(64))
    version: Mapped[str] = mapped_column(String(40))
    data: Mapped[dict[str, Any]] = mapped_column(JSONB)


class PlanRow(_TenantOwned, Base):
    """A load plan: the canonical JSON of a domain ``LoadPlan`` and its review status.

    ``customer_id`` is copied from the load list when the plan is stored and never changed: the
    plan holds the list's lines as they were (ADR-0056).
    """

    __tablename__ = "plans"
    __table_args__ = (
        *_owned("plans", ("vehicle_id", "vehicles", False), ("load_list_id", "load_lists", False),
                ("customer_id", "customers", False)),
        CheckConstraint(
            "status IN ('draft', 'validated', 'incomplete', 'refused')", name="ck_plans_status"
        ),
        Index("ix_plans_tenant_id_customer_id", "tenant_id", "customer_id"),
    )  # fmt: skip

    name: Mapped[str] = mapped_column(String(120))
    vehicle_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    load_list_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    customer_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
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
    """An account: a login identifier and one way to sign in, nothing more (PD-01).

    A local account has a password hash; a single sign-on account (P2.23, ADR-0054) has an
    ``sso_key`` instead (SHA-256 of the provider's issuer and the person's ``sub``) and the
    pseudonymous login ``sso.<key prefix>``. The database allows exactly one of the two.
    """

    __tablename__ = "users"
    __table_args__ = (
        *_owned("users"),
        UniqueConstraint("tenant_id", "login", name="uq_users_tenant_id_login"),
        UniqueConstraint("tenant_id", "sso_key", name="uq_users_tenant_id_sso_key"),
        CheckConstraint("(password_hash IS NULL) <> (sso_key IS NULL)",
                        name="ck_users_one_sign_in"),
    )  # fmt: skip

    login: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str | None] = mapped_column(String(200))
    sso_key: Mapped[str | None] = mapped_column(String(64))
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
    """A role of a user: one grant of ADR-0056.

    ``site_id`` null means every site, ``customer_id`` null every customer.
    """

    __tablename__ = "role_assignments"
    __table_args__ = (
        *_owned("role_assignments", ("user_id", "users", True), ("site_id", "sites", True),
                ("customer_id", "customers", True)),
        CheckConstraint("role IN ('loader', 'dock_manager', 'planner', 'qhse', 'data_manager', "
                        "'admin', 'driver')", name="ck_role_assignments_role"),
    )  # fmt: skip

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    role: Mapped[str] = mapped_column(String(20))
    site_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    customer_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)


class SessionRow(_TenantOwned, Base):
    """A bearer token, stored as its SHA-256 only, valid until ``expires_at``."""

    __tablename__ = "sessions"
    __table_args__ = (*_owned("sessions", ("user_id", "users", True)),
                      UniqueConstraint("token_hash", name="uq_sessions_token_hash"))  # fmt: skip

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    token_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class OidcProviderRow(_TenantOwned, Base):
    """A tenant's OpenID Connect provider and its role rules (P2.23, ADR-0054).

    One per tenant. The client secret is stored only encrypted (AES-256-GCM, key from
    ``TLO_OIDC_SECRET_KEY``, tenant bound as associated data) and is dropped from the audit
    trail. ``role_rules`` is a list of ``{"value", "role", "site_id"}``. Audited.
    """

    __tablename__ = "oidc_providers"
    __table_args__ = (
        *_owned("oidc_providers"),
        UniqueConstraint("tenant_id", name="uq_oidc_providers_one_per_tenant"),
        CheckConstraint("cardinality(scopes) <= 10", name="ck_oidc_providers_scopes"),
    )

    issuer: Mapped[str] = mapped_column(String(2048))
    client_id: Mapped[str] = mapped_column(String(255))
    client_secret_enc: Mapped[bytes | None] = mapped_column(LargeBinary)
    scopes: Mapped[list[str]] = mapped_column(ARRAY(String(64)))
    role_claim: Mapped[str] = mapped_column(String(200))
    role_rules: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    enabled: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))


class OidcLoginRow(_TenantOwned, Base):
    """A login started with the provider, used once within 10 minutes (not audited).

    Only the SHA-256 of the state and of the nonce are stored, with the PKCE challenge; the
    verifier stays in the browser until the callback (ADR-0054).
    """

    __tablename__ = "oidc_login_requests"
    __table_args__ = (
        *_owned("oidc_login_requests"),
        UniqueConstraint("state_hash", name="uq_oidc_login_requests_state_hash"),
    )

    state_hash: Mapped[str] = mapped_column(String(64))
    nonce_hash: Mapped[str] = mapped_column(String(64))
    code_challenge: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class SamlProviderRow(_TenantOwned, Base):
    """A tenant's SAML 2.0 identity provider and its role rules (P2.24, ADR-0055).

    One per tenant, and never next to an OpenID Connect provider (``tlo_sso_one_kind``).
    ``certificates`` are the provider's signing certificates (DER), the only keys an answer is
    checked with. ``metadata_url`` is where the metadata is read again every 24 hours (``None``
    when an administrator pasted it). ``role_rules`` is a list of ``{"value", "role",
    "site_id"}``. Audited.
    """

    __tablename__ = "saml_providers"
    __table_args__ = (
        *_owned("saml_providers"),
        UniqueConstraint("tenant_id", name="uq_saml_providers_one_per_tenant"),
        CheckConstraint("cardinality(certificates) BETWEEN 1 AND 10",
                        name="ck_saml_providers_certificates"),
    )  # fmt: skip

    idp_entity_id: Mapped[str] = mapped_column(String(1024))
    sso_url: Mapped[str] = mapped_column(String(2048))
    certificates: Mapped[list[bytes]] = mapped_column(ARRAY(LargeBinary))
    metadata_url: Mapped[str | None] = mapped_column(String(2048))
    metadata_refreshed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    refresh_error: Mapped[str | None] = mapped_column(String(200))
    role_attribute: Mapped[str] = mapped_column(String(200))
    role_rules: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    enabled: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))


class SamlLoginRow(_TenantOwned, Base):
    """A SAML login, used once within 10 minutes (not audited; ADR-0055).

    Started with hashes of the state and the AuthnRequest ID and the PKCE challenge. The
    provider's checked answer adds the hash of a one-time code (2 minutes), the account key and
    the mapped roles (``grants``: ``[[role, site_id or null], ...]``) for the web app's callback.
    """

    __tablename__ = "saml_login_requests"
    __table_args__ = (
        *_owned("saml_login_requests"),
        UniqueConstraint("state_hash", name="uq_saml_login_requests_state_hash"),
        UniqueConstraint("code_hash", name="uq_saml_login_requests_code_hash"),
    )

    state_hash: Mapped[str] = mapped_column(String(64))
    request_id_hash: Mapped[str] = mapped_column(String(64))
    code_challenge: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    code_hash: Mapped[str | None] = mapped_column(String(64))
    code_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sso_key: Mapped[str | None] = mapped_column(String(64))
    idp_entity_hash: Mapped[str | None] = mapped_column(String(64))
    grants: Mapped[list[list[str | None]] | None] = mapped_column(JSONB)


class SamlAssertionIdRow(_TenantOwned, Base):
    """The SHA-256 of an assertion ID already used, kept until it would expire (replay guard)."""

    __tablename__ = "saml_assertion_ids"
    __table_args__ = (
        *_owned("saml_assertion_ids"),
        UniqueConstraint("tenant_id", "id_hash", name="uq_saml_assertion_ids_id_hash"),
    )

    id_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


#: Scopes of API keys (P2.18, ADR-0051); the database checks them too.
SCOPES: Final = (
    "fleet:read",
    "fleet:write",
    "articles:read",
    "articles:write",
    "load_lists:read",
    "load_lists:write",
    "plans:read",
    "plans:write",
    "customers:read",
    "customers:write",
)


class ApiKeyRow(_TenantOwned, Base):
    """An API key of a machine client, stored as the SHA-256 of the whole key only.

    Keys are never deleted: a revoked or expired row stays, so that ``key:<id>`` in the audit
    trail always names a record. The API may change only ``expires_at`` and ``revoked_at``.
    """

    __tablename__ = "api_keys"
    __table_args__ = (
        *_owned("api_keys", ("rotated_from", "api_keys", False)),
        UniqueConstraint("token_hash", name="uq_api_keys_token_hash"),
        CheckConstraint(f"cardinality(scopes) BETWEEN 1 AND 10 AND scopes <@ "
                        f"ARRAY[{', '.join(repr(scope) for scope in SCOPES)}]::varchar[]",
                        name="ck_api_keys_scopes"),
        CheckConstraint("expires_at > created_at AND expires_at <= created_at + interval "
                        "'366 days'", name="ck_api_keys_expires_at"),
        CheckConstraint("revoked_at IS NULL OR revoked_at >= created_at",
                        name="ck_api_keys_revoked_at"),
    )  # fmt: skip

    name: Mapped[str] = mapped_column(String(60))
    scopes: Mapped[list[str]] = mapped_column(ARRAY(String(20)))
    token_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rotated_from: Mapped[uuid.UUID | None] = mapped_column(Uuid)


class ApiKeyUsageRow(_TenantOwned, Base):
    """When a key was last used, written at most once an hour (not audited: use is no change)."""

    __tablename__ = "api_key_usage"
    __table_args__ = (
        *_owned("api_key_usage", ("key_id", "api_keys", True)),
        UniqueConstraint("key_id", name="uq_api_key_usage_key_id"),
    )

    key_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class IdempotencyRow(_TenantOwned, Base):
    """The first answer to a POST sent with an ``Idempotency-Key`` (P2.19, ADR-0052).

    One row per tenant, caller (``user:<id>`` or ``key:<id>``) and key; the key itself is kept
    only as its SHA-256. While the first request runs, ``status_code`` is empty (a claim, named
    by ``claim_token``); once it succeeded, the row keeps its status, a few headers and the
    body for 24 hours; ``outcome_unknown`` marks a request that ended without a known result.
    Not audited: it is a short-lived copy of an answer, not a business change.
    """

    __tablename__ = "idempotency_records"
    __table_args__ = (
        *_owned("idempotency_records"),
        UniqueConstraint("tenant_id", "caller", "key_hash", name="uq_idempotency_records_key"),
        CheckConstraint(
            "status_code IS NULL OR status_code BETWEEN 200 AND 299",
            name="ck_idempotency_records_status_code",
        ),
        CheckConstraint(
            "expires_at <= created_at + interval '2 days'", name="ck_idempotency_records_expires_at"
        ),
    )

    caller: Mapped[str] = mapped_column(String(60))
    key_hash: Mapped[str] = mapped_column(String(64))
    fingerprint: Mapped[str] = mapped_column(String(64))
    claim_token: Mapped[uuid.UUID] = mapped_column(Uuid)
    outcome_unknown: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    status_code: Mapped[int | None] = mapped_column(Integer)
    headers: Mapped[list[list[str]] | None] = mapped_column(JSONB)
    body: Mapped[bytes | None] = mapped_column(LargeBinary)


#: Event types a webhook can subscribe to (P2.20, ADR-0053).
WEBHOOK_EVENTS: Final = ("plan.ready", "loading.finished")

#: States of a webhook delivery: waiting or retrying, received (2xx), or given up.
DELIVERY_STATES: Final = ("pending", "delivered", "dead")


class WebhookSubscriptionRow(_TenantOwned, Base):
    """A tenant's webhook target: an HTTPS address, its events and its secret version.

    The signing secret is never stored: it is derived from the server's signing key, the
    subscription and ``secret_version`` (ADR-0053). Audited (a change of target is a security
    event).
    """

    __tablename__ = "webhook_subscriptions"
    __table_args__ = (
        *_owned("webhook_subscriptions"),
        CheckConstraint("cardinality(events) BETWEEN 1 AND 2 AND events <@ "
                        "ARRAY['plan.ready', 'loading.finished']::varchar[]",
                        name="ck_webhook_subscriptions_events"),
        CheckConstraint("secret_version >= 1", name="ck_webhook_subscriptions_secret_version"),
    )  # fmt: skip

    label: Mapped[str] = mapped_column(String(60))
    url: Mapped[str] = mapped_column(String(2048))
    events: Mapped[list[str]] = mapped_column(ARRAY(String(40)))
    secret_version: Mapped[int] = mapped_column(Integer, server_default=text("1"))
    active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))


class WebhookDeliveryRow(_TenantOwned, Base):
    """One event for one subscription: the outbox row and its delivery log (not audited).

    Written in the same transaction as the change it reports (transactional outbox), then
    sent by the delivery worker with retries until it is delivered or dead.
    """

    __tablename__ = "webhook_deliveries"
    __table_args__ = (
        *_owned("webhook_deliveries", ("subscription_id", "webhook_subscriptions", True)),
        CheckConstraint("status IN ('pending', 'delivered', 'dead')",
                        name="ck_webhook_deliveries_status"),
        CheckConstraint("attempts >= 0", name="ck_webhook_deliveries_attempts"),
        Index("ix_webhook_deliveries_due", "next_attempt_at", "id",
              postgresql_where=text("status = 'pending'")),
    )  # fmt: skip

    subscription_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    event_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    event_type: Mapped[str] = mapped_column(String(40))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(12), server_default=text("'pending'"))
    attempts: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_status: Mapped[int | None] = mapped_column(Integer)
    last_error: Mapped[str | None] = mapped_column(String(40))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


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
TENANT_TABLES: Final = ("sites", "customers", "vehicles", "articles", "load_lists", "rule_sets",
                        "plans",
                        "placements", "users", "role_assignments", "sessions",
                        "login_attempts", "api_keys", "api_key_usage",
                        "idempotency_records", "webhook_subscriptions",
                        "webhook_deliveries", "oidc_providers",
                        "oidc_login_requests", "saml_providers", "saml_login_requests",
                        "saml_assertion_ids")  # fmt: skip

#: Tables whose changes are audited (sessions, login attempts and key use are not: logins and
#: key requests are logged instead; stored idempotent answers are copies, not changes; webhook
#: deliveries are a log of their own; a started single sign-on login or a used SAML assertion
#: ID is no change either).
AUDITED_TABLES: Final = tuple(
    t
    for t in TENANT_TABLES
    if t
    not in (
        "sessions",
        "login_attempts",
        "api_key_usage",
        "idempotency_records",
        "webhook_deliveries",
        "oidc_login_requests",
        "saml_login_requests",
        "saml_assertion_ids",
    )
)
