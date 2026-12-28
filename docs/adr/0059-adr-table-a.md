---
status: proposed
date: 2026-12-28
---

# 0059 ADR table A per UN number: an imported, versioned dataset in the domain, matched against the declaration by the engine and the validator independently

## Context and Problem Statement

Plan step P2.31 asks for a versioned copy of ADR table A (chapter 3.2), updated with every ADR
edition, with the data in the domain package and a separate lookup in the engine and in the
validator (ADR-0004). Acceptance criteria: property tests; each lookup cites the table version;
an unknown or missing UN number keeps the conservative default and is flagged. Requirements
AD-01 (mixed loading per edition), AD-03 (points per transport category, used by P2.32) and
AD-04 (dangerous goods kept accessible), with MA-07 (dangerous-goods data of an article).

What exists:

- `tlo_domain.adr.AdrTables` (ADR-0016) holds ADR 2025 7.5.2.1, 7.5.2.2, 7.5.2.4 and the 7.5.4
  lists as versioned JSON (`id`, `edition`, `version`, `valid_from`, `source`, `verified`).
- `tlo_domain.article.DangerousGoods` holds what the shipper declares: UN number, class,
  classification code, packing group, labels, limited or excepted quantity, tunnel code. A
  missing packing group is treated as the most severe; classes 1, 2 and 7 may not declare one
  (`_CLASSES_WITHOUT_PACKING_GROUP`, secondary source).
- The engine (`tlo_engine.hold`) and the validator (`tlo_validator.cargo`) each decide "toxic for
  food" with the same conservative fallback: every unit of class or label 6.1 or 6.2 is treated
  as if column 18 listed CV28 (ADR-0016). A unit without labels cannot be checked for mixed
  loading: the engine leaves it unplaced (`missing_data`), the validator reports
  `dangerous_goods`.
- The validator's `adr_review_required` warning names table A per UN number as "not checked".

The owner downloads the official ADR 2025 PDF of Part 3 by hand; the ministry and UNECE block
automated downloads. Table A has about 2 900 UN numbers and more rows, since one UN number can
have several entries (by classification code, packing group or name variant).

Questions: how does table A get into the repository without transcription errors? Which columns
are stored? How is a declaration matched to a row, and what happens on a contradiction, a
missing field or an unknown UN number? Where do the types live, how are the results shown, and
what is left to a later step?

## Decision Drivers

- Safety first (CLAUDE.md section 2.1): table A data may tighten a rule at any time, but may
  relax one (CV28 absent, labels filled in) only when the data are verified against the source.
- Independent validation (ADR-0004): matching and merging are rule logic, written twice; only the
  data and the result types are shared.
- Purity and determinism (ADR-0005): the lookup is a pure function of the declaration and the
  dataset; the dataset file is byte-identical for the same PDF.
- Explainability (principle 4): every result names the table id, edition, version, `verified`
  flag and the source page of the rows used.
- Robustness (principle 5): the dataset is validated by a Pydantic model on load; no silent
  fallback: a declaration that contradicts the table is never placed quietly.
- One edition at a time, chosen by data file: a new edition is a new file and a data update, not
  an engine release.
- Keep P2.31 to one reviewable pull request.

## Considered Options

Data and lookups:

- **A.** Imported dataset `data/adr_table_a.json` in `tlo_domain`, attached to `AdrTables`;
  shared result types in `tlo_domain`; one resolver in the engine and an independent one in the
  validator.
- **B.** The same dataset with one shared resolver in `tlo_domain`, like `effective_handling`
  (ADR-0012), used by both.
- **C.** A hand-curated subset of table A (the UN numbers customers use), maintained as data.

How the engine and the validator receive the dataset:

- **W1.** A new optional field `AdrTables.table_a`, filled by `load_default_adr_tables()`.
- **W2.** A new parameter `table_a` on every engine and validator function that takes `adr`.

Unknown UN number (not in the table of the edition):

- **U1.** Keep the current conservative behaviour and raise a warning naming the UN number and
  the table version.
- **U2.** Refuse the unit unless a safety adviser override with a source is given.

