# AI assistant and vision

TLO can use AI in two places: a **conversational assistant** that turns a sentence into actions
(specification §7.2), and **photo measurement** of items (§7.1). Both are optional. AI only
*proposes* data: the user confirms every proposal, the engine computes the plan and the
independent validator checks it. AI never computes or approves a load plan.

Phase 1 defines the interfaces (ports) and test fakes ([ADR-0031](adr/0031-ai-ports.md)). The
real adapters come in Phase 2: the language-model assistant in P2.04, vision levels N1 and N2
in P2.05. Vision is measured by our own vision worker with classical geometry, without a provider
([ADR-0073](adr/0073-vision-measurement-approach.md)): a printed ArUco marker gives the scale
for N1, a depth scan imported as a file or WebXR depth on Android gives N2; the 200-parcel
acceptance follows [the reference-parcel protocol](vision-reference-parcels.md).

## Degraded mode: everything works without AI

AI is **off by default**. It is on only when `TLO_AI_ENABLED=true` and an adapter is
configured. AI calls run on threads of their own, at most `TLO_AI_MAX_CONCURRENT` at once, so a
hanging provider cannot slow the forms. When AI is off, busy, failing or slower than
`TLO_AI_TIMEOUT_S`:

- `GET /v1/ai/status` answers `assistant: false`, so the interface shows the forms only
  (`vision` stays false until photo measurement is served, P2.05);
- `POST /v1/assistant/messages` answers 503 with the code `ai_unavailable`;
- every other route works as usual. A test runs the whole workflow with AI off, using ports
  that fail if they are called (AS-06).

## Assistant functions

The assistant may only propose calls to these functions. Each one has a form that does the
same without AI:

| Function | What it proposes | Form route |
| --- | --- | --- |
| `add_items` | Add items to the load list | `POST /v1/load-lists/complete` |
| `update_item` | Change the quantity, size, weight or stop of an item | `PUT /v1/load-lists/{list_id}` |
| `remove_item` | Remove an item | `PUT /v1/load-lists/{list_id}` |
| `set_vehicle` | Choose the vehicle to plan with | `POST /v1/plans` |
| `set_constraint` | Position wish, priority, "nothing on top" or "this side up" | `PUT /v1/load-lists/{list_id}` |
| `explain_unplaced` | Why items of a plan are not loaded | `GET /v1/plans/{plan_id}` |
| `what_fits` | Which items still fit into a plan | `POST /v1/plans/{plan_id}/what-fits` |

The API checks every proposed call against a strict schema. A call with an unknown function, an
unknown field or a wrong value is refused and listed in `rejected`, with the error type and
the field path; names the model invented are replaced, so injected text never comes back. The
assistant may set "nothing on top" and "this side up" but never remove them: relaxing a safety
rule is done by a person, in the form. Valid calls come back as `actions` with
`requires_confirmation: true`. Nothing is applied until the user confirms the action in its
form. At most 20 calls per answer are checked; more are reported as `<overflow>`, and a cut
message or question list sets `truncated`.

## Transparency

- Every assistant answer carries `ai_generated: true`, the model name and a notice telling the
  user to check every value (IA-03).
- Sizes and weights proposed by the assistant or measured on a photo are marked `estimated`,
  whatever the model claims. `ai_estimated` names the AI values, fragility and contents
  categories included.
- The message, the questions and text arguments are model text: the interface shows them as
  plain text, marked as AI output. Estimated values stay flagged
  on the plan until a person replaces them (DM-02).
- A photo measurement with a confidence below 0.8 needs a person's check before it is used
  (VI-01). This is a draft threshold; each vision level gets its own once tested.

## Privacy

A port receives only the user's sentence and language, or the photo. It never gets the tenant,
the user, the site or stored records (threat T14). The sentence is still user text: the
interface asks users not to type personal data. Providers are chosen in Phase 2 with processing
in the EU, under a data processing agreement without retention or training on the data.
[ADR-0072](adr/0072-language-model-and-speech-providers.md) chooses the Mistral model family behind
an OpenAI-compatible adapter: open weights hosted by us for development and the corpus evaluation
(free, nothing leaves our machines), and Mistral's EU endpoint or self-hosting in the EU in
production, switched on only by the owner. It also limits what is sent (a capped conversation
history, voice clips of at most 15 s kept in memory only).

## Writing an adapter

An adapter implements `AssistantPort.reply(text, language)` or `VisionPort.measure(image)` from
`tlo_api.ai.ports`, and is passed to `create_app(assistant=..., vision=...)`. Give the
provider's own network calls a timeout shorter than `TLO_AI_TIMEOUT_S`. `tool_definitions()` in
`tlo_api.ai.functions` gives the functions as provider-neutral JSON schemas. The fakes in
`tlo_api.ai.fakes` show the expected behaviour.
