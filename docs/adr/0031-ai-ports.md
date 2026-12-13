---
status: accepted
date: 2026-12-13
---

# 0031 AI behind ports: proposals only, a strict function schema, forms always available

## Context and Problem Statement

The specification plans a conversational assistant (§7.2, AS-01 to AS-06) and photo
measurement (§7.1, VI-01 to VI-07). The real adapters come in Phase 2 (P2.04, P2.05). Plan
step P1.31 defines what the API asks of an AI before any provider is chosen. Three things must
hold. The product works fully without AI (AS-06). Users know what comes from an AI (IA-03, EU
AI Act art. 50). An AI never decides a load plan (CLAUDE.md 2.6).

## Decision Drivers

- AI is an assistant, never the decision maker: it proposes data, the user confirms, the engine
  computes and the validator checks.
- Degraded mode: AI off, failing or slow must leave every action possible through forms.
- Transparency: AI output is marked, and AI measurements stay flagged as estimates.
- Privacy (threat T14): a provider gets only what it needs.
- Provider independence: no provider SDK in the API before the provider choice (P2.04).

## Considered Options

- Ports (protocols) in the API with a strict function schema and fakes; adapters later
- Pick a provider now and call its SDK from the routes
- Postpone all AI interfaces to Phase 2

### Pros and cons of the rejected options

- **A provider SDK now.** Good, because it shows real answers early. Bad, because it ties the
  API to one provider before the choice of an EU provider under a processing agreement (T14),
  and it makes tests depend on a network.
- **Postpone.** Good, because there is less code now. Bad, because the forms and the data model
  (estimated values, the AI notice) would be shaped without the assistant in mind, and AS-06
  would not be tested before the assistant exists.

## Decision Outcome

Chosen option: "ports in the API with a strict function schema and fakes".

- **Ports** (`tlo_api.ai.ports`):
  - `AssistantPort.reply(text, language)` gives proposed function calls (raw names and
    arguments) and follow-up questions.
  - `VisionPort.measure(image)` gives a bounding box in cm with a confidence score and the
    measuring level (N1 to N3).
  - Only the sentence and language, or the image, go to a port: no tenant, user, site or
    stored record.
  - `Disabled` stands in for both when AI is off.
  - Every call runs on threads of its own, never on the pool the form routes use, with a time
    limit (`TLO_AI_TIMEOUT_S`, below the request timeout; threat T19).
  - At most `TLO_AI_MAX_CONCURRENT` calls run at once. A call that timed out keeps its slot
    until the provider returns, so a hung provider fills the slots and further calls are
    refused at once instead of piling up threads (T17).
  - A refusal, an error, a full guard or a timeout becomes `ai_unavailable` (503); only its
    kind is logged, never a message (T13). The forms keep working.
- **Switch.** AI is used only when `TLO_AI_ENABLED` is true *and* an adapter is given to
  `create_app`. Otherwise both ports are `Disabled` and `GET /v1/ai/status` tells the interface
  to show the forms only. AI is off by default. `vision` stays false until the API serves
  photo measurement (P2.05).
- **Function schema** (`tlo_api.ai.functions`, a draft for P2.04):
  - The functions are `add_items`, `update_item`, `remove_item`, `set_vehicle`,
    `set_constraint`, `explain_unplaced` and `what_fits`.
  - Each has closed Pydantic arguments built on the domain types, and names its form route.
    A test checks that every form route exists in the API, so no action exists only through
    the assistant (AS-06).
  - A call with an unknown name, an unknown field or a wrong type is refused (numbers, texts
    and flags of the domain types are not converted). The refusal gives the error type and the
    field path. Names the model chose (an unknown function or field) are replaced, so injected
    text never comes back as if the system wrote it.
  - "Nothing on top" and "this side up" can only be *set* by the assistant. Removing them
    relaxes a hard constraint, which only a person does, in the form.
  - At most 20 calls per answer are checked. More calls, or a cut message, are reported
    (`<overflow>`, `truncated`), never dropped silently.
  - `tool_definitions()` gives provider-neutral JSON schemas for the adapter.
- **Proposals, not actions.** `POST /v1/assistant/messages` answers the validated actions,
  each with `requires_confirmation`, plus the refused calls and the questions. It applies
  nothing: the user confirms an action in its form, where the usual validation and
  authorisation apply (AS-02, threat T22).
- **Transparency** (IA-03):
  - Every assistant answer has `ai_generated: true`, the model name and a notice.
  - A line proposed by the assistant has its sizes and weight marked `estimated`, whatever the
    model claims. `ai_estimated` lists the AI values, fragility and contents categories
    included (they change the stacking and compatibility rules).
  - The message, the questions and the text arguments are model text: the interface shows
    them as plain text, marked as AI output.
  - A photo measurement becomes a draft line with `estimated` dimensions. Below a confidence
    of 0.8 (a draft value, to be set per level in P2.05) it needs a person's check (VI-01).
  - Estimated values stay flagged on the plan (DM-02).
- **Fakes** (`tlo_api.ai.fakes`): a scripted assistant and a fixed-size vision port, for tests
  and demos. They have no network access.

### Consequences

- Good, because the acceptance test runs the whole workflow with AI off, using ports that fail
  if called.
- Good, because the provider is chosen later behind an interface that is already tested.
- Bad, because the function schema is a draft: P2.04 may change it (an ADR update then).
- Bad, because a timed-out provider call keeps its thread and slot until it returns (a thread
  cannot be stopped); the adapter must set network timeouts shorter than `TLO_AI_TIMEOUT_S`.
- Bad, because with a real provider a user could run up its cost: P2.04 adds a rate limit
  per account and a quota per tenant.

## More Information

Requirements AS-06, IA-03 (also AS-02, AS-03, VI-01, DM-02). Modules `tlo_api.ai.ports`,
`tlo_api.ai.functions`, `tlo_api.ai.vision`, `tlo_api.ai.fakes`, `tlo_api.ai.routes`. Threats
T14, T19 and T22. Page: [AI assistant and vision](../ai.md).
