# Phase 0 gate report

| | |
| --- | --- |
| Phase | 0 - Foundation |
| Gate step | P0.19 |
| Report date | 2026-12-02 |
| Verified on | `main` at `d94419f`, plus this gate branch |
| Owner decision | **Approved** on 2026-12-02 (pull request #19 merged by the owner) |

## Summary

Phase 0 delivered the foundation of the Truck Loading Optimizer. No optimizer code exists yet:
the engine, validator, domain and API packages are minimal, tested skeletons. Around them sits
everything the following phases rely on:

- a reproducible monorepo (uv and pnpm workspaces, devcontainer, Docker);
- quality gates in CI (lint, strict types, tests with per-package coverage, architecture
  contracts, end-to-end tests, strict documentation build, requirement traceability);
- security scanning (CodeQL, dependency review, gitleaks, SBOM) and a protected `main`;
- an authorship policy enforced locally and in CI;
- a release process run by the owner;
- the documentation site, published on GitHub Pages: English requirements index, seven ADRs,
  STRIDE threat model, project agents, skills and guard hooks.

All 18 build steps of the phase are done, each delivered as one pull request (#1 to #18) with
green CI.

## Steps and acceptance criteria

Each criterion was re-checked for this report against the repository and GitHub as they are now.

| Step | PR | Acceptance criteria | Evidence | Result |
| --- | --- | --- | --- | --- |
| P0.01 Bootstrap repository and plan | #1 | Byte-identical plan renders; invalid plans rejected; owner-authored initial commit; `main` pushed | `tools/plan/tests` (determinism and validation tests); every commit on `main` has the owner's e-mail (19 commits, 0 AI trailers) | ✅ |
| P0.02 Monorepo skeleton | #2 | `uv sync` and `pnpm install` from a clean clone; tests pass in every package; validator does not import engine | Clean clone in a Linux container (P0.11); `make check`; import-linter contract in CI | ✅ |
| P0.03 Reproducible environment | #3 | `make setup` and `make check` in the devcontainer; `docker compose up` with `/health`; no secret committed | Devcontainer run by the owner (2026-12-01); `docker compose up` on 2026-12-02: `/health` returns `ok`, API runs as user 10001, PostgreSQL healthy; gitleaks clean | ✅ |
| P0.04 Python quality tooling | #4 | ruff, format and mypy `--strict` zero errors; coverage gates 85 / 70 %; missing docstring fails lint | `make check` (ruff, mypy: 0 errors); coverage gate loop in `make test-py`; docstring rule verified once in P0.04 | ✅ |
| P0.05 TypeScript quality tooling | #5 | lint, typecheck, test, e2e pass; missing TSDoc fails lint | `make check-web`; TSDoc rule verified once in P0.05 | ✅ |
| P0.06 Pre-commit and secret scanning | #6 | Co-author trailer rejected; fake secret rejected; `pre-commit run --all-files` passes | `tools/git/tests`; gitleaks blocked a fake token in P0.06; `pre-commit run --all-files` passed on 2026-12-02 | ✅ |
| P0.07 CI workflow | #7 | CI green; authorship check rejects foreign identities and AI trailers; actions SHA-pinned | Green on all 18 PRs; `tools/git/tests` on throw-away repositories; `tools/tests/test_workflows.py` | ✅ |
| P0.08 Protect `main` | #8 | Protection rules visible; direct push rejected | 7 required checks, strict, admins included, linear history, no force pushes; direct push rejected with GH006 in P0.08 | ✅ |
| P0.09 Security workflows | #9 | `security.yml` green with downloadable SBOM; no bot can open PRs or commit | Green on `d94419f`; artifact `sbom-cyclonedx` (36 kB); no `dependabot.yml` (test); Dependabot alerts only | ✅ |
| P0.10 Release workflow | #10 | Release refuses dirty tree or other branch; dry run builds changelog; `release.yml` read-only | `tools/release/tests` (22 tests); dry run in P0.10; permissions test | ✅ (see risk R3) |
| P0.11 Repository hygiene | #11 | Five-command quick start from a clean clone; PR checklist items | Clean clone in a Linux container as a non-root user; `tools/tests/test_repo_hygiene.py` | ✅ |
| P0.12 Documentation site | #12 | Strict build locally and in CI; Pages only after owner approval | Required check `docs`; Pages enabled on 2026-12-01 after approval; site returns HTTP 200 | ✅ |
| P0.13 Requirements index | #13 | Every specification ID exactly once; priority M/S/C and phase 0..3 | `tools/requirements/tests` (37 tests); 172 requirements | ✅ |
| P0.14 Founding ADRs | #14 | ADRs in the navigation; strict build passes | 7 ADRs; `tools/tests/test_adrs.py` | ✅ |
| P0.15 Threat model | #15 | Every STRIDE category covered; every mitigation referenced | 25 threats; `tools/tests/test_threat_model.py` checks references against the index and the plan | ✅ |
| P0.16 Traceability tool | #16 | Finds Python and TypeScript markers; fails on a due M requirement without test; unknown IDs are errors | `tools/traceability/tests` (20 tests, fixture repositories); CI step `Requirement traceability` | ✅ |
| P0.17 Project agents | #17 | Name, description, tools and prompt; reviewers without write tools | `tools/tests/test_agents.py`; 4 read-only reviewers | ✅ |
| P0.18 Skills, permissions and hooks | #18 | Hook blocks `rm -rf /`, force push to `main`, `git reset --hard` on `main`; attribution stays empty | `tools/agent_hooks/tests` (79 tests); `tools/tests/test_agent_settings.py`; the hooks ran live during P0.18 | ✅ |
| P0.19 Phase 0 gate | #19 | All steps done and `main` green; owner approval | This report; `ci`, `security`, `docs` and dependency graph green on `d94419f` | ✅ |

## Quality

| Measure | Value |
| --- | --- |
| Python tests | 403 passed (`make check`, 2026-12-02) |
| Web tests | 3 Vitest tests, 1 Playwright end-to-end test (Chromium) |
| Coverage | domain 100 %, engine 100 %, validator 100 %, API 100 %, tools 97 %; gates 85 % and 70 %. The packages are still skeletons, so these figures are not yet meaningful |
| Type checking | mypy `--strict` and `tsc` strict: 0 errors |
| Architecture contracts | 3 import-linter contracts kept (validator independent of engine, domain base, pure packages) |
| Traceability | Phase 0 has no product requirement due; 0 of 109 must-have requirements have tests yet (expected before Phase 1) |
| Documentation | Strict MkDocs build, published at <https://danezi.github.io/truck-loading-optimizer/> |
| Required checks on `main` | python, web, docker, authorship, dependency review, gitleaks, docs |

## Security status

| Item | Status |
| --- | --- |
| Dependabot alerts | 0 open |
| Secret scanning alerts | 0 open |
| Code scanning (CodeQL) | 1 open alert, fixed in this pull request: the reference prototype loaded three.js from a CDN without an integrity check; SHA-384 integrity hashes added. The alert closes with the next scan of `main` |
| Private vulnerability reporting | Enabled |
| Threat model | 25 threats: 6 mitigations in place, 17 planned with their steps, 2 accepted risks |

## Found and fixed during the gate

- `make step` called `$(MAKE)` recursively. On this Windows machine the `make` on the PATH is
  the one bundled with Atmel AVR Tools (`C:/Program Files (x86)/...`), and the parentheses broke
  the shell: the status changed but the Word plan was not rendered. The target now calls the
  generator directly.
- The CodeQL finding above.

## Demo (about five minutes)

```sh
git clone https://github.com/danezi/truck-loading-optimizer.git
cd truck-loading-optimizer
corepack enable pnpm
make setup
make check          # everything CI runs, about 2 minutes
make docs-serve     # documentation on http://127.0.0.1:8001
docker compose up -d --build && curl http://127.0.0.1:8000/health && docker compose down
make plan           # renders docs/plan/PROJECT_PLAN.docx
```

Or open the published documentation site, the [requirements index](../requirements.md), the
[ADRs](../adr/index.md) and the [threat model](../threat-model.md).

## Open risks and decisions for the owner

| # | Topic | Impact | Recommendation |
| --- | --- | --- | --- |
| R1 | Values from paid standards (VDI 2700, EN 12195-1, EN 12642, ADR tables) come from secondary sources (specification §14.2) | Phase 1 safety rules could rest on unverified numbers | Buy or borrow access to the official texts before P1.11 to P1.15, or accept the secondary-source values explicitly; each rule cites its source |
| R2 | Pure-Python engine (ADR-0006) may miss OP-01 to OP-03 | Performance rework later | Keep ADR-0006; the benchmarks of P1.20 decide on measurements |
| R3 | `release.yml` has never run (it needs a real tag) | First release could fail | After approving the gate, publish `v0.1.0` with `make release-prepare` and `make release` to prove the pipeline; decide whether the GHCR image is public or private |
| R4 | Derived priorities: NF-05 (scalability) and NF-06 (backup) set to **S**, OP-01 to OP-07 and NF-01 to NF-04 to **M** | Changes which requirements gate Phase 2 | Confirm, or tell me to make NF-05 and NF-06 must-haves |
| R5 | Material for MkDocs reaches end of support on 2027-05-05 (ADR-0007) | Documentation tool unmaintained | Migrate to Zensical with an ADR in the first half of 2027 |
| R6 | The project agents exist since P0.17; the Phase 0 pull requests were not reviewed by the `code-reviewer` agent | Less independent review in Phase 0 (all changes were tooling, documentation and tests) | From Phase 1 on, every pull request gets the `code-reviewer` review (and `security-reviewer` / `ui-designer` where relevant), as the `next-step` skill requires |
| R7 | Golden scenarios and OP-04 need real loading cases (specification: 50 real cases) | Optimization quality cannot be proven on synthetic data alone | Start collecting anonymised real loads (dimensions, weights, vehicle, stops) early in Phase 1 |
| R8 | The local `make` is the Atmel AVR toolchain's make | Surprising behaviour on this machine | Prefer the devcontainer or WSL2, or install GNU make for Windows |

## Next phase

Phase 1 (MVP pilot, 49 steps) starts with the domain model:

1. **P1.01** Units, geometry and core value types (OP-05).
2. **P1.02** Vehicles (FL-01 to FL-07).
3. **P1.03** Articles and load units (MA-01 to MA-07).
4. **P1.04** Load lists, stops and priorities.
5. **P1.05** Load plans, violations and reasons (CA-06, OP-06, QL-03).

The engine, the validator and the physics checks follow, then the API, the web app with the 3D
simulation and the documents. From the first step that delivers a must-have requirement, the
traceability gate requires its tests.

To prepare as the owner: the decisions R1, R3, R4 and R7 above.

## Approval

- [x] The owner approves the Phase 0 gate (date: 2026-12-02). Then P0.19 is marked done with this
  pull request's number, the pull request is merged and Phase 1 starts.
