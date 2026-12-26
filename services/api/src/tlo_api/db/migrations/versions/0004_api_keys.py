"""API keys of machine clients and their last use (P2.18; IN-01, SE-02, SE-05; ADR-0051).

Revision ID: 0004
Revises: 0003

- ``api_keys``: tenant-scoped keys, stored as the SHA-256 of the whole key only, with scopes,
  an expiry of at most 366 days, a revocation time and the key they replaced. Audited; the
  audit function of 0002 already drops ``token_hash`` from the row images. The API role may
  insert keys and change only ``expires_at`` and ``revoked_at``: it can neither change a key's
  hash, scopes or tenant nor delete a key, so ``key:<id>`` in the audit trail always names a
  record. A trigger also refuses to undo a revocation or to push an expiry later, whoever
  runs the update: a revoked or expired key can never come back.
- ``api_key_usage``: when a key was last used, written at most once an hour; not audited (use
  is no change; every request made with a key is in the request log).

Both tables are tenant tables under row-level security, like those of 0002.
"""

from __future__ import annotations

from alembic import op
from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.schema import SchemaItem

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

SCOPES = ("fleet:read", "fleet:write", "articles:read", "articles:write", "load_lists:read",
          "load_lists:write", "plans:read", "plans:write")  # fmt: skip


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
    """Create the key tables, their policies, grants and triggers."""
    scopes = ", ".join(f"'{s}'" for s in SCOPES)
    op.create_table(
        "api_keys", *_common("api_keys"),
        Column("name", String(60), nullable=False),
        Column("scopes", ARRAY(String(20)), nullable=False),
        Column("token_hash", String(64), nullable=False),
        Column("expires_at", DateTime(timezone=True), nullable=False),
        Column("revoked_at", DateTime(timezone=True)),
        Column("rotated_from", Uuid),
        UniqueConstraint("token_hash", name="uq_api_keys_token_hash"),
        ForeignKeyConstraint(["tenant_id", "rotated_from"], ["api_keys.tenant_id", "api_keys.id"],
                             name="fk_api_keys_rotated_from_api_keys"),
        CheckConstraint(f"cardinality(scopes) BETWEEN 1 AND 8 AND scopes <@ "
                        f"ARRAY[{scopes}]::varchar[]", name="ck_api_keys_scopes"),
        CheckConstraint("expires_at > created_at AND expires_at <= created_at + interval "
                        "'366 days'", name="ck_api_keys_expires_at"),
        CheckConstraint("revoked_at IS NULL OR revoked_at >= created_at",
                        name="ck_api_keys_revoked_at"),
    )  # fmt: skip
    op.create_table(
        "api_key_usage", *_common("api_key_usage"),
        Column("key_id", Uuid, nullable=False),
        Column("last_used_at", DateTime(timezone=True)),
        UniqueConstraint("key_id", name="uq_api_key_usage_key_id"),
        ForeignKeyConstraint(["tenant_id", "key_id"], ["api_keys.tenant_id", "api_keys.id"],
                             name="fk_api_key_usage_key_id_api_keys", ondelete="CASCADE"),
    )  # fmt: skip
    op.execute("GRANT SELECT, INSERT, UPDATE (expires_at, revoked_at) "
               "ON api_keys TO tlo_app")  # fmt: skip
    op.execute("GRANT SELECT, INSERT, UPDATE (last_used_at) ON api_key_usage TO tlo_app")
    tenant = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"
    for table in ("api_keys", "api_key_usage"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY tenant_isolation ON {table} USING (tenant_id = {tenant}) "
                   f"WITH CHECK (tenant_id = {tenant})")  # fmt: skip
        op.execute(f"CREATE TRIGGER touch_updated_at BEFORE UPDATE ON {table} "
                   "FOR EACH ROW EXECUTE FUNCTION tlo_touch()")  # fmt: skip
    op.execute("CREATE TRIGGER audit_changes AFTER INSERT OR UPDATE OR DELETE ON api_keys "
               "FOR EACH ROW EXECUTE FUNCTION tlo_audit()")  # fmt: skip
    op.execute("""
        CREATE FUNCTION tlo_api_key_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF OLD.revoked_at IS NOT NULL AND NEW.revoked_at IS DISTINCT FROM OLD.revoked_at THEN
            RAISE EXCEPTION 'a revoked API key stays revoked';
          END IF;
          IF NEW.expires_at > OLD.expires_at THEN
            RAISE EXCEPTION 'the expiry of an API key can only move earlier';
          END IF;
          RETURN NEW;
        END $$
    """)
    op.execute("CREATE TRIGGER api_key_guard BEFORE UPDATE ON api_keys "
               "FOR EACH ROW EXECUTE FUNCTION tlo_api_key_guard()")  # fmt: skip


def downgrade() -> None:
    """Drop the key tables."""
    op.drop_table("api_key_usage")
    op.drop_table("api_keys")
    op.execute("DROP FUNCTION tlo_api_key_guard()")
