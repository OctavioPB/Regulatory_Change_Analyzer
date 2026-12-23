"""Deterministic obligation candidates (ADR-003 step 1): sentences with deontic markers.

One candidate per sentence (the register's granularity; ADR-003 open question 1). Permissions ("podrá",
"may") are not candidates; "no podrá" / "may not" are prohibitions. Definitions and interpretive clauses
("se entenderá", "deberá entenderse") are skipped. Everything here is cheap and auditable: the model only
ever sees sentences this module selected.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from src.nlp.section_splitter import split_into_sections

_MARKERS: list[tuple[str, re.Pattern]] = [(kind, re.compile(p, re.IGNORECASE)) for kind, p in [
    ("prohibition", r"\bqueda(?:n|r[áa]n?)?\s+(?:estrictamente\s+)?prohibid[oa]s?\b"),
    ("prohibition", r"\bse\s+proh[íi]ben?\b"),
    ("prohibition", r"\bno\s+podr[áa]n?\b"),
    ("prohibition", r"\bestar[áa]n?\s+impedid[oa]s?\b"),
    ("prohibition", r"\bshall\s+not\b|\bmust\s+not\b|\bmay\s+not\b|\b(?:is|are)\s+prohibited\b"),
    ("obligation", r"\bdeber[áa]n?\b"),
    ("obligation", r"\bestar[áa]n?\s+obligad[oa]s?\b"),
    ("obligation", r"\btendr[áa]n?\s+(?:la\s+)?obligaci[óo]n\b"),
    ("obligation", r"\b(?:es|son|ser[áa]n?)\s+obligatori[oa]s?\b"),
    ("obligation", r"\bshall\b|\bmust\b|\b(?:is|are)\s+required\s+to\b"),
]]
_INTERPRETIVE = re.compile(r"\bdeber[áa]n?\s+entenderse\b|\bse\s+entender[áa]n?\b|\bshall\s+mean\b|"
                           r"\bshall\s+have\s+the\s+meaning\b", re.IGNORECASE)
_SENTENCE_END = re.compile(r"(?<=[.;:])\s+(?=(?:[IVXLC]+\.|[a-z]\)|\d+\.|[A-ZÁÉÍÓÚÑ(«\"]))")
_PREAMBLE_KEYS = {"__preamble__", "__document__"}


@dataclass(frozen=True)
class Candidate:
    article_key: str
    sentence: str
    kind: str           # obligation | prohibition
    marker: str


def sentences(text: str) -> list[str]:
    flat = " ".join((text or "").split())
    return [s.strip() for s in _SENTENCE_END.split(flat) if len(s.strip()) >= 25]


def deontic(sentence: str) -> tuple[str, str] | None:
    if _INTERPRETIVE.search(sentence):
        return None
    for kind, rx in _MARKERS:
        if m := rx.search(sentence):
            return kind, m.group(0)
    return None


def article_candidates(article_key: str, body: str) -> list[Candidate]:
    out = []
    for s in sentences(body):
        if (found := deontic(s)) is not None:
            out.append(Candidate(article_key, s, found[0], found[1]))
    return out


def document_candidates(text: str, articles: set[str] | None = None) -> list[Candidate]:
    """Candidates for every article of a text, or only for ``articles`` (keys as ``split_into_sections``
    returns them, e.g. "artículo 107 bis", the same keys ``RegulatoryChange.article_ref`` uses)."""
    out: list[Candidate] = []
    for key, body in split_into_sections(text or "").items():
        if key in _PREAMBLE_KEYS and len(split_into_sections(text)) > 1:
            continue
        if articles is not None and key not in articles:
            continue
        out.extend(article_candidates(key, body))
    return out
