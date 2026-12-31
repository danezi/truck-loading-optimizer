---
status: accepted
date: 2026-12-31
---

# 0077 Penetration test: a time-boxed grey-box test by an EU firm with certified testers, chosen from three quotes, after a free self-test; a bug bounty only after launch

## Context and Problem Statement

SE-03 asks for annual penetration tests, vulnerability management and secure development. Plan
step P2.70 needs an external penetration test of the deployed product, with no open critical or
high finding, before the customer IT acceptance (P2.71) and the Phase 2 gate. **Who tests, how,
and at what cost?**

Plan step P2.17 is an owner decision about a paid service. The owner delegated it on 2026-12-29
("choose yourself, always the best option"). This ADR is decided on that standing instruction and
is reversible. It sets the kind of provider, the scope, the selection criteria and the budget
range. **No contract is signed and nothing is paid without the owner.**

## Decision Drivers

- **Credibility for customers.** Logistics customers' IT departments ask for a report from an
  independent firm, with named and certified testers and a retest.
- **Coverage of our real attack surface.** This covers:
  - the web app and the public API v1;
  - single sign-on (SAML and OIDC) and API keys;
  - webhooks and connectors (outbound calls, T32, T40);
  - file imports, and the AI and vision routes (T12, T14, T38);
  - the tenant, site and customer separation (T36);
  - the deployment of ADR-0076 (T41 to T44).
- **Value for money.** A small team cannot pay for days spent finding issues that free tools
  find. Free self-testing goes first.
- **Privacy (PD-03).** The testers work on a staging environment with synthetic data, under a
  confidentiality and data processing agreement. No customer data is used.
- **EU.** A provider in the EU, under EU law, is preferred for the report and any data it sees.
- **Repeatability (SE-03).** The test is repeated each year and after major changes.

## Considered Options

1. **A specialised EU penetration-testing firm, grey-box, time-boxed.**
   - Testers hold a recognised certification (for example BSI-certified IS penetration tester,
     OSCP or OSWE, or CREST).
   - Methods: OWASP Web Security Testing Guide (WSTG), OWASP ASVS 5.0 level 2 and OWASP API
     Security Top 10.
   - Test accounts in two tenants, the source code on request (under the confidentiality
     agreement), and one retest included.
2. **A crowdsourced bug bounty platform in the EU** (for example YesWeHack or Intigriti).
   Continuous testing by many researchers, paid per finding plus a platform fee. Strong once the
   product is live, but it gives no single scoped report for an acceptance, and its cost is hard
   to predict.
3. **An individual freelance tester.** Cheaper, but customers' IT departments accept such a
   report less readily, and there is no retest guarantee or professional liability insurance in
   most cases.
4. **Self-testing only** (OWASP ZAP, our own ASVS review). Free, but not independent: it does
   not meet SE-03 or P2.70.

### Cost estimate

| Option | Effort | Cost (excluding VAT) | Notes |
|---|---|---|---|
| 1 EU firm, grey-box | 6 to 10 tester days plus 1 to 2 days of retest | about 7,700 to 19,000 euros | 7 to 12 days at about 1,100 to 1,600 euros a day |
| 2 Bug bounty platform | continuous | a platform fee in the order of several thousand euros a year, plus bounties | after launch |
| 3 Freelancer | 5 to 8 days | about 4,000 to 9,000 euros | weaker report for customers |
| 4 Self-test | our time | none | a preparation, not a replacement |

These are orders of magnitude from typical market rates, not quotes. The quotes of the chosen
firms replace them.

## Decision Outcome

Chosen option: "**option 1, a time-boxed grey-box test by an EU firm with certified testers,
chosen from three quotes, after a free self-test (option 4)**". A bug bounty (option 2) is
considered after launch.

