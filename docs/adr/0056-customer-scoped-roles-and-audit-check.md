---
status: accepted
date: 2026-12-27
---

# 0056 Customer-scoped roles and an audit chain check: a customer register, grants of role, site and customer, a read-only auditor role for the check command

## Context and Problem Statement

Plan step P2.25 completes SE-02 (must): "fine-grained roles and permissions per site, client and
function; tamper-proof audit log". Its acceptance criteria are: a user sees only the sites and
customers of their scope (property tests), and changing an audit row breaks the chain check.

What exists:

- **Function and site.** A role is granted on one site or on every site of the tenant
  (`role_assignments.site_id`, ADR-0028). `Principal.roles` holds `(role, site)` pairs. Vehicles
  carry a site; a plan takes the site of its vehicle. Load lists and articles have no site.
- **Customer.** "Client" in SE-02 is the tenant's own ordering customer (the "clients donneurs
  d'ordre" of the specification, LI-04 grouping by customer, MA-08 customer requirements), not
  the SaaS tenant (SE-05). There is no customer entity. Load list lines have a free `group`
  text.
- **Audit.** The trigger `tlo_audit` writes a per-tenant SHA-256 hash chain; the table refuses
  update, delete and truncate; `verify_chain` and `chain_head` exist (ADR-0027). No operator can
  run the check, and no chain head is anchored outside the database (threat T27, still planned).
  The API role sees only one tenant's entries (row-level security).

Questions: what is a customer and who manages it? Which records belong to a customer? How does a
grant express a customer scope, and how does it combine with the site? How do SSO role rules and
API keys behave? Who runs the chain check, with which database rights, and what does it prove?

## Decision Drivers

- Safety and privacy first: deny by default. A person restricted to a customer never sees another
  customer's data, nor data without a customer. When a scope is unknown, access is refused, never
  widened.
- One rule, checked twice: the Python check of a single record and the SQL filter of a list must
  give the same answer (a differential property test proves it).
- Small change: no new authorization framework, no change of the domain package (a customer is
  an access and storage concern, not a loading rule), additive changes to the public API only
  (ADR-0052).
- Least privilege for the check: no `BYPASSRLS`, no write right, no business table.
- No personal data beyond need (PD-01): a customer is a company or a person; only a name and an
  optional reference are stored.

## Considered Options

Customer scope:

- **A.** A customer register (`customers`) and a nullable `customer_id` on `role_assignments`,
  `load_lists` and `plans`. A grant is the triple `(role, site, customer)`, each `null` meaning
  "every"; both conditions of one grant must hold.
- **B.** No entity: match the free `group` text of load list lines against a text in the grant.
- **C.** A separate table of customers per user, combined with every site role of that user.
- **D.** As A, with the customer scope enforced by PostgreSQL row-level security (session
  variables holding the grants).

Chain check:

- **E.** A command-line check that connects with a new read-only group role `tlo_audit_reader`
  (select on `audit_entries` of every tenant, nothing else) and compares the heads with anchors
  saved by an earlier run.
- **F.** The same command with the API role, one tenant session per tenant given on the command
  line.
- **G.** The same command with the schema owner or a role with `BYPASSRLS`.

### Pros and cons of the rejected options

- **B.** Bad, because a typo in a free text widens or narrows access silently; a line, not a list,
  carries the group, so one list could belong to several customers; nothing is referenced or
  audited as an entity.
- **C.** Bad, because the product of sites and customers cannot express "planner for customer 1
  on site A and reader of customer 2 on site B": it would also grant customer 2 on site A.
- **D.** Good, as defence in depth. Bad, because the grants are pairs that do not fit one session
  variable, policies on four tables become complex, and the repository filter is needed anyway
  for paging. Kept as a possible later hardening; row-level security stays per tenant.
- **F.** Bad, because the operator must know every tenant ID; a tenant missing from the list is
  never checked. The API role must also stay the only login of the API.
- **G.** Bad, because a check would run with rights that can rewrite the chain it checks.

## Decision Outcome

Chosen option: "A. A customer register with grants of role, site and customer", together with
option "E. A read-only auditor role for the check command" for the audit check.

### Customers

- Table `customers` (tenant-owned, row-level security, audited): `id`, `name` (1 to 120
  characters), `reference` (optional, at most 64, unique per tenant: the code in the customer's
  ERP), `archived`. No address, no contact, no person data field. A customer is never deleted,
  only archived (it is referenced by lists, plans and the audit trail); an archived customer
  takes no new load lists, and its grants and data stay visible.
