# CLAUDE.md — Project rules for Claude Code

This file is read at the start of every Claude Code session. It is the permanent rulebook of this
repository. Follow it strictly. If a rule here conflicts with a request in chat, ask the owner before
breaking the rule.

## 1. What we are building

**Truck Loading Optimizer (TLO)**: a trustworthy system that computes optimal, safe and legal
load plans for trucks, vans and containers, and guides the user step by step in an interactive
3D simulation.

- Full specification (French, authoritative): `docs/SPECIFICATION_FR.md`
- Translations (English, German; kept in sync by a test): `docs/SPECIFICATION_EN.md`,
  `docs/SPECIFICATION_DE.md`
- English requirements index (generated in Phase 0): `docs/requirements.md`
- Working prototype (single HTML file, reference only): `docs/prototype/index.html`
- Project plan (source of truth): `docs/plan/plan.yaml` → rendered to `docs/plan/PROJECT_PLAN.docx`

Users range from large logistics companies to small delivery firms and private people who want to
know which rental van (e.g. car-sharing) their belongings fit into. One engine serves all of them.

## 2. Non-negotiable principles (trustworthy systems)

1. **Safety first.** The optimizer never returns a plan that violates a hard constraint
   (geometry, payload, axle loads, orientation, "nothing on top", packaging strength, delivery order,
   dangerous-goods compatibility, temperature). When in doubt, choose the conservative option.
2. **Independent validation.** Every plan is re-checked by `packages/validator`, which must NOT
   import any code from `packages/engine`. Two independent implementations of the rules
   (N-version principle). A plan that fails validation is never shown as valid.
3. **Determinism and reproducibility.** Same input + same parameters + same seed = byte-identical
   output. All randomness goes through an injected, seeded RNG. Lock files are committed.
   Tool and dependency versions are pinned. The devcontainer gives a reproducible environment.
4. **Explainability.** Every unplaced item has a precise reason. Every rule applied is traceable to
   a requirement ID of the specification (e.g. `EM-03`, `RE-01`, `AD-02`).
5. **Robustness.** Validate all inputs at the boundary (Pydantic / Zod). No silent fallbacks:
   missing or estimated data is flagged as such. Timeouts on every external call. The product must
   keep working when AI services are unavailable (degraded mode).
6. **AI is an assistant, never the decision maker.** LLM and vision components only produce data
   proposals (validated against a strict schema and confirmed by the user). They never compute or
   approve a load plan.
7. **Security and privacy by design.** No secrets in the repo (use `.env`, never committed). Least
   privilege. Minimal personal data (GDPR). No individual worker performance tracking (EU AI Act,
   Annex III). Dependencies scanned, SBOM produced.
8. **Decision support, not certification.** UI and documents state that the plan must be validated
   by a trained person. Never claim legal certification of load securing.

## 3. Architecture (monorepo)

```
/apps/web            React + TypeScript + Vite, react-three-fiber (3D), PWA
/services/api        Python FastAPI, SQLAlchemy 2, Alembic, PostgreSQL
/packages/engine     Pure Python optimizer (no I/O, no framework imports)
/packages/validator  Pure Python independent plan checker (must not import engine)
/packages/domain     Shared Pydantic models and units (cm, kg, N) — the only shared code
/tools               Scripts (plan generator, traceability matrix, etc.)
/docs                Specification, requirements, ADRs, plan, user and developer docs
/.claude             Claude Code subagents, skills/commands, hooks, settings
/.github             CI/CD workflows, templates, Dependabot, CODEOWNERS
```

Architecture decisions are recorded as ADRs in `docs/adr/NNNN-title.md` (MADR format). Any change
of stack, of a public interface or of a safety rule needs an ADR.

## 4. Tooling (use these, do not invent alternatives without an ADR)

- Python 3.12+, managed with **uv** (workspace). Lint/format: **ruff**. Types: **mypy --strict**.
  Tests: **pytest**, **hypothesis** (property-based), **pytest-cov**.
- TypeScript (strict), **pnpm** workspace. Lint: **eslint**. Format: **prettier**.
  Tests: **vitest**, **Playwright** (end-to-end).
