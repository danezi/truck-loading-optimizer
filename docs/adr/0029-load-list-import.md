---
status: accepted
date: 2026-12-11
---

# 0029 Load list import: one path for files and manual entry, strict limits

## Context and Problem Statement

Plan step P1.29 adds load list endpoints, a catalogue of common objects with typical, editable
sizes and weights (LI-02), and CSV/Excel import with consistency checks and a clear error
report (SA-02, IN-06). Imported data must go through the same data-quality checks as manual
input (SA-05), and malformed or oversized files must be rejected with line-level errors.
Files come from outside: they are an attack surface (threats T08, T18).

## Decision Drivers

- One behaviour whatever the source: the same estimates, exclusions and findings.
- Nothing repaired silently (CLAUDE.md 2.5): an unreadable cell is an error, not a guess.
- Hostile files must cost little: bounded size, rows, columns, cells and expansion.
- Cheapest sound option: the standard library for CSV, one well-known library for Excel.

## Considered Options

- Parse files into the domain's draft lines, then the same completion as manual entry
- Parse files directly into load lists
- pandas for both formats

### Pros and cons of the rejected options

- **Directly into load lists.** Good, because one step less. Bad, because missing weights and
  dimensions would need a second, divergent handling of what `complete_drafts` already does.
- **pandas.** Good, because powerful. Bad, because heavy, guesses types (silent repairs), and
  its readers are not built for hostile input.

## Decision Outcome

Chosen option: "draft lines, then the same completion as manual entry".

- **Format.** A header row names the columns (English, German or French names); only
  `designation` is required; numbers may use a decimal comma, but a number that could hold a
  thousands separator (`1.234`, `1,234`) is refused as ambiguous (a 1000x weight error);
  categories are separated by `;` or `|`; CSV in UTF-8 (BOM allowed) or Windows-1252 with `,`,
  `;` or tab. Excel: the first sheet of an `.xlsx`.
- **Sources and stops.** `dimensions_source` and `mass_source` columns (default `declared`)
  say where values come from; a `stop_sequence` column gives the unloading order. Without it,
  stops are numbered in the order they first appear and a `stop_order_assumed` finding says so.
- **Errors.** Every unreadable cell, unknown or repeated column, ill-formed row, byte undefined
  in Windows-1252 and value under a column without a name is reported with its file row and
  column (`rows.<row>.<column>`); a file with any error imports nothing.
- **Limits.** 2 MB, 2,000 lines, 30 columns, 1,000 characters per cell; an `.xlsx` may expand
  to 20 MB in 200 parts at most, and its XML is parsed with defusedxml. Parsing runs in the
  thread pool. Property-based fuzzing checks that no input crashes the parsers.
- **One path.** Imported and typed draft lines both go through `complete_drafts` (weights
  estimated and flagged, lines without dimensions excluded with their reason) and
  `check_load_list` (suspicious data); a test requires identical results. An import is shown,
  not stored, until the user saves the list.
- **Common items.** Twelve typical objects; their sizes and weights are project defaults, not
  measurements: the API serves them marked `estimated`, and a line made from one keeps that
  source, so every plan flags it (DM-02).
- **Export.** A list exports as CSV in the import format and imports again unchanged (a test
  compares the whole list). A list holding data the format cannot carry (non-box shapes,
  dangerous goods, stacking or orientation rules, packaging, parts, values, stop names) is
  refused with 409 naming the lines: nothing is dropped silently. Text a spreadsheet could run
  as a formula (`= + - @`, tab, CR) gets an apostrophe at the start of the text and after every
  separator or line break, because a spreadsheet may split cells on another separator than the
  file uses (T08).
- **Scope.** Load lists belong to the tenant, not to a site: a role on any site reaches every
  list of the tenant, so the sites of a firm share their lists. Site scoping is planned for
  Phase 2, when plans get a site.
- **Listing.** Line and unit counts are computed in SQL; a listing never loads the lists (T17).
- **Rule sets.** Weight estimates use the default combination of the reference scenarios until
  a tenant chooses its rule sets (P1.30).

### Consequences

- Good, because a list behaves the same however it was entered.
- Good, because hostile files are refused early and cheaply.
- Bad, because Excel export (`.xlsx`) is not offered yet: CSV opens in every spreadsheet.
- Bad, because richly described lists (dangerous goods, stacking rules) cannot be exported as
  CSV yet; they stay available through the API.
- Bad, because a role on one site reaches the lists of every site of the tenant.
- Neutral: openpyxl and defusedxml are new, free dependencies.

## More Information

Requirements LI-01, LI-02, LI-06, SA-02, SA-05, IN-06; threats T08, T18. Modules
`tlo_api.imports`, `tlo_api.load_lists`, `tlo_domain.items`.