- Routes `GET /v1/customers` and `GET /v1/customers/{id}` for the load list readers (a restricted
  person sees only their customers, others 404); `POST` and `PUT`
  (the `PUT` body carries `archived`) for `data_manager` and `admin` with a tenant-wide,
  unrestricted grant. New API key scopes `customers:read` and `customers:write` (additive), so an
  ERP can create a customer before its lists.

### Which records belong to a customer

- `load_lists.customer_id` (nullable). Set at creation with the optional query parameter
  `customer_id` of `POST /v1/load-lists` (the body stays the domain `LoadList`), changed only by
  `PUT /v1/load-lists/{id}/customer` (audited), which needs a write grant on both the old and
  the new customer. Answers carry `customer_id`.
- `plans.customer_id` (nullable), **copied** when the plan is stored and never changed: from the
  load list it is computed from, from the source plan for a plan derived from another, `null`
  otherwise. A copy, not a join: a plan holds the lines of the list as they were, so reassigning
  or editing the list later must not show those lines to the new customer's people.
- Not customer data: vehicles, articles, rule sets, sites, accounts, keys, webhooks. They are the
  tenant's own resources. A restricted person reads the vehicles of their sites and the articles
  (they are needed to plan); only an unrestricted grant changes them.

### Grants and their meaning

A grant is `(role, site_id, customer_id)`; `role_assignments` gains `customer_id` (nullable,
composite foreign key to `customers`, cascade like `site_id`). A record has a site (`null`: no
site or every site) and a customer (`null`: none). A grant **covers** a record when:

- its role is one of those the route allows, **and**
- the site matches as today (grant site `null`, or equal to the record's site, or the record has
  no site), **and**
- the customer matches: grant customer `null` covers every customer **and** customer-less
  records; grant customer `C` covers only records of `C`, never customer-less ones.

The principal is allowed when at least one grant covers the record; the two conditions are
checked in the same grant, never across grants. "Tenant-wide" (account, key, SSO and webhook
management) requires a grant with site `null` **and** customer `null`: a restricted
administrator is not an administrator of the tenant.

`Principal.roles` becomes `grants: frozenset[Grant]` with `Grant(role, site_id, customer_id)`.
`Principal.has(allowed, site_id=None, customer=None, *, tenant_wide=False)` takes the record's
customer; its **default `None` asks for a grant on every customer**, so a forgotten argument refuses
a restricted person instead of exposing data. The sentinel `ANY_CUSTOMER` says "this check is
not about customer data" (route guards in `allows`, reads of vehicles and articles) and must be
written explicitly.

Lists are filtered in SQL from the same grants: `visibility(principal, roles)` returns `None`
(no restriction) when one matching grant has site and customer `null`, else the set of
`(site, customer)` pairs of the matching grants. The repository turns it into
`OR` of `(site condition AND customer condition)` per pair, so a person with
`(planner, A, C1)` and `(planner, B, C2)` never sees a plan of `C2` on site A. Load lists, which
have no site, use the customer condition only.

Single records answer 404 when no grant covers reading them (as for sites today) and 403 when a
read grant covers them but no write grant does. Every store of a plan or load list checks a write
grant on the stored scope, so nobody can create a record they could not then read (for example a
customer-less plan by a restricted person).

### SSO role rules and API keys

- A role rule becomes `value → (role, site, customer)` (`customer_id` optional in the
  configuration of ADR-0054 and ADR-0055). Saving refuses a rule naming an unknown customer, as
  for sites. At sign-in, a grant whose site or customer no longer exists is **dropped whole**,
  never turned into a wider grant.
- API keys keep `KEY_ROLES`, now tenant-wide and unrestricted (site and customer `null`): a key is
  the tenant's machine client (its ERP), not a person. Keys restricted to a customer are left to a
  later step.

### The chain check

- Command `python -m tlo_api.db.audit_check` and target `make audit-check`. It connects with
  `TLO_AUDIT_DATABASE_URL`, a login role member of the new group role `tlo_audit_reader`
  (migration 0009: `NOLOGIN`, `SELECT` on `audit_entries` only, a policy `FOR SELECT TO
  tlo_audit_reader USING (true)`). It runs in one `REPEATABLE READ, READ ONLY` transaction and
  streams the entries by tenant, then by id.
