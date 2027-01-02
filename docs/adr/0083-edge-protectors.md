---
status: accepted
date: 2027-01-02
---

# 0083 Edge protectors: the plan lists one per unit a top-over strap bears on, with the strap numbers, and the validator derives the required set on its own

## Context and Problem Statement

AR-06 asks the system to recommend anti-slip mats, edge protectors ("cornières") and locking
bars. ADR-0082 added the plan's securing equipment list with anti-slip mats and left edge
protectors to plan step P2.93.

In the lashing mode (ADR-0079 to ADR-0082) a top-over strap lies on the upper convex hull of
its two anchors and the top corners of the units it crosses. It bends over every top edge on
that path. Two things go wrong at such an edge without a protector:

- **The strap cuts into the goods.** Cartons, film, unpacked goods and fragile contents give
  way. The strap sinks in, loses its pretension, and the credit the validator gave it is gone.
  The goods are damaged as well.
- **The edge cuts the strap.** Wooden crates, steel frames (machines, IBCs, roll cages) and
  pallet edges abrade or cut the webbing. EN 12195-2 requires webbing to be protected from sharp
  edges (from memory, to verify: EN 12195-2 is not available to the project, R1). A cut strap
  loses its LC and STF, and the credit with it.

Both lead to the same unsafe result: a listed strap that no longer holds. Today the validator
only adds a sentence for cartons to its lashing message ("Cartons: edge protectors on every
edge…"). The step card says "with edge protectors" for every strap. Nothing in the plan names
the units, nothing is checked, and a plan edited or imported without protectors is shown as
valid.

**How does the plan list the edge protectors its straps rely on, so that the crew knows where
to put them and the validator can fail a plan that leaves one out?**

This ADR is decided on the owner's standing instruction of 2026-12-29 ("always the best
option"), taking the conservative option at each point. The domain-expert agent reviewed the
rule before implementation; its findings are built in.

## Decision Drivers

- **Safety first (principle 1).** A strap credited to a stack is never relied on over an
  unprotected edge. No rule of ADR-0078 to ADR-0082 is relaxed, and protectors give no credit.
- **Independent validation (ADR-0004).** The validator derives the required protectors from
  its own strap paths. It never reads the engine's purpose or reason to decide.
- **No false failures between the two implementations.** The rule must not make valid engine
  plans fail on classification details.
- **Explainability (principle 4).** Each protector names its unit, the straps and why it is
  needed.
- **Determinism and bytes (principle 3).** Plans without straps keep their bytes
  (`mode_off_hashes.json`).
- **Decision support (principle 8).** Never "secured" or "compliant".

## Considered Options

- **A. Text only.** Keep the carton sentence and the step card's "with edge protectors".
- **B. One item per (unit, strap) pair.**
- **C. One item per unit, with the strap numbers (chosen).**
- **D. One plan-level item ("edge protectors on every strapped edge").**

### Pros and cons of the options

- **A.** Rejected. It does not say which units need a protector and checks nothing, so it
  does not meet AR-06 or the acceptance criterion of P2.93.
- **B.** Rejected. With up to 500 straps (`MAX_STRAPS`) and several units touched by each, the
  list could pass `MAX_EQUIPMENT`. It also repeats the unit for every strap on the crew's list.
- **C.**
  - Good, because the key (kind, unit) stays unique, as ADR-0082 rule 2 requires, and the list
    has at most one protector item per placed unit.
  - Good, because the crew reads one line per unit: "edge protectors where straps 2 and 3 bear
    on L0/1".
  - Bad, because the item gains two fields that only edge protectors use.
- **D.** Rejected. It is the text of option A in the list and cannot be checked per unit.

## Decision Outcome

Chosen option: "**C, one item per unit, with the strap numbers**". A, B and D are rejected.

### 1. Plan field

`tlo_domain.plan.EquipmentKind` gains `edge_protector`. `EquipmentItem` gains two fields, both
left out of the JSON when empty, so that stored mats keep their bytes:

| Field | Type | Meaning |
|---|---|---|
| `straps` | `tuple[int, ...]`, at most `MAX_STRAPS` | 1-based numbers of the plan's straps (their order in `LoadPlan.straps`) that bear on the unit; sorted, no repeats |
| `purpose` | `EdgePurpose` or `None` | `packaging`: protects the goods or their packaging from the strap; `strap`: protects the strap from a sharp edge |

Bookkeeping invariants in `LoadPlan` (the packages decide whether an item is needed):

- an `edge_protector` item names exactly one unit, at least one strap, and a purpose;
- every strap number lies between 1 and the number of listed straps, so a plan without straps
  lists no edge protectors;
- an `anti_slip_mat` item has no straps and no purpose;
- the key stays (kind, unit), sorted by (kind, loading rank, units), as in ADR-0082 rule 2;
- `MAX_EQUIPMENT` rises from 2 000 to 20 000: at most one mat and one edge protector item per
  unit, with `MAX_UNITS` = 10 000.

### 2. Where a protector is needed

A unit needs a protector under strap N when **strap N touches it** and **it is not a cylinder**:

- **Touched** is the validator's own reading (ADR-0079 rule 2, ADR-0081): one of the unit's top
  corners lies on the strap path at any shift of the placement tolerance. This takes in units
  of other stacks that the strap crosses, a wider lower unit whose top edge the strap bends
  over beside a narrower upper unit, and units the strap passes over flat. A protector is
  harmless where it is not strictly needed, and the rule stays simple. A unit the strap
  crosses above without touching needs none.
- **No protector** is decided by the shape alone: `CylinderShape`, standing or lying. A drum
  has rounded edges. The packaging `drum` on a box-like shape is a data conflict and gets a
  protector, which is the conservative choice.
- The edges are the unit's top edges along the length (parallel to x) that the strap bears on.
  A protector on a lower unit's edge beside a narrower upper unit is listed too: the strap
  bends over it.

The paths are read without the lift of an anti-slip mat (ADR-0082 rule 5, as the strap angles
are). The lift of at most 3 cm can only move a corner off the path or onto it where it lies
within that height. So when the plan lists a mat, the engine also lists every crossed unit
whose top corner lies within the mat's thickness below the strap (section 4); the validator
accepts a protector on any crossed unit. The crew text also says "on each top edge the strap
bears on".

### 3. Purpose

From article data only, first match wins:

1. `packaging` when the packaging is a carton (single, double or triple wall), `film`, `none`,
   `unknown` or `other`, or when the contents' fragility is `medium`, `high` or not declared;
2. `strap` otherwise: wooden crates, plastic containers, pallets, machines, IBCs and roll
   cages with fragility `none` or `low`.

`none` counts as `packaging`: an unpacked machine needs its surface protected as well as the
strap. The purpose changes only the crew text. Both purposes are required in the same way.

### 4. Engine

The engine derives the protectors from the final listed straps, after they are numbered, in
`tlo_engine.strapping.assign_straps`, which the construction and a recompute both call. Each
listed strap's path was computed at every shift of the placement tolerance with the credited
column moved, as in the strap search. The engine lists every unit touched at any shift that is
not a cylinder, reading "touched" leniently (within twice the geometric tolerance), so its list
covers the validator's. With a mat in the plan, it adds the crossed units whose top corner lies
within the mat's thickness below the strap's hull (section 2). The reason reads, for example, "edge
protectors where straps 2 and 3 bear on the top edges of L0/1: they protect the packaging from
the straps (AR-06)".

A fill keeps the plan's straps unchanged (ADR-0079), and no new unit enters a strap's swept range
or rests on a unit a strap holds (`tlo_engine.hold.hold_for_plan`), so it keeps the protectors as
they are, sorted again by the new loading ranks.

### 5. Validator

Written independently (ADR-0004), in `tlo_validator.edges`, called from
`tlo_validator.securing.check_securing`:

- **Missing protector (`equipment` error):** a unit that strap N touches (its own
  `strap_paths`) and that is not a cylinder has no `edge_protector` item naming N. The message
  gives the purpose the validator derives: "no edge protector listed where strap N bears on
  L0/1: the strap may cut into its packaging and lose its pretension" or "…: its sharp edge may
  cut the strap". Both are errors: either way the strap's credit is lost.
- **Protector under a strap that does not cross the unit (`equipment` error):** the list does
  not match the plan's straps.
- **Not errors:** a protector on a unit the strap crosses but does not touch (the engine reads
  "touched" leniently), a protector on a cylinder, or a purpose that differs from the
  validator's. The listed purpose and reason are never read to decide. The purpose the engine
  writes is checked against the validator's derivation by the property tests only.
- **Missing strap values:** when the rule set lacks a `lashing.*` value, the paths cannot be
  read. The plan already fails with the missing values named (ADR-0079), and no protector
  check runs.
- **Required action (`edge_protector_required`, new `ViolationCode`, severity warning, AR-06
  and AR-07), once per plan with protectors:** "Valid only with edge protectors (edge angles)
  on each top edge a strap bears on, as listed: each at least as long as the strap is wide plus
  N cm on each side (the placement tolerance), lying flat under the strap. Re-tension the
  straps after the first kilometres and after each stop (AR-06)." The tolerance comes from the
  rule set.
- The carton sentence in the lashing message stays.

### 6. Display

- **Plan page and PDF:** the "Securing equipment (required actions)" section of ADR-0082 lists
  the protectors, one line per unit, with the straps and the purpose. The step shown is the
  strap's `after_step` (the earliest of the unit's straps): the protector goes on with the
  strap, once the units above are in, never earlier.
