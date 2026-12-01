<!-- Title: a Conventional Commit, e.g. "feat: compute axle loads". English, no signature. -->

## Context

<!-- Why is this change needed? Link the plan step and the issue, if any. -->

Plan step: <!-- e.g. P1.04 -->
Requirement IDs: <!-- e.g. EM-03, RE-01, or "none" -->

## What changed

-

## How it was tested

<!-- Commands run, new tests, manual checks. Add screenshots (light and dark) for UI changes. -->

## Checklist

- [ ] **Tests:** added or updated; `make check` passes locally
- [ ] **Plan updated:** step status, `completed_on` and PR number set in `docs/plan/plan.yaml`, `make plan` run
- [ ] **Requirement IDs:** listed above and carried by the tests (`@pytest.mark.req(...)` / `describe("[XX-NN] ...")`), `make traceability` run
- [ ] **Docs:** docstrings, `docs/` pages and README updated; ADR added for a stack, interface or safety-rule change
- [ ] **Safety:** no hard constraint weakened; the validator still does not import the engine
- [ ] **Security and privacy:** no secrets, no new personal data without a reason
- [ ] **Authorship:** commits by the owner only, no co-author or tool trailers