1. **Self-test first (free, no account).** Before the paid test, we:
   - run an OWASP ZAP baseline scan (passive) and a ZAP API scan from the OpenAPI schema
     (active), both against staging only, with the ZAP image pinned by digest and a job that
     holds no secrets (T06, T23);
   - review the API against OWASP ASVS 5.0 level 2 and the OWASP API Security Top 10, with each
     open item recorded;
   - check that every threat-model row marked "in place" has its test, and record the result in
     the P2.70 self-test report.

   This runs in P2.70 before the external test starts. ZAP is a free, open-source tool (Apache
   2.0).
2. **Test environment.** The test runs on the staging environment of ADR-0076, which:
   - is deployed from the same OpenTofu modules, manifests and release images (by digest) as
     production, with `TLO_ENV=production` and the production configuration, and stays on for
     the whole test window;
   - has its own secrets (database passwords, `TLO_WEBHOOK_SIGNING_KEY`, `TLO_OIDC_SECRET_KEY`),
     never production's, rotated after the test;
   - holds synthetic data from our generator only, never a production snapshot or backup
     (PD-03);
   - sends AI and vision requests to the self-hosted model only, never with a production
     provider key (T14, T17).
3. **Scope of the external test** (statement of work), most important first:
   - plan integrity: a plan altered by the client, or a split or variant accepted without
     re-validation, must never be shown as valid (T04);
   - tenant isolation, site and role access and customer separation (T11, T21, T36);
   - authentication and session handling, lockout abuse, SAML and OIDC single sign-on (T01, T02,
     T34, T35), API keys and their scopes, idempotency replay (T19);
   - file imports, including zip bombs and size limits (T08, T18);
   - webhooks, connectors and outbound calls (SSRF, T32, T40), against hosts the testers control
     only;
   - the AI and vision routes, including prompt injection (T22), and the vision worker and model
     server reached directly instead of through the API (T38);
   - shared links (T16), PDF markup injection (T28), XSS, the content security policy and the
     service worker cache (T29, T31), audit trail and roles (T09, T27), documentation
     endpoints in production mode (T26);
   - a configuration review of the cloud account and the cluster (T41 to T44), see item 5.

   Out of scope: denial-of-service load (logic checks at low volume such as limits, quotas and
   lockout stay in scope), social engineering, third-party systems (customers' identity
   providers, the AI provider, the hosting provider's own infrastructure, webhook and connector
   targets) and the CI/CD pipeline, which is covered by the supply-chain controls of T06 and
   T23.
4. **Tester accounts.**
   - One named account per tester, sent out of band, expiring at the end of the test window; API
     keys expire then too.
   - Accounts in two tenants and in two customers of one tenant (T36), with a tenant-wide
     administrator in each to test escalation.
   - SAML and OIDC against a test identity provider that we own. An identity provider controlled
     by the testers may be configured only in a tenant they administer.
   - At the end, every account, key, webhook, single sign-on setting and uploaded file is
     removed, checked against a cleanup list and the audit trail.
5. **Configuration review access** (T41, T42).
   - A time-limited, read-only role bound to MFA on the staging project. No write rights, no
     Secret Manager read and no `get secrets` in the Kubernetes RBAC.
   - Production and backup projects are reviewed from exported configuration only (OpenTofu
     code, manifests, IAM and policy dumps), never with live access. This covers the
     production-only parts of T41 and T42 (IAM, audit trail, object lock, Kubernetes API
     exposure); the report states which parts were seen live and which from exports.
   - Source code, if the repository is private by then, is shared read-only and time-limited
     under the confidentiality agreement.
6. **Selection.** We send an NDA first, then the detailed statement of work to three EU firms
   for quotes on the same scope. The firm is chosen on:
   - named certified testers, and no conflict of interest;
   - methods (WSTG, ASVS level 2, API Top 10);
   - one retest included;
   - a sample report;
   - professional liability insurance;
   - a data processing and confidentiality agreement: encrypted storage, no subcontracting
     without our approval, deletion of the report and working data 90 days after the retest
     with written confirmation;
   - price.

   The owner signs.
