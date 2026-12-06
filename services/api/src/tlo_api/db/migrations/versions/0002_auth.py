"""Accounts, role assignments and sessions (P1.27; SE-02, PD-01; ADR-0028).

Revision ID: 0002
Revises: 0001

- ``users``: local accounts of a tenant: a login identifier and a password hash, nothing more
  about the person (PD-01);
- ``login_attempts``: failed logins in a row and the lock time of an account; kept apart from
  ``users`` and not audited, so that guessing cannot flood the audit trail;
- ``role_assignments``: a role for a user, on one site or on all sites of the tenant;
- ``sessions``: opaque bearer tokens, stored as their SHA-256 only, with an expiry.

All three are tenant tables under row-level security. Users and role assignments are audited;
the audit function is replaced so that secret columns (password and token hashes) and the
login identifier (possibly an e-mail address, which must stay erasable) never reach the audit
trail. Sessions and login attempts are not audited (the API logs logins without secrets).
"""

from __future__ import annotations

from alembic import op
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.schema import SchemaItem

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

ROLES = ("loader", "dock_manager", "planner", "qhse", "data_manager", "admin", "driver")
_TABLES = ("users", "role_assignments", "sessions", "login_attempts")


def _common(table: str) -> list[SchemaItem]:
    return [
        Column("id", Uuid, primary_key=True),
        Column("tenant_id", Uuid, ForeignKey("tenants.id", name=f"fk_{table}_tenant_id_tenants"),
               nullable=False, index=True),
        Column("created_at", DateTime(timezone=True), server_default=func.now(), nullable=False),
        Column("updated_at", DateTime(timezone=True), server_default=func.now(), nullable=False),
        UniqueConstraint("tenant_id", "id", name=f"uq_{table}_tenant_id"),
    ]  # fmt: skip


#: The audit function of 0001 with "{strip}" after each row image (a constant, no input).
_AUDIT_TEMPLATE = """
        CREATE OR REPLACE FUNCTION tlo_audit() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
        SET search_path = pg_catalog, public AS $$
        DECLARE
          t uuid; rid uuid; old_j jsonb; new_j jsonb; prev text; h text; who text;
          stamp timestamptz := now(); fields text[]; payload text := '';
          f text;
        BEGIN
          IF current_setting('transaction_isolation') <> 'read committed' THEN
            RAISE EXCEPTION 'audited changes need READ COMMITTED isolation';
          END IF;
          IF TG_OP = 'DELETE' THEN
            t := OLD.tenant_id; rid := OLD.id; old_j := to_jsonb(OLD){strip}; new_j := NULL;
          ELSIF TG_OP = 'UPDATE' THEN
            t := NEW.tenant_id; rid := NEW.id; old_j := to_jsonb(OLD){strip};
            new_j := to_jsonb(NEW){strip};
          ELSE
            t := NEW.tenant_id; rid := NEW.id; old_j := NULL; new_j := to_jsonb(NEW){strip};
          END IF;
          who := COALESCE(NULLIF(current_setting('app.actor', true), ''), 'unknown');
          PERFORM pg_advisory_xact_lock(hashtext('tlo_audit:' || t::text));
          SELECT a.hash INTO prev FROM public.audit_entries a WHERE a.tenant_id = t
            ORDER BY a.id DESC LIMIT 1;
          prev := COALESCE(prev, repeat('0', 64));
          fields := ARRAY[prev, t::text, TG_TABLE_NAME, TG_OP, rid::text, who,
                          to_char(stamp AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US"Z"'),
                          COALESCE(old_j::text, ''), COALESCE(new_j::text, '')];
          FOREACH f IN ARRAY fields LOOP
            payload := payload || length(f)::text || ':' || f;
          END LOOP;
          h := encode(sha256(convert_to(payload, 'UTF8')), 'hex');
          INSERT INTO public.audit_entries (tenant_id, at, actor, action, table_name, row_id,
                                            old_data, new_data, prev_hash, hash)
          VALUES (t, stamp, who, TG_OP, TG_TABLE_NAME, rid, old_j, new_j, prev, h);
          RETURN NULL;
        END $$
"""


