"""Plan status ``incomplete`` (P1.30; CA-06, OP-07; ADR-0030).

Revision ID: 0003
Revises: 0002

A plan that the independent validator accepts may still leave a mandatory unit out (the engine
records a ``mandatory_not_loaded`` error). It is safe to load but not complete, so it is stored
as ``incomplete``, never as ``validated``.
"""

from __future__ import annotations

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Allow the ``incomplete`` status."""
    op.drop_constraint("ck_plans_status", "plans", type_="check")
    op.create_check_constraint(
        "ck_plans_status", "plans", "status IN ('draft', 'validated', 'incomplete', 'refused')"
    )


def downgrade() -> None:
    """Restore the three statuses; incomplete plans become refused (never validated)."""
    op.execute("UPDATE plans SET status = 'refused' WHERE status = 'incomplete'")
    op.drop_constraint("ck_plans_status", "plans", type_="check")
    op.create_check_constraint(
        "ck_plans_status", "plans", "status IN ('draft', 'validated', 'refused')"
    )
