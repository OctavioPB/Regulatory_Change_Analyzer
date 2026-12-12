# ADR-003: Obligations register linked to controls, policies and contracts

- **Status:** Proposed — 2026-12-10, awaiting the product owner's decision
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

## Decision (proposed)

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

1. Granularity: one obligation per sentence, or per article with sub-obligations.
2. Whether CNBV secondary rules (the CUB) enter the register before they are covered by a watcher.
   Today they are not watched (KNOWLEDGE_LEARNED §7).
3. Which control taxonomy to use: the client's own, or a default starter set per entity type.

## Validation

- **Obligation extraction eval.** Build a gold set of obligations annotated by a lawyer on the
  applicable articles of 2–3 laws. LIC, LFPIORPI and Ley Fintech are good candidates. Measure
  precision and recall of confirmed-ready obligations and the grounding failure rate. For English,
  ObliQA (ADGM regulations, obligation-focused) can serve as a sanity check
  ([RIRAG](https://arxiv.org/abs/2409.05677v2)).
- **Product metrics.** Track the share of applicable obligations with at least one control, and the
  time to review controls after a reform.
