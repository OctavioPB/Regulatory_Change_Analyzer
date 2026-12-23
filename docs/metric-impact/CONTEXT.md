# Metric impact: context

Facts to know before writing code. The decision is [ADR-011](../adr/ADR-011-metric-impact.md), the
order of work is [PLAN.md](PLAN.md). Everything under "Verified" was run on 2026-12-23.

## The problem

A regulator changes how a figure is defined. The SQL still runs, the tests still pass, and the
dashboard shows a movement that is a definition, not the business. Nobody is told which metrics are
affected.

**What this module does.** Given a regulatory text, it says which metric definitions it changes,
which dbt models and dashboards depend on them, and proposes a new version of the definition. Code
computes the effect in figures. A person approves.

**Who it is for.** Data and regulatory-reporting teams in banks. The first purpose is a portfolio
piece: one case measured well is worth more than a broad system.

## The anchor case, verified

Source: CNBV monthly bulletins for Banca Múltiple (`BE_BM_YYYYMM.xlsx`). IMOR is the delinquency ratio.

| Version | IMOR formula in the bulletin's note 5/ | In bulletins |
|---|---|---|
| v1 | vencida / (vigente + vencida) | up to 202112 |
| v2 | stage 3 / (stages 1 + 2 + 3 **+ fair value**) | 202201 to 202302 |
| v3 | stage 3 / (stages 1 + 2 + 3) | from 202303 |

- **v1 → v2 is the IFRS 9 adoption**, in force on 1 January 2022, from the resolution published in the
  DOF on 13 March 2020 and later postponed (stated in the 202201 bulletin, sheet `Nota`).
- **v2 → v3 is a publisher's change with no announcement found.** It is visible only in the footnote.
  The note words it as valid "a partir de enero 2022", so it is retroactive by its text.
- **Recomputed:** with the published stage balances, v2 reproduces the published system IMOR in 14 of
  14 months (202201–202302) and v3 in 10 of 10 (202303–202312). Largest difference 1.2e-10 points.

**The same rule moved two series in opposite directions:**

| System IMOR, % | Dec 2021 (v1) | Jan 2022 (v2) | Change |
|---|---|---|---|
| Total portfolio (`CCT`) | 2.051 | 2.437 | +0.387 |
| Credit cards (`CCCTC`) | 3.282 | 2.511 | −0.771 |

