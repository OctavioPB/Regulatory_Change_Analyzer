# Fixtures

Frozen input for an offline `dbt build`.

| File | Content |
|---|---|
| `bulletins_long.csv` | The system rows (`Sistema`) of 31 CNBV bulletins, 2020-07 to 2023-12: every printed number, with its bulletin, period and the SHA-256 of the file it came from |
| `bulletins_sources.csv` | One citation per bulletin: URL, SHA-256 and the date it was collected |

## Source and citation

Comisión Nacional Bancaria y de Valores (CNBV), *Boletín estadístico de Banca Múltiple*, Portafolio de
Información, <https://portafolioinfo.cnbv.gob.mx/>. The exact URL and collection date of each bulletin are
in `bulletins_sources.csv`. All 31 were collected on 2026-12-23.

These are open data on the condition that every use cites the source with the date it was collected. Keep
the citation with any figure taken from these files.

The CNBV states that its figures are subject to revision and that each bulletin reflects the information
available when it was prepared (sheet `Nota`). A period can carry different values in different bulletins.

## Regenerate

```bash
python -m src.metric_impact.bulletins fetch 202007 202008 ...     # records URL, SHA-256, collection date
python -m src.metric_impact.bulletins fixture data/cache/cnbv     # refuses any file without its citation
```
