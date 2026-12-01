---
status: accepted
date: 2026-12-02
---

# 0001 Record architecture decisions

## Context and Problem Statement

TLO computes load plans that people act on, and it must stay understandable for a client's IT
team, an auditor or a new developer years from now. Why the system is built the way it is gets
lost when decisions only live in chat, commit messages or people's heads. How do we keep
architecture decisions traceable?

## Decision Drivers

- Explainability and traceability are project principles (CLAUDE.md section 2).
- CLAUDE.md section 3 requires an ADR for any change of stack, of a public interface or of a
  safety rule.
- Decisions must be reviewable in pull requests like code.

## Considered Options

- Architecture Decision Records in Markdown, MADR format, in the repository
- A wiki page per decision
- No formal record (commit messages and pull request descriptions only)

## Decision Outcome

Chosen option: "Architecture Decision Records in MADR format in `docs/adr/`", because they are
versioned with the code, reviewed in the same pull requests and published on the documentation
site.

### Rules

- File name `NNNN-title-in-kebab-case.md`, numbered consecutively from `0001`; the number is never
  reused.
- Front matter with `status` (`proposed`, `accepted`, `deprecated` or `superseded`) and `date`
  (YYYY-MM-DD).
- Sections as in the template below. *Context and Problem Statement*, *Considered Options* and
  *Decision Outcome* are mandatory.
- An accepted ADR is not rewritten. A new decision supersedes it: the new ADR says
  `Supersedes [ADR-NNNN](...)` and the old one gets `status: superseded` and the line
  `Superseded by [ADR-NNNN](...)`.
- Every ADR is added to the navigation in `mkdocs.yml` and to the [ADR index](index.md).
- The `architect` subagent drafts ADRs; the owner accepts them by merging the pull request.

### Template

```markdown
---
status: proposed
date: YYYY-MM-DD
---

# NNNN Title: the decision in a few words

## Context and Problem Statement

## Decision Drivers

## Considered Options

## Decision Outcome

Chosen option: "...", because ...

### Consequences

- Good, because ...
- Bad, because ...

### Confirmation

How compliance with the decision is checked (test, CI job, review).

## More Information
```

### Consequences

- Good, because the reasons behind the architecture stay available and reviewable.
- Good, because tests check the format and that every ADR is published.
- Bad, because structural changes take a little longer: an ADR comes first.

### Confirmation

`tools/tests/test_adrs.py` checks the file names, the numbering, the front matter, the mandatory
sections and the navigation; `make docs` fails on a broken ADR link.

## More Information

MADR (Markdown Architectural Decision Records): <https://adr.github.io/madr/>.
