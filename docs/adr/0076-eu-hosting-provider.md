---
status: accepted
date: 2026-12-31
---

# 0076 EU hosting: Scaleway in Paris behind portable infrastructure as code, STACKIT for customers who need a German C5 provider; nothing is booked without the owner

## Context and Problem Statement

Phase 2 deploys the product for real customers. SE-01 needs encryption in transit (TLS 1.2+)
and at rest, and hosting in the EU. T20 and NF-01/NF-06 need backups with a tested restore
(RPO 1 h, RTO 4 h) and monitoring. The specification names Kubernetes, CI/CD and OpenTelemetry
for operations (§10.1). ADR-0072 adds a self-hosted model server, which may later need a GPU in
the EU, and ADR-0073 a vision worker that runs on CPU. **Which provider hosts the reference deployment (P2.65)?**

Plan step P2.16 is an owner decision about a paid service. The owner delegated it on 2026-12-29
("choose yourself, always the best option"). This ADR is decided on that standing instruction and
is reversible. It recommends a provider and records the options and costs. **No account is
opened and nothing is booked without the owner.**

## Decision Drivers

- **EU only (SE-01, PD-03).** Data stays in the EU, with a GDPR art. 28 data processing
  agreement. A provider under EU jurisdiction with no US parent company is preferred, because it
  removes the most direct exposure to non-EU law (for example the US CLOUD Act).
- **Managed building blocks for a small team.** Managed Kubernetes and a managed PostgreSQL 17
  with backups and encryption at rest, S3-compatible object storage, a key manager and
  monitoring. Running databases ourselves costs time and adds risk.
- **No lock-in.** Only standard interfaces: Kubernetes, PostgreSQL, S3, OpenTelemetry. The
  infrastructure is described in code that runs against another provider with a new module.
- **Availability (NF-01, T20).** Several availability zones in one region, and a backup copy in
  a second EU region.
- **GPU later (ADR-0072 stage 2).** GPU instances in the EU at the same provider keep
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
| 5 Hyperscaler | about 500 to 900 euros | about 150 to 300 euros | a cluster fee may apply |

These are orders of magnitude from public list prices and comparisons, not quotes. The owner
checks the provider's calculator on the day of booking. A GPU instance for stage 2 of ADR-0072
adds roughly 0.8 to 3 euros per hour while it runs and is booked only on its own approval.

## Decision Outcome

Chosen option: "**Scaleway in Paris behind portable infrastructure as code, with STACKIT as the
alternative for customers who require a German C5-attested provider**".

1. **Recommended provider: Scaleway, region Paris (`fr-par`), three availability zones.**
   - Managed Kubernetes Kapsule, nodes spread over the zones. The free standard control plane
     has no SLA: running workloads keep serving if it fails. A paid dedicated control plane is
     booked if a customer contract needs an SLA.
   - Managed Database for PostgreSQL 17 in high-availability mode, with encryption at rest
     switched on at creation (opt-in at Scaleway, LUKS on the volume, key managed by the
     provider) and automatic backups stored in a second EU region.
   - Object Storage for backups and exports.
   - Key Manager and Secret Manager.
   - Cockpit for metrics and logs, fed by OpenTelemetry. The uptime monitor of P2.66 probes from
     outside the provider, so that a provider outage is not hidden by its own monitoring.

   Scaleway is an EU company with no US parent. It has free control planes and offers GPUs in
   the same region for later.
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

### Conditions (checked by P2.65 and P2.66 before the first customer data)

Claims about the provider's services are verified on the live account by P2.65. Where one does
not hold, the named fallback applies.

1. **Data processing agreement.** The owner reviews the provider's own sub-processor list and
   signs its GDPR art. 28 agreement. The provider is named as a sub-processor in the customers'
   agreements (PD-03), together with any AI processing of ADR-0072.
