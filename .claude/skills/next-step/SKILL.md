---
name: next-step
description: Pick the next step of docs/plan/plan.yaml whose dependencies are done and run the full workflow for it - branch, plan status, implementation with tests, reviews, make check, pull request, green CI, squash merge and a short report to the owner.
---

# Next plan step

Run one plan step from start to finish, following `CLAUDE.md` sections 5 and 6.

## 1. Choose

1. Read `docs/plan/plan.yaml`. The next step is the first step in file order with
   `status: todo` whose `depends_on` steps are all `done`. If a step is `in_progress`, finish it
   first.
2. If the next step is a phase gate (title starts with "Prepare the Phase"), use the
   `phase-gate` skill instead.
3. Read the step's description, deliverables, acceptance criteria and requirement IDs, and the
   requirements in `docs/requirements.md`. If anything is ambiguous, ask the owner one precise
   question before writing code.

## 2. Start

```sh
git switch main && git pull --ff-only
git switch -c feat/<step-id>-<slug>          # fix/, docs/ or chore/ when more fitting
make step STEP=<step-id> STATUS=in_progress   # also renders the Word plan
make traceability
git add docs/plan docs/traceability.md
git commit -m "docs: start plan step <step-id>" -m "Mark <title> as in progress."
```

## 3. Build

- Structural change, new interface or safety rule: ask the `architect` agent for the design and
  the ADR first.
- New or changed loading rule: consult the `domain-expert` agent before and after implementing.
- Tests first for bugs; the `test-engineer` agent designs property-based and golden tests. Every
  test that covers a requirement carries its marker.
- Engine and validator rules are implemented independently (ADR-0004).
- Update the documentation in the same branch (`docs-writer` agent).

## 4. Verify

1. `make check` must pass (it is what CI runs).
2. Write the diff to a scratch file (`git diff main...HEAD`) and ask the `code-reviewer` agent to
   review it; also the `security-reviewer` for input handling, authentication, dependencies, CI
   or personal data, and the `ui-designer` for UI changes. Fix or answer every finding.

## 5. Deliver

1. Push the branch and open the pull request with the template (`gh pr create`): title in
   Conventional Commit form, body with context, changes, tests, requirement IDs and plan step.
2. `make step STEP=<step-id> STATUS=done PR=<number>`, `make traceability`, commit
   `docs: mark plan step <step-id> done`, push.
3. Wait for CI: `gh pr checks <number> --watch`. Never merge with a failing or pending check.
4. `gh pr merge <number> --squash`, switch to `main`, pull, delete the branch.

## 6. Report to the owner

Five short lines: what was done, how it was tested, PR link, plan progress (done / total), next
step. Stop at phase gates and before irreversible or paid actions.

## Never

- Add `Co-Authored-By`, tool or AI attribution anywhere; change the git identity; use
  `--no-verify`; force-push; push to `main` directly.
- Mark a step done while tests fail or acceptance criteria are unmet; split the step instead.
