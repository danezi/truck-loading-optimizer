---
status: accepted
date: 2026-12-03
---

# 0012 Content handling defaults and compatibility data in the domain

## Context and Problem Statement

The contents of an item set its handling rules (specification §4.3) and which goods it may
travel next to (CO-01, CO-02). Both the engine and the validator need the same answer to "which
restrictions apply to this item" and "how must these two items be kept apart", otherwise they
disagree by construction. Deciding which restrictions apply is safety relevant: deriving too
few tags, or letting a client lift a restriction that comes from law, would let an unsafe plan
through both implementations at once.

## Decision Drivers

- The engine and the validator must start from the same restrictions (ADR-0004).
- Missing or vague contents must lead to the conservative assumption (DM-03).
- Restrictions from declared data or law must never be lifted by a client.
- Every rule must be traceable to its source and to the data version used (OP-06, QL-03).

## Considered Options

- Category defaults, compatibility data and the derivation of restrictions in `packages/domain`
- Each of the engine and the validator derives the restrictions on its own
- Compatibility rules hard-coded in the rules

## Decision Outcome

Chosen option: "in `packages/domain`", for the reason of ADR-0010 and ADR-0011: it decides
*which restrictions apply*, not *whether a plan respects them*.

- `tlo_domain.compatibility` holds the versioned data (`data/compatibility.json`, every value
  with its source), `tags_of`, `effective_handling` and `CompatibilityData.between`. Whether a
  plan respects the rules is checked by the engine and, independently, by the validator, using
  the shared geometric definitions of `docs/algorithms.md`.
- **Tags only add restrictions.** Tags are derived from everything an article declares:
  categories, or `unknown_contents` when none (kept apart like food); traits; `liquid` for IBCs,
  drums and liquid dangerous goods; `dangerous_goods` for ADR data.
- **Declared and legal restrictions are not liftable.** Orientation, stacking, a temperature
  range, unknown or high fragility, dangerous goods accessible and liquid ones upright always
  apply. A client may lift a category default only with a source, and the lifted defaults are
  returned for the plan to show.
- **Traceability.** `between()` returns the rules that apply with their sources; a plan records
  the compatibility data id and version in its provenance.
- **One more I/O entry point.** `load_default_compatibility()` reads the shipped JSON file with
  `importlib.resources`, like `load_default_rule_sets()` (ADR-0010).
- The guard against a shared bug is a set of property tests: relations are symmetric, above and
  below mirror each other, adding a category never makes a pair more lenient or clears a
  restriction, declared and legal restrictions survive any override.

### Consequences

- Good, because both implementations apply the same restrictions, every rejection names its
  rule and source, and undeclared contents are handled conservatively.
- Bad, because a bug in the derivation is shared; the property tests and the domain-expert review
  of every data change reduce this risk.

### Confirmation

`packages/domain/tests/test_compatibility.py`.

## More Information

ADR-0004, ADR-0010, ADR-0011; specification §4.3, CO-01, CO-02, MA-02, DM-03, TE-01, AD-04.