2. **EU only.** All resources, backups and logs are in EU regions: Paris for production, and
   Amsterdam or Warsaw for the backup copy. No service that copies data outside the EU is
   switched on.
3. **Encryption at rest everywhere (SE-01).** This covers the database and its backups, the node
   and persistent volumes, and object storage. Keys are managed by the provider or held in the
   Key Manager, whichever each service supports; P2.65 records the key owner per service and
   checks each setting by an automated test of the deployed environment.
4. **TLS 1.2+ and the edge (SE-01, T01, T17, T34).**
   - The ingress controller terminates TLS with TLS 1.2 or later only and HSTS. The provider's
     load balancer passes TLS through, unless it can enforce the same minimum itself.
   - The web server's security headers stay as tested today.
   - Inside the cluster, connections to the database, the model server and the vision worker use
     TLS (T38).
   - The ingress limits requests per client address on the sign-in, SAML, OIDC start and API-key
     routes, and caps the body size at the API's limit. The provider's network-level DDoS
     protection applies; a volumetric attack beyond it is an accepted residual (T20).
5. **Backups (NF-06, T20).**
   - RPO 1 hour for the loss of an instance or a zone. Scaleway documents scheduled automatic
     backups and snapshots, not point-in-time recovery. P2.65 sets the backup frequency to one
     hour if the service allows it. If it does not, the reference deployment runs PostgreSQL with
     CloudNativePG and continuous WAL archiving to encrypted object storage, which gives an RPO of
     minutes. This is against the driver of managed databases and is accepted only as a
     fallback.
   - RPO of up to 24 hours for the loss of the whole region, from the daily copy in the second
     region. NF-06 is a "should" requirement; this limit is stated in the SLO report.
   - The backup copy sits in its own project, written with object lock (write-once, retention at
     least the backup period). Production credentials cannot delete it.
   - A restore drill within an RTO of 4 hours before go-live (P2.66).
   - Backup retention is set explicitly (30 days by default) and stated in the privacy page.
     Data erased on request stays in backups until they expire.
6. **Account and cluster security (T41).**
   - MFA on every console account. One IAM user per person, no shared logins. The organisation
     owner's account is not used for daily work.
   - Separate projects for production, staging and backups.
   - Pipeline API keys get the narrowest IAM policy and an expiry of at most 90 days. They are
     kept in GitHub environments limited to `main` with the owner as required reviewer. No
     personal or non-expiring keys go into CI.
   - The Kubernetes API is reachable only from allowed address ranges or the private network,
     with RBAC and no cluster-admin kubeconfig in CI.
   - The provider's audit trail of console and API actions is on, kept in the EU, and alerts on
     IAM changes, key creation and project or bucket deletion.
7. **Network isolation (T07, T32, T38, T40, T43).**
   - The database is attached to the private network only, with no public endpoint, and only the
     API's pods may connect to it.
   - Kubernetes NetworkPolicies deny by default. The model server and the vision worker accept
     traffic only from the API and have no egress.
   - The API's egress is limited to the database, the internal services and public internet
     addresses. Link-local, cloud metadata and the provider's private ranges are blocked: this
     closes the residual left by T32 and T40.
8. **Secrets and infrastructure state (T42).**
   - The OpenTofu state is kept in a versioned, access-restricted bucket of the production
     project and encrypted with OpenTofu state encryption. It is never committed and never
     uploaded as an artifact.
   - Application secrets live in the Secret Manager and reach the pods through a secrets
     operator. RBAC limits `get secrets` to the workloads that need them.
   - The API and the migrator have separate database credentials (T27).
   - `TLO_WEBHOOK_SIGNING_KEY`, `TLO_OIDC_SECRET_KEY`, the database passwords and the pipeline
     keys have a documented rotation procedure and schedule.
