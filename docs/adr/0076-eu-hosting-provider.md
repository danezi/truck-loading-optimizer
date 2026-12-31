---
status: accepted
date: 2026-12-31
---

# 0076 EU hosting: Scaleway in Paris behind portable infrastructure as code, STACKIT for customers who need a German C5 provider; nothing is booked without the owner

## Context and Problem Statement

Phase 2 deploys the product for real customers. SE-01 needs encryption in transit (TLS 1.2+)
and at rest, and hosting in the EU. T20 and NF-01/NF-06 need backups with a tested restore
(RPO 1 h, RTO 4 h) and monitoring. The specification names Kubernetes, CI/CD and OpenTelemetry
for operations (§10.1). ADR-0072 and ADR-0073 add a self-hosted model server and a vision worker,
which may later need a GPU in the EU. **Which provider hosts the reference deployment (P2.65)?**

Plan step P2.16 is an owner decision about a paid service. The owner delegated it on 2026-12-29
("choose yourself, always the best option"). This ADR is decided on that standing instruction and
is reversible. It recommends a provider and records the options and costs. **No account is
opened and nothing is booked without the owner.**

## Decision Drivers

- **EU only (SE-01, PD-01).** Data stays in the EU, with a GDPR art. 28 data processing
  agreement. A provider under EU jurisdiction only is preferred, so that no non-EU law (for
  example the US CLOUD Act) reaches the data.
- **Managed building blocks for a small team.** Managed Kubernetes and a managed PostgreSQL 17
  with point-in-time recovery, encryption at rest, S3-compatible object storage, a key manager
  and monitoring. Running databases ourselves costs time and adds risk.
- **No lock-in.** Only standard interfaces: Kubernetes, PostgreSQL, S3, OpenTelemetry. The
  infrastructure is described in code that runs against another provider with a new module.
- **Availability (NF-01, T20).** Several availability zones in one region, and a backup copy in
  a second EU region.
- **GPU later (ADR-0072 stage 2, ADR-0073).** GPU instances in the EU at the same provider keep
  data inside one processor.
- **Customer requirements.** German logistics customers often ask for a BSI C5 attestation or
  ISO 27001. The chosen provider must not block such customers.
- **Cost.** Low and predictable for a small production; a staging environment that can be
  switched off.

## Considered Options

1. **Scaleway** (France; regions Paris, Amsterdam, Warsaw): managed Kubernetes Kapsule with a
   free standard control plane, Managed Database for PostgreSQL, Object Storage, Key Manager,
   Secret Manager, Cockpit monitoring (Grafana-based), GPU instances in Paris. EU company.
2. **OVHcloud** (France; regions including Gravelines, Frankfurt, Warsaw): Managed Kubernetes
   with a free control plane plan (99.5 % SLO) or a paid plan (99.99 % SLA), Public Cloud
   Databases for PostgreSQL, Object Storage, GPU instances. EU company.
3. **STACKIT** (Germany, Schwarz group; regions EU01 and EU02): Kubernetes Engine SKE,
   PostgreSQL Flex, Object Storage; aimed at regulated German customers. EU company. Higher
   fixed prices: the cluster fee alone starts at about 72 euros a month, PostgreSQL Flex at
   about 91 euros a month (list prices consulted on 2026-12-31).
4. **Hetzner** (Germany): the cheapest servers, but no managed Kubernetes and no managed
   PostgreSQL. We would run both ourselves.
5. **A US hyperscaler in an EU region** (AWS, Azure, Google Cloud): the broadest services, but a
   US parent company under the CLOUD Act, higher cost and more lock-in.

### Cost estimate for one small production environment

Three worker nodes across availability zones, a highly available PostgreSQL with backups, a
load balancer, object storage for backups and exports, monitoring and a key manager. Staging is
a smaller copy that is switched off when not used. No GPU.

| Option | Production per month | Staging per month | Fixed fees |
|---|---|---|---|
| 1 Scaleway | about 250 to 450 euros | about 60 to 120 euros | none for the standard control plane |
| 2 OVHcloud | about 250 to 450 euros | about 60 to 120 euros | none on the free plan; the 99.99 % plan is billed per hour |
| 3 STACKIT | about 400 to 700 euros | about 150 to 250 euros | cluster fee and database plan |
| 4 Hetzner | about 100 to 200 euros | about 30 to 60 euros | none, but our own database and cluster operations |
| 5 Hyperscaler | about 500 to 900 euros | about 150 to 300 euros | cluster fee (EKS, GKE) |

These are orders of magnitude from public list prices and comparisons, not quotes. The owner
checks the provider's calculator on the day of booking. A GPU instance for stage 2 of ADR-0072
adds roughly 0.8 to 3 euros per hour while it runs and is booked only on its own approval.

## Decision Outcome

Chosen option: "**Scaleway in Paris behind portable infrastructure as code, with STACKIT as the
alternative for customers who require a German C5-attested provider**".