Source PDF:

- **S1.** UNECE ECE/TRANS/352 (Vol. I), English.
- **S2.** The official Czech publication of the Ministry of Transport (source of
  `adr_mixed_loading.json`).

### Pros and cons of the rejected options

- **B.** Good, because one implementation is shorter and cannot disagree with itself. Bad,
  because row matching, merging several rows and the field checks are rules: one bug would pass
  both the engine and the validator, which ADR-0004 exists to prevent, and the plan step asks for
  separate lookups. ADR-0012 shares a resolver for handling defaults, which are data
  interpretation without a safety decision; table A matching decides whether a unit may travel.
- **C.** Good, because small and quick. Bad, because every UN number outside the subset is
  "unknown" and gets only the fallback, the subset has no source hash or page to check against,
  and hand transcription is the error source the import tool removes.
- **W2.** Good, because explicit. Bad, because about twenty engine signatures and the API's
  `Reference` change for data that always travel with the other ADR tables of the same edition;
  W1 keeps one object per edition and checks that both files are the same edition.
- **U2.** Good, because nothing unknown travels without a person deciding; the domain expert
  recommends it. Bad, because it contradicts the acceptance criterion of P2.31, it needs an
  override model and audit (P2.32 brings the safety adviser's approval), and the fallback is
  already conservative. Recorded as an open question for the owner; it can be added with P2.32
  without changing the data.
- **S2.** Good, because the codes are language-independent, the publication is an official legal
  text, and it is the source of the mixed-loading data. Bad, because column 2 (the proper
  shipping name) is in Czech and English page references are easier to check. It stays a
  cross-check source for the codes.

## Decision Outcome

Chosen option: "A. imported dataset in the domain, independent resolvers in the engine and the
validator", with "W1. `AdrTables.table_a`", "U1. conservative default and a warning" and "S1.
UNECE English", because it keeps the N-version principle for every rule that decides whether a
unit may travel, turns a new ADR edition into a data update, follows the acceptance criterion,
and fits one step.

### Import tool (`tools/adr/import_table_a.py`, development only)

- Reads the PDF from a local path given on the command line (`--pdf`, `--pages`, `--edition`,
  `--version`, `--valid-from`, `--source`, `--out`). The PDF is never committed; its SHA-256 is.
  `pdfplumber` (MIT, with `pdfminer.six`) is a development dependency of the root workspace,
  never of `tlo_domain`.
- Writes `packages/domain/src/tlo_domain/data/adr_table_a.json`: rows sorted by the row key,
  keys sorted, fixed indentation, no timestamp, `verified: false`. The same PDF gives the same
  bytes.
- `--check` extracts again and compares with the committed file (run by the owner when the PDF
  is at hand; CI has no PDF).
- The checks of the import, each failing the run with the page and row:
  1. rows split by a page break are joined; continued text in column 6 is joined (column 2 is
     read only to find the row boundaries and is not written);
  2. duplicate row keys;
  3. class 1: UN numbers keep their leading zeros (`0xxx`), the classification code matches
     `^1\.[1-6][A-S]$`;
  4. column 15 parses as a transport category (`0` to `4` or `-`) and a tunnel code in
     brackets (`(B1000C)`, `(-)`), stored as two fields;
  5. codes of columns 6, 16, 18 and 19 match `^(\d{1,3}[A-Z]?|V\d+|CV\d+|S\d+)$`, each in its
     column's family;
  6. column 5: the primary label fits column 3a; `7X` is expanded to `7A`, `7B`, `7C`;
  7. rows "NOT SUBJECT TO ADR" and "CARRIAGE PROHIBITED" are kept, as flags;
  8. footnote markers are kept raw in `notes` and the row is listed in the run's report;
  9. column 7a parses as a value and a unit (`ml`, `l`, `g`, `kg`) or `0` (not allowed);
     column 7b is `E0` to `E5`;
  10. sanity: row count within a stated range, UN numbers between 0004 and 3600 (to be fixed
      from the PDF), every UN number of table B (chapter 3.2, alphabetical) present in table A
      when table B is extracted from the same PDF.

### Data (`tlo_domain.adr_table_a`, data only, no rule logic)

- `TableARow`: `un_number` (string, 4 digits), `variant` (1, 2, ... in table order among the
  rows with the same UN number, classification code and packing group), `adr_class` (3a, `AdrClass`),
  `classification_code` (3b), `packing_group` (4, `PackingGroup | None`), `labels` (5, tuple,
  primary first), `special_provisions` (6), `limited_quantity` (7a: `LimitedQuantity` with
  `value` and `unit`, value 0 means not allowed), `excepted_quantity` (7b, `E0` to `E5`),
  `transport_category` (15, `0` to `4` or `None` for `-`), `tunnel_code` (15, `TunnelCode | None`),
  `vehicle_codes` (16, V), `stowage_codes` (18, CV), `operation_codes` (19, S), `hazard_id`
  (20), `not_subject_to_adr`, `carriage_prohibited`, `notes` (raw footnote markers) and `page`.
  Row key: (UN number, classification code, packing group, variant). Column 2 (the proper
  shipping name) is not stored (owner decision 2026-12-28, see "Copyright" below): messages name
  the UN number, class, packing group and page. The other columns (tanks,
  packing instructions, columns 8 to 14 and 17) are not stored: a loading planner does not use
  them.
- `AdrTableA`: `id`, `edition`, `version` (`^\d{4}\.\d+$`), `valid_from`, `valid_until` (optional),
  `source`, `source_sha256`, `verified`, `rows`. The model validator checks the patterns of the
  import again, sorted unique keys, and that the primary label fits the class (structural
  consistency, as `AdrTables` checks symmetry). `rows_for(un_number)` returns the rows of one UN
  number in key order (data access, no matching).
- `AdrTables.table_a: AdrTableA | None = None`; `AdrTables` checks that both have the same
  `edition`. `load_default_adr_tables()` loads both files; `parse_table_a` and
  `load_default_table_a` follow the pattern of `parse_adr_tables`.
- Shared result types: `TableAFindingCode` (enum), `TableAFinding` (`code`, `severity`, `field`,
  `declared`, `table`), `TableACitation` (`table_id`, `edition`, `version`, `verified`, `pages`)
  and `ResolvedGoods` (`status`: `matched`, `merged`, `unknown_un`, `no_table`, `contradicted`;
  the effective `labels` and whether they were `labels_derived`, `packing_group`, `tunnel_code`,
  `transport_category`, `stowage_codes`, `vehicle_codes`, `food_toxic`, `findings`, `citation`).
  The engine and the validator each fill a `ResolvedGoods` with their own code; the types let
  tests compare the two.

### Matching rules (written twice: `tlo_engine.dangerous`, `tlo_validator.table_a`)

1. **Candidates.** The rows of the UN number, filtered by the declared class, then classification
   code, then packing group. A field the shipper did not declare does not filter. When a filter
   leaves no row, the field that removed the last rows gives the error: `class_mismatch`,
   `classification_code_mismatch` or `packing_group_mismatch` (a packing group declared for an
   entry without one is a mismatch). The name is not stored and does not filter; rows that
   differ only by name (variants) are candidates together.
2. **One candidate:** used as is. **Several:** merged to the most severe: union of labels, CV and
   V codes; the strictest tunnel code; the lowest transport category; the most severe packing
   group among them; warning `several_rows_merged`.
3. **Field checks against the result:**
   - a table label missing from the declared labels: error `label_missing`; a declared label
     not in the table: warning `label_extra` (it is kept, which is stricter);
   - no declared labels: the table's labels are used, warning `label_derived`;
   - limited quantity declared where 7a is 0: error `limited_quantity_not_allowed`; excepted
     quantity where 7b is E0: error `excepted_quantity_not_allowed`;
   - declared tunnel code differs: the stricter is used, warning `tunnel_code_stricter`;
     no declared tunnel code: the table's, warning `field_derived`; a missing packing group with
     several candidates: the most severe, warning `field_derived`;
   - "carriage prohibited": error `carriage_prohibited`; "not subject to ADR": warning
     `not_subject_to_adr`, and the unit is still treated as dangerous goods (conservative).
4. **CV28 (ADR 7.5.4, AD-02).** `food_toxic` is true when the result lists CV28. The class-based
   fallback of ADR-0016 (class or label 6.1 or 6.2, class 9 of the 7.5.4 list) stays for an
   unknown UN number, without a table, and is added to the table result while the table is not
   verified.
5. **Only verified data relax.** With `verified: false`, a rule may only become stricter:
   `food_toxic` is the table result or the fallback; derived labels are added for mixed loading
   but a unit without declared labels still cannot travel on unverified data alone
   (`label_derived` becomes an error). With `verified: true`, the table governs.
6. **Unknown UN number (U1).** A UN number absent from the table, or no table loaded: the current
   conservative behaviour (missing packing group as I, the CV28 fallback, labels as declared, no
   labels means not placed) and warning `unknown_un` (or `no_table`) naming the UN number and
   the table id and version.
7. **Citation.** Every finding and message cites "table A <id> <version>, ADR <edition>,
   verified|not verified, page <n>".

### How results show in the plan

- **Engine.** A unit whose resolution has an error is left unplaced with the new reason
  `adr_declaration` and a detail naming the field, the declared and the table value and the
  citation. Otherwise the engine plans with the effective labels and `food_toxic`. Results are
  cached per article, as `Hold.info`.
- **Validator.** Re-resolves every placed dangerous-goods unit on its own: an error finding gives
  the error `adr_declaration`; warnings give `adr_table_a_adjusted` (merged, extra or derived
  values, stricter tunnel code, not subject to ADR) and `adr_unknown_un`. Mixed loading and the
  food check use its own effective labels and `food_toxic`. `adr_review_required` stays and no
  longer lists table A as unchecked; it still lists the 7.5.5 limits, column 18 stowage codes
  other than CV28, 1.1.3.6 and vehicle approvals.
- **Provenance.** Not changed in P2.31 (decision during implementation, 2026-12-28): new
  `Provenance` fields would change the JSON of every stored plan, while every table A message
  already cites the table id, version, verification state and pages. Fields for the ADR data
  used can come with a later step that versions all reference data together.

New codes in `tlo_domain.plan`:

| Code | Kind | Severity | Requirements |
| --- | --- | --- | --- |
| `adr_declaration` | `UnplacedReason` | - | AD-01, MA-07 |
| `adr_declaration` | `ViolationCode`, hard constraint | error | AD-01, AD-02, MA-07 |
| `adr_table_a_adjusted` | `ViolationCode` | warning | AD-01, AD-03 |
| `adr_unknown_un` | `ViolationCode` | warning | AD-01, DM-03 |

AD-03 is served by storing the transport category and the tunnel code for P2.32; AD-04 by the
effective labels, which decide that a unit is kept accessible. The stowage codes for AD-04
(CV9 to CV11) come with P2.73.

### API and web app

- No new route and no request change. `planning.reference()` gets table A through
  `load_default_adr_tables()`. The OpenAPI enums, `apps/web/src/api/schema.d.ts` and the fr, de
  and en messages get the new codes; the plan views show them as other violations.
- Load list import keeps its schema validation only; checking a declaration against table A at
  import (an early warning) is left to a later step, since the plan shows every finding.
- Threat model: a new data-integrity threat for the reference data (table A mis-extracted or
  edited to make a plan pass), mitigated by the source hash, the import checks, model validation
  on load, the sample transcription test, the "only verified data relax" rule and review of
  every change under `tlo_domain/data/` (`.github/CODEOWNERS` already names the owner for every
  path).

### Scope

In P2.31: the dataset and the import tool, the data model, both resolvers, the matching and field
checks, CV28 from column 18, the unknown-UN flag and the new codes.

Follow-up step P2.73 "Stowage codes of ADR column 18 and 7.5.5 limits" (depends on P2.31): CV9,
CV10 and CV11 (orientation and handling), CV22 (stacks of at most 5 000 kg with air gaps), CV33
(class 7 distances), CV36 (open or ventilated vehicle), V8 (temperature control), 7.5.5.2
(explosives per transport unit, with a vehicle field EX/II, EX/III) and 7.5.5.3 (self-reactive
substances and organic peroxides, 20 000 kg per transport unit).

Data corrections in P2.31: the `DangerousGoods` docstring refers to P2.08 instead of P2.31, and
says the table A lookup will flag a missing "environmentally hazardous" mark, which table A
does not hold (it stays a declaration). A test checks that no row of classes 1, 2 and 7 has a
packing group; the set is not extended by class, since classes such as 6.2 have entries with and
without one, which the row matching handles.

### Copyright (owner decision 2026-12-28)

The repository is public and the UN holds the copyright on the ADR publication. Only the factual
codes of each row are committed (UN number, class, classification code, packing group, labels,
special provisions, LQ, EQ, transport category, tunnel code, V, CV and S codes, hazard
identification number, flags and page), with the source and the SHA-256 of the PDF. The proper
shipping names (column 2) and every other text of the publication are left out. The source PDF
is the English UNECE ECE/TRANS/352 Vol. I (S1), chosen by the owner the same day, with its
corrigenda when published.

### Editions

One edition at a time, chosen by data file. ADR 2023 could be used until 30 June 2025 and is
not shipped. A new edition is a new file with its own `version`; `valid_until` records the end
of its transitional period once known. Whether a plan dated after `valid_until` is refused or
flagged is left to the owner.

### Consequences

- Good, because the declaration of every dangerous-goods unit is checked per UN number, and a
  contradiction is never placed quietly.
- Good, because a verified table removes the over-strict CV28 fallback for 6.1 and 6.2 entries
  without CV28, and fills missing labels from the law instead of refusing the unit.
- Good, because a new edition is a data update with a reproducible import and a source hash.
- Bad, because the dataset (about 3 000 rows) adds load time and package size; it is read once
  per process (the API caches `reference()`).
- Bad, because golden scenarios with dangerous goods may change once the data are verified; the
  change is reviewed and explained in the pull request that sets `verified: true`.
- Bad, because the import depends on the PDF layout; a new edition may need parser changes.
- Neutral: until `verified` is true, P2.31 makes plans only stricter.

### Confirmation

- Domain: model validation of the shipped file; a sample of at least 60 rows transcribed by hand
  from the PDF (every class, rows across page breaks, several rows per UN number, LQ 0, E0,
  carriage prohibited, footnotes) compared with the dataset, as the independent transcription
  test of ADR-0016; class 9 rows with CV28 equal `food_class_9_un` of `adr_mixed_loading.json`;
  classes 1, 2, 7 without packing group; the same edition in both files.
- Import tool: unit tests of the parsers on text fixtures (page-break rows, column 15, LQ, `7X`,
  flags, footnotes) and a byte-identical output test of the writer.
- Engine and validator (markers AD-01, AD-03, AD-04, MA-07): Hypothesis tests that both
  resolvers give the same `ResolvedGoods` for declarations derived from random rows with random
  omissions and mutations; a merged result is at least as strict as each candidate row; an
  unverified table never relaxes the fallback; every result cites the table id and version; an
  unknown UN number keeps the fallback and is flagged. A plan with a contradicted unit placed by
  hand is refused by the validator; the engine leaves it unplaced with `adr_declaration`.
- The domain-expert agent gave the column list, the matching rules and the import checks
  (2026-12-28); they are secondary until checked against the PDF.

## More Information

ADR 2025, chapter 3.2 table A, 3.4, 3.5, 7.5.4, 7.5.5 (UNECE ECE/TRANS/352 Vol. I; official
Czech publication of the Ministry of Transport). Requirements AD-01, AD-02, AD-03, AD-04, MA-07,
DM-03. Builds on ADR-0004, ADR-0005, ADR-0012 and ADR-0016. Plan step P2.31; follow-up P2.73.
Decision support, not certification (AR-07): the safety adviser validates every
dangerous-goods plan (AD-05).
