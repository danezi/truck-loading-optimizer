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
   system that can also be written to. It is paid: the hyperscaler hosting runs at roughly
   several hundred euros a month while it is switched on, and a licence is needed after the
   trial.
4. **A customer's quality-assurance system**: the most realistic option. It needs a customer, a
   contract and a VPN, which is the integration acceptance of Phase 3 (§12, WP 2).

### WMS (IN-03, P2.53)

1. **Contract simulator** for picking waves and the dock staging order.
2. **Odoo Community** (LGPL-3, self-hosted in Docker): its Inventory app has batch and wave
   transfers (module `stock_picking_batch`) and an external JSON-RPC API. It is free.
3. **OpenWMS.org** (Apache 2.0): a set of microservices that is heavier to run, with no wave
   concept that matches §8 directly.
4. **A customer's WMS**: Phase 3.

### TMS (IN-04, P2.54)

1. **Contract simulator** for vehicles, tours, stop order and the returned fill rate.
2. **Fleetbase** (AGPL-3, self-hosted in Docker): an open-source logistics platform with a REST
   API for orders, vehicles and routes. Its fit for tours with an ordered list of stops must be
   checked in a spike.
3. **Source-available or non-commercial TMS projects** (Trenova, CC BY-NC projects): rejected,
   because their licences restrict commercial use.
4. **A customer's TMS**: Phase 3.

### Cost summary

| Option | One-off | Running | Account needed |
|---|---|---|---|
| Contract simulators (all three) | development time in P2.52 to P2.54 | none | no |
| SAP sandbox | none | none known (SAP's terms to be read at sign-up) | owner's SAP ID |
| Odoo Community, Fleetbase in Docker | none | CI minutes of the nightly job | no |
| SAP appliance (CAL) | setup | about several hundred euros a month while on, plus a licence after the trial | owner's SAP and cloud accounts |
| Customer systems | contract, VPN | none for us | customer's |

The appliance figure is an order of magnitude. It is checked against SAP's and the cloud
provider's price lists on the day the owner considers switching it on.

## Decision Outcome

Chosen option: "**our own contract simulators in CI, then the SAP sandbox, Odoo Community and
Fleetbase; paid systems only with the owner**", in three layers.

1. **Layer 1, every pull request: contract simulators.** For each adapter we write a small
   simulator in the test suite. It serves the interface's published shapes (OData V2 for SAP, the
   Odoo JSON-RPC models, the Fleetbase REST resources) from fixtures we write ourselves. It covers
   the error cases too: paging, missing fields, wrong units, duplicates, timeouts, HTTP 401, 429
   and 5xx. These tests gate the merge and are fully deterministic.
2. **Layer 2, a real implementation of each interface.**
   - **SAP:** the Business Accelerator Hub sandbox, read-only, for articles and orders. The plan
     feedback (a write) is tested against the simulator only until layer 3.
   - **WMS:** Odoo Community, pinned to a released image digest, started by
     `docker compose --profile integration`, seeded with a script.
   - **TMS:** Fleetbase, pinned the same way. The P2.54 spike first confirms that it models tours
     with an ordered list of stops. If it does not, the TMS adapter is accepted against the
     simulator, the gap is recorded as a risk at the Phase 2 gate, and a customer TMS takes over
     in layer 3.

   These checks run in a separate GitHub workflow, `integration`, started manually and nightly.
   It never gates a merge, because remote state is not deterministic. Its results are recorded
   in the step's pull request.
3. **Layer 3, with the owner: paid and customer systems.** The SAP appliance and the customers'
   quality-assurance systems are used only after the owner approves the cost or the contract.
   This is the integration acceptance at the client (§12, WP 2, Phase 3).

### Conditions

1. **Accounts are the owner's.** The SAP ID and the sandbox API key belong to the owner. Until
   the owner provides them, the SAP layer-2 check is skipped and reported as "not run", never as
   passed.
2. **Secrets.** Sandbox keys and test-system passwords live only in GitHub Actions secrets of the
   `integration` environment and in a local `.env`. They are never logged, never written into
   fixtures, and never available to workflows triggered from forks.
3. **Fixtures.** Recordings from layer 2 are cleaned before they are committed: no keys, cookies
   or host names, and no personal data. They contain SAP's or our own test data only. A test
   scans the fixture folder for key patterns and e-mail addresses.
4. **Pinned versions.** Odoo and Fleetbase run from images pinned by digest, with Dependabot
   security alerts only (CLAUDE.md §6.0). They run in the isolated `integration` compose profile,
   bound to `127.0.0.1`, never in the production stack.
5. **Mapping stays ours.** The adapters map external records into our domain models at the
   boundary (Pydantic, principle 5). External identifiers are kept as references only. A missing
   or estimated value from an external system is flagged, never silently filled.
6. **Timeouts.** Every call to a test system or customer system has a timeout and a bounded
   retry (principle 5), the same as in production.
7. **Licences.** Odoo (LGPL-3) and Fleetbase (AGPL-3) are run as separate services and are never
   linked or shipped. `docs/assets.md` is not affected, because no asset is copied.

### Consequences

- Good: deterministic merges at no cost; every adapter is checked once against a real
  implementation; no paid system before the owner says so.
- Bad: the plan feedback to SAP is verified only against our simulator until layer 3. A
  simulator can share our misreading of the interface, which is why layer 2 exists.
- Neutral: one more compose profile and one manual or nightly workflow. The threat model gains
  T39 (test-system credentials and recorded fixtures).

### Confirmation

- P2.52 to P2.54: the layer-1 simulator tests pass in `make check`. Each pull request reports
  the layer-2 run (or "not run" with the reason) and links the `integration` workflow run.
- The fixture scan test (condition 3) runs in `make check`.
- The Phase 2 gate report lists, per adapter, which layers passed.

## More Information

- Specification §8 (IN-02 to IN-05) and §12 (WP 2: integration acceptance at the client).
- SAP Business Accelerator Hub: sandbox APIs for SAP S/4HANA Cloud with test data, key per
  user.
- Odoo documentation: wave transfers (Inventory, `stock_picking_batch`, LGPL-3).
- Fleetbase: open-source logistics platform (AGPL-3) with a REST API.
- EDIFACT despatch advice (IN-05, P2.51) needs no test system: reference messages are files.
- Related: [ADR-0051](0051-api-keys-for-machine-clients.md) (API keys),
  [ADR-0052](0052-public-api-v1-contract.md) (public API),
  [ADR-0053](0053-signed-webhooks.md) (webhooks).
- Plan steps: P2.50 (connector framework), P2.52 (SAP), P2.53 (WMS), P2.54 (TMS).
