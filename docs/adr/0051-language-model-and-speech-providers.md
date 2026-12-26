---
status: proposed
date: 2026-12-26
---

# 0051 Language model and speech providers for the assistant

## Context and Problem Statement

The assistant needs a real language model (§7.2, AS-01 to AS-05), and voice commands at the dock
need speech recognition. The API already keeps every AI behind a port and sends it only the
sentence and its language ([ADR-0031](0031-ai-ports.md), threat T14). What is still open is
**which provider sits behind that port**. Plan step P2.12 is an owner decision: this ADR lists the
options, what they cost and a recommendation. No account is opened and nothing paid is used until
the owner approves.

## Decision Drivers

- **Privacy (T14, PD-01, GDPR art. 28).** Users may type personal data in a sentence, so:
  - processing stays in the EU;
  - there is a data processing agreement;
  - inputs are not used for training;
  - retention is short or zero.
- **Quality.** At least 95 % of the 300-sentence multilingual corpus is understood (§11.1). Six
  languages are needed: fr, de, en, pl, ro, tr (AS-05). Function calling must work against our
  strict schema (AS-02).
- **Latency at the dock.** An answer takes no more than about 3 s. The AI timeout
  (`TLO_AI_TIMEOUT_S`, T19) protects the forms in any case (AS-06).
- **Cost.** Running cost is low and predictable. The real-model evaluation needs a bounded budget.
- **Independence.** The port allows a change of provider. An open-weight model also allows us to
  host it ourselves later.
- **Operations.** A small team has to run it: a hosted API is preferred to running GPUs.

## Considered Options

1. **Mistral, EU endpoint**: a language model with function calling, plus Voxtral for speech.
2. **Azure OpenAI, EU Data Zone**: a GPT mini model, plus Azure speech.
3. **Self-hosted open-weight models**: a small Mistral model and Voxtral or Whisper, on a rented
   GPU in the EU.
4. **No language model**: rule-based parsing only, with voice through the browser's speech API.

### Cost estimate

Assumptions:

- One assistant request is about 3,000 input tokens (instructions, function schema, short
  history) and 300 output tokens.
- One voice command is about 10 s of audio.
- The load is 10,000 assistant requests and 10,000 voice commands a month. That is about 2 % of
  NF-01's 5,000 plans a day, with several requests per plan.

The prices below are list prices from public pages in December 2026. They are to be confirmed when
the account is opened.

| Option | Language model | Speech | About a month at the assumed load |
| --- | --- | --- | --- |
| 1 Mistral EU | Mistral Large: 0.5 $ / 1.5 $ per million tokens in / out, +10 % on the EU endpoint | Voxtral transcription: about 0.003 $ a minute | about 20 $ + 5 $ |
| 2 Azure OpenAI EU | GPT mini model, Data Zone EU (price on the Azure page) | Whisper on Azure: about 0.0066 $ a minute | same order of magnitude |
| 3 Self-hosted | No per-token price | No per-minute price | an EU GPU server running all month costs several hundred euros, plus our operating time |
| 4 No model | — | browser speech API | 0 $, but AS-01, AS-03 and AS-05 are only partly met |

Real-model evaluation (the job of P2.56, on the corpus of P2.55):

- One run of 300 sentences costs about 300 × 0.002 $ ≈ 0.60 $.
- The job runs by hand and on `main` only, never on pull requests, so forks cannot spend the
  budget.
- **Proposed budget:** a hard limit of 20 € a month, set in the provider console, plus a run
  counter in the job.

### Pros and cons of the options

- **1 Mistral, EU endpoint**
  - Good: a European company with an EU endpoint (`api.eu.mistral.ai`) for processing.
  - Good: strong in French and German, with function calling.
  - Good: the same vendor and contract for speech (Voxtral).
  - Good: open-weight models of the same family, so option 3 remains a way out without
    changing the prompts.
  - Bad: the EU endpoint covers processing. Logs and retention must be checked in the data
    processing agreement (DPA).
  - Bad: Polish, Romanian and Turkish quality is unproven. The corpus run decides.
