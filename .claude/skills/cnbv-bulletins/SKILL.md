---
name: cnbv-bulletins
description: Download, read or parse CNBV monthly bank bulletins (BE_BM_YYYYMM.xlsx) and their IMOR, ICOR and stage balances. Use when fetching CNBV data, building the loader or staging models, checking a published figure, looking for a definition change in the footnotes, or fixing a CNBV TLS error.
---

# CNBV bulletins

`scripts/cnbv_bulletin.py` is tested against the real files. Use it, or move its functions into
`src/metric_impact/bulletins.py`; do not write a new parser from zero.

```bash
S=.claude/skills/cnbv-bulletins/scripts/cnbv_bulletin.py
python $S fetch 202112 202201 202302 202303        # to data/cache/cnbv (ignored by git)
python $S notes     data/cache/cnbv/BE_BM_202303.xlsx   # methodology footnotes
python $S system    data/cache/cnbv/BE_BM_202201.xlsx   # published portfolio and IMOR, 3 periods
python $S recompute data/cache/cnbv/BE_BM_202303.xlsx   # published against both formulas (202201 on)
```

`fetch` exits with 1 when a month is missing. Known gaps are listed in `docs/metric-impact/CONTEXT.md`.

## Layout

| Sheet | Content |
|---|---|
| `Portadilla II` | Footnotes with the formulas. **Compare them between months: this is where definitions change** |
| `CCT` | Total portfolio by bank: balance, IMOR, ICOR, expected loss, each for 3 periods |
| `CCCTC` | Credit cards, same layout. Other `CC…` sheets are other portfolios |
| `EF Resumen` | Balance sheet with stages 1, 2, 3 and fair value; banks in columns (from 202201) |
| `Nota` | Statements on comparability |

The 3 periods are: same month a year before, previous month, current month.

## Traps

- **Period headers have three formats:** `Dic 2021`, a date cell, `202201`. Use `period()`.
- **Missing has several spellings:** `n.a`, `n.a.`, `n. a.`, `n. d.`. Convert to null, not to 0.
- **Row and column order changes** between months: banks are sorted by size. Match by name, never by position.
- **Labels change case** ("Cartera de crédito" / "Cartera de Crédito"). Compare in lower case.
- **`EF Resumen` starts one row lower in some months.** Find rows by label.
- **Stage rows repeat** further down as interest income. Take the first match that starts with "Cartera".
- **A period can appear with different values** in different bulletins. Keep both, with the bulletin.
- **"Sistema"** consolidates banks with some of their SOFOM subsidiaries, and that list changes. See `Portadilla II`.

## TLS

The server does not send its intermediate certificate. The script adds it after checking its SHA-256.
If the pin fails, look at the new certificate and tell the user. **Never use `verify=False` or `curl -k`.**

## Citation

The bulletins are open data on the condition that every use cites the source **with its collection date**.
`python -m src.metric_impact.bulletins fetch` records URL, SHA-256 and date in `data/cache/cnbv/manifest.csv`;
`sources` backfills files fetched another way. `build` and `fixture` refuse an uncited file. Never publish a
figure, chart or table from these files without the citation.

## Manners

One request at a time, with the pause. On 403 or 429, stop. Tests use a small frozen fixture, not the network.
