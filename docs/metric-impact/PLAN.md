# Metric impact: plan

Read [CONTEXT.md](CONTEXT.md) first. Each phase ends in an exit check. **Do not start a phase before
the previous exit check passes.** Update the status here in the same commit as the work.

| Phase | Result | Status |
|---|---|---|
| 0 | Clean base, radar launched | Exit check passed; radar launch with the owner |
| 1 | dbt project that reproduces the CNBV figures | Exit check passed 2026-12-23 |
| 2 | Labelled eval set | Pending |
| 3 | Impact detection, measured. **Go / no-go** | Pending |
| 4 | Definition proposal and figures | Pending |
| 5 | Pull request with human approval | Pending |
| 6 | Public page and README | Pending |
| 7 | Link with the radar | Optional |

Phases 0 to 3 are enough to show. Phase 1 alone already gives the chart of the anchor case.

## Phase 0. Base

- [x] Commit the radar work that sits uncommitted on `feat/radar`; open its pull request. Merged as #15.
- [ ] Launch the radar with its [runbook](../radar/README.md). Its 28-day window needs calendar time, so it
      starts first and runs while this module is built. *Owner: Neon, secrets, Pages, spike run.*
- [x] Decide ADR-011 (Proposed → Accepted): accepted 2026-12-23. Branch `feat/metric-impact` from `master`.
- [x] Add an optional extra `metrics` to `pyproject.toml`: `dbt-core>=1.12,<1.13`, `dbt-duckdb>=1.12,<1.13`.
      A dry-run resolve with the app's dependencies passed on Python 3.13 and on 3.11.9 (2026-12-23:
      dbt-core 1.12.8, dbt-duckdb 1.12.0, duckdb 2.0.1, protobuf 6.33.6).

*Exit:* `python -m pytest` and `ruff check` pass with `.[dev,metrics]` installed. **Passed 2026-12-23** on
Python 3.11.9 in a clean venv: 398 passed, 1 skipped (`numpy`, from the `ml` extra), ruff clean.

## Phase 1. dbt project (`dbt/bank_metrics/`)

Skills: `cnbv-bulletins`, `dbt-metric-definitions`.

- [x] `src/metric_impact/bulletins.py`: the skill's script turned into a loader (the script is now a wrapper
      over it). Output: one long Parquet file with bulletin, period, entity, sheet, portfolio, item, value,
      status and the file's SHA-256; `fixture` writes the system rows as CSV.
- [x] Keep `n.a.`, `n. a.`, `n. d.` and `0` distinct. A missing value is never zero (`value_status`).
- [x] Staging → `int_balances_long` → one model per metric → marts → exposures for dashboards.
- [x] Definitions as seeds, v1 to v3, for IMOR, ICOR and expected loss. Total portfolio is the
      denominator of these, not a ratio, so it is not a metric of its own.
- [x] 36 metrics, 85 definition versions, across 15 portfolios.
- [x] Mark each metric `recomputable` (10) or published only (26): `metric_catalog.recomputable`.
- [x] Tests: published = recomputed for the system within 1e-6 points; exactly one approved version per
      metric, period and bulletin; every version has both roles and a source; components in the closed list.
- [x] [Chart](imor_definition_breaks.svg) of the total and card IMOR (`python -m src.metric_impact.chart`).

*Exit:* `dbt build` passes offline from a small frozen fixture, and reproduces the 24 months of 2022 and
2023 for the system total. **Passed 2026-12-23**: 193 nodes, 138 tests, from `fixtures/bulletins_long.csv`
(31 bulletins, system rows) and its citations `fixtures/bulletins_sources.csv`. IMOR v2 14/14 months, v3 10/10, ICOR and expected loss 24/24, largest
difference 5.3e-9 points. v1 also reproduces the 5 months whose bulletin carries the balances. A mutation
(fair value added to v3) fails the two reproduction tests on exactly the 10 v3 months.

**Found while building it** (also in [CONTEXT.md](CONTEXT.md)):
- Consumer and housing IMOR v2 cannot be recomputed: v2 adds fair value, which is not split by product. The
  14 months are marked incomplete (a break), not estimated. v3 reproduces 10/10 for both.
- `CCG EyM` prints its IMOR header one column off its data: the loader reads measures by blocks of three.
- dbt resolves relative paths from the working directory: run it from `dbt/bank_metrics`.

## Phase 2. Eval set (`evals/data/metric_impact/`)

Skill: `metric-impact-eval`.

- [x] Write the labelling rules before labelling. **Label only direct impact.** → `evals/data/metric_impact/RULES.md` (2026-12-23)
- [~] Positives: the 2020 resolution (v1 → v2) and the 2023 footnote (v2 → v3) are the two confirmed. Search
      the DOF for more CNBV resolutions that change a definition in the catalogue. Target: 10.
      **2026-12-24: 5 real positives proposed** (`cub-ifrs9-2020`, `cub-ifrs9-precisions-2021`,
      `cnbv-bulletin-note5-2023` in dev; `cub-b6-roa-housing-2024`, `cub-b6-concurso-2014` in held-out). Search:
      a SIDOF sweep of every CUB amending resolution in the header of the CNBV's consolidated CUB (178 dates,
      2006–2026, 236 notes). Only five resolutions with text name B-6 in their amending clause (2007, 2011, 2014,
      2017, 2024), plus the Anexo 33 substitutions of 2020, 2021 and 2025 published as PDF. The real set is
      unlikely to reach 10 positives from the CUB alone; other sources (CNBV bulletin footnotes over more months,
      the SOFOM and popular-sector rules) are the next place to look. See `evals/data/metric_impact/CHANGES.md`.