- **Purpose shown:** the crew text shows the purpose the validator derives from the article
  data (`tlo_validator.edges.edge_purpose`, through the API), not the one the plan lists: a
  wrong listed purpose cannot tell the crew the wrong harm.
- **Step card, dock card and rental steps:** the strap note names the units that need a
  protector under that strap. The API gives this structured:
  `instructions.straps[].edge_protectors`, a list of (unit, purpose), empty by default.
  Edge protectors are put on with the strap, not before the unit goes in, so they are not in
  `instructions.steps[].equipment`.
- **Texts:** en, de and fr. The validator's message stays English in the French and German
  PDFs after a translated first sentence, as for the other required actions (ADR-0081 section
  10).

### Consequences

- **Good:**
  - AR-06 is met for edge protectors with a checkable item per unit. The validator cannot be
    made to accept a strap over an unprotected edge.
  - No new input: the lashing mode is turned on only after the user confirms that edge
    protectors are on hand (`SecuringOptions`, ADR-0079 section 1).
- **Bad:**
  - Plans stored in the lashing mode before P2.93 list no protectors. They now fail the
    validator when opened and must be recomputed. The lashing mode is limited to pilot use, so
    few plans are affected.
  - The golden scenarios with straps record new equipment items; their expected metrics are
    updated in the same pull request, with the reason given.
  - A public plan field and API field more.

