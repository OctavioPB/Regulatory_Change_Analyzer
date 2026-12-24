# ADR-003: Obligations register linked to controls, policies and contracts

- **Status:** Accepted — 2026-12-23 (option D). Implemented; see [Implementation](#implementation). A grounding and schema run on 30 real candidates is recorded under [Validation](#validation); the extraction eval against a lawyer-annotated gold set is still open
- **Deciders:** product owner
- **Research:** [RESEARCH.md §3.1, §4](../RESEARCH.md)
- **Depends on:** ADR-001 (scopes which laws to extract from), ADR-002 (control gaps become actions)

## Context

The app reasons about **changes**: a regulatory change maps to contract clauses
(`impact_service`, `semantic_mapper`, rules R001–R008). It keeps no inventory of the obligations
currently in force, so it cannot answer the questions an analyst and an examiner ask about the
standing rulebook:
- Which obligations apply to us?
- Which control or policy covers each one?
- Which obligations have no control?
- When a law changes, which controls are now exposed?

Part of the raw material already exists. Since ED-11 the weekly watcher keeps the full current text
of 21 federal financial laws as baselines, split into articles. The app also detects which articles
each reform changed, and the DOF eval showed that detection matches the decree exactly.

Linking obligations to policies, risks and controls, so gaps show before they become violations, is
the central capability of regulatory change management platforms
([MetricStream](https://www.metricstream.com/apps/regulatory-change-management.htm);
[Diligent](https://www.diligent.com/resources/blog/regulatory-change-management-software);
[SmartSuite](https://www.smartsuite.com/products/regulatory-change-management)). A change also ripples
into obligations, policies, controls, systems, vendors, training and board materials
([SmartSuite](https://www.smartsuite.com/grc-foundation/regulatory-change-management-turning-change-into-action)).

## Options

| | Option | Pros | Cons |
|---|---|---|---|
| A | **LLM extraction** of obligations from articles, then human confirmation | High coverage, structured fields | Cost and latency over thousands of articles; can invent obligations |
| B | **Rule-based candidates**: sentences with deontic markers ("deberá", "estará obligado", "queda prohibido", "shall", "must") | Deterministic, cheap, auditable | Misses implicit obligations; no structure |
| C | Import obligations from a commercial regulatory content provider | Curated, fast to start | Licence cost, vendor lock-in, little CNBV coverage; does not use the app's own corpus |
| D | **B, then A, then human confirmation** (hybrid) | Rules find the candidates; the LLM only structures them; grounding is checked by code | More pieces to build |

## Decision

**Option D.** It follows the lessons already in this repo: the pipeline selects, the model only
structures, and code verifies (APPLIED_AI §4, KNOWLEDGE_LEARNED §3).

**1. Candidates.** A deterministic pass marks the sentences with deontic markers in each article of
an applicable law (ADR-001).

**2. Structure.** The LLM turns each candidate into `{subject, action, condition, deadline}` and
must return the **verbatim span** it relied on. Code checks that the span exists in the article,
with the same approach as the citation validator in `services/grounding.py`. A failed check is
retried once, then the candidate is discarded.

**3. Confirmation.** An analyst confirms, edits or rejects each obligation. Only confirmed
obligations enter the register.

**4. Model.**
- `obligations`: source document, article key, verbatim span, subject, action, condition, deadline,
  status (`active` or `superseded`), and links to the previous and next versions.
- `controls`: name, description, owner, department and testing frequency.
- `obligation_links`: links each obligation to its controls, policies and contract clauses.

**5. Lineage.**
- When the watcher stores a new law version, only the articles the reform changed are re-extracted.
- Their old obligations become `superseded`, and their links are carried to the new obligations.
- The linked controls are flagged for review, which creates an ADR-002 action.

**6. Reporting.**
- Coverage: obligations with no control.
- Change exposure: controls linked to obligations that changed this period.
- A register export for examiners.

## Consequences

- **Data dependency.** The register is only as useful as the institution's control catalogue. An
  import path is needed: CSV/XLSX from the GRC tool or spreadsheet the client already has.
- **Cost.** Extraction over 21 laws is thousands of articles. It is scoped by ADR-001 to applicable
  laws, runs once per law, and afterwards re-runs only on changed articles. Local models (gemma via
  Ollama) keep the cost at zero, but they need their own eval first.
- **Provenance, not faithfulness.** As with the citation validator, a verified span proves the
  obligation's source, not that its paraphrase is right. Human confirmation stays mandatory.
- **Scale.** This is the largest of the three features and should come after ADR-001 and ADR-002.

## Open questions

This ADR gave no suggestions for them. These are the implementer's defaults, chosen to be the cheapest to
change later; **the owner should confirm or overrule them**:

1. **Granularity: one obligation per sentence.** The candidate unit is the sentence (fracciones introduced
   by "I.", "a)" are split as sentences), and the verified span must come from that sentence. An article
   with several duties yields several obligations.
2. **CUB: not until it is watched.** Any document already in the app can be extracted once it is decided
   as applying (ADR-001), including CNBV circulars the scraper ingests. Lineage, though, works only where
   the app tracks versions, which today means the 21 federal laws. CUB obligations entered by hand would
   silently go stale, so no CUB-specific path was built.
3. **Taxonomy: the client's own.** Controls are imported from the client's CSV/XLSX
   (`name`, `external_id`, `description`, `owner`, `department`, `frequency`); no starter set ships,
   because a default control catalogue per entity type would be content no lawyer has reviewed.

## Validation

- **Obligation extraction eval.** Build a gold set of obligations annotated by a lawyer on the
  applicable articles of 2–3 laws. LIC, LFPIORPI and Ley Fintech are good candidates. Measure
  precision and recall of confirmed-ready obligations and the grounding failure rate. For English,
  ObliQA (ADGM regulations, obligation-focused) can serve as a sanity check
  ([RIRAG](https://arxiv.org/abs/2409.05677v2)).
- **Product metrics.** Track the share of applicable obligations with at least one control, and the
  time to review controls after a reform.

### What was measured (2026-12-23), without a gold set

`python -X utf8 -m evals.obligations --model ollama:<tag> --limit 30` structures 30 deontic candidates
taken round-robin from the modified articles of the five DOF decrees (21 of them come from the LGOAAC
reform, which has the most candidates; 7 LIC, 1 LRITF, 1 LMV). Local models only, no billed API. It measures
**grounding and schema**, not correctness: there is no lawyer's gold set yet, so "structured" means "passed
the code checks", not "right".

| Model | Structured | Not an obligation | Discarded | Regenerations | s / candidate |
|---|---|---|---|---|---|
| `qwen3:4b-instruct-2507-q4_K_M` | 24 of 30 | 3 | 3 | 3 | 1.8 |
| `gemma4:26b-a4b-it-qat` | 28 of 30 | 2 | 0 | 0 | 7.1 |

Report: `evals/runs/20261223T231204Z-obligations/report.json`. What reading every row showed:

- **The span check works as intended.** qwen's two span discards are one-letter changes to the law
  ("se emitan" → "se emiten", "obligatorias" → "obligatoria"); the check refused both, twice, and nothing
  reached the register. Its third discard is a schema failure (no `subject`/`action`).
- **A check change with no effect on this sample, recorded as such.** After a first qwen run
  (`evals/runs/20261223T230659Z-obligations/`, identical counts) I read the two span discards as PDF split
  words ("legít imos" in the sentence) and made the obligation check blind to spaces
  (`verbatim.occurs_ignoring_spaces`). The re-run showed the cause was the model's edits, not the spaces:
  the change did not alter any outcome here. It stays, because a model that quotes a split word whole is still
  quoting the source, but no figure above depends on it. The radar keeps the strict check.
- **Small models write the JSON null as the string `"null"`**: 14 of qwen's 24 rows, 5 of gemma's 28. The
  schema now maps it to null (`Structured._empty_is_none`, tested); the report above predates the fix and still
  shows the strings.
- **Subjects are where the models differ**, read by the developer, not a lawyer. qwen gave 5 subjects that
  are not a party (a fine, a condition clause, "el cliente" where the duty falls on the institution);
  gemma gave 1 ("las mercancías en tránsito"). This is why confirmation edits subject, action, condition and
  deadline, and never the span.
- **Duties of the authority** ("la Comisión … establecerá") were structured as obligations in some rows and
  refused in others, by both models. Whether the register holds the supervisor's duties is a scope decision for
  the owner; the prompt was not tuned on this sample, because it is not held out.

- **The span check does not cover the structured fields.** In the demo run of 2026-12-24 (qwen3 4B, the
  LIC reform of January 2024), one obligation quoted "a dicho formato deberá anexarse fotocopia de alguna
  identificación oficial del cliente" while its `action` came from the previous sentence of the article. The
  review screen now marks an action that does not occur in the quote (case- and space-blind,
  `frontend/src/pages/quote.ts`) and notes an inferred subject without alarm, since Spanish often leaves the
  subject implicit. It is a hint for the reviewer, not a gate: paraphrase is allowed and the person decides.

Still open: the gold set below, with a held-out split, before any precision or recall is quoted.

## Implementation

- Candidates: `src/obligations/candidates.py`, deterministic. Spanish and English deontic markers
  ("deberá", "estará obligado", "tendrá la obligación", "queda prohibido", "no podrá", "shall", "must",
  "may not"). Permissions ("podrá", "may") and interpretive clauses ("se entenderá", "shall mean") are not
  candidates. Articles come from `nlp.section_splitter`, the same keys `RegulatoryChange.article_ref` uses.
- Structure: `src/obligations/structure.py`. The configured model (`services/llm.get_client`, so Claude or
  Ollama) gets the article as data plus one sentence and returns `{subject, action, condition, deadline,
  span}` or `{not_an_obligation, reason}`. Code checks the schema (`extra="forbid"`), that the span occurs
  in the article (`services/verbatim`, moved out of `radar/gate.py`; spaces ignored because the PDF text
  layer splits words) and that it comes from the given sentence. One regeneration with code-written
  feedback, then the candidate is discarded. The model never writes the refusal or repairs a span.
- Models: `src/models/obligation.py` (`Obligation`, `Control`, `ObligationLink`, `ExtractionRun`);
  migration `alembic/versions/010_obligations.py`. `remediation_actions.impact_item_id` becomes nullable,
  and the table gains `control_id` and `obligation_id`, so a control review is an ADR-002 action.
- Service: `src/services/obligation_service.py`.
  - Extraction is refused unless the document's applicability is `applies` / `partially_applies` (409),
    or when no model is configured. `max_candidates` (default 300) bounds the cost of one run.
  - Each run is recorded with counts, tokens and model. Re-running does not duplicate proposals.
  - Confirmation can edit subject, action, condition and deadline, never the span. Rejection needs a
    reason. Links (control, policy, contract clause) attach to active obligations only.
  - Lineage (`apply_new_version`, also run by the weekly watcher): obligations of the changed articles
    become `superseded`. Their controls are flagged `review_required`, and one review action is opened per
    control, with its due date proposed from the new decree's transitorios. A re-extracted obligation points
    to the confirmed one it replaces; confirming it carries the links over. Closing a control review needs
    a note.
- Reports: coverage (active obligations with at least one control), the list without control, change
  exposure (controls linked to obligations superseded in a period), and the examiner XLSX
  (compliance officer).
- API under `/api/v1/obligations`: `GET /coverage`, `GET /exposure`, `GET /export`, `GET /runs`,
  `POST /extract/{document_id}`, `POST /lineage/{document_id}`, `GET|POST /controls`,
  `POST /controls/import`, `POST /controls/{id}/reviewed`, `GET /`, `GET /{id}`, `POST /{id}/confirm`,
  `POST /{id}/reject`, `POST /{id}/links`, `DELETE /{id}/links/{link_id}`.
- UI: `frontend/src/pages/Obligations.tsx`, with five tabs: to review, register, without control, controls
  (import, reviews) and extract (runs).
- Tests: `tests/test_obligations.py` (fake model, offline) and `tests/integration/test_obligations.py`
  (extraction, review, controls, lineage with carried links, reports, the ADR-001 gate).
