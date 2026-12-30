---
status: accepted
date: 2026-12-30
---

# 0072 Mistral models behind an open adapter: self-hosted for development, EU endpoint or self-hosting in production

## Context and Problem Statement

The assistant needs a real language model (§7.2, AS-01 to AS-05). Voice commands at the dock
need speech recognition (AS-05, LI-03). The API already keeps every AI behind a port and sends it
only what it needs ([ADR-0031](0031-ai-ports.md), threat T14). The open question is **which
provider sits behind those ports**.

Plan step P2.12 is an owner decision. The owner delegated it on 2026-12-29 ("choose yourself,
always the best option"): this ADR is decided on that standing instruction and is reversible. It
compares the options, gives their costs and sets the conditions that must hold before the first
real call. A first proposal (pull request 75, then numbered 0052) recommended the paid EU
endpoint outright; this version keeps its analysis and conditions but starts with what costs
nothing and needs no account. No account is opened and nothing paid is used without the owner.

## Decision Drivers

- **Privacy (T14, PD-01, PD-03).** Users may type or say personal data, so we need:
  - processing in the EU, with any transfer outside the EU covered (GDPR chapter V);
  - a data processing agreement (DPA) under GDPR art. 28;
  - **no training on the data, and no retention**, as T14 and the [AI page](../ai.md) already
    promise.
- **Quality.** At least 95 % of the 300-sentence multilingual corpus is understood (§11.1). This
  holds in fr, de, en, pl, ro and tr (AS-05). Function calling works against our strict schema
  (AS-02). Follow-up questions work (AS-03).
- **Latency at the dock.** Our own target is p95 ≤ 3 s per answer. The specification only has
  NF-02 (< 1 s screen response) and OP-03 (< 3 s recomputation); we take the second as the order
  of magnitude. The AI timeout (`TLO_AI_TIMEOUT_S`, T19) protects the forms in any case (AS-06).
- **Availability (NF-01, T19).** An outside dependency must not lower availability. When the AI
  fails, the forms keep working.
- **Cost.** Running cost is low and predictable. The real-model evaluation has a hard budget.
- **Independence.** The ports allow a change of provider. An open-weight model also allows us to
  host it ourselves later.
- **Operations.** A small team runs this, so a hosted API is preferred over running GPUs in
  production.
- **No lock-in, no spending without the owner.** The owner's standing instruction prefers free or
  self-hostable components in the EU behind ports, and paid services need the owner's account
  and approval.

## Considered Options

1. **Mistral, EU endpoint**: a language model with function calling, plus Voxtral for speech.
2. **Azure OpenAI, EU Data Zone**: a GPT mini model, plus Whisper on Azure.
3. **Self-hosted open-weight models**: a Mistral model and Voxtral or Whisper on a rented GPU in
   the EU.
4. **No language model**: rule-based parsing only.

### Load assumption

NF-05 aims at "thousands of plans a day". We assume:

- 5,000 plans a day, about 150,000 a month;
- 2 % of plans (3,300) use the assistant;
- about 3 requests per plan, so **10,000 assistant requests a month**;
- **10,000 voice commands a month** of about 10 s each, about 1,670 minutes.

One assistant request is about 3,000 input tokens and 300 output tokens. The input contains the
fixed instructions, the function schema and the capped history of the conversation (see
condition 5).

### Cost

List prices come from the providers' public pages on 2026-12-26. They are to be confirmed when
the account is opened, together with the billing currency.

| Option | Language model | Speech | About a month at the assumed load | Latency |
| --- | --- | --- | --- | --- |
| 1 Mistral EU | Mistral Large: 0.5 $ / 1.5 $ per million tokens in / out, +10 % on the EU endpoint | Voxtral transcription: about 0.003 $ a minute | about 21 $ + 5 $ | measured in P2.56 |
| 2 Azure OpenAI EU | GPT mini model, Data Zone EU: the price per model is on the Azure page and was not readable when this ADR was written | Whisper on Azure: about 0.006 $ a minute | the same order of magnitude, to be confirmed | measured if chosen |
| 3 Self-hosted | none per token | none per minute | an EU GPU server running all month costs several hundred euros, plus our operating time | depends on the GPU |
| 4 No model | — | — | 0 $ | instant |

How the option 1 figures are worked out:

- Assistant: 10,000 requests × (3,000 × 0.5 $ + 300 × 1.5 $) / 1,000,000 = 19.50 $. With the
  10 % premium for the EU endpoint that is 21.45 $, about 0.002 $ per request.
- Speech: 1,670 min × 0.003 $ = 5.0 $.

Real-model evaluation (the job of P2.56, on the corpus of P2.55):

- One run of 300 sentences costs about 300 × 0.00215 $ ≈ 0.65 $.
- **Proposed budget:** a hard limit of 20 $ a month, about 30 runs.

The evaluation starts with Mistral Large, the model priced above. A smaller Mistral model is
tried in the same run. We keep the cheapest model that reaches ≥ 95 % and p95 ≤ 3 s.

### Pros and cons of the options

- **1 Mistral, EU endpoint**
  - Good: a European company with an EU endpoint for processing (`api.eu.mistral.ai`).
  - Good: strong in French and German, with function calling.
  - Good: one vendor and one DPA for both language and speech.
  - Good: open-weight models of the same family, so option 3 remains a way out with the same
    prompts.
  - Bad: the EU endpoint covers processing only. Logs, abuse-review copies and backups must be
    checked in the DPA.
  - Bad: retention for abuse monitoring may be the default, so zero retention has to be obtained
    (condition 2).
  - Bad: quality in Polish, Romanian and Turkish is unproven until the corpus run.
  - To confirm: that Voxtral transcription is also served from the EU endpoint (condition 2).
- **2 Azure OpenAI, EU Data Zone**
  - Good: mature function calling.
  - Good: a common choice for corporate IT teams.
  - Good: OpenAI's open-weight models (gpt-oss) are a possible way out.
  - Bad: a non-EU provider with EU processing. Transfer and US access requests remain a risk
    (GDPR chapter V).
  - Bad: the Data Zone has to be set on every deployment.
  - Bad: T14 and the AI page say "EU providers", so they would need rewording to "EU processing".
- **3 Self-hosted**
  - Good: no data leaves our hosting.
  - Bad: a fixed cost far above the expected use.
  - Bad: GPU operations, model updates and peak capacity at the dock fall on us.
  - Bad: it depends on the hosting choice (P2.16).
  - Kept as the way out for customers who forbid any outside processing.
- **4 No model**
  - Good: free and deterministic.
  - Bad: it fails the must requirements AS-01 (free sentences) and AS-03 (follow-up questions),
    and meets AS-05 only partly.
  - Voice through the browser is not an option either: Chrome's speech API sends audio to
    Google, which breaks T14.
  - It stays the degraded mode (AS-06), and that mode is touch only.

## Decision Outcome

Chosen option: "the Mistral model family behind one OpenAI-compatible adapter", in two stages.
It combines option 3 now and option 1 when the owner switches it on.

1. **Now (no cost, no account).** The adapters of P2.56 (assistant) and P2.58 (speech) speak the
   OpenAI-compatible chat-completions API with tool calls, and an HTTPS transcription request
   (plain HTTP only to a server on loopback).
   That one adapter serves a self-hosted server (llama.cpp server, vLLM or Ollama) and Mistral's
   EU endpoint alike; only the base URL, the key and the dated model name change
   (`TLO_AI_BASE_URL`, `TLO_AI_MODEL`, key as `SecretStr`). Development and the corpus
   evaluation (P2.55, P2.56) run on open-weight Mistral models released under Apache 2.0 (each
   named with its exact identifier and licence in `docs/assets.md`; models under the Mistral
   Research Licence or another non-commercial licence are never used) on our own machine:
   no data leaves it and nothing is paid. Speech uses an open-weight transcription model (Voxtral
   or Whisper) the same way. CI uses recorded responses and the fakes of ADR-0031, never a
   network call.
2. **Production (owner's switch).** The recommended provider remains option 1, Mistral on its EU
   endpoint, for the reasons above: EU-based for language and speech under one DPA, tens of
   dollars a month at the assumed load, and the same model family as stage 1 so prompts and the corpus
   results carry over in kind; the stage 2 model still gets its own corpus run before it is
   enabled (condition 9). Option 3 (self-hosting in the EU) serves customers who forbid any outside
   processing, on the hosting of P2.16. Either is switched on only when the owner has opened the
   account, set the budget and the conditions below hold. Until then AI stays off by default
   (`TLO_AI_ENABLED`) and the forms do everything (AS-06).

Why not option 1 at once, as first proposed: it needs the owner's account, payment details and a
signed DPA before any test, and a proprietary endpoint as the only path would tie quality results
to a paid service. Stage 1 gives the same model family, the corpus results and the full adapter
without that, and keeps option 1 one configuration change away.

### Conditions before AI is enabled for real users

They hold for any stage 2 backend. Conditions 1 to 3 concern an outside provider only; 4 to 11
also bind production self-hosting.

1. **Account.** The owner opens the account in their own name and accepts the DPA. Stage 1 needs
   none of conditions 1 to 4: no data leaves our machines.
2. **DPA checks** before signing, against the provider's own legal pages (DPA, list of
   sub-processors, privacy terms for API data):
   - no training on inputs in the plan we buy; opt out explicitly where needed;
   - **zero retention**, including copies kept for abuse monitoring. Without it in writing the
     provider is not used, and the owner decides again;
   - where logs and backups are stored. Sub-processors outside the EU need SCCs or the EU-US Data
     Privacy Framework, and a recorded transfer impact assessment;
   - art. 28(3) terms: breach notice deadline, deletion at the end of the contract, audit rights,
     confidentiality of staff;
   - Voxtral transcription is served from the EU endpoint.

   If any check fails, the owner decides again. Option 2 then gets the same checklist in full, with
   the EU Data Zone set on every deployment. There is no automatic swap.
3. **Customers first (art. 28(2), (4)).** Our customers are the controllers, so Mistral is a
   sub-processor. Before AI is turned on for a tenant, the customer DPA template and the record of
   processing (PD-03, P2.09) name Mistral, with its purpose and data categories.
4. **Budget and abuse (T17).**
   - Evaluation and production use separate workspaces, each with its own key and its own hard
     spending limit. We confirm that the limit blocks calls and does not only send alerts.
   - Before any production key is set, P2.56 adds a rate limit per account and a quota per
     tenant. Without them, one tenant could use up the shared budget and turn the assistant off
     for everyone.
   - Every call sets `max_tokens`. The sentence keeps its length limit, and audio gets its own
     limits (condition 6).
   - With self-hosting the same rate limit and tenant quota apply, and the model server bounds its
     concurrent requests, so one tenant cannot take all the GPU capacity.
5. **What the assistant sends (P2.56, T14).**
   - A fixed system prompt that holds no tenant data and no secrets.
   - The function schema.
   - The sentence, its language, and at most 6 earlier turns of the same conversation. Those turns
     are rebuilt only from the user's own sentences and the server's record of the model's
     answers, never from stored records or plan data.

   The history is bound to the session, the account and the tenant; it lives in memory (or under
   row-level security) for at most 30 minutes after the last turn, is never logged or audited,
   and an unknown conversation or one of another user answers 404 (T11, T21).

   This extends `AssistantPort.reply(text, language)` of ADR-0031 with that capped history. P2.56
   records the change in ADR-0031. An adapter test with a recorded response and no network checks
   the whole payload against this allow-list.
6. **What speech sends (P2.58, T37).**
   - A `SpeechPort.transcribe(audio, language)` port behind the same AI guard.
   - The browser never calls the provider and never holds the key.
   - Push-to-talk only: no wake word, no background capture, a visible recording indicator, and
     the microphone allowed for the app's own origin only (`Permissions-Policy:
     microphone=(self)`).
   - The audio clip is limited to 15 s and 1 MB; its container and duration are checked from its
     bytes, without decoding in the API, before the call. Decoding happens only in the model
     server or at the provider.
   - No metrics per user on voice commands (IA-01, EU AI Act Annex III).
   - The audio stays in memory only: it is never written to disk, logs, the audit trail or error
     reports.
   - No speaker identification or diarisation is requested.
   - The transcript is untrusted user text and takes the same path as a typed sentence.
   - A spoken "yes" never confirms a proposal: confirmation stays a tap in the form (T22).
7. **Secrets (T15, SE-03).**
   - The API key lives only in `.env` or the hosting vault, and is read as `SecretStr`.
   - The adapter's HTTP client logs no headers, and no exception text is logged (ADR-0031).
   - The key never reaches the web app.
   - Keys are rotated on a schedule and when staff change. The evaluation key is revoked when it is
     not used.
   - `TLO_AI_BASE_URL` comes from the environment only, never per tenant, from the API or the admin
     interface. At start-up it must be on an allow-list (loopback or a private address for
     self-hosting, `https://api.eu.mistral.ai`), otherwise the API refuses to start; `https` is
     required except on loopback; the client never follows redirects and sends no
     `Authorization` header when no key is set.
8. **Evaluation job (T23).**
   - The evaluation key is a secret of a GitHub Environment `ai-eval`, limited to `main`, with
     the owner as required reviewer.
   - Triggers are `workflow_dispatch` and `schedule` only. `pull_request_target` and `workflow_run`
     are forbidden.
   - `permissions: contents: read`, actions pinned to commit SHAs, and a `concurrency` group.
   - `actions/checkout` with `persist-credentials: false`, no cache restore in the job; the
     required reviewer means every scheduled run waits for the owner.
   - Stage 1 evaluations run on a developer machine, never on a self-hosted runner of the
     public repository.
   - The harness caps the number of sentences per run. The real cap is the workspace limit; the
     run count is only reported.
9. **Timeouts and versions (T19).**
   - Connect and read timeouts are separate, and both are below `TLO_AI_TIMEOUT_S`.
   - The adapter does not retry. The transcription timeout matches the 15 s audio limit.
   - The model is a dated identifier, never a `-latest` alias; a self-hosted model is pinned to a
     Hugging Face revision or a SHA-256 digest checked before loading. A new model runs the
     corpus evaluation (P2.56) before it is used.
   - Deprecation notices are checked at each phase gate.
10. **Notice.** The interface asks users not to type or say personal data (T14). In voice mode at
    the dock, the notice is shown on screen.
11. **Self-hosted model server (T38), in stage 1 and stage 2.** It listens on `127.0.0.1` or a
    private network only; off loopback it requires an API key and TLS. Model files are
    safetensors or GGUF, never pickled checkpoints (`.bin`, `.pt`). It runs sandboxed in its own
    container without access to the database or the API's secrets.

### Consequences

- Good:
  - nothing paid and no account until the owner decides; no data leaves our machines in
    development;
  - one EU vendor;
  - low running cost (tens of dollars a month at the assumed load);
  - a way out to self-hosting with open weights;
  - the ports (ADR-0031) stay the only coupling.
- Bad:
  - an outside AI processor, and with speech a new kind of personal data (voice), enter the record
    of processing and the customer DPAs (PD-03);
  - quality in pl, ro and tr is only known after the corpus run. If it stays below 95 %, the owner
    decides again between a larger model and option 2.
- Neutral:
  - AI stays off by default (`TLO_AI_ENABLED`);
  - the forms work without it (AS-06).

### Confirmation

- Decided on the owner's standing instruction of 2026-12-29 (accepted in this pull request); the
  owner can reverse it at any time, at the latest at the Phase 2 gate.
- P2.56: the adapter test checks the EU endpoint, the timeouts, the payload allow-list and
  `max_tokens`. The corpus run with the real model reports quality (≥ 95 %), p95 latency (≤ 3 s)
  and cost per request.
- P2.58: an adapter test with a recorded response and no network checks:
  - the EU endpoint;
  - the timeout;
  - the audio limits;
  - that only the clip and the language are sent;
  - that audio is never stored or logged.
- The threat model (T14, T15, T17, T19, T22, T23, T37, T38) and the
  [privacy page](../privacy.md) carry these controls as `planned`, pointing to P2.56 and P2.58.

## What the owner still has to do (production only)

1. Open the provider account in their own name and accept its DPA, when real users should get the
   assistant or voice input.
2. Set the hard monthly limits: the proposal stays 20 $ a month for evaluation against the real
   endpoint; production by expected use.

Nothing in Phase 2 waits for these: stage 1 covers development, the corpus evaluation and the
tests.

## More Information

Public pages consulted on 2026-12-26. Prices change; the provider's own legal pages decide at
signing.

- [Mistral API pricing](https://mistral.ai/pricing/api/)
- [Mistral regional inference (EU endpoint)](https://docs.mistral.ai/studio/regional-inference)
- [Voxtral Transcribe 2](https://mistral.ai/news/voxtral-transcribe-2)
- [Azure OpenAI pricing](https://azure.microsoft.com/en-us/pricing/details/azure-openai/)
- [OpenAI whisper-1](https://developers.openai.com/api/docs/models/whisper-1) (reference price for
  Whisper)
- [The Decoder: the limits of Mistral's EU processing](https://the-decoder.com/mistral-now-offers-eu-data-processing-and-priority-access-but-both-come-with-important-limits/)
  (background only)

Related: [ADR-0031](0031-ai-ports.md) (ports); threats T14, T15, T17, T19, T22, T23 and T37; plan
steps P2.55 to P2.58.
