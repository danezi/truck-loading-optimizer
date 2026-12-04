---
status: accepted
date: 2026-12-04
---

# 0013 Packaging strength rule

## Context and Problem Statement

A crushed carton is the main cause of breakage in stacking (specification §4.2). The rule must
give the admissible load on top of a carton from the best available data (EM-01), with factors
a client can tune (EM-02) and a dynamic factor for driving shocks (EM-05). Most inputs come
from secondary sources (Phase 0 gate, risk R1), and the rule meets other shared decisions:
which items it covers, what happens to items it does not cover, and where the dynamic factor
applies.

## Decision Drivers

- No item may end up without any stacking limit (DM-03).
- Partial or missing data must never give a higher strength than the real one.
- The dynamic factor must be applied exactly once.
- Every number is traceable and tunable (EM-02, RG-02).

## Considered Options

- McKee with per-input fallbacks, cartons only, dynamic factor on the load side
- A single overall safety factor (3 to 5) instead of separate k factors
- McKee for any unit load, using its outer perimeter

## Decision Outcome

Chosen option: "McKee with per-input fallbacks, cartons only, dynamic factor on the load side".

- **Formula.** `F_adm = BCT × k_humidity × k_duration [× k_overhang] [× k_stacking] / S`, and the
  static load on top × `f_dyn` must not exceed it. All factors are rule-set values with sources,
  flagged unverified.
- **BCT priority (EM-01).** Measured; else simplified McKee `5.87 × ECT × √(Z × t)` with the
  article's board data, each missing input replaced on its own (thickness from the flute's lower
  bound before the wall-class default); else McKee with the wall-class defaults. Unknown
  packaging on a box counts as single wall. Z is the carton's own base perimeter when upright.
- **Lying carton.** `k_lying × min(class default on the placed perimeter, upright BCT)`, so
  lying never gives more than standing.
- **Scope.** Only boxes in corrugated cartons or of unknown packaging have a strength model
  (`has_strength_model`, one definition shared by the engine and the validator). Every other item
  gets its limits from the stacking declarations and, when none is declared, from the
  conservative default (two levels, at most its own low mass). A unit-load model for pallets of
  cartons is a later step and will not apply McKee to the outer perimeter.
- **Range.** McKee is calibrated on regular slotted boxes of usual proportions; an estimate for a
  base perimeter above 400 cm or a height above twice a side is flagged.
- **Defaults** (TLO-DEFAULTS, weak end of common grades, domain-expert review): ECT 30 / 70 /
  110 N/cm and board 0.15 / 0.45 / 1.0 cm for single / double / triple wall; S 2.0; k_humidity
  0.8, reefer 0.45; k_duration 0.6; k_overhang 0.6; k_stacking 0.4; k_lying 0.5; f_dyn 1.3.

### Consequences

- Good, because missing data never raise the strength, every item has a limit, and the result
  shows the source of its BCT and every factor applied.
- Bad, because the separate factors multiply to an overall margin of about 4 dry and 7 humid
  (×1.3 with the dynamic factor), which can be stricter than practice; the factors are tunable
  per client (EM-02) and shown in the explanation.

### Confirmation

`packages/validator/tests/test_strength.py`: unit invariance and scaling of McKee, the 498 lbf
regression value, data priority, per-input fallbacks, lying never above standing, every item
bounded by strength or by the stacking default, monotonic factors.

## More Information

McKee R.C., Gander J.W., Wachuta J.R. (1963), *Compression strength formula for corrugated
boxes*, Paperboard Packaging 48(8); Urbanik T.J., Frank B. (2006), Wood and Fiber Science
38(3); Frank B. (2014), Packaging Technology and Science 27(2) (secondary sources). Specification
§4.2, EM-01, EM-02, EM-04, EM-05, DM-03. ADR-0004, ADR-0010, ADR-0011.
