# ADR-007: LLM provider for the radar

- **Status:** Accepted — 2026-12-22, implemented in `src/radar/` (runbook: [docs/radar/README.md](../radar/README.md)). The open questions below stay with the product owner.
- **Deciders:** product owner
- **Depends on:** ADR-004
- **Extends:** ED-04 (one client interface over Claude and Ollama)

## Context

`services/llm.get_client()` returns Claude or Ollama behind one interface. Neither fits a free daily
job as it is:
- **Claude** is billed. It has also never been evaluated in this repo (KNOWLEDGE_LEARNED §7).
- **gemma4 26B**, the best local agent (9/9), needs more memory than a runner has.
- **qwen3 4B** would run on a runner's CPU, but it fails multi-hop agent questions (5/9).

**Gemini API, free tier.** Google's [pricing page](https://ai.google.dev/gemini-api/docs/pricing)
lists Flash and Flash-Lite models free of charge and marks free-tier content as **used to improve its
products**. Google publishes no fixed quotas. Third parties
[report](https://www.aifreeapi.com/en/posts/google-gemini-api-free-tier) 15 requests per minute and
500 per day on Flash-Lite, and only 20 per day on Flash.

**Expected use.** The busiest day in the sample brought 5 financial rules. At up to 6 model turns each, plus one
retry, that is well under 100 requests.

## Options

| | Option | Cost | Pros | Cons |
|---|---|---|---|---|
| A | **Gemini Flash-Lite, free tier** | $0 | Enough reported quota; tool calling | New adapter; content used by Google; quota can change |
| B | qwen3 4B with Ollama on the runner | $0 | No new code; nothing sent out | Weak agent; slow on CPU; downloads the model |
| C | Claude, billed | Low, not zero | Adapter exists | Breaks the zero-cost goal |
| D | No LLM | $0 | Nothing to fail | No relevance judgement: the noise stays |

## Decision (proposed)

**Option A, with D as the permanent fallback.**

- **Adapter.** `src/services/gemini_client.py` implements the same `messages.stream()` /
  `messages.create()` surface as `ollama_client.py`. `llm_provider` accepts `gemini`. Feature code
  does not change.
- **Reasoning state.** Gemini returns signatures attached to its tool calls that must be sent back
  unchanged. `loop.run_agent` already returns the content blocks as received; the adapter must carry
  the signature inside them. A test covers a two-step tool conversation.
- **Model.** Pinned by exact id in configuration and stored with each entry. The id is chosen by the
  radar eval (ADR-008), not by this record. No `-latest` alias.
- **Budget in code.** A hard limit of model requests per run (suggestion: 150). When it is reached,
  or on a 429, the remaining items go to the fallback.
- **Fallback.** With no model the run still finishes. Track A publishes the code-written diff. Track
  B publishes title, issuer, date and link, marked "not summarised", and is retried on later runs
  within the 7-day window.
- **Public data only.** The radar process has no access to the app's database, so no contract can
  reach a free-tier provider. Settings refuse to start when `LLM_PROVIDER=gemini` is set without
  `RADAR_MODE=true`.

## Consequences

- The app gains a third provider, but it is locked to the radar.
- Results may change when Google retires a model. Changing the id means running the eval again.
- The radar never depends on the LLM to be up, only to be better.

## Open questions

1. The project's real quotas, shown in AI Studio. Record them here before accepting.
2. Whether to compare one paid run of Claude on the same eval, to know what "free" costs in quality.

## Validation

- Adapter unit tests with recorded responses: text, tool call, two-step tool use, JSON schema, 429.
- Run the radar eval on at least two free models and qwen3 4B, and keep the reports.
- Kill switch: with an invalid key, the run publishes the fallback entries and reports `degraded`.