- **2 Azure OpenAI, EU Data Zone**
  - Good: mature function calling.
  - Good: a standard choice for corporate customers' IT teams.
  - Bad: a US provider.
  - Bad: the Data Zone has to be chosen for each deployment.
  - Bad: a second contract for speech.
  - Bad: no open-weight way out.
- **3 Self-hosted**
  - Good: no data leaves our hosting.
  - Bad: a fixed cost far above the expected use.
  - Bad: we must handle GPU operations, model updates and capacity for the dock.
  - Bad: it depends on the hosting choice (P2.16).
  - Kept as the way out for customers who forbid any external processing.
- **4 No model**
  - Good: free and fully deterministic.
  - Bad: free sentences in six languages (AS-01, AS-05) and follow-up questions (AS-03) are not
    possible.
  - Bad: the browser speech API of Chrome sends audio to Google, which breaks T14.
  - It remains the degraded mode (AS-06) anyway.

## Decision Outcome

Chosen option: "1 Mistral, EU endpoint", for both the assistant and speech. The choice is
proposed: it takes effect when the owner approves it, and only after the checks below.

Conditions before the first real call:

1. The owner opens the account and accepts the DPA.
2. Before signing, check in the DPA:
   - inputs are not used for training;
   - retention is zero or as short as possible;
   - the list of sub-processors.

   If one of these is not acceptable, fall back to option 2 and ask the owner again.
3. Set a monthly spending limit in the provider console: the evaluation budget above, plus the
   running use the owner approves.
4. Store the API key only as a secret in `.env` or the hosting vault, and in GitHub secrets for
   the evaluation job (SE-03, T15). Use a separate key for the evaluation job and for
   production.
5. The adapter (P2.56) calls only the EU endpoint:
   - its network timeout is below `TLO_AI_TIMEOUT_S` (T19);
   - it sends only the sentence and its language, or the audio clip (T14);
   - audio is transcribed and dropped, never stored.
6. The model and its version are pinned in the settings. Any change to them runs the corpus
   evaluation again (P2.56) before it is used.

### Consequences

- Good:
  - one EU vendor;
  - low running cost (tens of euros a month at the assumed load);
  - a way out to self-hosting through open weights;
  - the port (ADR-0031) stays the only coupling.
- Bad:
  - a second external processor appears in the record of processing (PD-03, P2.09);
  - quality in pl, ro and tr is only known after the corpus run. If it is below 95 %, the
    owner decides again between a larger model and option 2.
- Neutral:
  - the AI stays off by default (`TLO_AI_ENABLED`);
  - forms keep working without it (AS-06).

### Confirmation

- The owner approves this ADR. Its status then becomes `accepted`, with the date.
- P2.56 adds an adapter test, using a recorded response with no network, that checks:
  - the EU endpoint is used;
  - the timeout is set;
  - only the sentence and its language are sent.
- P2.56 runs the corpus of P2.55 with the real model and reports quality, latency and cost per request.

## Open questions for the owner

1. Do you approve Mistral (EU endpoint) for the assistant and for speech?
2. Do you approve a spending limit of 20 € a month for the evaluation, and how much for real use?
3. Will you open the provider account yourself? It is in your name and needs your payment
   details.

## More Information

Public pages consulted on 2026-12-26 (prices change, to be confirmed at signing):

- [Mistral API pricing](https://mistral.ai/pricing/api/)
- [Mistral regional inference (EU endpoint)](https://docs.mistral.ai/studio/regional-inference)
- [The Decoder: Mistral EU data processing and its limits](https://the-decoder.com/mistral-now-offers-eu-data-processing-and-priority-access-but-both-come-with-important-limits/)
- [Voxtral Transcribe 2](https://mistral.ai/news/voxtral-transcribe-2)
- [Azure OpenAI pricing](https://azure.microsoft.com/en-us/pricing/details/azure-openai/)
- [OpenAI whisper-1](https://developers.openai.com/api/docs/models/whisper-1)

Related: [ADR-0031](0031-ai-ports.md) (ports), threats T14, T15 and T19, plan steps P2.55 to P2.58.
