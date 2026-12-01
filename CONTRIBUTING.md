# Contributing

Thank you for your interest in the Truck Loading Optimizer.

## How you can help

This is a proprietary project with a single author (see [LICENSE](LICENSE)). **Pull requests from
outside the project are not accepted**: every commit must carry the owner's identity, and CI
rejects any other author or committer. You are welcome to:

- report a bug or propose a feature with the [issue templates](.github/ISSUE_TEMPLATE);
- report a gap or an error in a requirement of the [specification](docs/SPECIFICATION_FR.md)
  with the *Requirement* template;
- report a vulnerability **privately**, as described in [SECURITY.md](SECURITY.md). Never open a
  public issue for a vulnerability.

Please follow the [code of conduct](CODE_OF_CONDUCT.md) in all project spaces.

## How the owner works

The rules live in [CLAUDE.md](CLAUDE.md) and the details in the
[development guide](docs/development.md). In short:

1. **One plan step, one branch, one pull request.** Branches are named
   `feat/<step-id>-<slug>`, `fix/...`, `docs/...` or `chore/...`. The step's status in
   [docs/plan/plan.yaml](docs/plan/plan.yaml) is set to `in_progress` when work starts and to
   `done` (with date and PR number) in the same pull request, then `make plan` renders the
   Word plan.
2. **Conventional Commits** in English, imperative mood, with the why in the body:
   `feat:`, `fix:`, `test:`, `docs:`, `ci:`, `refactor:`, `chore:`. The changelog is generated
   from them.
3. **Tests first for bugs.** Every hard loading constraint has property-based tests; tests that
   cover a requirement carry `@pytest.mark.req("EM-03")` or `describe("[EM-03] ...")`.
4. **`make check` passes locally** before pushing; it is exactly what CI runs.
5. **Documentation is part of done:** docstrings with units and requirement IDs, and the
   relevant pages under `docs/` updated.
6. **Merge** with squash after CI is green and the review findings are fixed or answered.
   `main` is protected: no direct or force pushes, hooks are never bypassed.

## Safety rules for code changes

- The validator (`packages/validator`) never imports the engine (`packages/engine`).
- Engine and validator are pure: no I/O, no global state, all randomness through a seeded RNG.
- Units: lengths in cm, masses in kg, forces in N internally; convert only at the boundary.
- A change of stack, of a public interface or of a safety rule needs an ADR in `docs/adr/`.
- No secrets in the repository: configuration comes from `.env` (see `.env.example`).