### Confirmation

- Property tests (Hypothesis, lashing mode on): the engine's items cover the validator's
  required (unit, strap) set, with no cylinder; every (unit, strap) pair appears once, sorted;
  removing any one required item makes the plan fail with `equipment`; the engine's purpose
  equals the validator's derivation.
- Examples: a standing drum touched by a neighbour's strap gets no item; unknown packaging or
  undeclared fragility protects the packaging; a wooden crate with low fragility protects the
  strap and removing it is an error; a narrower top on a wider lower unit gives both units an
  item; a crossed but untouched unit gets none and listing one is accepted; a strap number out
  of range or a repeated unit is refused by the model (the repeat on an engine plan, as the
  domain tests hold no straps); under a mat, a crossed unit just below the strap is listed; a protector under a strap that does not
  cross the unit is an error.
- Plans without straps keep their bytes (`test_mode_off_bytes.py`).

## More Information

- Requirements: AR-06, AR-05, AR-07.
- Sources to verify (R1): EN 12195-2 (protection of webbing from sharp edges); European Best
  Practice Guidelines on Cargo Securing for Road Transport (2014), edge protection. Neither is
  available to the project.
- Related: ADR-0079 (top-over straps), ADR-0081 (placement tolerance), ADR-0082 (equipment
  list). Plan step P2.93; P2.94 (locking bars) follows.
