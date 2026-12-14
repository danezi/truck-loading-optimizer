---
status: accepted
date: 2026-12-14
---

# 0032 PDF load plan: reportlab in invariant mode, built from a checked plan only

## Context and Problem Statement

The loading team needs the plan on paper or on a tablet without the 3D view (DO-01): two
views of the load, the units in loading order with position, orientation and support (SI-03),
the securing hints (DO-03), the estimated or missing data (DM-02) and the decision-support
notice (AR-07). Plan step P1.32 adds this document to the API. It must not weaken two rules:

- A plan the validator refuses is never shown as valid (CLAUDE.md 2.2). A printed plan is
  the hardest to take back.
- The same plan gives the same output (CLAUDE.md 2.3).

## Decision Drivers

- Pure Python, no system packages or browser, so the API container stays small and the
  tests run everywhere.
- Byte-identical output for the same plan, so the document can be tested and compared.
- Permissive licences that allow commercial use.
- Text that can be extracted, so that tests read the document instead of comparing images.

## Considered Options

- reportlab (BSD) with its invariant mode
- HTML to PDF with WeasyPrint (BSD, needs the Pango system libraries)
- A headless browser (Chromium, through Playwright)
- fpdf2 (LGPL)

### Pros and cons of the rejected options

- **WeasyPrint.** Good, because the layout would be HTML and CSS. Bad, because it needs
  Pango and its fonts in the container and on every developer machine (Windows included), and
  its output embeds the font subset, which depends on the installed fonts.
- **Headless browser.** Good, because the PDF could match the web interface. Bad, because it
  adds a browser (hundreds of MB, frequent security updates) to the API image, and the output
  carries dates and identifiers that are hard to fix.
- **fpdf2.** Good, because it is small. Bad, because of the LGPL and its weaker tables
  (repeated header rows on page breaks, wrapping cells).

## Decision Outcome

Chosen option: "reportlab with its invariant mode".

- **Content apart from layout.**
  - `tlo_api.documents.content.plan_document(checked, language)` builds what the document
    says from a `Checked` plan, the result of the independent validator. It raises
    `NotDocumentableError` for a refused plan.
  - `tlo_api.documents.pdf.render_pdf(document)` only lays it out.
  - A later format (an image for the tablet, P1.43) can reuse the content.
- **What the PDF shows** (A4 landscape):
  - The first page has the status. An incomplete plan gets a banner with the plan's own
    errors (which mandatory units are missing) and is never called validated.
  - The notice in a frame, and again in the footer of every page (AR-07).
  - A summary: vehicle, cargo space, units, mass, payload, volume used, engine version and
    seed.
  - A top view and a side view with the step number in each unit. Estimated units are
    shaded.
  - The steps table, repeated on each page, with:
    - the position (the corner nearest to the front wall, the left wall and the floor, in cm);
    - the orientation in words plus the rotation code (ADR-0009);
    - what each unit rests on: the floor or earlier steps, found with the validator's
      tolerance;
    - the securing hints and the "estimated" mark.
  - The units not loaded with their reason, mandatory ones marked.
  - The estimated or missing data.
  - The securing hints of the validator.
  - The validator's other warnings.
- **Status.** The route `GET /v1/plans/{id}/document.pdf?language=en|de|fr` checks the
  stored plan again, as a read does.
  - A refused plan, or a stored status that differs from the fresh check, answers 409 and
    gives no document.
  - User text (plan name, designations, stop names) is XML-escaped before it reaches
    reportlab's paragraph markup, so it can never add an image, a link or a font tag. A test
    checks that such text prints literally and that the PDF has no link or image.
  - A table cell holds at most 600 characters (a row cannot break across pages). A step's
    notes also appear in full under the securing hints. A document that still cannot be laid
    out answers 409; reportlab's message, which quotes customer text, is not passed on.
  - The route is open to every role that reads plans (the driver and the loader included).
  - The PDF is rendered on the plan worker pool. If it is not ready within `TLO_PLAN_WAIT_S`,
    the answer is 503 with `Retry-After`. The job is then dropped when it ends: a document is
    never kept on the server for polling.
  - The answer is `Cache-Control: no-store` and the file is named after the plan id, never
    after user text (no header injection).
- **Determinism.** reportlab's `invariant` mode fixes the creation date and the file
  identifier. The document uses the standard Helvetica font, which is never embedded, so no
  font file of the machine enters the output. A test renders every language twice and
  compares bytes.
- **Languages.** The document's own texts exist in English, German and French. A test checks
  that all three have the same keys and placeholders. The notice in English is the domain's
  `DECISION_SUPPORT_NOTICE`. The messages of the plan and of the validator (unplaced details,
  warnings) stay in English until the messages get codes with parameters (P1.37).
- **Tests.** The text of the reference scenario's PDF is a golden file
  (`services/api/tests/golden/`), read back with pypdf (BSD, development only). Accept a
  deliberate change with `UPDATE_GOLDEN=1`. A new engine version changes the summary line, so
  the golden file is renewed with it.

### Consequences

- Good, because the acceptance criteria are tested on the text of the real PDF: every placed
  unit once, in loading order, with position and orientation; estimated marks; the notice on
  every page.
- Good, because a refused plan cannot be printed through the API.
- Bad, because the standard fonts cover only Western European characters (cp1252). Other
  characters (Polish, Czech, Asian names) print as `?`. Embedding a Unicode font (for
  example DejaVu, free licence) is needed before such markets (gate risk).
- Bad, because the number of straps (DO-03, "indicative number") is not computed yet: the
  document says so and points to EN 12195-1. It lists the blocking and filling measures of
  the validator.
- Bad, because each retry after a 503 renders the document again: there is no sharing of an
  identical running job, and a plan too large to render within `TLO_PLAN_WAIT_S` cannot be
  printed. The tenant quota of the pool bounds the cost (T17).
- Bad, because reportlab pulls in Pillow (image decoding). The API does not pass it any image;
  Dependabot and the SBOM cover it.

## More Information

Requirements DO-01, SI-03, AR-07, DO-03 (partly: no strap count). Modules
`tlo_api.documents.content`, `tlo_api.documents.pdf`, `tlo_api.documents.texts`, route
`plan_pdf` in `tlo_api.plans`. Threat T17 (rendering on the worker pool). Related: ADR-0030
(plan API, jobs), ADR-0009 (rotation codes).