1. **Recommended provider: Scaleway, region Paris (`fr-par`), three availability zones.**
   - Managed Kubernetes Kapsule on the standard control plane, nodes spread over the zones.
   - Managed Database for PostgreSQL 17 in high-availability mode, with point-in-time
     recovery.
   - Object Storage for backups and exports.
   - Key Manager and Secret Manager.
   - Cockpit for metrics and logs, fed by OpenTelemetry.

   It is an EU company with no US parent, has free control planes, and offers GPUs in the same
   region for later.
2. **Portability first.** The infrastructure is written in OpenTofu (MPL 2.0) with one
   provider module, and the workloads in plain Kubernetes manifests or Helm charts. Only
   standard interfaces are used: Kubernetes, PostgreSQL, S3 and OpenTelemetry. A second module
   for STACKIT or OVHcloud is enough to move, and the reference deployment documents how.
3. **STACKIT for customers who need it.** A customer that requires a German provider with a C5
   attestation gets a deployment on STACKIT from the same code, at its higher price. OVHcloud
   is the fallback if Scaleway cannot meet a condition below.
4. **Not chosen:**
   - Hetzner: running Kubernetes and PostgreSQL ourselves is too much operational risk for a
     small team;
   - US hyperscalers: jurisdiction, cost and lock-in.

   Both stay possible later through the same code.

### Conditions (checked by P2.65 before the first customer data)

1. **Data processing agreement.** The provider's GDPR art. 28 agreement is signed by the owner.
   The provider is named as a sub-processor in the customers' agreements (PD-03), together with
   any AI processing of ADR-0072.
2. **EU only.** All resources, backups and logs are in EU regions: Paris for production, and
   Amsterdam or Warsaw for the backup copy. No service that copies data outside the EU is
   switched on.
3. **Encryption at rest everywhere (SE-01).** This covers the database and its backups, the
   node and persistent volumes, and object storage. Keys are in the Key Manager. P2.65 checks
   each by an automated test of the deployed settings. If the managed database cannot encrypt
   at rest, the reference deployment runs PostgreSQL with CloudNativePG on encrypted volumes
   instead.
4. **TLS 1.2+ (SE-01).** The load balancer accepts TLS 1.2 or later only, with HSTS. The web
   server's security headers stay as tested today. Inside the cluster, connections to the
   database use TLS.
5. **Backups (NF-06, T20).** Point-in-time recovery with an RPO of 1 hour, a daily copy to the
   second region, and a restore drill within an RTO of 4 hours before go-live (P2.66).
6. **Least privilege.** Separate projects for production and staging. API tokens per pipeline
   with the narrowest scopes, kept in GitHub environments with the owner as required reviewer.
   No long-lived personal tokens in CI.
7. **Spending guard.** Budget alerts at the owner's limit, set at account creation. Staging is
   switched off outside use. A GPU only with its own approval.
8. **Exit.** A documented export of the database and object storage, and the OpenTofu module
   for a second provider, tested once in P2.65 against a throwaway environment if the owner
   approves its cost.

### Consequences

- Good:
  - EU-only provider with managed building blocks;
  - low fixed costs;
  - GPUs available later in the same region;
  - portable code;
  - a clear option for customers who require C5.
- Bad: the owner must open and pay for an account before P2.65 can deploy. Until then P2.65 and
  P2.66 cannot be finished, and the Phase 2 gate reports this.
- Neutral: one more ADR to revisit if a customer asks for another provider. The infrastructure
  code makes that a module, not a rewrite.

### Confirmation

- Decided on the owner's standing instruction of 2026-12-29 and reversible, at the latest at the
  Phase 2 gate.
- P2.65: infrastructure as code, and automated checks of TLS and encryption at rest on the
  deployed environment (SE-01).
- P2.66: the backup and restore drill and the SLO report.
- The Phase 2 gate report states whether the account exists and which conditions are met.

## What the owner still has to do

- Decide on the provider (recommended: Scaleway), open the account and set a budget alert.
- Sign the provider's data processing agreement.
- Create the GitHub environments `staging` and `production`, limited to `main` with the owner as
  required reviewer, and add the scoped deployment tokens as their secrets.

## More Information

- Public pages consulted on 2026-12-31:
  - Scaleway Kubernetes control plane offers (free standard plane, dedicated planes paid):
    <https://www.scaleway.com/en/docs/kubernetes/faq/>;
  - OVHcloud Managed Kubernetes plans (free plan 99.5 % SLO, standard plan 99.99 % SLA):
    <https://docs.ovhcloud.com/en/guides/public-cloud/containers-orchestration/managed-kubernetes/mks-plans>;
  - STACKIT PostgreSQL Flex: <https://stackit.com/en/products/database/stackit-postgresql-flex>;
  - STACKIT Kubernetes Engine:
    <https://stackit.com/en/products/runtime/stackit-kubernetes-engine>.
- Specification §9.1 (NF-01, NF-06), §9.2 (SE-01) and §10.1 (operations).
- Related:
  - [ADR-0072](0072-language-model-and-speech-providers.md) (self-hosting in the EU);
  - [ADR-0073](0073-vision-measurement-approach.md) (vision worker);
  - [privacy](../privacy.md) (processors).
- Plan steps: P2.65 (EU deployment with encryption), P2.66 (availability and backups).
