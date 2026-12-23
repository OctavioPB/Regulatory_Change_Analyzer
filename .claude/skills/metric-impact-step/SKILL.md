---
name: metric-impact-step
description: Write or change a model step of src/metric_impact (extract, decide, propose), its prompt, JSON schema or gate. Use when working with Ollama in this module, when an output is wrong or invented, or when a prompt changes.
---

# Model steps

Three steps, each one call with a JSON schema: no tools and no loop. Code does everything else.

| Step | Input | Output | Code checks |
|---|---|---|---|
| extract | The text, in tagged passages | `changes[]`: what, `effective_from` or null, quote + tag | Quote is verbatim; date is in the text |
| decide | One change + one candidate definition | `changes` / `mentions_only` / `unrelated`, quote, reason | Quote is verbatim; an answer exists for every candidate |
| propose | The change + the current definition + the component list | numerator[], denominator[], `valid_from`, `unknown_components[]` | Components in the list; both roles present; differs from the current version |

## Rules

1. `get_client().messages.create(...)` with `output_config={"format": {"type": "json_schema", "schema": …}}`. Pydantic
   models with `extra="forbid"`. The Ollama adapter fixes temperature and seed.
2. **Give the model what it needs.** Code loads the definition and the passage. Never tell it to go and look.
3. **Every enum has a way out:** `mentions_only`, `unrelated`, null, `unknown_components`. Without one, small models invent.
4. **Do not show internal scores** (similarity, ratios). Models turn them into facts (lesson 3.2).
5. One retry, with feedback written by code that names the failed check. Then status `needs_person`.
6. The text goes inside delimiters as data. Reuse `neutralise` from `src/radar/agent.py`.
7. Long texts: split into passages and extract per passage. Set the size from `settings.ollama_num_ctx`, and
   fail loudly when it does not fit. Never cut in silence.
8. Record per call: step, model tag, prompt version, tokens, duration, retries, checks failed.

## Changing a prompt

1. Raise the prompt version.
2. Change one thing, run the development set, and read the cases that flipped.
3. Fix a wrong **format** in the schema or the adapter, not in the prompt.
4. Do not open held-out cases.

## Tests

Offline, with a fake client. For each step: a good output, an invented quote, an unknown component, a date
not in the text, invalid JSON, a failed retry, and a text that contains instructions for the model.
