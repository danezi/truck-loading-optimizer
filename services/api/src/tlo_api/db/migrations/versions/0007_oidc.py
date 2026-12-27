"""Single sign-on with OpenID Connect (P2.23; IN-10, SE-02, PD-01; ADR-0054).

Revision ID: 0007
Revises: 0006

- ``oidc_providers``: one OpenID Connect provider per tenant, with its role rules. The client
  secret is stored only encrypted (``client_secret_enc``). Audited, without that column.
- ``oidc_login_requests``: logins started with the provider, used once within 10 minutes;
  only hashes of state and nonce and the PKCE challenge. Not audited. The API role may insert,
  read and delete rows, never change one.
- ``users``: a single sign-on account has no password hash but an ``sso_key`` (SHA-256 of the
  provider's issuer and the person's subject), unique per tenant; a check allows exactly one
  of the two.

The audit function is replaced so that ``sso_key`` (it identifies the person at the provider,
like the login) and ``client_secret_enc`` never reach the audit trail either.
"""

from __future__ import annotations

import importlib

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

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

#: The audit function template of 0002 (a constant, no input): reused, not copied.
_TEMPLATE: str = importlib.import_module("tlo_api.db.migrations.versions.0002_auth")._AUDIT_TEMPLATE
_STRIP_0002 = " - 'password_hash' - 'token_hash' - 'login'"
_STRIP_0007 = _STRIP_0002 + " - 'sso_key' - 'client_secret_enc'"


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
    """Create the provider and login request tables and let accounts sign in with SSO."""
    op.create_table(
        "oidc_providers", *_common("oidc_providers"),
        Column("issuer", String(2048), nullable=False),
        Column("client_id", String(255), nullable=False),
        Column("client_secret_enc", LargeBinary),
        Column("scopes", ARRAY(String(64)), nullable=False),
        Column("role_claim", String(200), nullable=False),
        Column("role_rules", JSONB, nullable=False),
        Column("enabled", Boolean, server_default=text("true"), nullable=False),
        UniqueConstraint("tenant_id", name="uq_oidc_providers_one_per_tenant"),
        CheckConstraint("cardinality(scopes) <= 10", name="ck_oidc_providers_scopes"),
    )  # fmt: skip
    op.create_table(
        "oidc_login_requests", *_common("oidc_login_requests"),
        Column("state_hash", String(64), nullable=False),
        Column("nonce_hash", String(64), nullable=False),
        Column("code_challenge", String(64), nullable=False),
        Column("expires_at", DateTime(timezone=True), nullable=False, index=True),
        UniqueConstraint("state_hash", name="uq_oidc_login_requests_state_hash"),
    )  # fmt: skip
    op.alter_column("users", "password_hash", nullable=True)
    op.add_column("users", Column("sso_key", String(64)))
    op.create_unique_constraint("uq_users_tenant_id_sso_key", "users", ["tenant_id", "sso_key"])
    op.create_check_constraint("ck_users_one_sign_in", "users",
                               "(password_hash IS NULL) <> (sso_key IS NULL)")  # fmt: skip
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON oidc_providers TO tlo_app")
    op.execute("GRANT SELECT, INSERT, DELETE ON oidc_login_requests TO tlo_app")
    tenant = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"
    for table in ("oidc_providers", "oidc_login_requests"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY tenant_isolation ON {table} USING (tenant_id = {tenant}) "
                   f"WITH CHECK (tenant_id = {tenant})")  # fmt: skip
        op.execute(f"CREATE TRIGGER touch_updated_at BEFORE UPDATE ON {table} "
                   "FOR EACH ROW EXECUTE FUNCTION tlo_touch()")  # fmt: skip
    op.execute(_TEMPLATE.replace("{strip}", _STRIP_0007))
    op.execute("REVOKE EXECUTE ON FUNCTION tlo_audit() FROM PUBLIC")
    op.execute("CREATE TRIGGER audit_changes AFTER INSERT OR UPDATE OR DELETE ON "
               "oidc_providers FOR EACH ROW EXECUTE FUNCTION tlo_audit()")  # fmt: skip


def downgrade() -> None:
    """Drop the tables, the single sign-on accounts and restore the audit function of 0002."""
    op.drop_table("oidc_login_requests")
    op.drop_table("oidc_providers")
    # users has FORCE ROW LEVEL SECURITY: without a tenant set, a migrator that is not a
    # superuser would see no row. The accounts of every tenant go, so lift it for the delete.
    op.execute("ALTER TABLE users NO FORCE ROW LEVEL SECURITY")
    op.execute("DELETE FROM users WHERE password_hash IS NULL")
    op.execute("ALTER TABLE users FORCE ROW LEVEL SECURITY")
    op.drop_constraint("ck_users_one_sign_in", "users", type_="check")
    op.drop_constraint("uq_users_tenant_id_sso_key", "users", type_="unique")
    op.drop_column("users", "sso_key")
    op.alter_column("users", "password_hash", nullable=False)
    op.execute(_TEMPLATE.replace("{strip}", _STRIP_0002))
    op.execute("REVOKE EXECUTE ON FUNCTION tlo_audit() FROM PUBLIC")
