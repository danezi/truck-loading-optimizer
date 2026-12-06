"""Initial schema: tenants, business tables, row-level security and the audit trail.

Revision ID: 0001
Revises: (none)

Written by hand (ADR-0027) so that every statement is reviewed. Run by the schema owner (the
migrator); the API connects with a separate login role that is a member of ``tlo_app``:

- business tables with ``tenant_id``; references between them carry the tenant too (composite
  foreign keys), so a row can never point into another tenant;
- the group role ``tlo_app`` (no login, no superuser, no ``BYPASSRLS``) holding the API's
  privileges: read and write business rows, read the audit trail, nothing else;
- row-level security, forced on every tenant table, failing closed: without ``app.tenant_id``
  no row is visible or writable;
- ``audit_entries``: written only by the ``SECURITY DEFINER`` trigger ``tlo_audit`` on every
  insert, update and delete of a business table, hash-chained per tenant with length-prefixed
  fields, refusing update, delete and truncate; the trigger refuses to run outside READ
  COMMITTED, where its lock would not order the chain;
- ``updated_at`` maintained by a trigger, whatever statement changes the row.

The group role is cluster-wide and is kept by the downgrade (it then holds no privilege here).
"""

from __future__ import annotations

from alembic import op
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.schema import SchemaItem

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

_TENANT_TABLES = ("sites", "vehicles", "articles", "load_lists", "rule_sets", "plans",
                  "placements")  # fmt: skip
_FUNCTIONS = ("tlo_audit()", "tlo_audit_immutable()", "tlo_touch()")


def _common(table: str) -> list[SchemaItem]:
    return [
        Column("id", Uuid, primary_key=True),
        Column("tenant_id", Uuid, ForeignKey("tenants.id", name=f"fk_{table}_tenant_id_tenants"),
               nullable=False, index=True),
        Column("created_at", DateTime(timezone=True), server_default=func.now(), nullable=False),
        Column("updated_at", DateTime(timezone=True), server_default=func.now(), nullable=False),
        # Target of the composite foreign keys: (tenant, id) is unique since id is.
        UniqueConstraint("tenant_id", "id", name=f"uq_{table}_tenant_id"),
    ]  # fmt: skip


def _ref(table: str, column: str, parent: str, *, cascade: bool = False) -> ForeignKeyConstraint:
    """A reference that stays inside the tenant: (tenant_id, column) -> parent (tenant_id, id)."""
    return ForeignKeyConstraint(["tenant_id", column], [f"{parent}.tenant_id", f"{parent}.id"],
                                name=f"fk_{table}_{column}_{parent}",
                                ondelete="CASCADE" if cascade else None)  # fmt: skip


