# dbt project: bank_metrics

Metrics of Mexican banks with **versioned definitions**. Use the `dbt-metric-definitions` skill before
changing anything here. Context: `docs/metric-impact/CONTEXT.md`.

- Layers: `staging` (one per bulletin sheet) → `intermediate/int_balances_long` → `metrics` (one model per
  metric, one macro call) → `marts` → exposures.
- A formula lives in the seeds, never in a model. An old version is closed, never edited or deleted.
- Every row keeps `bulletin` and `period`. A figure without both is ambiguous: the CNBV restates.
- `as_published` reproduces what the CNBV printed. `current` applies the latest formula to its whole validity.
- Missing (`n.a.`, `n. d.`) stays null. Zero stays zero.
- Never draw or compute a change across two definition versions without marking the break.
- Do not commit `target/`, `*.duckdb` or downloaded workbooks. `fixtures/bulletins_long.csv` (system rows,
  from `python -m src.metric_impact.bulletins fixture`) is the frozen input; the default build reads it, with
  `fixtures/bulletins_sources.csv`, the citation of each file.
- **Every figure is cited with its collection date** (the condition of the open data). Every value links to a
  cited file (`relationships` test), and every metric row carries `source_url` and `source_collected_on`. A new
  model or mart that drops them is wrong.
- Run dbt **from this directory** (`dbt build --profiles-dir .`): dbt resolves relative paths from the cwd.
- `macros/metric_ratio.sql` is the only formula renderer. It returns `value_recomputed` only when every
  component of the version is present (`components_missing` counts the rest) and carries `value_published`
  beside it. Marts are per subject, never one over every metric.