def _audit_function(secret_free: bool) -> str:
    """The audit trigger function; with ``secret_free`` the row images drop secret columns."""
    strip = " - 'password_hash' - 'token_hash' - 'login'" if secret_free else ""
    return _AUDIT_TEMPLATE.replace("{strip}", strip)


def upgrade() -> None:
    """Create the account tables, their policies, grants and triggers."""
    op.create_table(
        "users", *_common("users"),
        Column("login", String(120), nullable=False),
        Column("password_hash", String(200), nullable=False),
        Column("active", Boolean, nullable=False, server_default=text("true")),
        UniqueConstraint("tenant_id", "login", name="uq_users_tenant_id_login"),
    )  # fmt: skip
    op.create_table(
        "login_attempts", *_common("login_attempts"),
        Column("user_id", Uuid, nullable=False),
        Column("failed_logins", Integer, nullable=False, server_default=text("0")),
        Column("locked_until", DateTime(timezone=True)),
        UniqueConstraint("user_id", name="uq_login_attempts_user_id"),
        ForeignKeyConstraint(["tenant_id", "user_id"], ["users.tenant_id", "users.id"],
                             name="fk_login_attempts_user_id_users", ondelete="CASCADE"),
    )  # fmt: skip
    roles = ", ".join(f"'{r}'" for r in ROLES)
    op.create_table(
        "role_assignments", *_common("role_assignments"),
        Column("user_id", Uuid, nullable=False, index=True),
        Column("role", String(20), nullable=False),
        Column("site_id", Uuid),
        CheckConstraint(f"role IN ({roles})", name="ck_role_assignments_role"),
        ForeignKeyConstraint(["tenant_id", "user_id"], ["users.tenant_id", "users.id"],
                             name="fk_role_assignments_user_id_users", ondelete="CASCADE"),
        ForeignKeyConstraint(["tenant_id", "site_id"], ["sites.tenant_id", "sites.id"],
                             name="fk_role_assignments_site_id_sites", ondelete="CASCADE"),
    )  # fmt: skip
    op.create_table(
        "sessions", *_common("sessions"),
        Column("user_id", Uuid, nullable=False, index=True),
        Column("token_hash", String(64), nullable=False),
        Column("expires_at", DateTime(timezone=True), nullable=False),
        UniqueConstraint("token_hash", name="uq_sessions_token_hash"),
        ForeignKeyConstraint(["tenant_id", "user_id"], ["users.tenant_id", "users.id"],
                             name="fk_sessions_user_id_users", ondelete="CASCADE"),
    )  # fmt: skip
    tenant = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"
    for table in _TABLES:
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO tlo_app")
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY tenant_isolation ON {table} USING (tenant_id = {tenant}) "
                   f"WITH CHECK (tenant_id = {tenant})")  # fmt: skip
        op.execute(f"CREATE TRIGGER touch_updated_at BEFORE UPDATE ON {table} "
                   "FOR EACH ROW EXECUTE FUNCTION tlo_touch()")  # fmt: skip
    op.execute(_audit_function(secret_free=True))
    op.execute("REVOKE EXECUTE ON FUNCTION tlo_audit() FROM PUBLIC")
    for table in ("users", "role_assignments"):
        op.execute(f"CREATE TRIGGER audit_changes AFTER INSERT OR UPDATE OR DELETE ON {table} "
                   "FOR EACH ROW EXECUTE FUNCTION tlo_audit()")  # fmt: skip


def downgrade() -> None:
    """Drop the account tables and restore the previous audit function."""
    for table in ("login_attempts", "sessions", "role_assignments", "users"):
        op.drop_table(table)
    op.execute(_audit_function(secret_free=False))
    op.execute("REVOKE EXECUTE ON FUNCTION tlo_audit() FROM PUBLIC")
