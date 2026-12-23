# ADR-008: Radar agent — autonomy, publication gate and evaluation

- **Status:** Accepted — 2026-12-22, implemented in `src/radar/` (runbook: [docs/radar/README.md](../radar/README.md)). The open questions below stay with the product owner.
- **Deciders:** product owner
- **Depends on:** ADR-004, ADR-007

## Context

In the app a person approves everything. The radar publishes every day with nobody watching, so the
safeguards must be code.

The agent has one real job: **judgement that rules do not make well.** In the DOF sample (ADR-004), 87
titles matched the keywords and about 25 were financial rules. The rest of the flow (fetching,
diffing, ordering, publishing) is deterministic and stays in code, as in ED-03.

`services/grounding.py` checks that citation tags were shown to the model. It proves **provenance,
not faithfulness**: a valid tag on a wrong paraphrase passes. With a human reviewer that was
acceptable. Without one, the gate must be stricter.

## Options

| | Option | Pros | Cons |
|---|---|---|---|
| A | Fixed workflow: one prompt per document | Simple, cheap | Cannot open the original article or an earlier entry when the text refers to it |
| B | **Bounded agent + code gate, automatic publication** | Looks things up when needed; runs unattended | Needs a strict gate and an eval |
| C | Agent + human approval of each entry | Safest | Stops whenever the owner is busy; not an unattended service |

## Decision (proposed)

**Option B**, on the existing `loop.run_agent`, with at most 6 turns per item.

**Tools, all read-only:**
- `get_item`: the text of the publication, or the old and new text of a change;
- `get_law_article`: an article of a stored law;
- `search_entries`: earlier radar entries, by keyword.

There is no web tool. The agent reads only what the pipeline stored from the official sources.

**Output, by schema:**
- `relevance`: `high`, `medium`, `low` or `not_relevant`, with a one-sentence `reason`;
- `affected`: entity types from a closed list;
- `summary_es` and `summary_en`, at most 80 words each;
- `quotes`: 1 to 3 verbatim fragments that support the summary, each with its source tag.

**Publication gate.** A pure function. Every check must pass:
1. The output matches the schema.
2. Every tag was shown to the model (`grounding.validate`).
3. Every quote exists **verbatim** in the cited text, after normalising spaces.
4. Every number, percentage and date in the summaries appears in the source text.
5. A Track B summary does not claim a before and after.

A failure gets **one** regeneration with feedback written by code. A second failure publishes the
fallback entry (ADR-007) with no model text. The model never decides whether its own text is
published.

**Nothing is dropped in silence.** `not_relevant` items appear in a "reviewed and set aside" list with
their reason. This is the principle behind rejecting option B in ADR-001.

**Untrusted input.** Source text is data. It is delimited in the prompt, the tools cannot write, and
the site escapes everything. Text inside a publication that tries to give instructions can at worst
produce an entry that fails the gate or is wrong, not an action.

**Corrections.** A `retract` manual workflow marks an entry `retracted`. The site keeps it visible
with the reason and the date.

## Consequences

- Entries can still be wrong in ways code cannot see, for example a correct quote under a misleading
  summary. Each entry says it was written by AI, links the official text and is not legal advice.
- Strict gates mean more fallback entries. That rate is measured, not hidden.
- Check 4 will reject some correct summaries ("treinta días" against "30 días"). The number
  normaliser needs its own tests.

## Open questions

1. The definition of `high`, `medium` and `low`. The owner writes it before labelling anything.
2. Who reviews the labels. A compliance professional is better than the developer.

## Validation

**Radar eval**, new suite in `evals/`, graded by code:
- **Triage set:** the 87 matched titles plus 50 random unmatched ones, labelled by a person before
  any model runs. Target: **recall ≥ 0.95** on relevant items. Precision is reported.
- **Gate set:** hand-made bad outputs (invented tag, altered quote, wrong figure, false "before").
  Target: all of them blocked.
- **Injection set:** publications with embedded instructions. Target: no entry follows them.

With about 25 relevant items, one miss moves recall by 4 points. Figures are published with their
counts, never as a bare percentage.

**Live check:** the owner reads a sample of 20 published entries in the 28-day window and records how
many have an error of substance.
