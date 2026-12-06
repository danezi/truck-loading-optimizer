---
status: accepted
date: 2026-12-06
---

# 0027 Database: tenant isolation with row-level security, trigger-written audit trail

## Context and Problem Statement

Plan step P1.26 adds the database: SQLAlchemy 2 models and Alembic migrations for sites,
vehicles, articles, load lists, plans, placements and rule sets, a tenant column on every row
and an append-only audit trail (DO-05, SE-02, SE-05). The acceptance criteria are that a query
can never return another tenant's rows and that every change to a plan writes an audit entry.

## Decision Drivers

- Safety and trust: isolation and auditing must hold even when application code has a bug.
- One source of truth: the validated domain models (`tlo_domain`).
- The cheapest sound option: PostgreSQL features over extra services; free libraries.

## Considered Options

- Tenant filter in the repositories plus PostgreSQL row-level security; audit trail written by
  a trigger, hash-chained
- Tenant filter in the application only; audit entries written by the repositories
- One schema or database per tenant

### Pros and cons of the rejected options

- **Application only.** Good, because portable. Bad, because one forgotten filter or one direct
  query leaks data, and a code path that forgets the audit call leaves no trace.
- **Schema per tenant.** Good, because strong separation. Bad, because migrations multiply and
  operations cost more; row-level security gives the same guarantee in one schema.

## Decision Outcome

Chosen option: "repository filter plus row-level security, trigger-written audit trail".

- **Storage.** Each business row holds the JSON of its validated domain model (`data`, JSONB)
  and a few lookup columns; placements are also columns for queries, the plan JSON stays
  authoritative. Libraries: SQLAlchemy 2, Alembic, psycopg 3 (all free).
- **Two roles.** The migrator owns the schema and runs `make db-migrate`. The API logs in
  with its own role, a member of the group role `tlo_app` (no superuser, no `BYPASSRLS`, not
  the owner): it may read and write business rows and read the audit trail, nothing else.
  A tenant session refuses any login that is owner, superuser or bypasses row-level security
  (so `RESET ROLE` cannot widen anything). Tenants are provisioned by the owner only.
- **Barriers between tenants.** Every repository query filters `tenant_id`. Under it,
  PostgreSQL row-level security is enabled and forced on every tenant table, failing closed
  (`tenant_id = current_setting('app.tenant_id')`; unset means no row). References between
  tables are composite foreign keys `(tenant_id, x_id)`, so a row cannot point into another
  tenant (foreign-key checks ignore row-level security). A tenant session sets `app.tenant_id`
  and `app.actor` at the start of every transaction, runs in READ COMMITTED, and SQLAlchemy
  refuses a commit inside the block, so no statement runs unscoped. Residual risk: code inside
  a session could call `set_config`; the repository filter still reaches no data.
- **Audit trail.** The `SECURITY DEFINER` trigger `tlo_audit` writes one entry per inserted,
  updated or deleted row of every business table (placements too), with the actor (an account
  identifier of safe characters), the time and both row images. The API role cannot insert
  entries itself. Entries are chained per tenant: the hash covers the previous hash, tenant,
  table, action, row, actor, time and both row images, each field written as
  `<length>:<text>` so that no content can move between fields; a per-tenant advisory lock
  orders the chain, and the trigger refuses to run outside READ COMMITTED, where the lock
  would not. Update, delete and truncate of `audit_entries` are refused for every role.
  `verify_chain` recomputes the chain and names the first broken entry. Someone able to
  disable triggers could rewrite a whole chain: `chain_head` gives the value to anchor
  outside the database, planned with the operations steps.
- **Integrity.** `updated_at` is set by a trigger on every update; plan status has a database
  check (`draft`, `validated`, `refused`), and a new plan is always a draft: it becomes
  validated only through the validator (P1.30).
- **Migrations.** Written by hand and reviewed; `make db-migrate` applies them. They create the
  group role, grants, policies and triggers; the downgrade drops all but the cluster-wide role
  and is refused when `TLO_ENV=production` (it deletes the audit trail). A test compares the
  models with the migrated schema (no drift).
- **Timeouts.** Connection timeout 5 s, statement timeout 30 s (CLAUDE.md section 2.5).
- **Tests.** Against PostgreSQL (a disposable container locally, a service in CI with
  `REQUIRE_DB_TESTS=1` so that they cannot be skipped there), with a dedicated API login.
  Reviewed by the security-reviewer and code-reviewer agents; their findings are applied.

### Consequences

- Good, because a bug in a query cannot cross tenants, and no code path can change data
  without an audit entry.
- Good, because the audit trail is tamper-evident, not only access-protected.
- Bad, because PostgreSQL is required (no SQLite for tests); the stack already is PostgreSQL.
- Bad, because the audit trail keeps full row images, which may hold personal data of
  business partners; retention and erasure rules come with the privacy steps (PD-03).

## More Information

Requirements DO-05, SE-02, SE-05; threats T09, T11. Modules `tlo_api.db.*`.
