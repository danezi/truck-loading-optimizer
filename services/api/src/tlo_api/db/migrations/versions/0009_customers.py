"""Customers, grants per customer and the audit reader role (P2.25; SE-02, PD-01; ADR-0056).

Revision ID: 0009
Revises: 0008

- ``customers``: the tenant's customers (shippers): a name and an optional ERP reference, no
  contact or person data. Audited; the API role may insert and update (archive), never delete.
- ``customer_id`` on ``load_lists`` and ``plans`` (no cascade: a customer is never deleted) and
  on ``role_assignments`` (cascade, like ``site_id``): one grant is a role, a site and a
  customer, ``null`` meaning "every".
- The API key scopes ``customers:read`` and ``customers:write``; a key may hold all ten.
- ``tlo_audit_reader``: a group role that may only read every tenant's audit entries, for the
  chain check command (``tlo_api.db.audit_check``). It is not a member of ``tlo_app`` and reads
  no business table. The downgrade keeps the role (it may still have members).
"""

from __future__ import annotations

from alembic import op
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

_OLD_SCOPES = ("fleet:read", "fleet:write", "articles:read", "articles:write",
               "load_lists:read", "load_lists:write", "plans:read", "plans:write")  # fmt: skip
_NEW_SCOPES = (*_OLD_SCOPES, "customers:read", "customers:write")
#: Tables that gain ``customer_id`` and whether their rows go with the customer.
#: Downgrade: the role rules of a provider table without those naming a customer.
_KEEP_RULES_WITHOUT_CUSTOMER = (
    "UPDATE {table} SET role_rules = (SELECT coalesce(jsonb_agg(r), '[]'::jsonb) "
    "FROM jsonb_array_elements(role_rules) r WHERE r->>'customer_id' IS NULL) "
    "WHERE jsonb_path_exists(role_rules, '$[*] ? (@.customer_id != null)')"
)
_REFERENCES = (("load_lists", False), ("plans", False), ("role_assignments", True))


def _scope_check(scopes: tuple[str, ...]) -> None:
    """Allow ``scopes``, each at most once: a key may hold all of them."""
    listed = ", ".join(f"'{s}'" for s in scopes)
    op.drop_constraint("ck_api_keys_scopes", "api_keys", type_="check")
    op.create_check_constraint(
        "ck_api_keys_scopes", "api_keys",
        f"cardinality(scopes) BETWEEN 1 AND {len(scopes)} AND scopes <@ ARRAY[{listed}]::varchar[]",
    )  # fmt: skip


def upgrade() -> None:
    """Create the customers, their references, the new scopes and the audit reader role."""
    op.create_table(
        "customers",
        Column("id", Uuid, primary_key=True),
        Column("tenant_id", Uuid, ForeignKey("tenants.id", name="fk_customers_tenant_id_tenants"),
               nullable=False, index=True),
        Column("created_at", DateTime(timezone=True), server_default=func.now(), nullable=False),
        Column("updated_at", DateTime(timezone=True), server_default=func.now(), nullable=False),
        Column("name", String(120), nullable=False),
        Column("reference", String(64)),
        Column("archived", Boolean, server_default=text("false"), nullable=False),
        UniqueConstraint("tenant_id", "id", name="uq_customers_tenant_id"),
        UniqueConstraint("tenant_id", "reference", name="uq_customers_tenant_id_reference"),
    )  # fmt: skip
    op.execute("GRANT SELECT, INSERT, UPDATE ON customers TO tlo_app")
    tenant = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"
    op.execute("ALTER TABLE customers ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE customers FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON customers USING (tenant_id = {tenant}) "
               f"WITH CHECK (tenant_id = {tenant})")  # fmt: skip
    op.execute("CREATE TRIGGER touch_updated_at BEFORE UPDATE ON customers "
               "FOR EACH ROW EXECUTE FUNCTION tlo_touch()")  # fmt: skip
    op.execute("CREATE TRIGGER audit_changes AFTER INSERT OR UPDATE OR DELETE ON customers "
               "FOR EACH ROW EXECUTE FUNCTION tlo_audit()")  # fmt: skip
    for table, cascade in _REFERENCES:
        op.add_column(table, Column("customer_id", Uuid))
        op.create_foreign_key(
            f"fk_{table}_customer_id_customers", table, "customers",
            ["tenant_id", "customer_id"], ["tenant_id", "id"],
            ondelete="CASCADE" if cascade else None,
        )  # fmt: skip
    op.create_index("ix_load_lists_tenant_id_customer_id", "load_lists",
                    ["tenant_id", "customer_id"])  # fmt: skip
    op.create_index("ix_plans_tenant_id_customer_id", "plans", ["tenant_id", "customer_id"])
    _scope_check(_NEW_SCOPES)
    op.execute("""
        DO $$ BEGIN
          IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'tlo_audit_reader') THEN
            CREATE ROLE tlo_audit_reader NOLOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB
              NOCREATEROLE;
          END IF;
        END $$
    """)
    op.execute("GRANT USAGE ON SCHEMA public TO tlo_audit_reader")
    op.execute("GRANT SELECT ON audit_entries TO tlo_audit_reader")
    op.execute("CREATE POLICY audit_reader ON audit_entries FOR SELECT TO tlo_audit_reader "
               "USING (true)")  # fmt: skip


def downgrade() -> None:
    """Remove the reader's rights, the scopes, the references and the customers.

    Development only (a downgrade is refused in production). Nothing may become wider than it
    was: a grant or an SSO rule limited to a customer would cover every customer without its
    column, so it is removed, with the SSO logins in progress; keys holding a scope the old
    schema does not know are deleted rather than narrowed.
    """
    op.execute("DROP POLICY audit_reader ON audit_entries")
    op.execute("REVOKE SELECT ON audit_entries FROM tlo_audit_reader")
    op.execute("REVOKE USAGE ON SCHEMA public FROM tlo_audit_reader")
    touched = ("api_keys", "role_assignments", "oidc_providers", "saml_providers",
               "saml_login_requests")  # fmt: skip
    for table in touched:  # the owner is subject to forced row-level security too
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
    op.execute("DELETE FROM role_assignments WHERE customer_id IS NOT NULL")
    # Keep only the SSO rules that name no customer (constant SQL, one statement per table).
    op.execute(_KEEP_RULES_WITHOUT_CUSTOMER.format(table="oidc_providers"))
    op.execute(_KEEP_RULES_WITHOUT_CUSTOMER.format(table="saml_providers"))
    op.execute("DELETE FROM saml_login_requests")
    op.execute("UPDATE api_keys SET rotated_from = NULL WHERE rotated_from IN ("
               "SELECT id FROM api_keys WHERE scopes && ARRAY['customers:read', "
               "'customers:write']::varchar[])")  # fmt: skip
    op.execute("DELETE FROM api_keys WHERE scopes && ARRAY['customers:read', "
               "'customers:write']::varchar[]")  # fmt: skip
    for table in touched:
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    _scope_check(_OLD_SCOPES)
    op.drop_index("ix_plans_tenant_id_customer_id", "plans")
    op.drop_index("ix_load_lists_tenant_id_customer_id", "load_lists")
    for table, _ in reversed(_REFERENCES):
        op.drop_constraint(f"fk_{table}_customer_id_customers", table, type_="foreignkey")
        op.drop_column(table, "customer_id")
    op.drop_table("customers")
