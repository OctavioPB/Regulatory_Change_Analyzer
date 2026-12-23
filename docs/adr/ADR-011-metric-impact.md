# ADR-011: Regulatory impact on data metrics, with dbt and local models

- **Status:** Accepted — 2026-12-23 by the product owner (A2, B2, C1). Phase 1 built in `dbt/bank_metrics/`
  and `src/metric_impact/`; progress in the plan
- **Deciders:** product owner
- **Depends on:** — (related: ADR-004 for sources, ADR-008 for the gate)
- **Context and evidence:** [docs/metric-impact/CONTEXT.md](../metric-impact/CONTEXT.md)
- **Plan:** [docs/metric-impact/PLAN.md](../metric-impact/PLAN.md)

## Context

The app maps a regulatory change to **contracts**. A change can also alter how a **figure** is defined, and
nothing detects that. Verified on CNBV bulletins: the IMOR formula changed in January 2022 with IFRS 9 and
again in March 2023, the second time only in a footnote. Every query kept working both times.

Constraints: local models with under 8 GB of memory; a 4B model that fails multi-hop questions (5/9);
public data only; one developer.

## Options

**A. What the model writes**

| | Option | Pros | Cons |
|---|---|---|---|
| A1 | The model writes SQL or dbt code | Covers any change | Wrong meaning with valid syntax; generated Jinja can read environment variables; hard for a 4B model |
| A2 | **The model fills a versioned definition from a closed list of components; code renders the SQL** | Small, checkable output; every version is kept | Covers ratio metrics only; new components need a person |
| A3 | The model only flags, a person writes | Safest | Shows less; still a good fallback |

**B. Who controls the flow**

| | Option | Pros | Cons |
|---|---|---|---|
| B1 | Agent that chooses its steps | Flexible | Evidence in this repo is against it with small models |
| B2 | **Fixed workflow with model steps between code checks** | Each step can be measured alone | Cannot go off the path |

**C. Where it lives**

| | Option | Pros | Cons |
|---|---|---|---|
| C1 | **`src/metric_impact/` and `dbt/bank_metrics/` in this repo** | Reuses the client, embedder and gate | One more module here |
| C2 | New repository | Clean showcase | Copies the shared code; another unfinished repo |

## Decision

**A2, B2 and C1.**

1. **Definitions are data.** Seeds hold each version with its components, `valid_from`, `valid_to`,
   `published_from`, `published_to`, status and source. One macro renders the SQL. One dbt model per metric, so lineage
   stays per metric.
2. **Two time axes.** Reference period and publishing bulletin. Without both, the 2023 formula and the
   restated January 2022 figure cannot be represented.
3. **The model decides direct impact only.** The dbt graph gives the rest. Metrics of quality are never
   computed on the transitive set, which would hide errors.
4. **Checks in code:** verbatim quotes, figures and dates present in the text, components from the list.
   One retry with feedback, then the case goes to a person.
5. **Nothing is approved by the tool.** It writes `proposed`; a person changes it to `approved` in a pull request.
6. **Files, not Postgres.** DuckDB, seeds and JSON run records. The module does not touch the app's database.
7. **dbt Core 1.12 with `dbt-duckdb`**, pinned. Its `manifest.json` (schema v12) and its lineage were
   tested. dbt v2 also ships DuckDB, but it is new and was not tested here.

## Consequences

- The first version covers ratios. Averages over 12 months, such as ROE, stay out.
- The bulletins found stop in 2024, so this demonstrates history. It is not a live service.
- A footnote is a source of change that the radar does not read.
- The result may be that a model is not needed for detection. The plan accepts that.

## Open questions

1. The materiality threshold, and the phase 3 targets. The owner fixes both before the first run.
2. Who reviews the labels. Someone in regulatory reporting is better than the developer.
3. The CNBV terms of use for publishing derived data.

## Validation

- Published and recomputed system IMOR agree for the 24 months of 2022 and 2023.
- Phase 3 targets on held-out cases, against keyword and embedding baselines.
- From the 2023 footnote alone, the tool proposes v3 and calls it not material.