- **pre-commit** hooks for formatting, linting, secret scanning (gitleaks).
- **Docker** + **docker compose** for API and PostgreSQL; **devcontainer** for VS Code.
- **git-cliff** for the changelog, **MkDocs Material** for the documentation site.
- Single entry point for every common task: `make setup`, `make dev`, `make check`, `make test`,
  `make plan` (regenerate the Word plan), `make docs`, `make release`. `make check` must be what CI runs.

## 5. The project plan (Word table) — mandatory workflow

- `docs/plan/plan.yaml` is the single source of truth for steps and their status.
- `tools/plan/build_plan_docx.py` renders it to `docs/plan/PROJECT_PLAN.docx`: one table with
  columns `ID | Phase | Step | Description | Deliverables | Acceptance criteria | Requirement IDs |
  Status | Completed on | PR`. Status is shown as ☐ (todo), ◐ (in progress), ☑ (done).
- The docx output must be deterministic (fixed document metadata and zip timestamps) and covered by
  a test that renders twice and compares bytes.
- **When a step starts:** set it to `in_progress`, run `make plan`, commit.
- **When a step is finished** (all acceptance criteria met, CI green): set `done`, fill
  `completed_on` (YYYY-MM-DD) and the PR number, run `make plan`, commit in the same PR.
- Never mark a step done if tests fail or acceptance criteria are not met. Split the step instead.

## 6. Git and GitHub workflow

### 6.0 Authorship policy (mandatory, check before every commit and PR)

The repository owner is the **only author and contributor** of this project.

