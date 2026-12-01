---
status: accepted
date: 2026-12-02
---

# 0007 Documentation site with MkDocs and Material

## Context and Problem Statement

CLAUDE.md section 8b requires a documentation site that builds in strict mode in CI and is easy
to follow for clients, auditors and new developers. CLAUDE.md section 4 names MkDocs Material.
During plan step P0.12 we learned that Material for MkDocs receives only critical fixes until
2027-05-05; its maintainers recommend their successor, Zensical, which reads the same
`mkdocs.yml`. Which tool do we use, and what about the end of support?

## Decision Drivers

- Strict build: broken links and warnings must fail CI.
- Mermaid diagrams (C4 views), admonitions, light and dark themes.
- Privacy: no third-party requests from readers' browsers (CLAUDE.md principle 7).
- Long-term maintenance of the tool.

## Considered Options

- MkDocs with Material now, migrate to Zensical before 2027-05-05
- Zensical now
- Another generator (Docusaurus, Sphinx)

## Decision Outcome

Chosen option: "MkDocs with Material now, migrate to Zensical before 2027-05-05", because it is
the tool named in CLAUDE.md, it is mature and fully supported until that date, and the migration
keeps the same configuration and pages.

- `make docs` builds in strict mode with link, anchor and navigation validation; CI job `docs`
  is a required check; every push to `main` publishes to GitHub Pages.
- Theme fonts are off and the privacy plugin self-hosts external assets.
- A follow-up ADR records the migration to Zensical once it supports the features used here
  (strict validation, Mermaid, privacy) and before 2027-05-05.

### Consequences

- Good, because the site works today with a stable, well-documented tool.
- Bad, because one migration is already planned; it should be small, as the configuration stays.

### Confirmation

`tools/tests/test_docs_site.py` checks strict mode, the required pages and the privacy settings.

## More Information

<https://squidfunk.github.io/mkdocs-material/> and <https://zensical.org/>.
