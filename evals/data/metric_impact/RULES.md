# Labelling rules: metric impact eval (ADR-011, phase 2)

Written before any case is labelled and before any model run. A change to these rules after a run needs a
written reason in `CHANGES.md`, and every arm is graded again.

## The question

Given one regulatory text, which metrics of `dbt/bank_metrics/seeds/metric_catalog.csv` have their
**definition** changed by it? Label **direct impact only**. Transitive impact (a mart or dashboard that reads
the metric) is the lineage graph's answer and is never labelled.

## Direct (label the metric)

The text, read with the catalogue, changes at least one of:

1. a **component** of the numerator or denominator (adds, removes or replaces one);
2. the **numerator** or **denominator** as a whole (a new formula);
3. a **threshold or criterion that moves balances between components** (for example, the days past due that
   send a loan to stage 3, or what counts as past due);
4. the **perimeter**: which entities or portfolios the metric covers.

## Not direct (do not label)

- It names the metric, or credit portfolios, without changing how either is computed.
- It changes a deadline, a reporting form, a template, a file format or a submission channel.
- It affects the metric only through another metric, or only through the institution's behaviour
  (a new product, a new limit on lending).
- It postpones a change without changing its content (label the text that sets the content, not the one
  that moves the date).

## Procedure

1. One case per text: `evals/data/metric_impact/<id>.json`, schema in the `metric-impact-eval` skill.
   `origin` is `real` or `constructed`; an empty `direct` is a negative.
2. Freeze the text with its URL, publication date, collection date and SHA-256 of the exact bytes used.
   CNBV figures quoted in a case carry their citation and collection date (owner's legal review, 2026-12-23).
3. Write in `rationale` the sentence that supports each label, verbatim, and any doubt.
4. **Every label is confirmed by a person** other than the one who proposed it, with name and date in
   `labelled_by` / `labelled_on`. A case without that confirmation is not used.
5. Split into `dev` and `held_out` before any prompt is written. The two confirmed positives (the 2020 IFRS 9
   resolution, v1 → v2; the 2023 footnote, v2 → v3) go in `dev`: everybody here knows their answers. Two
   versions of one rule, or two parts of one decree, stay in the same split.
6. Constructed cases are allowed only if fewer than 10 real positives exist, and are **always reported apart**.
7. Commit the labels before the first model run. The git history is the evidence.