7. **Rules of engagement.**
   - A written authorisation signed by the owner, with the test window, the testers' source
     addresses and a named contact and emergency contact on both sides. Our ingress limits and
     the provider's abuse protection are told about these addresses.
   - The hosting provider's acceptable-use policy is checked for penetration tests beforehand.
   - Test accounts and synthetic data only; production is never attacked live (item 5).
   - No persistence or backdoor; the test stops at once on request or when an unexpected system
     is reached.
   - Critical findings are reported at once.
   - Findings travel only through an encrypted channel agreed in the contract (the firm's portal
     or age/PGP with keys checked by phone).
8. **Severity and fixes.**
   - Severity by CVSS 4.0 with environmental scoring. Any cross-tenant or cross-customer access,
     authentication or single sign-on bypass, or a plan wrongly shown as valid is at least high,
     whatever the score.
   - Critical and high findings are fixed, test first, before P2.70 is marked done; the retest
     covers all of them and states which medium findings it checked.
   - Medium findings are fixed within 90 days, low ones in a later release, under the P2.67
     policy. An accepted finding gets a threat-model row with the owner's decision.
9. **Confidentiality of the results.** The repository is public, so:
   - the full report and the retest letter stay outside the repository, in the owner's encrypted
     storage;
   - the repository gets only a redacted attestation: firm, date, scope, methods, counts by
     severity and the retest statement, with no titles of open findings;
   - findings are tracked in private GitHub security advisories, not public issues; fix commits
     and pull requests carry neutral titles, and their regression tests become public only once
     the fix is deployed;
   - the summary can be shown to customers under a confidentiality agreement.
10. **Every year and after major changes** (SE-03). A major change is a new authentication
    method, a new entry point or connector, a new hosting provider, or a change to the tenant or
    customer model. The next due date is kept in the vulnerability management calendar of P2.67.
    A different firm is considered every few years. A bug bounty on an EU platform is
    reconsidered after the first paying customers, and only with a safe-harbour policy and
    updated data processing agreements, because it would test production with real data.

### Consequences

- Good:
  - an independent report that customers' IT departments accept;
  - free tools remove the trivial findings first, so the paid days go to the hard parts;
  - an EU provider under a data processing agreement.
- Bad: it is the largest single external cost of Phase 2, and it needs the deployment of
  ADR-0076 first. Without the owner's account and budget, P2.70 cannot be finished, and the
  Phase 2 gate reports this.
- Neutral: the self-test adds ZAP scans and an ASVS checklist to P2.70.

### Confirmation

- Decided on the owner's standing instruction of 2026-12-29 and reversible, at the latest at the
  Phase 2 gate. Signing the contract remains the owner's decision (CLAUDE.md §6.1).
- P2.70:
  - the ZAP report and the ASVS checklist;
  - the redacted attestation of the external report, with no open critical or high finding
    after the retest;
  - a regression test for every fixed finding;
  - the cleanup list of tester accounts, keys and settings, checked against the audit trail.
- P2.67: the yearly repeat and the "major change" trigger are in the vulnerability management
  policy.
- Threat model row T45 covers the test engagement itself.
- The Phase 2 gate report states the test date, the provider and the open findings by
  severity.

## What the owner still has to do

- Approve the budget range and sign the contract with the chosen firm after the three quotes.
- Approve the staging environment of ADR-0076 (P2.65), which the test needs.
- Sign the written test authorisation and keep the full report in encrypted storage.

## More Information

- OWASP Web Security Testing Guide, OWASP ASVS 5.0 level 2, OWASP API Security Top 10 (2023),
  OWASP ZAP.
- BSI: certification of IS penetration testers; CREST; OffSec OSCP and OSWE.
- Related:
  - [ADR-0076](0076-eu-hosting-provider.md) (staging and production deployment);
  - [threat model](../threat-model.md).
- Plan steps: P2.65 (deployment), P2.67 (vulnerability management), P2.70 (penetration test and
  fixes), P2.71 (customer IT acceptance).
