---
name: update-plan
description: Change the status of a step in docs/plan/plan.yaml (todo, in_progress, or done with PR number and date), regenerate the Word plan and the traceability page, and commit the result.
---

# Update the project plan

`docs/plan/plan.yaml` is the single source of truth for the plan (`CLAUDE.md` section 5).

## Steps

1. Decide the change:
   - work starts: `in_progress`;
   - work finished, all acceptance criteria met and CI green: `done` with the pull request
     number (the date defaults to today);
   - work abandoned or split: back to `todo`.
2. Apply it with the tested helper, never by hand:

   ```sh
   make step STEP=P1.04 STATUS=in_progress
   make step STEP=P1.04 STATUS=done PR=42
   ```

   `make step` runs `tools/plan/set_status.py` and then `make plan`, which validates the whole
   plan and renders `docs/plan/PROJECT_PLAN.docx` deterministically.
3. Run `make traceability`: a finished step can make must-have requirements due, and the gate
   fails if one of them has no test.
4. Commit on the step's branch:

   ```sh
   git add docs/plan docs/traceability.md
   git commit -m "docs: mark plan step P1.04 done" -m "<why, one line> (PR #42)."
   ```

## Rules

- Never mark a step done if tests fail or acceptance criteria are not met; split the step
  instead (add a new step to `plan.yaml` with its own ID, dependencies and criteria).
- The status commit goes into the same pull request as the work.
- Run `make plan` after any other edit of `plan.yaml` too; `make check` fails when the committed
  docx is out of date.
