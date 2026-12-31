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
   - Methods: OWASP Web Security Testing Guide (WSTG), OWASP ASVS level 2 and OWASP API Security
     Top 10.
   - Test accounts in two tenants, the source code on request, and one retest included.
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
| 1 EU firm, grey-box | 6 to 10 tester days plus 1 to 2 days of retest | about 8,000 to 18,000 euros | day rates of about 1,100 to 1,600 euros |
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
   - run an OWASP ZAP baseline scan of the staging environment and fix its findings;
   - review the API against OWASP ASVS level 2 and the OWASP API Security Top 10, with each
     open item recorded;
   - check that every threat-model row marked "in place" has its test.

   This runs in P2.70 before the external test starts. ZAP is a free, open-source tool (Apache
   2.0).
2. **Scope of the external test** (statement of work):
   - the web app and API v1 on the staging environment of ADR-0076, with synthetic data;
   - authentication and session handling, SAML and OIDC single sign-on, API keys and their
     scopes;
   - tenant, site and customer separation (T36), and the roles;
   - file imports, webhooks, connectors and outbound calls (SSRF, T32, T40);
   - the AI and vision routes (T14, T38);
   - a configuration review of the Kubernetes deployment and the cloud account (T41 to T44).

   Out of scope: denial-of-service load and social engineering.
3. **Selection.** We ask three EU firms for quotes on the same statement of work. The firm is
   chosen on:
   - named certified testers;
   - methods (WSTG, ASVS level 2, API Top 10);
   - one retest included;
   - a sample report;
   - professional liability insurance;
   - a data processing and confidentiality agreement;
   - price.

   The owner signs.
4. **Rules of engagement.**
   - A written test window, test accounts only, and a named contact on both sides.
   - Synthetic data only.
   - Production stays out of scope unless the owner agrees in writing.
   - Findings are sent encrypted and are never published.
   - Critical findings are reported at once.
5. **After the report.** Critical and high findings are fixed, test first, and retested before
   P2.70 is marked done. Medium findings get a dated plan. The report summary, without exploit
   details, can be shown to customers under a confidentiality agreement.
6. **Every year and after major changes** (SE-03): the test is repeated. A bug bounty on an EU
   platform is reconsidered after the first paying customers.

### Consequences

- Good:
  - an independent report that customers' IT departments accept;
  - free tools remove the trivial findings first, so the paid days go to the hard parts;
  - an EU provider under a data processing agreement.
- Bad: it is the largest single external cost of Phase 2, and it needs the deployment of
  ADR-0076 first. Without the owner's account and budget, P2.70 cannot be finished, and the
  Phase 2 gate reports this.
- Neutral: the self-test adds a ZAP scan and an ASVS checklist to P2.70.

### Confirmation

- Decided on the owner's standing instruction of 2026-12-29 and reversible, at the latest at the
  Phase 2 gate. Signing the contract remains the owner's decision (CLAUDE.md §6.1).
- P2.70:
  - the ZAP report and the ASVS checklist;
  - the external report with no open critical or high finding after the retest;
  - a regression test for every fixed finding.
- The Phase 2 gate report states the test date, the provider and the open findings by
  severity.

## What the owner still has to do

- Approve the budget range and sign the contract with the chosen firm after the three quotes.
- Approve the staging environment of ADR-0076 (P2.65), which the test needs.

## More Information

- OWASP Web Security Testing Guide, OWASP ASVS 4.0 level 2, OWASP API Security Top 10 (2023),
  OWASP ZAP.
- BSI: certification of IS penetration testers; CREST; OffSec OSCP and OSWE.
- Related:
  - [ADR-0076](0076-eu-hosting-provider.md) (staging and production deployment);
  - [threat model](../threat-model.md).
- Plan steps: P2.65 (deployment), P2.67 (vulnerability management), P2.70 (penetration test and
  fixes), P2.71 (customer IT acceptance).
