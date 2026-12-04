---
status: accepted
date: 2026-12-04
---

# 0016 Delivery order, ADR, food and temperature rules

## Context and Problem Statement

Plan step P1.14 checks that no later stop blocks an earlier one (LI-04), that dangerous goods
may travel together (ADR 7.5.2, AD-01), stay apart from food (ADR 7.5.4, AD-02) and stay
accessible (AD-04), that content categories respect their compatibility (CO-01, CO-02), and
that each unit travels within its temperature range (TE-01). The specification names these
rules but leaves open what "blocks", "accessible", "heavy load", "separated by packages" and
"suitable temperature" mean, and the ADR tables must be updatable with each edition and come
from a verified source.

## Decision Drivers

- The engine (P1.16) and the validator must apply the same definitions (ADR-0004).
- When the specification is silent, choose the conservative reading and say so.
- Never grant an exemption the data cannot prove (CLAUDE.md section 2.1).

## Considered Options

- Shared geometric definitions with conservative project rules, ADR tables as versioned data
- Rules hard-coded per class, definitions left to each implementation
- Checking only what ADR states literally (labelled packages, CV28 entries)

### Pros and cons of the rejected options

- **Hard-coded per class.** Good, because short. Bad, because every ADR edition would need a
  release, and the engine and the validator could read the rules differently.
- **Literal ADR only.** Good, because nothing is stricter than the law. Bad, because without
  ADR table A the CV28 entries are unknown, and limited quantities carry no labels: 6.1 goods
  could sit next to food unreported.

## Decision Outcome

Chosen option: "shared definitions with conservative project rules, ADR tables as data".

- **ADR tables** (AD-01): `tlo_domain.adr` loads ADR 2025 tables 7.5.2.1 and 7.5.2.2, the
  7.5.2.4 exemptions and the 7.5.4 lists from `data/adr_mixed_loading.json`, checked for
  symmetry and known notes. They were read in the official Czech publication of ADR 2025 Part
  7 (Ministry of Transport; the tables are language-independent); the canonical English text is
  UNECE ECE/TRANS/352. A test compares them with an independent transcription.
- **Label groups.** Label 4.1 or 5.2 with the subsidiary label 1 forms the single key 4.1+1 or
  5.2+1; every other label, subsidiaries included, is its own key, and every pair of keys must
  be allowed (conservative). A class 1 unit needs a classification code matching its label.
- **Notes.** A note is accepted only when its condition can be read from the data (1.4S;
  life-saving appliances UN 2990, 3072, 3268; UN 0503 with UN 3268; the same UN number for
  groups L and N). Note d of 7.5.2.1, note a of 7.5.2.2 and note b for different UN numbers
  need decisions outside the data: reported as errors for the safety adviser.
- **Food** (AD-02): toxic = class or any label 6.1 or 6.2, or class 9 with the listed UN
  numbers, also in limited and excepted quantities, and every 6.1 and 6.2 entry is treated as
  CV28 until table A is in the data. Food-like = food, animal feed, pharmaceuticals and
  undeclared contents. "Overpacked or fully covered" is not granted.
- **Separation by units.** A wall of units counts for ADR 7.5.4 and, by analogy, between
  chemicals or dangerous goods and food-like goods (`separator_units_allowed`); never for
  odours or dirt, which a row of boxes does not stop. Dangerous goods of any class keep 80 cm
  from food-like goods (project rule after specification §4.3).
- **Accessible** (AD-04): units whose handling asks for it (dangerous goods, chemicals) have
  nothing above them and at least one empty way out. This also covers "never under heavy
  loads". It is stricter than practice; a relaxed variant (bounded load on top) needs the
  owner's decision.
- **Delivery order** (LI-04): a later stop above a unit, or in every way out of it, blocks it;
  units without a stop count as last; side openings count only for units within their span and
  height; a narrow rear door is accepted (a small sideways move is operational, not a safety
  matter).
- **Temperature** (TE-01): the body and compartment ranges are the band kept on this trip,
  and that band must lie within the unit's range; with compartments a unit lies wholly inside
  exactly one. The ATP class must reach the band (ATP Annex 1 classes; heated equipment keeps
  at least +12 °C; insulated-only bodies hold no band; an unknown marking is an error); a band
  without an ATP class is flagged as not verified.
- **No way out.** A unit that reaches no opening cannot be verified for the delivery order or
  for accessibility; it is reported, never passed.
- **ADR table A** (per UN number: packing group, special provisions such as CV28, quantity
  limits, tunnel codes) is planned in step P2.08.
- **Safety adviser** (AD-05): a plan with dangerous goods always carries the new warning
  `adr_review_required`, which also names what is not checked: table A per UN number, the
  quantity limits of 7.5.5, the exemption of 1.1.3.6, tunnel codes and vehicle approvals.

### Consequences

- Good, because the engine and the validator share one written definition for every rule, and
  a new ADR edition is a data update.
- Good, because no exemption is granted on data the plan does not contain.
- Bad, because some plans are rejected that practice would accept: every 6.1 entry is treated
  as CV28, accessibility is strict, and two dangerous-goods units with any pair of labels are
  checked label by label. The messages say why, and the safety adviser decides.
- Bad, because the ATP marking is parsed without its certificate's expiry, the count of
  excepted-quantity packages (ADR 3.5.5) is not checked, and side unloading cannot yet be
  switched off per plan.

### Confirmation

`packages/validator/tests/test_cargo.py` (delivery-order property tests against a voxel
oracle, the ADR table against an independent transcription, notes and compatibility groups,
food distances, walls and bulkheads, compatibility, accessibility, temperature bands,
compartments and ATP classes) and `packages/domain/tests/test_adr.py`. The `domain-expert`
agent reviewed the design and the table transcription.

## More Information

ADR 2025, 7.5.2.1 to 7.5.2.4 and 7.5.4 (UNECE ECE/TRANS/352; official Czech publication, Ministry
of Transport, 13_ADR-2025_Cast_7.pdf, pages 1282 to 1285); ATP Annex 1 (UNECE); specification
§4.3, §4.4, §5.4 (LI-04, AD-01 to AD-05, CO-01, CO-02, TE-01). ADR-0004, ADR-0012.
