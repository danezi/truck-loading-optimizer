---
status: accepted
date: 2026-12-02
---

# 0010 Rule-set resolution lives in the shared domain package

## Context and Problem Statement

ADR-0004 keeps the engine and the validator independent: each implements every loading rule
on its own, and the shared `packages/domain` holds no rule logic. Plan step P1.06 adds rule
sets: versioned legal limits, acceleration coefficients and safety parameters, the combination
of the sets of all crossed countries into the strictest one, and the client overrides of
EM-02. Both the engine and the validator need these numbers. Where does this code live, and how
do we protect against a bug in it, which the N-version principle cannot catch if it is shared?

## Decision Drivers

- The engine and the validator must check a plan against the same numbers; otherwise they
  disagree for reasons that have nothing to do with the rules.
- A bug in the selection of the numbers would affect both implementations at once.
- The domain package should stay free of I/O and of plan checking.

## Considered Options

- Rule-set data, the strictest combination and the override policy in `packages/domain`
- Each of the engine and the validator resolves the rule sets on its own
- A separate `packages/rules` package shared by both

## Decision Outcome

Chosen option: "in `packages/domain`", because resolving the parameters is not checking a
plan: it decides *which numbers* apply, not *whether a plan respects them*, and two different
resolutions would make the engine and the validator disagree by construction.

- `tlo_domain.rules` holds the rule-set schema, the shipped data, `strictest()` and
  `with_overrides()`. The loading rules that check a plan stay in the engine and, independently,
  in the validator (ADR-0004).
- The guard against a shared bug is a set of property tests in the domain: the combination is
  the most conservative value for every field, it is deterministic and idempotent, and an
  override never relaxes a fixed value or fills a missing one.
- Reading shipped JSON files with `importlib.resources` (`load_default_rule_sets()`, and
  `load_default_compatibility()` from ADR-0012) is the only I/O in the domain package.

### Consequences

- Good, because both implementations are guaranteed to use the same numbers, and a plan records
  the exact rule-set versions it used (`components`, QL-03).
- Bad, because a bug in the resolution is shared; the property tests and the domain-expert review
  of every value change reduce this risk.

### Confirmation

`packages/domain/tests/test_rules.py`: property tests of `strictest` and `with_overrides`; every
shipped value has a source and is flagged unverified until checked against the official text.

## More Information

ADR-0004 (independent validator), ADR-0005 (determinism), specification RG-02, AR-01, EM-02.
