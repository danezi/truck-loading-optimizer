# Security policy

TLO produces load plans that people act on, so safety and security defects are treated with
the highest priority.

## Reporting a vulnerability

**Do not open a public issue, discussion or pull request for a vulnerability.**

Report it privately through GitHub:
[Security → Report a vulnerability](https://github.com/danezi/truck-loading-optimizer/security/advisories/new).
Only the owner can read the report. Please include:

- what is affected (component, version or commit) and the impact you expect;
- steps or a minimal input to reproduce it;
- whether the issue is already known to others.

You will get an acknowledgement within **7 days** and an assessment within **30 days**. Fixes are
released as soon as they are ready; you will be credited in the advisory unless you prefer
otherwise. Please give us reasonable time to fix the issue before disclosing it.

## What counts

Besides classic vulnerabilities (injection, authentication, secrets, dependencies), the
following are security issues for this project, because a wrong plan can hurt people:

- a load plan shown as valid that violates a hard constraint (overload, axle load, stacking,
  dangerous-goods segregation, ...), or a way to bypass the independent validator;
- input that makes the optimizer or the API crash, hang or exhaust resources;
- exposure of personal data (GDPR).

## Supported versions

Until the first stable release, only the latest commit on `main` and the latest release receive
security fixes.

## How the project protects itself

- Secret scanning with gitleaks in pre-commit and CI; no secrets in the repository (`.env`).
- CodeQL analysis, dependency review on every pull request and Dependabot security alerts.
- Every GitHub Action pinned to a commit SHA, minimal workflow permissions.
- A CycloneDX SBOM for every build and provenance attestations on release images.
- Protected `main`: pull request and green CI required, no force pushes.