9. **Images and runtime (T43).**
   - Workloads reference images by digest. The deploy job verifies each image's provenance
     attestation before applying.
   - Pods run under the `restricted` Pod Security Standard: non-root, read-only root filesystem,
     no privilege escalation, resource limits.
   - Node auto-upgrade and the maintenance window are on, and the Kubernetes minor version stays
     within the provider's support window.
10. **Logs and telemetry (T44, PD-01, IA-01).**
    - The ingress and the load balancer log no query string and no full client address. List
      cursors carry record names (T13), and the single-sign-on callback carries a code (T34).
    - The OpenTelemetry collector keeps an allow-list of attributes: no `url.query`, `url.full`,
      `client.address`, bodies or header values.
    - Log and trace retention is set explicitly (30 days by default) and stated in the privacy
      page. No metric is labelled with an account or a person (IA-01).
11. **Spending guard.** Billing alerts at 50 %, 80 % and 100 % of the owner's limit are set at
    account creation; alerts do not stop spending. The cluster autoscaler has a fixed maximum
    node count. The pipeline's IAM policy cannot create GPU instances or new projects. Staging is
    switched off outside use, and a GPU is booked only with its own approval.
12. **Exit.**
    - The export of the database and object storage is documented.
    - A second provider module is tested once against a throwaway environment, if the owner
      approves its cost.
    - At the end of the contract, data and backups at the provider are deleted and the deletion
      is recorded.

### Consequences

- Good:
  - EU-only provider with managed building blocks;
  - low fixed costs;
  - GPUs available later in the same region;
  - portable code;
  - a clear option for customers who require C5;
  - the deployment closes residuals that earlier threats left to it (T32, T40, T13, T34).
- Bad:
  - The owner must open and pay for an account before P2.65 can deploy. Until then P2.65 and
    P2.66 cannot be finished, and the Phase 2 gate reports this.
  - If the managed backups cannot reach the RPO of 1 hour, we run PostgreSQL ourselves with
    CloudNativePG, which is the operational load this ADR wanted to avoid.
  - A region loss has an RPO of up to 24 hours.
- Neutral: one more ADR to revisit if a customer asks for another provider. The infrastructure
  code makes that a module, not a rewrite. The threat model gains T41 to T44.

### Confirmation

- Decided on the owner's standing instruction of 2026-12-29 and reversible, at the latest at the
  Phase 2 gate. Opening the paid account remains the owner's decision (CLAUDE.md §6.1).
- P2.65:
  - infrastructure as code;
  - automated checks on the deployed environment for TLS, encryption at rest with the key owner
    per service, network policies, the private database endpoint, the Pod Security Standard and
    the log attribute allow-list;
  - a checklist of conditions 1 to 12 in its pull request.
- P2.66: the restore drill, the measured RPO and the SLO report.
- The Phase 2 gate report states whether the account exists and which conditions are met.

## What the owner still has to do

- Decide on the provider (recommended: Scaleway), open the account with MFA, and set the
  billing alerts.
- Sign the provider's data processing agreement.
- Create the GitHub environments `staging` and `production`, limited to `main` with the owner as
  required reviewer, and add the scoped deployment tokens as their secrets.

## More Information

- Public pages consulted on 2026-12-31:
  - Scaleway Kubernetes control plane offers (free standard plane, dedicated planes paid):
    <https://www.scaleway.com/en/docs/kubernetes/faq/>;
  - Scaleway managed PostgreSQL: encryption at rest (opt-in, LUKS, provider-managed key):
    <https://www.scaleway.com/en/docs/managed-databases-for-postgresql-and-mysql/api-cli/setting-up-encryption-at-rest/>;
    backups and snapshots:
    <https://www.scaleway.com/en/docs/managed-databases-for-postgresql-and-mysql/how-to/manage-backups/>;
    versions 12 to 17:
    <https://www.scaleway.com/en/docs/managed-databases-for-postgresql-and-mysql/reference-content/pg-version-updates>;
  - Scaleway container pricing: <https://www.scaleway.com/en/pricing/containers/>;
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