- [~] Negatives: the 16 frozen amendments, after a person confirms each. Target: at least as many as
      positives, including texts that mention credit portfolios without changing a formula.
      **2026-12-24: 24 proposed**: the 16 frozen cases plus 8 CUB resolutions of the same instrument. The CUB ones
      are the hard ones: an IFRS 9 postponement, a provisions methodology that names IMOR, capital, two reporting changes and a postponement, the 2017 reserves and recoveries reform of B-6, and the 2025
      substitution of Anexo 33 with B-6 unchanged.
- [ ] If fewer than 10 real positives exist, add constructed ones. Report them **separately, always**.
      Pending: write them after a person confirms the real ones, so they cover what the real set lacks.
- [x] Freeze the texts with URL, date and SHA-256. Split into development and held-out before any prompt.
      `scripts/freeze_metric_impact_cases.py` writes `evals/data/metric_impact/<id>.json[.gz]` (URL, publication
      and collection dates, SHA-256 of the bytes used, text SHA-256). Splits by rule; no text is in both splits
      (checked by `evals/metric_impact.load`). Grader: `evals/metric_impact.py`, tested with a perfect and an
      empty prediction (`tests/test_metric_impact_eval.py`).
- [ ] **A person confirms every label** (`labelled_by`, `labelled_on`; not the proposer). All 29 are proposals by
      the assistant, written from the text and the catalogue before any model run; doubts are in each `rationale`.
      The grader ignores unconfirmed cases.

*Exit:* labels are committed before the first model run, and the git history shows it.

## Phase 3. Impact detection. Go / no-go

Skill: `metric-impact-step`.

- [ ] `extract.py` (model): what changes, from when, with verbatim quotes.
- [ ] `gate.py` (code): quotes exist, figures and dates exist, dates are valid.
- [ ] `candidates.py` (code): rank the catalogue by keywords and embeddings.
- [ ] `decide.py` (model): for each candidate, `changes`, `mentions_only` or `unrelated`, with a quote.
- [ ] `lineage.py` (code): downstream closure from `manifest.json`.
- [ ] Compare four arms on the same cases: keywords; embeddings; model with keywords; model with both.

*Exit, on the held-out set. Targets proposed; the owner fixes them before running:*

| Measure, direct impact only | Target |
|---|---|
| Recall | ≥ 0.90 |
| Precision | ≥ 0.70 |
| Negatives with no metric flagged | ≥ 0.80 |
| Gain over the best arm without a model | at least 2 cases |

**No-go:** if the model does not beat the simple arms, publish that result, keep the simple arm and skip
the `decide` step. That is a finding, not a failure.

## Phase 4. Proposal and figures

- [ ] `propose.py` (model): a new row of components from the closed list. **Never SQL or Jinja.**
- [ ] Code validates it, writes it as `status: proposed`, and builds into a throwaway DuckDB file.
- [ ] Report per metric: before, after, difference, and whether it passes a materiality threshold the owner sets.
- [ ] When components are missing (v1 → v2), say "break in series, not computable". Never estimate.

*Exit:* from the 2023 footnote text alone, it proposes v3 and reports a non-material change.

## Phase 5. Approval

- [ ] `python -m src.metric_impact.run <text>` writes a branch and a pull request body: quote, affected
      metrics, downstream models, figures, and what the model is unsure of.
- [ ] The person opens the pull request. The tool never merges and never sets `approved`.
- [ ] CI job: `dbt build` on the fixture, without a model.

*Exit:* one real pull request, reviewed by a person, stays visible in the repo.

## Phase 6. Public evidence

- [ ] README section in English that starts with the anchor case, not the architecture.
- [ ] Static page with stored results: chart, eval table with its errors, limits. No live model.
- [x] Read the CNBV terms of use before publishing derived data. Settled 2026-12-23 by the owner's legal
      review: open data, cited with the collection date every time (see [CONTEXT.md](CONTEXT.md)). The page
      must show the citation next to each figure.

**Wording for the CV, only with measured figures:** "Built a regulatory impact workflow that maps Mexican
banking rule changes to affected dbt metrics using local LLMs and lineage: [P] precision and [R] recall on
[N] held-out changes." Not "agent", and not "in production": the workflow is fixed and runs on demand.

## Phase 7. Link with the radar (optional)

- [ ] A radar entry that affects banks can be sent to `run.py` by hand. The scheduled job does not call it:
      it needs a local model.

## Out of scope

User interface, Postgres tables, other sectors, US data, dbt Cloud, automatic merge, fine-tuning.

## Risks

| Risk | Signal | Response |
|---|---|---|
| Too few real definition changes | < 10 positives in phase 2 | Report the small N; constructed cases apart; make no general claim |
| The catalogue is too easy | Keywords alone reach the targets | Add neighbouring metrics, or accept the no-go |
| A 4B model is not enough | Fails the targets in development | Try gemma4 26B once; record latency; do not tune on held-out |
| The source disappears | 404 on known files | Work from the frozen fixture |
| It competes with the job search | A phase drags on | Stop at phase 3 and publish |
