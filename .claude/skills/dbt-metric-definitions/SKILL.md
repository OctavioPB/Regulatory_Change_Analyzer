---
name: dbt-metric-definitions
description: Add or change a metric, a versioned definition, a dbt model, test or exposure in dbt/bank_metrics, or read its lineage from manifest.json. Use when a formula changes, a metric is added, a series breaks at a definition change, or downstream impact must be computed.
---

# Versioned metric definitions in dbt

A formula is **data with dates**, not SQL in a model. A change adds a version; it never edits one.

## Seeds

`metric_definitions.csv`

```csv
metric_id,version,valid_from,valid_to,published_from,published_to,status,source_ref
imor_total,1,2000-12-01,2021-12-01,2000-12-01,,approved,BE_BM_202112 note 5/
imor_total,2,2022-01-01,,2022-01-01,2023-02-01,approved,BE_BM_202201 note 5/
imor_total,3,2022-01-01,,2023-03-01,,approved,BE_BM_202303 note 5/
```

`metric_components.csv`: `metric_id,version,role,component`, with role `numerator` or `denominator`.

- `valid_from`/`valid_to`: first and last **period** the formula covers. `published_from`/`published_to`: first and last
  **bulletin** that used it. v1 has no `published_to`: later bulletins still print 2021 periods with it.
- Always close `valid_to` when a formula stops applying. Otherwise a component shared by two versions
  (provisions, in ICOR) produces a second row with a null value for the same period.
- The v1 start dates above are placeholders: set them to the first period loaded.
- `status`: `proposed` or `approved`. Only a person writes `approved`. The macro reads approved rows only.
- `source_ref` is required.
- Declare date `+column_types` for the date columns, or an empty `published_to` can change the inferred type.

## Models

- `dbt/bank_metrics/macros/metric_ratio.sql` grew from `assets/metric_ratio.sql` (tested with dbt-core 1.12.8
  and DuckDB): it adds the portfolio (`metric_catalog.balance_portfolio`), a null value plus
  `components_missing` when a component is absent, and the published figure beside the recomputed one. Edit
  the project's macro; the asset is the minimal reference.
- **One model per metric**, `models/metrics/metric_<id>.sql`, holding only `{{ metric_ratio('<id>') }}`. A single model
  for all metrics would make every dashboard depend on every metric, and lineage would be useless.
- A component missing from the data makes the sum smaller, not null. **Test that every component of the
  version exists for each period and entity** before trusting a value.
- Metrics the CNBV publishes but whose components it does not (card IMOR) get their own staging-based
  model and `meta: {recomputable: false}`.

## Add a version

1. Find the exact sentence in the source. Record it in `source_ref`.
2. Close the old version: `valid_to` if the new formula starts at a later period, `published_to` if it replaces
   the formula for the same periods.
3. Add the new rows as `proposed`, with their components.
4. Build in a throwaway database and compare before and after, per metric.
5. Update the chart's break marks and the metric's description.

If the old components do not exist in the new period, as in v1 → v2, there is no common formula. Report a
break. Do not chain, splice or estimate.

## Tests every change must keep

- Published = recomputed for the system total, within 1e-6 points.
- One approved version, and one row, per metric, entity, period and bulletin, in both bases.
- `component` in the accepted list; both roles present in each version.

## Lineage

```python
m = json.load(open("dbt/bank_metrics/target/manifest.json", encoding="utf-8"))
m["child_map"]["model.bank_metrics.metric_imor_total"]   # direct children: models, tests, exposures
```

Walk `child_map` breadth-first, keep `model.` and `exposure.` ids, and drop `test.`. Run `dbt parse` first so the
manifest is fresh. Metrics share the definition seeds, so start from the **metric model**, never from a seed.
