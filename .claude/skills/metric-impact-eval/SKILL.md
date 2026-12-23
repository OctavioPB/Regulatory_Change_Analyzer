---
name: metric-impact-eval
description: Label cases, run, grade or report the metric-impact evaluation (precision, recall, baselines). Use when adding regulatory changes to the eval set, comparing models or prompts, deciding the phase 3 go/no-go, or quoting any figure from this module.
---

# Metric impact eval

Question: given a regulatory text, does the system find the metrics whose **definition** it changes?

## A case (`evals/data/metric_impact/<id>.json`)

```json
{
  "id": "cub-ifrs9-2020",
  "origin": "real",
  "split": "dev",
  "source": {"title": "", "url": "", "published": "", "sha256": ""},
  "text": "",
  "direct": ["imor_total", "icor_total"],
  "rationale": "The sentence that supports each label",
  "labelled_by": "", "labelled_on": ""
}
```

`origin` is `real` or `constructed`. An empty `direct` is a negative.

## Labelling

- **Direct:** the text changes a component, the numerator, the denominator, a threshold that moves balances between
  components, or the perimeter.
- **Not direct:** it names the metric, changes a deadline or a form, or affects it only through another metric.
- Label from the text and the catalogue, **before any model output exists**. When unsure, write the doubt in `rationale`.
- The anchor case goes in `dev`: everybody working here knows its answer.
- Two versions of one rule, or two parts of one decree, stay in the same split.

## Grading, by code

- Unit: a pair (case, metric). Compute micro precision and recall on **direct** labels only.
- Report negatives apart: the share with nothing flagged.
- Report `real` and `constructed` apart. Never add them together.
- Report how many cases reached `needs_person`, and count them as misses.
- Arms: keywords, embeddings, model + keywords, model + both. Same cases, same catalogue.
- Record commit, dirty flag, model tag, prompt version and catalogue size, as `evals/run.py` does.

## Reading results

1. Test the grader first, with a perfect and an empty prediction.
2. Give counts next to every rate: "9 of 10", not "90%".
3. Pairs of one case are not independent. Count **cases** when saying one arm beats another. One case is noise.
4. Read every error, and say whether it is the model, the candidates, the gate or the label.
5. Run held-out **once** per release decision. After looking at it, it is development data.
6. A wrong label is fixed with a written reason, and every arm is graded again.

Do not quote a figure in the README or a CV without N, the model tag and the split.
