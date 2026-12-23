"""Verbatim span checks shared by every gate that asks a model to quote its source.

Used by the radar's publication gate (``radar/gate.py``) and the obligation extractor (ADR-003). A quote
passes when it occurs in the source after normalising whitespace, non-breaking spaces, typographic quotes
and dashes, and case. This proves provenance, not faithfulness: a person still reads the paraphrase.
"""
import re

_TYPOGRAPHY = str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'", "–": "-", "—": "-"})


def normalise(text: str) -> str:
    """Normalise whitespace and typographic quotes / dashes for the verbatim comparison."""
    t = (text or "").replace("\u00a0", " ").translate(_TYPOGRAPHY)
    return re.sub(r"\s+", " ", t).strip().lower()


def occurs(quote: str, source: str) -> bool:
    """Whether ``quote`` (non-empty) occurs verbatim in ``source``, modulo ``normalise``."""
    q = normalise(quote)
    return bool(q) and q in normalise(source)


def occurs_ignoring_spaces(quote: str, source: str) -> bool:
    """Like ``occurs``, but blind to every space. PDF text layers split words ("legít imos", "in icio"); a
    model that quotes the word whole is still quoting the source. Used where the source is PDF-extracted law
    text (ADR-003); the radar keeps the stricter ``occurs``."""
    q = re.sub(r"\s+", "", normalise(quote))
    return len(q) >= 10 and q in re.sub(r"\s+", "", normalise(source))
