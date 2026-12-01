---
name: phase-gate
description: Prepare the gate at the end of a phase - verify every acceptance criterion of the phase, write docs/reports/phase-N-gate.md with results, open risks and demo instructions, open the pull request, then stop and wait for the owner's approval.
---

# Phase gate

The last step of every phase ("Prepare the Phase N gate"). The owner decides whether the project
moves on (`CLAUDE.md` section 10).

## 1. Verify

1. Every other step of the phase is `done` in `docs/plan/plan.yaml`, with date and PR.
2. For each step, re-check every acceptance criterion against the repository as it is now (not
   from memory): run the commands, open the files, look at CI. Record the evidence (command and
   result, file, link).
3. `make check` passes locally; on `main`, the latest `ci`, `security` and `docs` runs are green
   (`gh run list --branch main`).
4. `make trace-check` passes: every must-have requirement of the phase has a test.
5. Review `docs/threat-model.md` and the ADRs for changes during the phase.

## 2. Report

Write `docs/reports/phase-N-gate.md` and add it to `mkdocs.yml`:

- **Summary:** what the phase delivered, in a few sentences.
- **Steps:** table with step, PR, result of the acceptance check and evidence.
- **Quality:** test counts, coverage per package, traceability, CI and security status.
- **Demo:** commands to try the result in under five minutes.
- **Open risks and decisions for the owner:** each with impact and a recommendation.
- **Next phase:** the first steps and anything the owner must prepare (accounts, data, budget).

## 3. Deliver and stop

1. Branch `docs/phase-N-gate`, set the gate step `in_progress`, commit the report, run
   `make check`, open the pull request and wait for green CI.
2. Send the owner a short summary with the link to the report and the pull request.
3. **Stop.** Do not start the next phase. The gate step is marked `done` (with the PR number) and
   merged only after the owner approves; record the approval date in the report.
