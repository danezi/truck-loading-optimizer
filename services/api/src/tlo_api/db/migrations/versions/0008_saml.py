"""Single sign-on with SAML 2.0 (P2.24; IN-10, SE-02, PD-01; ADR-0055).

Revision ID: 0008
Revises: 0007

- ``saml_providers``: one SAML identity provider per tenant: its entity ID, sign-in address,
  signing certificates (DER, at most 10), where its metadata comes from, and the role rules.
  Audited (nothing secret in it).
- ``saml_login_requests``: logins started with the provider, used once within 10 minutes.
  Only hashes of the state, the request ID and the one-time code are stored, with the PKCE
  challenge; after the provider's answer also the account key and roles for the callback.
  Not audited. The API role may update a row (the answer adds the code and the hash of the
  provider's entity ID, so a provider replaced before the callback voids the code).
- ``saml_assertion_ids``: hashes of the assertion IDs used, kept until the assertion could no
  longer be accepted, so an answer works once.

A tenant has one kind of provider: ``tlo_sso_one_kind`` refuses a SAML provider next to an
OpenID Connect one and the reverse, under a per-tenant advisory lock, so two administrators
saving at once cannot get both.
"""

from __future__ import annotations

from alembic import op
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    LargeBinary,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.schema import SchemaItem

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

_TABLES = ("saml_providers", "saml_login_requests", "saml_assertion_ids")

#: The other kind's table, by table: a tenant has one provider kind (ADR-0055).
_ONE_KIND = """
CREATE FUNCTION tlo_sso_one_kind() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    PERFORM pg_advisory_xact_lock(hashtextextended('tlo-sso:' || NEW.tenant_id::text, 0));
    IF TG_TABLE_NAME = 'saml_providers' THEN
        PERFORM 1 FROM oidc_providers WHERE tenant_id = NEW.tenant_id;
    ELSE
        PERFORM 1 FROM saml_providers WHERE tenant_id = NEW.tenant_id;
    END IF;
    IF FOUND THEN
        RAISE EXCEPTION 'the tenant already has a single sign-on provider of the other kind'
            USING ERRCODE = 'unique_violation', CONSTRAINT = 'tlo_sso_one_kind';
    END IF;
    RETURN NEW;
END $$
"""


def _common(table: str) -> list[SchemaItem]:
    return [
        Column("id", Uuid, primary_key=True),
        Column("tenant_id", Uuid, ForeignKey("tenants.id", name=f"fk_{table}_tenant_id_tenants"),
               nullable=False, index=True),
        Column("created_at", DateTime(timezone=True), server_default=func.now(), nullable=False),
        Column("updated_at", DateTime(timezone=True), server_default=func.now(), nullable=False),
        UniqueConstraint("tenant_id", "id", name=f"uq_{table}_tenant_id"),
    ]  # fmt: skip


def upgrade() -> None:
    """Create the SAML tables and the guard that keeps one provider kind per tenant."""
    op.create_table(
        "saml_providers", *_common("saml_providers"),
        Column("idp_entity_id", String(1024), nullable=False),
        Column("sso_url", String(2048), nullable=False),
        Column("certificates", ARRAY(LargeBinary), nullable=False),
        Column("metadata_url", String(2048)),
        Column("metadata_refreshed_at", DateTime(timezone=True)),
        Column("refresh_error", String(200)),
        Column("role_attribute", String(200), nullable=False),
        Column("role_rules", JSONB, nullable=False),
        Column("enabled", Boolean, server_default=text("true"), nullable=False),
        UniqueConstraint("tenant_id", name="uq_saml_providers_one_per_tenant"),
        CheckConstraint("cardinality(certificates) BETWEEN 1 AND 10",
                        name="ck_saml_providers_certificates"),
    )  # fmt: skip
    op.create_table(
        "saml_login_requests", *_common("saml_login_requests"),
        Column("state_hash", String(64), nullable=False),
        Column("request_id_hash", String(64), nullable=False),
        Column("code_challenge", String(64), nullable=False),
        Column("expires_at", DateTime(timezone=True), nullable=False, index=True),
        Column("code_hash", String(64)),
        Column("code_expires_at", DateTime(timezone=True)),
        Column("sso_key", String(64)),
        Column("idp_entity_hash", String(64)),
        Column("grants", JSONB),
        UniqueConstraint("state_hash", name="uq_saml_login_requests_state_hash"),
        UniqueConstraint("code_hash", name="uq_saml_login_requests_code_hash"),
    )  # fmt: skip
    op.create_table(
        "saml_assertion_ids", *_common("saml_assertion_ids"),
        Column("id_hash", String(64), nullable=False),
        Column("expires_at", DateTime(timezone=True), nullable=False, index=True),
        UniqueConstraint("tenant_id", "id_hash", name="uq_saml_assertion_ids_id_hash"),
    )  # fmt: skip
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON saml_providers TO tlo_app")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON saml_login_requests TO tlo_app")
    op.execute("GRANT SELECT, INSERT, DELETE ON saml_assertion_ids TO tlo_app")
    tenant = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"
    for table in _TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY tenant_isolation ON {table} USING (tenant_id = {tenant}) "
                   f"WITH CHECK (tenant_id = {tenant})")  # fmt: skip
        op.execute(f"CREATE TRIGGER touch_updated_at BEFORE UPDATE ON {table} "
                   "FOR EACH ROW EXECUTE FUNCTION tlo_touch()")  # fmt: skip
    op.execute("CREATE TRIGGER audit_changes AFTER INSERT OR UPDATE OR DELETE ON "
               "saml_providers FOR EACH ROW EXECUTE FUNCTION tlo_audit()")  # fmt: skip
    op.execute(_ONE_KIND)
    op.execute("REVOKE EXECUTE ON FUNCTION tlo_sso_one_kind() FROM PUBLIC")
    for table in ("saml_providers", "oidc_providers"):
        op.execute(f"CREATE TRIGGER sso_one_kind BEFORE INSERT ON {table} "
                   "FOR EACH ROW EXECUTE FUNCTION tlo_sso_one_kind()")  # fmt: skip


def downgrade() -> None:
    """Drop the guard and the SAML tables (SAML accounts stay, as after removing a provider)."""
    op.execute("DROP TRIGGER sso_one_kind ON oidc_providers")
    for table in reversed(_TABLES):
        op.drop_table(table)
    op.execute("DROP FUNCTION tlo_sso_one_kind()")
