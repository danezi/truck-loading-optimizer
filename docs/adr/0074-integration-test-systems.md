---
status: accepted
date: 2026-12-31
---

# 0074 Integration test systems: our own contract simulators in CI, then the SAP sandbox, Odoo Community and Fleetbase; paid systems only with the owner

## Context and Problem Statement

Phase 2 builds connectors to the customer's ERP, WMS and TMS (§8, IN-02 to IN-04; plan steps
P2.52 to P2.54). Each step's acceptance criterion is met "against the chosen test system".
**Which systems do we test the connectors against?**

Plan step P2.14 is an owner decision. The owner delegated it on 2026-12-29 ("choose yourself,
always the best option"). This ADR is decided on that standing instruction and is reversible. It
compares the options and gives their costs. No account is opened and nothing paid is used
without the owner.

## Decision Drivers

- **Determinism (principle 3).** Tests that gate a merge give the same result on every run. They
  do not depend on a remote system's state, uptime or test data.
- **Realism.** A simulator only proves that we match our own reading of the interface. Each
  adapter must also be checked at least once against a real implementation of the interface.
- **Cost and independence.** Free or self-hostable first, with no lock-in. Paid systems and
  accounts need the owner (CLAUDE.md §6.1).
- **Privacy (PD-01, T39).** Test systems hold test data only. Recorded fixtures never contain a
  customer's personal data, and credentials never enter the repository.
- **Licences.** A test system is run, never linked into or shipped with our code. A copyleft
  licence (LGPL, AGPL) on a test system therefore places no duty on our code.
- **Small team.** Running the systems must fit a laptop and the GitHub-hosted runners.

## Considered Options

### ERP (IN-02, P2.52)

1. **Contract simulator** built from SAP's published OData service definitions:
   `API_PRODUCT_SRV` (articles) and `API_SALES_ORDER_SRV` (orders) in OData V2. Free and
   deterministic, and it runs on every pull request.
2. **SAP Business Accelerator Hub sandbox**: SAP's public sandbox host
   (`sandbox.api.sap.com/s4hanacloud`) serves the same APIs with SAP's test data. It needs a
   personal SAP ID and an API key sent in the `apiKey` header. It is read-only, so it cannot test
   the plan feedback.
3. **SAP S/4HANA fully-activated appliance** through SAP Cloud Appliance Library: a complete
   system that can also be written to. It is paid: it needs a large virtual machine (128 GB of
   memory or more) at a hyperscaler, which costs a few euros per hour while it is switched on
   and likely more than 1,000 euros a month if left on; a licence is needed after the trial.
4. **A customer's quality-assurance system**: the most realistic option. It needs a customer, a
   contract and a VPN. It is the customer IT acceptance of Phase 2 (§12 WP 2; plan steps P2.71
   and the gate P2.10).

### WMS (IN-03, P2.53)

1. **Contract simulator** for picking waves and the dock staging order.
2. **Odoo Community** (LGPL-3, self-hosted in Docker): its Inventory app has batch and wave
   transfers (module `stock_picking_batch`) and an external API. It is free. Odoo 19 introduced
   a JSON-2 external API and announced the removal of XML-RPC and JSON-RPC in a later major
   version, so P2.53 pins one major version and uses the API that version recommends.
3. **OpenWMS.org** (Apache 2.0): a set of microservices that is heavier to run, with no wave
   concept that matches §8 directly.
4. **A customer's WMS**: the customer IT acceptance (P2.71).

### TMS (IN-04, P2.54)

1. **Contract simulator** for vehicles, tours, stop order and the returned fill rate.
2. **Fleetbase** (AGPL-3, self-hosted in Docker): an open-source logistics platform with a REST
   API for orders, vehicles and routes. Its fit for tours with an ordered list of stops must be
   checked in a spike.
3. **Source-available or non-commercial TMS projects** (Trenova, CC BY-NC projects): rejected,
   because their licences restrict commercial use.
4. **A customer's TMS**: the customer IT acceptance (P2.71).

### Cost summary

| Option | One-off | Running | Account needed |
|---|---|---|---|
| Contract simulators (all three) | development time in P2.52 to P2.54 | none | no |
| SAP sandbox | none | none known (SAP's terms to be read at sign-up, including whether its answers may be stored in a public repository) | owner's SAP ID |
| Odoo Community, Fleetbase in Docker | none | CI minutes of the nightly job | no |
| SAP appliance (CAL) | setup | a few euros per hour while on, likely over 1,000 euros a month if left on, plus a licence after the trial | owner's SAP and cloud accounts |
| Customer systems | contract, VPN | none for us | customer's |

The appliance figures are orders of magnitude, not quotes. They are checked against SAP's and
the cloud provider's price lists on the day the owner considers switching it on.

## Decision Outcome

Chosen option: "**our own contract simulators in CI, then the SAP sandbox, Odoo Community and
Fleetbase; paid systems only with the owner**", in three layers.

1. **Layer 1, every pull request: contract simulators.** For each adapter we write a small
   simulator in the test suite. It serves the interface's published shapes (OData V2 for SAP, the
   Odoo external API models, the Fleetbase REST resources) from fixtures we write ourselves. It
   covers the error cases too: paging, missing fields, wrong units, duplicates, timeouts, HTTP
   401, 429 and 5xx. Timeouts use an injected transport and clock, never real sleeps. These tests
   gate the merge and are fully deterministic. Which SAP service receives the plan feedback is
   chosen and recorded by P2.52 from SAP's published APIs.
2. **Layer 2, a real implementation of each interface.**
   - **SAP:** the Business Accelerator Hub sandbox, read-only, for articles and orders. The plan
     feedback (a write) is tested against the simulator only until layer 3.
   - **WMS:** Odoo Community, pinned to a released image digest, started by
     `docker compose --profile integration`, seeded with a script.
   - **TMS:** Fleetbase, pinned the same way. The P2.54 spike first confirms that it models tours
     with an ordered list of stops. If it does not, the TMS adapter is accepted against the
     simulator, the gap is recorded as a risk at the Phase 2 gate, and the customer IT
     acceptance (P2.71) closes it against a customer TMS.

   These checks run in a separate GitHub workflow, `integration`, started manually and nightly.
   It never gates a merge, because remote state is not deterministic. Its results are recorded
   in the step's pull request.
3. **Layer 3, with the owner: paid and customer systems.** The SAP appliance and the customers'
   quality-assurance systems are used only after the owner approves the cost or the contract.
   The customer systems are the customer IT acceptance of Phase 2 (§12 WP 2, P2.71, needed by
   the gate P2.10). A customer system is
   used only under a data processing agreement, and with test data rather than a copy of
   production wherever the customer can provide it. Its data stays in the customer's system:
   nothing recorded from it is committed.

### What counts as the "chosen test system" for each step

| Step | Acceptance criterion met against | If that is not available |
|---|---|---|
| P2.52 SAP | the layer-1 simulator **and** the SAP sandbox for reading articles and orders | without the owner's sandbox key the step is split: the simulator part is done, the sandbox check stays open as its own step |
| P2.53 WMS | Odoo Community (layer 2) | none needed: free, self-hosted |
| P2.54 TMS | Fleetbase (layer 2) if the spike confirms tours with ordered stops | the layer-1 simulator, with the gap reported at the gate and closed by P2.71 |

A step is never marked done on a check reported as "not run" (CLAUDE.md §5).

### Conditions

1. **Accounts are the owner's.** The SAP ID and the sandbox API key belong to the owner. Until
   the owner provides them, the SAP layer-2 check is skipped and reported as "not run", never as
   passed.
2. **Secrets and the workflow (T23, T39).** The SAP sandbox key lives only in the GitHub
   `integration` environment, limited to `main` with the owner as required reviewer, and in a
   local `.env`. The `integration` workflow runs on `workflow_dispatch` and `schedule` only,
   never on `pull_request_target` or `workflow_run`. It has `permissions: contents: read` and
   `persist-credentials: false`, neither restores nor saves caches, and pins its actions to a
   commit SHA. Each secret is passed only to the step that needs it, never to the
   `docker compose` steps. Test-system passwords and keys (the Odoo admin password, the
   Fleetbase key) are generated at random per run and masked with `::add-mask::` before first
   use; there are no committed default credentials. No raw recording or container log is
   uploaded as an artifact. The owner revokes the SAP key when it is not in use.
3. **Fixtures (T39).** The recorder keeps response bodies and an allow-list of response headers
   only; request bodies and request headers are dropped, because Odoo's JSON-RPC carries the
   password in every request body and SAP sends keys, CSRF tokens and session cookies in
   headers. It writes to a git-ignored folder; only the sanitiser writes into the fixtures
   folder, removing host names and anything that is not SAP's or our own test data. A test
   scans the fixtures for `Authorization`, `Cookie`, `Set-Cookie`, `apiKey`, `x-csrf-token`,
   JWT and Basic-auth shapes, e-mail addresses, IP addresses and host names outside
   `example.com` and `localhost`. If SAP's terms do not allow its sandbox
   answers in a public repository, the SAP fixtures are written by hand from the published
   service definitions instead. Recordings from a customer's system are never committed.
4. **Images (T39).** Every image of the `integration` profile (Odoo and its database; Fleetbase
   with its database, cache and socket server) comes from the vendor's official repository and
   is pinned by digest. Dependabot does not alert on pinned images, so the `integration`
   workflow scans them (Trivy or Grype) and the owner refreshes the digests at least every
   quarter. The containers run on their own compose network, separate from the development API
   and database, bound to `127.0.0.1`, never in the production stack. They hold none of our
   secrets, and their database managers are closed (Odoo `list_db = False` with a random
   `admin_passwd`).
5. **Mapping stays ours.** The adapters map external records into our domain models at the
   boundary (Pydantic, principle 5). External identifiers are kept as references only. A missing
   or estimated value from an external system is flagged, never silently filled.
6. **Timeouts.** Every call to a test system or customer system has a timeout and a bounded
   retry (principle 5), the same as in production.
7. **Outbound calls (T40).** Connectors call customer systems only through `tlo_api.outbound`
   with the rules of T32: the name is resolved and the connection pinned, redirects are never
   followed, answers and page counts are capped. Private targets (systems behind a VPN) are
   allowed only through an operator list like `TLO_OIDC_PRIVATE_HOSTS`, never set by a tenant;
   link-local and cloud metadata addresses stay refused. Off loopback `https` with certificate
   verification is required, with no switch to turn verification off; plain `http` to loopback
   exists only in the test settings. Connector credentials are sealed per tenant like the
   single-sign-on client secret and never returned by the API. Imported records are untrusted
   input (T08, T18).
8. **Licences.** Odoo (LGPL-3) and Fleetbase (AGPL-3) are run as separate services and are never
   linked or shipped. `docs/assets.md` is not affected, because no asset is copied.

### Consequences

- Good: deterministic merges at no cost; every adapter is checked once against a real
  implementation; no paid system before the owner says so.
- Bad: the plan feedback to SAP is verified only against our simulator until layer 3. A
  simulator can share our misreading of the interface, which is why layer 2 exists.
- Neutral: one more compose profile and one manual or nightly workflow. The threat model gains
  T39 (test systems, their credentials and recorded fixtures) and T40 (connector calls to
  customer systems).

### Confirmation

- Decided on the owner's standing instruction of 2026-12-29 and reversible, at the latest at the
  Phase 2 gate.
- P2.52 to P2.54: the layer-1 simulator tests pass in `make check`. Each pull request reports
  the layer-2 run (or "not run" with the reason) and links the `integration` workflow run.
- The fixture scan test (condition 3) runs in `make check`.
- When the `integration` workflow is added (P2.53), a test checks its triggers, permissions,
  environment and `persist-credentials` against condition 2.
- The Phase 2 gate report lists, per adapter, which layers passed.

## What the owner still has to do

- For the SAP sandbox (P2.52): open a personal SAP ID, read and accept the Business Accelerator
  Hub terms (including whether answers may be stored in a public repository), and give the
  sandbox key as a secret of the `integration` environment.
- Create the `integration` environment in the repository settings, limited to `main`, with the
  owner as required reviewer.
- Only if wanted: approve the SAP appliance's cost, and agree a customer's quality-assurance
  system for P2.71.

## More Information

- Specification §8 (IN-02 to IN-05) and §12 (WP 2: integration acceptance at the client).
- Public pages consulted on 2026-12-31:
  - SAP Business Accelerator Hub, sandbox APIs with test data and a key per user:
    <https://developers.sap.com/tutorials/hcp-abh-test-locally.html>;
  - Odoo 18 documentation, wave transfers:
    <https://www.odoo.com/documentation/18.0/applications/inventory_and_mrp/inventory/shipping_receiving/picking_methods/wave.html>;
  - Odoo `stock_picking_batch` manifest (LGPL-3):
    <https://sources.debian.org/src/odoo/18.0.0%2Bdfsg-2/addons/stock_picking_batch/__manifest__.py>;
  - Fleetbase, open-source logistics platform (AGPL-3): <https://github.com/fleetbase/fleetbase>.
- EDIFACT despatch advice (IN-05, P2.51) needs no test system: reference messages are files.
- Related: [ADR-0051](0051-api-keys-for-machine-clients.md) (API keys),
  [ADR-0052](0052-public-api-v1-contract.md) (public API),
  [ADR-0053](0053-signed-webhooks.md) (webhooks).
- Plan steps: P2.50 (connector framework), P2.52 (SAP), P2.53 (WMS), P2.54 (TMS).
