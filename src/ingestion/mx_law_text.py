"""Text of Mexican federal laws as published by the Cámara de Diputados (LeyesBiblio).

Shared by the weekly federal-law watcher (``services/mx_law_watcher.py``) and the DOF
change-detection eval (``evals/sources/mx_laws.py``).

The consolidated PDF carries things that are not law: page headers ("CÁMARA DE DIPUTADOS…",
"Última Reforma DOF …", "12 de 234"), editorial notes ("Fracción reformada DOF 09-03-2018") and,
at the end, the transitory articles of every past decree. ``clean`` removes them; otherwise every
page would "change" with each reform. The consolidated text is a reference, not the official
version: the DOF decree is, so every new version links to it.
"""
from __future__ import annotations

import io
import re
from datetime import date

_MONTHS = {m: i for i, m in enumerate(
    ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"], 1)}


def pdf_text(data: bytes) -> str:
    from pypdf import PdfReader

    return "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(data)).pages)


_PAGE_NOISE = re.compile(
    r"^\s*(?:CÁMARA DE DIPUTADOS DEL H\. CONGRESO DE LA UNIÓN|Secretaría General|"
    r"Secretaría de Servicios Parlamentarios|Última [Rr]eforma(?: publicada)? DOF.*|TEXTO VIGENTE|"
    r"\d+\s+de\s+\d+)\s*$"
)
_NOTE_HEAD = (r"(?:Art[íi]culos?|P[áa]rrafos?|Fracci(?:ón|ones)|Incisos?|Subincisos?|Apartados?|Cap[íi]tulos?|"
              r"Secci(?:ón|ones)|T[íi]tulos?|Denominaci[óo]n|Numerales?|Fe de erratas|Reforma|Nota|Libro)")
_EDITORIAL_NOTE = re.compile(rf"^\s*{_NOTE_HEAD}\b[^\n]{{0,240}}\bDOF\s+\d{{2}}-\d{{2}}-\d{{4}}[^\n]*$")
_TRANSITORIOS = re.compile(r"(?m)^\s*(?:ART[ÍI]CULOS\s+)?TRANSITORIOS?\b")
_LAST_REFORM = re.compile(r"Última reforma publicada DOF\s+(\d{2})-(\d{2})-(\d{4})", re.I)


def law_name(raw: str) -> str:
    """The law's name: the first non-empty line of the PDF text."""
    return next((" ".join(line.split()) for line in raw.splitlines() if line.strip()), "")


def clean(text: str, law_name: str = "") -> str:
    title = " ".join(law_name.split()).upper()
    keep = []
    for line in text.splitlines():
        stripped = " ".join(line.split())
        if not stripped or _PAGE_NOISE.match(stripped) or (title and stripped.upper() == title):
            continue
        if _EDITORIAL_NOTE.match(stripped):
            continue
        keep.append(line.rstrip())
    body = "\n".join(keep)
    m = _TRANSITORIOS.search(body)
    return body[: m.start()].rstrip() if m else body


def version_date(raw: str) -> date | None:
    """The "Última reforma publicada DOF dd-mm-yyyy" date printed on the consolidated text."""
    m = _LAST_REFORM.search(raw)
    if not m:
        return None
    d, mth, y = (int(x) for x in m.groups())
    return date(y, mth, d)


def parse_reform_links(html: str) -> list[tuple[date, str]]:
    """(DOF date, decree PDF path) for every reform listed on a law's LeyesBiblio/ref page, oldest first."""
    out = set()
    for href, d, mon, y in re.findall(r'href="([^"]*_ref\d+_(\d{2})([a-z]{3})(\d{2})\.pdf)"', html):
        if mon not in _MONTHS:
            continue
        year = int(y) + (2000 if int(y) < 70 else 1900)
        out.add((date(year, _MONTHS[mon], int(d)), href))
    return sorted(out)
