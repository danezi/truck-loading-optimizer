"""Webhook subscriptions and their delivery outbox (P2.20; IN-01; ADR-0053).

Revision ID: 0006
Revises: 0005

- ``webhook_subscriptions``: a tenant's HTTPS target, its events and the version of its
  signing secret. The secret itself is never stored: it derives from the server's signing key
  (ADR-0053). Audited. The API role may insert rows and change only the secret version
  (upwards) and the active flag (to false): a trigger refuses bringing back an old secret or
  a disabled webhook. It never deletes one, so a delivery always names its subscription.
- ``webhook_deliveries``: the transactional outbox and delivery log. One row per event and
  subscription, written in the same transaction as the change it reports; the worker updates
  its state. Not audited (a log of its own). The API role never deletes rows.
- ``tlo_due_webhooks(n)``: the ``(tenant, delivery)`` pairs due now, across tenants, for the
  delivery worker, at most 5 per tenant and turn (one busy tenant cannot starve the others);
  ``tlo_purge_webhook_deliveries()``: deletes finished deliveries older than 30 days. Both
  are ``SECURITY DEFINER`` functions of the owner, with policies for the owner that reach only
  those rows: the API role itself still sees one tenant at a time.

Both tables are tenant tables under row-level security, like those of 0002.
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
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.schema import SchemaItem

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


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
    """Create the tables, their policies, grants, triggers and worker functions."""
    op.create_table(
        "webhook_subscriptions", *_common("webhook_subscriptions"),
        Column("label", String(60), nullable=False),
        Column("url", String(2048), nullable=False),
        Column("events", ARRAY(String(40)), nullable=False),
        Column("secret_version", Integer, server_default=text("1"), nullable=False),
        Column("active", Boolean, server_default=text("true"), nullable=False),
        CheckConstraint("cardinality(events) BETWEEN 1 AND 2 AND events <@ "
                        "ARRAY['plan.ready', 'loading.finished']::varchar[]",
                        name="ck_webhook_subscriptions_events"),
        CheckConstraint("secret_version >= 1", name="ck_webhook_subscriptions_secret_version"),
    )  # fmt: skip
    op.create_table(
        "webhook_deliveries", *_common("webhook_deliveries"),
        Column("subscription_id", Uuid, nullable=False, index=True),
        Column("event_id", Uuid, nullable=False),
        Column("event_type", String(40), nullable=False),
        Column("payload", JSONB, nullable=False),
        Column("status", String(12), server_default=text("'pending'"), nullable=False),
        Column("attempts", Integer, server_default=text("0"), nullable=False),
        Column("next_attempt_at", DateTime(timezone=True), nullable=False),
        Column("last_status", Integer),
        Column("last_error", String(40)),
        Column("delivered_at", DateTime(timezone=True)),
        ForeignKeyConstraint(["tenant_id", "subscription_id"],
                             ["webhook_subscriptions.tenant_id", "webhook_subscriptions.id"],
                             name="fk_webhook_deliveries_subscription_id_webhook_subscriptions",
                             ondelete="CASCADE"),
        CheckConstraint("status IN ('pending', 'delivered', 'dead')",
                        name="ck_webhook_deliveries_status"),
        CheckConstraint("attempts >= 0", name="ck_webhook_deliveries_attempts"),
    )  # fmt: skip
    # Due rows are found by this partial index; finished rows stay out of it.
    op.execute("CREATE INDEX ix_webhook_deliveries_due ON webhook_deliveries "
               "(next_attempt_at, id) WHERE status = 'pending'")  # fmt: skip
    op.execute("GRANT SELECT, INSERT, UPDATE (secret_version, active) "
               "ON webhook_subscriptions TO tlo_app")  # fmt: skip
    op.execute("GRANT SELECT, INSERT, UPDATE (status, attempts, next_attempt_at, last_status, "
               "last_error, delivered_at) ON webhook_deliveries TO tlo_app")  # fmt: skip
    tenant = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"
    for table in ("webhook_subscriptions", "webhook_deliveries"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY tenant_isolation ON {table} USING (tenant_id = {tenant}) "
                   f"WITH CHECK (tenant_id = {tenant})")  # fmt: skip
        op.execute(f"CREATE TRIGGER touch_updated_at BEFORE UPDATE ON {table} "
                   "FOR EACH ROW EXECUTE FUNCTION tlo_touch()")  # fmt: skip
    op.execute("CREATE TRIGGER audit_changes AFTER INSERT OR UPDATE OR DELETE ON "
               "webhook_subscriptions FOR EACH ROW EXECUTE FUNCTION tlo_audit()")  # fmt: skip
    # The worker functions run as the owner (the migration role): these policies let it reach
    # due or old finished deliveries of every tenant, and nothing else; the API role is not
    # named, so it gains nothing.
    due = "status = 'pending' AND next_attempt_at <= now()"
    old = "status <> 'pending' AND created_at < now() - interval '30 days'"
    op.execute("CREATE POLICY owner_read ON webhook_deliveries FOR SELECT TO CURRENT_USER "
               f"USING (({due}) OR ({old}))")  # fmt: skip
    op.execute("CREATE POLICY owner_purge ON webhook_deliveries FOR DELETE TO CURRENT_USER "
               f"USING ({old})")  # fmt: skip
    op.execute("""
        CREATE FUNCTION tlo_webhook_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF NEW.secret_version < OLD.secret_version THEN
            RAISE EXCEPTION 'a webhook secret version can only go up';
          END IF;
          IF NEW.active AND NOT OLD.active THEN
            RAISE EXCEPTION 'a disabled webhook stays disabled';
          END IF;
          RETURN NEW;
        END $$
    """)
    op.execute("CREATE TRIGGER webhook_guard BEFORE UPDATE ON webhook_subscriptions "
               "FOR EACH ROW EXECUTE FUNCTION tlo_webhook_guard()")  # fmt: skip
    op.execute("""
        CREATE FUNCTION tlo_due_webhooks(n integer)
        RETURNS TABLE (tenant_id uuid, delivery_id uuid) LANGUAGE sql SECURITY DEFINER
        SET search_path = pg_catalog, pg_temp AS $$
          SELECT f.tenant_id, f.id FROM (
            SELECT d.tenant_id, d.id, d.next_attempt_at, row_number() OVER (
              PARTITION BY d.tenant_id ORDER BY d.next_attempt_at, d.id) AS turn
            FROM public.webhook_deliveries d
            WHERE d.status = 'pending' AND d.next_attempt_at <= now()) f
          WHERE f.turn <= 5
          ORDER BY f.turn, f.next_attempt_at, f.id LIMIT least(greatest(n, 1), 500)
        $$
    """)
    op.execute("""
        CREATE FUNCTION tlo_purge_webhook_deliveries() RETURNS integer LANGUAGE sql
        SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
          WITH gone AS (DELETE FROM public.webhook_deliveries
                        WHERE status <> 'pending' AND created_at < now() - interval '30 days'
                        RETURNING 1)
          SELECT count(*)::integer FROM gone
        $$
    """)
    for function in ("tlo_due_webhooks(integer)", "tlo_purge_webhook_deliveries()"):
        op.execute(f"REVOKE EXECUTE ON FUNCTION {function} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {function} TO tlo_app")


def downgrade() -> None:
    """Drop the tables and the worker functions."""
    op.drop_table("webhook_deliveries")
    op.drop_table("webhook_subscriptions")
    op.execute("DROP FUNCTION tlo_due_webhooks(integer)")
    op.execute("DROP FUNCTION tlo_purge_webhook_deliveries()")
    op.execute("DROP FUNCTION tlo_webhook_guard()")