def upgrade() -> None:
    """Create the schema, the grants, the policies and the triggers."""
    op.create_table(
        "tenants",
        Column("id", Uuid, primary_key=True),
        Column("name", String(120), nullable=False),
        Column("created_at", DateTime(timezone=True), server_default=func.now(), nullable=False),
    )
    op.create_table("sites", *_common("sites"), Column("name", String(120), nullable=False))
    op.create_table(
        "vehicles", *_common("vehicles"),
        Column("site_id", Uuid),
        Column("name", String(120), nullable=False),
        Column("catalogue_entry", String(64)),
        Column("archived", Boolean, nullable=False, server_default=text("false")),
        Column("data", JSONB, nullable=False),
        _ref("vehicles", "site_id", "sites"),
    )  # fmt: skip
    op.create_table(
        "articles", *_common("articles"),
        Column("reference", String(64), nullable=False, index=True),
        Column("archived", Boolean, nullable=False, server_default=text("false")),
        Column("data", JSONB, nullable=False),
    )  # fmt: skip
    op.create_table("load_lists", *_common("load_lists"),
                    Column("name", String(120), nullable=False),
                    Column("data", JSONB, nullable=False))  # fmt: skip
    op.create_table(
        "rule_sets", *_common("rule_sets"),
        Column("rule_set_id", String(64), nullable=False),
        Column("version", String(40), nullable=False),
        Column("data", JSONB, nullable=False),
    )  # fmt: skip
    op.create_table(
        "plans", *_common("plans"),
        Column("name", String(120), nullable=False),
        Column("vehicle_id", Uuid),
        Column("load_list_id", Uuid),
        Column("status", String(20), nullable=False),
        Column("data", JSONB, nullable=False),
        CheckConstraint("status IN ('draft', 'validated', 'refused')", name="ck_plans_status"),
        _ref("plans", "vehicle_id", "vehicles"),
        _ref("plans", "load_list_id", "load_lists"),
    )  # fmt: skip
    op.create_table(
        "placements", *_common("placements"),
        Column("plan_id", Uuid, nullable=False, index=True),
        Column("unit_id", String(300), nullable=False),
        Column("loading_rank", Integer, nullable=False),
        Column("x_cm", Float, nullable=False),
        Column("y_cm", Float, nullable=False),
        Column("z_cm", Float, nullable=False),
        Column("rotation", String(8), nullable=False),
        _ref("placements", "plan_id", "plans", cascade=True),
    )  # fmt: skip
    op.create_table(
        "audit_entries",
        Column("id", BigInteger, Identity(always=True), primary_key=True),
        Column("tenant_id", Uuid,
               ForeignKey("tenants.id", name="fk_audit_entries_tenant_id_tenants"),
               nullable=False, index=True),
        Column("at", DateTime(timezone=True), server_default=func.now(), nullable=False),
        Column("actor", String(120), nullable=False),
        Column("action", String(10), nullable=False),
        Column("table_name", String(64), nullable=False),
        Column("row_id", Uuid, nullable=False),
        Column("old_data", JSONB),
        Column("new_data", JSONB),
        Column("prev_hash", String(64), nullable=False),
        Column("hash", String(64), nullable=False),
    )  # fmt: skip

    op.execute("""
        DO $$ BEGIN
          IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'tlo_app') THEN
            CREATE ROLE tlo_app NOLOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
          END IF;
        END $$
    """)
    op.execute("GRANT USAGE ON SCHEMA public TO tlo_app")
    op.execute("GRANT SELECT ON tenants TO tlo_app")
    for table in _TENANT_TABLES:
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO tlo_app")
    op.execute("GRANT SELECT ON audit_entries TO tlo_app")  # entries come from the trigger only

    # Row-level security, failing closed: current_setting(..., true) is NULL when unset.
    tenant = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"
    for table in (*_TENANT_TABLES, "audit_entries"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY tenant_isolation ON {table} USING (tenant_id = {tenant}) "
                   f"WITH CHECK (tenant_id = {tenant})")  # fmt: skip
    op.execute("ALTER TABLE tenants ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE tenants FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON tenants FOR SELECT USING (id = {tenant})")
    # Provisioning: the schema owner (the migrator) manages tenants; tlo_app sees only its own.
    op.execute("CREATE POLICY owner_manages ON tenants TO CURRENT_USER USING (true) "
               "WITH CHECK (true)")  # fmt: skip

    op.execute("""
        CREATE FUNCTION tlo_touch() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          NEW.updated_at := now();
          RETURN NEW;
        END $$
    """)
    for table in _TENANT_TABLES:
        op.execute(f"CREATE TRIGGER touch_updated_at BEFORE UPDATE ON {table} "
                   "FOR EACH ROW EXECUTE FUNCTION tlo_touch()")  # fmt: skip

    # Append-only audit trail (SE-02): no update, delete or truncate, whoever asks.
    op.execute("""
        CREATE FUNCTION tlo_audit_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          RAISE EXCEPTION 'audit entries are append-only';
        END $$
    """)
    op.execute("CREATE TRIGGER audit_immutable BEFORE UPDATE OR DELETE ON audit_entries "
               "FOR EACH ROW EXECUTE FUNCTION tlo_audit_immutable()")  # fmt: skip
    op.execute("CREATE TRIGGER audit_no_truncate BEFORE TRUNCATE ON audit_entries "
               "FOR EACH STATEMENT EXECUTE FUNCTION tlo_audit_immutable()")  # fmt: skip

    # One audit entry per changed row, chained per tenant (DO-05, SE-02). SECURITY DEFINER: the
    # API role cannot insert entries itself. Each hashed field is length-prefixed ("<n>:<text>")
    # so that no content can move from one field to the next with the same hash.
    op.execute("""
        CREATE FUNCTION tlo_audit() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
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
            t := OLD.tenant_id; rid := OLD.id; old_j := to_jsonb(OLD); new_j := NULL;
          ELSIF TG_OP = 'UPDATE' THEN
            t := NEW.tenant_id; rid := NEW.id; old_j := to_jsonb(OLD); new_j := to_jsonb(NEW);
          ELSE
            t := NEW.tenant_id; rid := NEW.id; old_j := NULL; new_j := to_jsonb(NEW);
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
    """)
    for function in _FUNCTIONS:
        op.execute(f"REVOKE EXECUTE ON FUNCTION {function} FROM PUBLIC")
    for table in _TENANT_TABLES:
        op.execute(f"CREATE TRIGGER audit_changes AFTER INSERT OR UPDATE OR DELETE ON {table} "
                   "FOR EACH ROW EXECUTE FUNCTION tlo_audit()")  # fmt: skip


def downgrade() -> None:
    """Drop everything ``upgrade`` created except the cluster-wide group role.

    :mod:`tlo_api.db.migrate` refuses to run it in production: it deletes the audit trail.
    """
    for table in ("audit_entries", "placements", "plans", "rule_sets", "load_lists", "articles",
                  "vehicles", "sites", "tenants"):  # fmt: skip
        op.drop_table(table)
    for function in _FUNCTIONS:
        op.execute(f"DROP FUNCTION IF EXISTS {function}")
    op.execute("REVOKE USAGE ON SCHEMA public FROM tlo_app")