- Every commit is authored and committed with the owner's git identity
  (`git config user.name` / `user.email`, the email verified on the owner's GitHub account).
  Never change `user.name`, `user.email`, `--author` or committer data.
- **Never** add `Co-Authored-By` trailers, "Generated with Claude Code", robot emoji, AI
  signatures, session links or any mention of an AI tool in commit messages, PR titles, PR
  descriptions, issue texts, release notes, tags or code comments.
- `.claude/settings.json` sets `"attribution": {"commit": "", "pr": ""}`. Do not change it.
- The `commit-msg` hook (`tools/git/check_commit_msg.py`, via pre-commit) rejects forbidden
  trailers. Never bypass hooks (`--no-verify` is forbidden).
- CI job `authorship` (`tools/git/check_authorship.py`) fails if any commit on the branch has
  another author/committer email than the allowed owner emails, or contains a forbidden trailer.
- No bot commits on `main`: no release-please or auto-merge bots. Dependabot is used for
  **security alerts only**; dependency updates are applied in normal commits by the owner's
  identity. Releases are created locally with `make release` (git-cliff for the changelog,
  annotated tag, `gh release create`).
- If you ever notice a forbidden trailer in a commit that is not pushed yet, amend it before
  pushing. If it is already pushed, stop and ask the owner.

### 6.1 Branches, commits and pull requests

- `main` is protected: no direct pushes, no force pushes. Work on branches
  `feat/<step-id>-<slug>`, `fix/...`, `docs/...`, `chore/...`.
- One plan step = one branch = one pull request (small, reviewable).
- **Conventional Commits** (`feat:`, `fix:`, `test:`, `docs:`, `ci:`, `refactor:`, `chore:`),
  in English, imperative mood, explaining the why in the body.
- Open PRs with `gh pr create` using the PR template; link requirement IDs and the plan step.
- Before merging: `make check` passes locally, CI is green, the `code-reviewer` and (when relevant)
  `security-reviewer` subagents reviewed the diff and their findings are fixed or answered.
- Merge with squash. Delete the branch. Pull `main`.
- **Stop and ask the owner** at each phase gate, before any irreversible action (deleting data,
  rewriting history, changing repository visibility or settings, publishing a release) and before
  adding a paid service.

## 7. Quality gates (CI must enforce)

- Lint, format check, type check (Python and TypeScript) with zero errors.
- Tests: all green. Coverage ≥ 85 % for `packages/engine`, `packages/validator`, `packages/domain`;
  ≥ 70 % elsewhere.
- Property-based tests for every hard constraint (no overlap, inside bounds, payload, support area,
  load-bearing, delivery order, compatibility).
- Golden tests: reference scenarios in `tests/scenarios/` with expected metrics; a regression in
  fill rate or a new violation fails the build.
- Traceability: each test that covers a requirement carries a marker
  (`@pytest.mark.req("EM-03")` / `describe("[EM-03] ...")`); `tools/traceability` generates
  `docs/traceability.md`. CI fails if an "M" (must) requirement of the current phase has no test.
- Security: CodeQL, dependency review, gitleaks, SBOM (CycloneDX) as a build artifact.
- Authorship: `tools/git/check_authorship.py` passes (owner identity only, no AI trailers).
- Documentation: MkDocs site builds in strict mode (no broken links, no warnings); public
  functions without docstrings fail the lint (ruff `D` rules, eslint `jsdoc` plugin).

## 8. Coding rules

- Units: lengths in **cm** (float), masses in **kg**, forces in **N** internally. Convert only at
  the boundary. Name units in variable names when ambiguous (`height_cm`).
- Coordinate system: x = length from the front wall (headboard) toward the doors, y = width from the
  left wall in driving direction, z = height from the floor.
- Pure functions in engine and validator. No global state. No hidden I/O.
- Small modules, clear names, docstrings on public functions with the requirement IDs they implement.
- Errors are explicit types, never bare `except`. Never swallow an exception.
- Write the test first when fixing a bug.
- English everywhere in code, comments, docs and commits. The UI is internationalized
  (fr, de, en at minimum) from the start.

## 8b. Documentation standard (the project must be easy to follow)

Anyone (a recruiter, a client's IT team, a new developer) must understand the project without
asking. Documentation is part of the definition of done of every step.

- **Code comments in English.** Explain *why*, not what the code obviously does. Every non-trivial
  formula cites its source and requirement ID, e.g.
  `# McKee simplified formula (spec §4.2, EM-01). Units converted from lb/in to N/mm.`
- **Docstrings** on every public module, class and function: Google style in Python, TSDoc in
  TypeScript. Include parameters with units, return value, raised errors, requirement IDs and a
  short example for core functions.
- **README.md**: purpose, features, screenshot/GIF of the 3D simulation, architecture diagram
  (Mermaid), quick start in under 5 commands, project status, links to all docs.
- **docs/** (published as a static site with MkDocs Material, built in CI):
  - `architecture.md` (C4 context + container diagrams in Mermaid), `domain-model.md`,
    `algorithms.md` (engine, validator, physics formulas with references), `api.md` (generated
    from OpenAPI), `development.md` (setup, make targets, conventions, how to add a loading rule),
    `testing.md` (strategy, how to run, golden scenarios), `security.md`, `privacy.md` (GDPR),
    `user-guide/` (fr, de, en), `adr/`, `traceability.md`, `reports/`.
- **CHANGELOG.md** generated from Conventional Commits (git-cliff), human-readable.
- Every PR description: context, what changed, how it was tested, screenshots for UI, requirement
  IDs, plan step. Written in English, signed by nobody.
- A step is not done if its documentation is missing or outdated.

## 8c. Frontend and visual quality standard (the product must look premium)

The 3D simulation and the interface are what clients see first. They must look like a polished
commercial product (level of Linear, Vercel, Figma), never like a tutorial demo.

### Stack
- React + TypeScript + Vite, **Tailwind CSS** with design tokens, **shadcn/ui** (Radix primitives,
  accessible), **lucide-react** icons, **Framer Motion** for UI motion, **Zustand** for UI state,
  **TanStack Query** for server state.
- 3D: **react-three-fiber**, **@react-three/drei** (CameraControls, Environment, ContactShadows,
  Edges, Html, Bounds, Instances), **@react-three/postprocessing** (ambient occlusion, selection
  outline, anti-aliasing). Only CC0 or self-made assets (e.g. CC0 HDRI), licence noted in
  `docs/assets.md`.
- **Storybook** for every UI component, with light and dark themes.

### Design system
- Tokens in one place (`apps/web/src/styles/tokens.css` + Tailwind config): colours, typography,
  spacing (4/8 px grid), radius, shadows, motion durations. No hard-coded colours in components.
- Light and dark themes, both first-class. Industrial, calm palette with one strong accent for
  actions and warnings; colour never carries meaning alone (icons + text too).
- Typography: one modern sans (e.g. Inter or Geist) with tabular numbers for all figures.
- States designed for everything: loading (skeletons), empty (helpful illustration + call to
  action), error (clear message + recovery), offline.

### Layout
- Desktop: top bar with KPIs (fill rate, weight, items loaded, axle status), left panel (load
  list and step timeline), large central 3D viewport, right inspector (selected item, rules,
  warnings). Panels resizable and collapsible.
- Tablet "dock mode" for the loading bay: huge step card ("Item 12 of 48: place it here"), big
  Previous/Next buttons (≥ 56 px), high contrast, readable at arm's length, works with gloves.
- Mobile: simple flow for private users (list → vehicle → result → step by step).
- Command palette (Ctrl/Cmd+K) and keyboard shortcuts (space = play/pause, arrows = steps).

### 3D scene quality
- Realistic but clean vehicle: chassis, wheels and axles at their true positions, cab, walls
  that can be shown, made transparent or cut away (side, roof, section plane).
- Physically based materials: cardboard, wood pallet, plastic, metal; soft shadows, environment
  lighting, ambient occlusion, subtle floor reflection. Crisp edges on every item.
- Step-by-step animation: the item enters through the doors and settles in place with eased
  motion; a ghost preview shows where the next item goes; the camera smoothly frames each step
  (cinematic mode) or stays free (expert mode).
- Overlays: centre of gravity marker, live axle-load gauges, colour modes (by stop, by type, by
  fragility, by load vs. capacity heat map), free spaces as glowing translucent volumes with their
  dimensions, labels on hover, explode view by stop, X-ray mode.
- Selection: click an item → outline + inspector details + its supporting items highlighted.
- Performance: 60 fps on a mid-range laptop and ≥ 30 fps on a standard tablet with 500 items
  (instancing, level of detail, render on demand).
- Export a shareable image and a short video/GIF of the loading sequence (sales and training).

### Quality gates for the frontend
- Playwright visual regression screenshots of key screens and 3D views (light and dark).
- Accessibility: axe tests with zero serious issues, WCAG 2.2 AA, full keyboard navigation.
- Lighthouse CI: performance ≥ 90, accessibility ≥ 95, best practices ≥ 95.
- The `ui-designer` subagent reviews every UI pull request (consistency with tokens, spacing,
  states, accessibility, motion, polish) before merge.

## 9. Subagents and skills

Project subagents live in `.claude/agents/`. Use them proactively:

- `architect` — design and ADRs before structural changes.
- `domain-expert` — checks logic against `docs/SPECIFICATION_FR.md` (logistics, VDI 2700,
  EN 12195-1, ADR, packaging strength). Must be consulted for every new loading rule.
- `test-engineer` — designs property-based, golden and end-to-end tests.
- `code-reviewer` — reviews every PR diff before merge.
- `security-reviewer` — reviews auth, input handling, dependencies, secrets, privacy.
- `docs-writer` — keeps README, docs and changelog accurate.
- `ui-designer` — senior product designer: visual quality, design system, UX flows,
  accessibility and motion; reviews every UI change against `CLAUDE.md` §8c.

Project skills/commands in `.claude/`: `next-step` (pick the next plan step and run the full
workflow), `update-plan` (tick a step and regenerate the docx), `phase-gate` (prepare the gate report
for the owner), `autopilot` (run `next-step` for one step after another without waiting, until a
hard stop: phase gate, release, paid service, credentials, irreversible action).

## 10. How to communicate with the owner

- The owner works in VS Code and prefers clear, short status updates.
- At the end of each step: what was done, how it was tested, PR link, next step.
- At each phase gate: a short report (`docs/reports/phase-N-gate.md`) with results, open risks and
  the demo instructions; then wait for approval.
- If a requirement is ambiguous, ask one precise question instead of guessing.
