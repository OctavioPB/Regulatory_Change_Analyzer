"""Mexican federal financial laws: the closed registry the weekly watcher follows, and the index it reads.

Source: Cámara de Diputados, "Leyes Federales Vigentes" (``LeyesBiblio/index.htm``). One row per law
with its file name, its reform page and the date of its last reform — one request tells which laws
changed since the last run.

Only the laws in ``FEDERAL_FINANCIAL_LAWS`` are downloaded (this app is about financial regulation;
the index lists 300+ laws). A law not in the registry is never fetched; extend the registry on purpose.
"""
from __future__ import annotations

import html as html_lib
import re
from dataclasses import dataclass
from datetime import date

DIPUTADOS = "https://www.diputados.gob.mx/LeyesBiblio"
INDEX_URL = f"{DIPUTADOS}/index.htm"
MIN_INDEX_ROWS = 200   # the index lists 300+ laws; fewer rows means its layout changed


@dataclass(frozen=True)
class LawSpec:
    slug: str        # reform page: LeyesBiblio/ref/<slug>.htm — the stable key in the index
    pdf: str         # consolidated text: LeyesBiblio/pdf/<pdf>.pdf
    name: str


# Financial-sector federal laws (file names and slugs from the index, 2026-12-09)
FEDERAL_FINANCIAL_LAWS: tuple[LawSpec, ...] = (
    LawSpec("lic", "LIC", "Ley de Instituciones de Crédito"),
    LawSpec("lmv", "LMV", "Ley del Mercado de Valores"),
    LawSpec("lritf", "LRITF", "Ley para Regular las Instituciones de Tecnología Financiera"),
    LawSpec("lgoaac", "LGOAAC", "Ley General de Organizaciones y Actividades Auxiliares del Crédito"),
    LawSpec("lgtoc", "LGTOC", "Ley General de Títulos y Operaciones de Crédito"),
    LawSpec("lraf", "LRAF", "Ley para Regular las Agrupaciones Financieras"),
    LawSpec("lfi", "LFI", "Ley de Fondos de Inversión"),
    LawSpec("lisf", "LISF", "Ley de Instituciones de Seguros y de Fianzas"),
    LawSpec("lsar", "LSAR", "Ley de los Sistemas de Ahorro para el Retiro"),
    LawSpec("lacp", "LACP", "Ley de Ahorro y Crédito Popular"),
    LawSpec("lrascap", "LRASCAP", "Ley para Regular las Actividades de las Sociedades Cooperativas de Ahorro y Préstamo"),
    LawSpec("luc", "LUC", "Ley de Uniones de Crédito"),
    LawSpec("lrsic", "LRSIC", "Ley para Regular las Sociedades de Información Crediticia"),
    LawSpec("ltosf", "LTOSF", "Ley para la Transparencia y Ordenamiento de los Servicios Financieros"),
    LawSpec("lpdusf", "LPDUSF", "Ley de Protección y Defensa al Usuario de Servicios Financieros"),
    LawSpec("lpab", "LPAB", "Ley de Protección al Ahorro Bancario"),
    LawSpec("lsp", "LSP", "Ley de Sistemas de Pagos"),
    LawSpec("lbm", "74", "Ley del Banco de México"),
    LawSpec("ltfccg", "256", "Ley de Transparencia y de Fomento a la Competencia en el Crédito Garantizado"),
    LawSpec("lfpiorpi", "LFPIORPI", "Ley Federal para la Prevención e Identificación de Operaciones con Recursos de Procedencia Ilícita"),
    LawSpec("cff", "CFF", "Código Fiscal de la Federación"),
)


@dataclass(frozen=True)
class IndexEntry:
    slug: str
    pdf: str
    title: str
    published: date | None
    last_reform: date | None     # None: "Sin reforma"


class IndexLayoutError(RuntimeError):
    """The index parsed to too few rows: its layout changed. Fail loudly, mark nothing as gone."""


_ROW_DATE = re.compile(r"DOF\s+(\d{2})/(\d{2})/(\d{4})")


def _date(m: re.Match) -> date:
    d, mth, y = (int(x) for x in m.groups())
    return date(y, mth, d)


def parse_index(page: str) -> dict[str, IndexEntry]:
    """Rows of "Leyes Federales Vigentes", keyed by reform-page slug."""
    out: dict[str, IndexEntry] = {}
    for row in re.split(r"<tr", page, flags=re.I):
        pdf = re.search(r'pdf/([A-Za-z_0-9]+)\.pdf', row)
        ref = re.search(r'ref/([a-z_0-9]+)\.htm', row)
        if not (pdf and ref):
            continue
        text = " ".join(html_lib.unescape(re.sub(r"<[^>]+>", " ", row)).split())
        dates = list(_ROW_DATE.finditer(text))
        title = text[: dates[0].start()] if dates else text
        title = re.sub(r"^[>\s]*\d+\s+", "", title).strip()
        out[ref.group(1)] = IndexEntry(
            slug=ref.group(1), pdf=pdf.group(1), title=title,
            published=_date(dates[0]) if dates else None,
            last_reform=_date(dates[1]) if len(dates) > 1 else None,
        )
    if len(out) < MIN_INDEX_ROWS:
        raise IndexLayoutError(f"the federal-law index parsed to {len(out)} rows (expected ≥ {MIN_INDEX_ROWS})")
    return out