For cards, BBVA Research reports that stage 3 starts at 90 days, against 60 days before
([June 2022 note](https://www.bbvaresearch.com/wp-content/uploads/2022/06/20220616-Flash-RESF.pdf)).

**What must not be claimed:**
- That the whole Dec–Jan movement is the definition. One month of real change is mixed in, and v1 and v2
  cannot be computed on the same month with this data. Say "coincides with", never "caused by".
- That v2 → v3 matters in size. It moves the total IMOR by 0.002 to 0.006 points. It is the example of
  a real change that is **not material**, and the tool must say so.

**Two more traps in the same files, useful as tests:**
- **Restatement.** January 2022 was published as 2.437 (202201, 202202) and as 2.595 in 202301, with
  almost the same portfolio. So a figure needs both its period and the bulletin that published it.
- **Perimeter.** American Express has 12,799 million pesos of cards in Dec 2020 and 0 from Nov 2021 in
  this table. The reason was not checked.

## Data source

| Topic | Verified |
|---|---|
| URL | `https://portafolioinfo.cnbv.gob.mx/PortafolioInformacion/BE_BM_YYYYMM.xlsx`. 202308 and 202309 have `%20` before the period |
| Found | 202007, 202008, 202011–202102, 202112–202405, 202409 |
| Not found (404) | 202009, 202010, 202103–202111, 202406, and every later month tried (202412, 202503, 202506, 202512, 202608–202611). Other months were not tried |
| Coverage of the series | Each sheet carries the period, the month before and the same month a year before. `CCT` and `CCCTC` cover 201907–202312 except 201909, 201910, 202003–202005 and 202009 |
| Stage balances | Sheet `EF Resumen`, by bank and system, for the bulletin's own month: stages 1–3 by product (commercial, consumer, housing), fair value and provisions as totals, from 202201 |
| Balances before IFRS 9 | `EF Resumen` also exists in 202007, 202008, 202011, 202101 and 202102 (not 202012 nor 202112), with performing (`vigente`) and past due (`vencida`) by product. IMOR, ICOR and expected loss v1 reproduce in those 5 months |
| Not found | Balances below the product level (cards, payroll...) and fair value by product. Card IMOR is **published only, not recomputable**; consumer and housing IMOR v2 cannot be recomputed (their denominator adds fair value), v3 can |
| Expected loss | The bulletin's "Pérdida esperada" (note 7/) is provisions / portfolio, without fair value since 202201. Reproduces 24 of 24 months |
| TLS | The server omits its intermediate certificate. The `cnbv-bulletins` skill completes the chain. Never disable verification |
| Terms of use | **Settled 2026-12-23 by the owner's legal review: open data, on the condition that every use cites the source with the date it was collected.** Enforced in code: `fetch` records URL, SHA-256 and collection date per file (`manifest.csv`); `build`/`fixture` refuse an uncited file and write `bulletins_sources.csv`; every metric row carries `source_url` and `source_collected_on` (tested not null); the chart prints the citation. What was found before the review: the bulletins carry no licence (sheets `Nota`, `Presentación`: published under art. 4 XXIII of the Ley de la CNBV "para proveer a los mercados y al público en general información"). The portal's "Términos y Condiciones" link goes to the generic `gob.mx/terminos`: personal, non-commercial use, no reproduction or redistribution. The open data decree (DOF 2015-02-20) covers órganos desconcentrados and makes catalogued data free to reuse citing the source, but the datos.gob.mx catalogue lists one CNBV dataset (security incidents, CC BY 4.0), not the bulletins. Contact for the portal: portafoliodeinformacion@cnbv.gob.mx |

**Consequence:** this file series cannot feed a live monthly service. Newer figures are in Power BI
views on the CNBV portal, whose export was not tested. The module is a historical demonstration until
another source is found.

## Terms

| Term | Meaning here |
|---|---|
| Component | A balance used in a formula: `stage1`, `stage2`, `stage3`, `fair_value`, `performing`, `past_due`, `provisions` |
| Metric definition | A versioned formula: components in the numerator and the denominator, with its dates and source |
| `valid_from` / `valid_to` | First and last reference period the formula applies to |
| `published_from` / `published_to` | First and last bulletin that used it. v2 and v3 share `valid_from` and differ here |
| Direct impact | The text changes the definition itself. **This is what the model decides** |
| Transitive impact | Everything downstream in the dbt graph. **Code computes it; it is never a model result** |
| ICOR | Coverage: provisions / stage 3 (before 2022: / past due) |
| CUB | Circular Única de Bancos, the CNBV's general provisions for banks |

## What already exists in this repo

| Need | Reuse |
|---|---|
| Local model, JSON-schema output, temperature 0 | `src/services/llm.get_client()` with `LLM_PROVIDER=ollama` |
| Embeddings | `src/mapping/embedder.py` (bge-m3); always check `available()` |
| Quotes and figures checked against the source | `src/radar/gate.py` (`_spaces`, quote check), `src/radar/numbers.py` (`unsupported`) |
| One retry with feedback written by code | the pattern in `src/radar/agent.py` |
| DOF texts | `src/ingestion/dof_sidof.py` |
| Real amendments with no metric impact, as negatives | `evals/data/ecfr/`, `evals/data/mx/` (16 frozen cases) |

**Lessons that bind this module** ([KNOWLEDGE_LEARNED](../KNOWLEDGE_LEARNED.md)):
- qwen3 4B fails multi-hop agent questions (5/9). So the workflow is fixed; the model does not choose steps.
- Small models skip optional lookups (3.3). So code loads the metric catalogue into the prompt.
- A small reviewer approves everything (3.4). So its approval is never a quality signal.
- One case is noise (1.2) and graders have bugs (1.3).