- For every tenant it recomputes the chain (`verify_chain`) and prints one JSON line on stdout:
  `{"tenant", "entries", "head_id", "head_hash", "status", "first_broken_id"}`, with `status`
  `ok`, `broken` or `anchor_mismatch`. Identifiers and hashes only: no row data, no actor.
- `--anchors FILE` takes the output of an earlier run. Every anchored head must still be in the
  chain with the same id and hash; a tenant whose anchored entries have disappeared is an
  `anchor_mismatch`. This detects a chain rewritten as a whole by someone able to disable the
  triggers, and entries removed from the end, as long as the anchor was kept outside the
  database (threat T27). `--tenant UUID` (repeatable) limits the run.
- Exit codes: `0` every chain intact and every anchor found; `1` tampering found (a broken entry
  or an anchor mismatch); `2` usage or configuration error; `3` database error (unreachable,
  missing rights). Errors go to stderr without connection strings.
- The output of a run is the next run's anchor file; operators keep it in write-once storage. A
  scheduled run and alerts belong to the operations steps.

### Hardening after review

- The check fails closed: the login must be a member of `tlo_audit_reader` and not a
  superuser, the owner or a member of `tlo_app`; the `audit_reader` policy must exist; a run
  that reads no entry fails unless `--allow-empty` is given (row-level security hides rows
  silently). A tenant asked for with `--tenant` is always reported, with 0 entries if need be.
- Anchors are written with `--write-anchors FILE` only by a full run (no `--tenant`) that found
  everything intact, and never over an existing file; `--anchors` accepts only result lines
  with status `ok` and a 64-character hash, so a forged head never becomes the reference.
- Tenant sessions refuse a login that is a member of `tlo_audit_reader` (like the owner).
- The downgrade of 0009 removes grants and SSO rules limited to a customer instead of widening
  them, and deletes the keys holding a customer scope (with forced row-level security lifted
  for the migrator during the downgrade).
- Load lists used to plan (compute, recompute, rental) need a planning role in the grant that
  covers their customer: a loader's grant for another customer opens nothing.
- API keys may hold all ten scopes (the limit grows from 8 to 10).

### Migration 0009

`customers` (with row-level security, `tlo_audit` trigger, `SELECT, INSERT, UPDATE` for
`tlo_app`, no `DELETE`); `customer_id` and an index `(tenant_id, customer_id)` on `load_lists`
and `plans` (composite foreign key, no cascade); `customer_id` on `role_assignments` (composite
foreign key, cascade); the API key scope check extended with the two new scopes; the group role
`tlo_audit_reader` and its policy. The downgrade removes the columns, table, policy and grants;
the cluster-wide role is left in place (a role may still have members).

### Consequences

- Good, because SE-02 is met with one more column per grant and one rule; existing grants keep
  their meaning (customer `null` = every customer, as today).
- Good, because the safe default is built into `has`: code that does not name a customer
  refuses restricted people.
- Good, because the chain check runs across all tenants with read-only rights and can prove a
  whole-chain rewrite once anchors are kept.
- Bad, because the customer scope is enforced by the API, not by row-level security: a missed
  route would leak. Mitigated by the safe default, by the differential property test of the SQL
  filter against `has`, and by a test that walks every plan and load list route as a restricted
  person.
- Bad, because the auditor role reads the audit images of every tenant (business data). It is an
  operator credential and must be kept like the migrator's.
- Bad, because restricted API keys and a check visible to tenant administrators are not part of
  this step.
- Neutral: the web app needs a customer picker in the load list editor and the customer in the
  grant editor (settings screen, P2.72); the generated API types change additively.

### Owner decisions (2026-12-27)

The owner accepted this design and decided four open points: articles stay shared by the tenant
(no customer on articles); API keys are not restrictable to a customer in this step; the chain
check is an operator command only (no API route for tenant administrators yet). Erasing a
customer's name from the audit images stays the retention question of ADR-0027.

## More Information

Requirements SE-02, SE-05, DO-05, PD-01, LI-04, MA-08, IN-01. Threats T11 (extended to customers
inside a tenant; a new threat T36 "a person restricted to one customer reads another customer's
data") and T27 (chain heads anchored by the check command). Builds on ADR-0027, ADR-0028,
ADR-0051, ADR-0052, ADR-0054 and ADR-0055. Modules `tlo_api.auth.principal` (with `visibility`),
`tlo_api.customers`, `tlo_api.db.audit`, `tlo_api.db.audit_check`;
migration 0009.
