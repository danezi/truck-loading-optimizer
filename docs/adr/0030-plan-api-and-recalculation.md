---
status: accepted
date: 2026-12-13
---

# 0030 Plan API: validation before anything is shown, background jobs, incremental recalculation

## Context and Problem Statement

Plan step P1.30 exposes the engine through the API: compute a plan for a chosen vehicle
(CA-01), recompute after any change of the list (CA-07, LI-06; under 3 s after a minor change,
OP-03), fill suggestions (RP-01 to RP-03) and rental mode (LO-02). The engine may not import the
validator (ADR-0004), so the API must make sure that no plan, suggestion or rental option is
shown before the independent validator has re-checked it (OP-07, QL-02). A large plan takes
minutes in pure Python (ADR-0006), longer than an HTTP request may last.

## Decision Drivers

- Safety first: a plan with an error is never shown as valid (CLAUDE.md 2.1, 2.2).
- Testable: the guarantee must be proven with an engine that returns wrong plans.
- The service stays responsive: computations off the event loop, bounded in number.
- OP-03: a minor change answered, validated, in under 3 s on the benchmark (300 units).
- No new paid or external service (a job queue server, a cache).

## Considered Options

- Validate in the API around an injectable engine port; a thread pool with bounded jobs;
  incremental recalculation in the engine
- A separate job queue (Celery, RQ) with a broker
- Recompute from scratch, made faster only by a native kernel

### Pros and cons of the rejected options

- **Job queue with a broker.** Good, because jobs survive a restart and scale out. Bad,
  because it adds a broker to run and secure, for a load one API process handles in Phase 1.
- **Full rebuild only.** Good, because one code path. Bad, because a 300-unit list takes minutes
  in pure Python: OP-03 is out of reach until a native kernel exists (ADR-0006).

## Decision Outcome

Chosen option: "validate in the API around an injectable engine port; a thread pool with
bounded jobs; incremental recalculation in the engine".

- **Engine port.** `tlo_api.planning.Planner` is the only place the API calls the engine; the
  application takes one at creation (`create_app(planner=...)`). Tests inject one that breaks
  every plan, suggestion and rental option, and prove that each is refused.
- **Validation.** Every plan goes through all validator checks (geometry, stacking, loads,
  axles, cargo, securing). Any error makes it `refused`: stored with that status and its
  findings, never `validated`. A plan the validator accepts but that records an error of its
  own (a mandatory unit left out, which the validator has no rule for) is `incomplete` (a new
  status, migration 0003). A read checks the plan again on the worker pool and never trusts
  the stored status over a fresh check. Suggestions and what-fits answers are validated with
  the item added, and the plan checked must be the old one plus the item exactly at the
  suggested position (the port is not trusted); proposals and rental plans one by one, a
  larger vehicle matched by its data, never its name. Those refused are left out and counted;
  a rental vehicle whose plan is refused is reported once and the question is asked again
  without it. Two trips are accepted when each passes the validator and together they load
  every mandatory unit (each trip alone is `incomplete`).
- **Jobs.** Computations run on a fixed pool of worker threads (`TLO_PLAN_WORKERS`, default 2)
  with at most `TLO_PLAN_MAX_PENDING` (default 8) queued or running, and a quarter of them (at
  least one) per tenant; beyond, 503 with `Retry-After`. Database reads and parsing run off the
  event loop. A request waits up to `TLO_PLAN_WAIT_S` (default 10 s since P1.51, below the web app's
  15 s request timeout; 20 s before); a result answered in time
  is forgotten at once. A longer computation answers 202 with a job, polled at
  `GET /v1/plan-jobs/{id}`, visible to the account that started it only, kept 15 minutes after
  it ends and at most 64 of them (oldest first). Queued jobs are dropped at shutdown. The improvement search has a time budget
  (`TLO_PLAN_SEARCH_BUDGET_S`); the constructive build cannot be stopped, so the pool bounds
  the load. Jobs live in the API process: a restart loses running jobs, not stored plans.
- **Incremental recalculation** (`tlo_engine.recompute`). The placements of unchanged units are
  put back in their loading order, each checked again by the engine's full check against the
  units already back (payload and axle loads once for the whole kept set, unit by unit only if
  that fails); new, changed and no longer valid units are placed in the free spaces, mandatory
  units first, then later stops first, with a free way in (the fill rule, ADR-0023). If a
  mandatory unit is left out while optional or desired units were kept, it runs again keeping
  only the mandatory units (spec 6.1, objective 2). The states while loading at the dock are
  not limits (RE-01 names the full plan and each stop) and are not checked for the kept units:
  the step view shows them as information. The provenance names the versions that recomputed
  the plan. It can be less dense than a new computation; `mode=full` asks for one. The current
  fleet record of the vehicle is used, never the copy in the old plan (an archived vehicle
  answers 409).
- **Speed with the same answers.** The engine asks the compatibility rules once per pair of tag
  sets instead of once per pair of units; the validator computes "who rests on whom" once per
  plan instead of once per unit, and the overlap lists of the securing check once per axis.
  Golden scenarios and all tests give the same results.
- **Rule sets.** A plan records the names of its rule sets in its provenance (`rule_sets`), so
  that recalculations and suggestions use the same ones.
- **Roles and sites.** Planners and administrators compute; dock managers, loaders, QHSE and
  drivers read. A plan is reached through its vehicle's site; a plan the caller cannot read
  answers 404, one it may not change 403. Rental mode uses fleet vehicles (a catalogue model is
  copied into the fleet first, ADR-0024).

### Consequences

- Good, because the guarantee "never shown as valid" is tested with a faulty engine.
- Good, because a minor change on the 300-unit benchmark is recomputed and validated in under
  3 s on the development machine (was minutes). The benchmark times the engine and the
  validator; the API adds reading and storing the plan.
- Bad, because a full computation of a large list still takes minutes (OP-01, OP-02: ADR-0006).
- Bad, because jobs are lost when the API restarts; the user computes again.
- Bad, because a job result not polled within 15 minutes is lost (the stored plan stays).
- Bad, because a refused plan costs the user a computation: the engine's own checks make it
  rare (zero validator errors on the golden scenarios and the property tests).

## More Information

Requirements CA-01, CA-07, OP-03, OP-07, QL-02, LI-06, RP-01, LO-02. Modules `tlo_api.planning`,
`tlo_api.plans`, `tlo_engine.recompute`. Threats T17 and T21.
