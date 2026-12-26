"""Stored first answers of POST requests sent with an idempotency key (P2.19; IN-01; ADR-0052).

Revision ID: 0005
Revises: 0004

- ``idempotency_records``: one row per tenant, caller and key (the key kept as its SHA-256).
  An empty ``status_code`` is a claim of a request still running; a filled one is the stored
  answer, replayed for 24 hours. A tenant table under row-level security like those of 0002;
  the API role may read, write and delete the rows (they are short-lived copies, deleted when
  they expire or when the first request fails). Not audited.
"""

from __future__ import annotations

from alembic import op
from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

_TABLE = "idempotency_records"


def upgrade() -> None:
    """Create the table, its policy, grants and trigger."""
    op.create_table(
        _TABLE,
        Column("id", Uuid, primary_key=True),
        Column("tenant_id", Uuid, ForeignKey("tenants.id", name=f"fk_{_TABLE}_tenant_id_tenants"),
               nullable=False, index=True),
        Column("created_at", DateTime(timezone=True), server_default=func.now(), nullable=False),
        Column("updated_at", DateTime(timezone=True), server_default=func.now(), nullable=False),
        Column("caller", String(60), nullable=False),
        Column("key_hash", String(64), nullable=False),
        Column("fingerprint", String(64), nullable=False),
        Column("expires_at", DateTime(timezone=True), nullable=False, index=True),
        Column("status_code", Integer),
        Column("headers", JSONB),
        Column("body", LargeBinary),
        UniqueConstraint("tenant_id", "id", name=f"uq_{_TABLE}_tenant_id"),
        UniqueConstraint("tenant_id", "caller", "key_hash", name=f"uq_{_TABLE}_key"),
        CheckConstraint("status_code IS NULL OR status_code BETWEEN 200 AND 299",
                        name=f"ck_{_TABLE}_status_code"),
        CheckConstraint("expires_at <= created_at + interval '2 days'",
                        name=f"ck_{_TABLE}_expires_at"),
    )  # fmt: skip
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {_TABLE} TO tlo_app")
    tenant = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"
    op.execute(f"ALTER TABLE {_TABLE} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {_TABLE} FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON {_TABLE} USING (tenant_id = {tenant}) "
               f"WITH CHECK (tenant_id = {tenant})")  # fmt: skip
    op.execute(f"CREATE TRIGGER touch_updated_at BEFORE UPDATE ON {_TABLE} "
               "FOR EACH ROW EXECUTE FUNCTION tlo_touch()")  # fmt: skip


def downgrade() -> None:
    """Drop the table."""
    op.drop_table(_TABLE)
