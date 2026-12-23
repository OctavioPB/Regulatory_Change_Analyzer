"""Numbers, percentages and dates as canonical facts, for the gate's check 4 (ADR-008).

Every number, percentage and date in a summary must appear in the source text. Both sides are
reduced to the same canonical tokens first, so the check is about values, not spelling:

* "treinta días" and "30 días"                 → ``N:30``
* "15 %", "15%", "quince por ciento", "15 percent" → ``P:15``
* "18 de diciembre de 2026", "December 18, 2026", "18/12/2026", "2026-12-18" → ``D:2026-12-18``
* "1,000,000" and "1.000.000" (thousands)      → ``N:1000000``; "2.5" and "2,5" → ``N:2.5``

A date in the source also yields its parts (day, month-day, year), so a summary that says only
"in 2026" or "on December 18" still matches. Citation tags (``[REG-3]``) are not numbers.
"""
from __future__ import annotations

import re
import unicodedata

_MONTHS = {
    "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7, "agosto": 8,
    "septiembre": 9, "setiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12,
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6, "july": 7, "august": 8,
    "september": 9, "october": 10, "november": 11, "december": 12,
}
_MONTH_RE = "|".join(sorted(_MONTHS, key=len, reverse=True))

_UNITS = {
    "cero": 0, "un": 1, "uno": 1, "una": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6,
    # "once" (11) is left out: in English it means "one time"
    "siete": 7, "ocho": 8, "nueve": 9, "diez": 10, "doce": 12, "trece": 13, "catorce": 14,
    "quince": 15, "dieciseis": 16, "diecisiete": 17, "dieciocho": 18, "diecinueve": 19, "veinte": 20,
    "veintiuno": 21, "veintiun": 21, "veintiuna": 21, "veintidos": 22, "veintitres": 23,
    "veinticuatro": 24, "veinticinco": 25, "veintiseis": 26, "veintisiete": 27, "veintiocho": 28,
    "veintinueve": 29,
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20,
}
_TENS = {
    "treinta": 30, "cuarenta": 40, "cincuenta": 50, "sesenta": 60, "setenta": 70, "ochenta": 80,
    "noventa": 90,
    "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
}
_HUNDREDS = {
    "cien": 100, "ciento": 100, "doscientos": 200, "doscientas": 200, "trescientos": 300,
    "trescientas": 300, "cuatrocientos": 400, "cuatrocientas": 400, "quinientos": 500, "quinientas": 500,
    "seiscientos": 600, "seiscientas": 600, "setecientos": 700, "setecientas": 700,
    "ochocientos": 800, "ochocientas": 800, "novecientos": 900, "novecientas": 900,
}
# Words that are numbers only in context ("un", "una", "one") are converted only before a noun of
# quantity would be guesswork; they are left alone unless part of a longer number.
_AMBIGUOUS = {"un", "una", "uno", "one"}

_TAG = re.compile(r"\[(?:REG|CON)-[A-Za-z0-9]+\]")


def fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text or "")
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).lower()


def _words_to_digits(text: str) -> str:
    """Replace number words (0–999, Spanish and English) with digits."""
    tokens = re.split(r"(\s+|-)", text)
    out: list[str] = []
    i = 0
    while i < len(tokens):
        value, j = _parse_number(tokens, i)
        if value is None:
            out.append(tokens[i])
            i += 1
            continue
        out.append(str(value))
        i = j
    return "".join(out)


def _word(tokens: list[str], i: int) -> str:
    return re.sub(r"[^a-z]", "", tokens[i]) if i < len(tokens) else ""


def _skip_sep(tokens: list[str], i: int) -> int:
    while i < len(tokens) and (not tokens[i].strip() or tokens[i] == "-"):
        i += 1
    return i


def _parse_number(tokens: list[str], i: int) -> tuple[int | None, int]:
    """Longest number phrase starting at token ``i``: (value, index after it) or (None, i)."""
    start = i
    total, used, last = 0, 0, i
    w = _word(tokens, i)
    if w in _HUNDREDS:
        total, used, last = _HUNDREDS[w], 1, i + 1
        i = _skip_sep(tokens, i + 1)
        w = _word(tokens, i)
        if w in ("y", "and"):  # "one hundred and five" (English only; Spanish has no "y" here)
            i = _skip_sep(tokens, i + 1)
            w = _word(tokens, i)
    if w in _TENS:
        total += _TENS[w]
        used, last = used + 1, i + 1
        k = _skip_sep(tokens, i + 1)
        if _word(tokens, k) == "y":
            k2 = _skip_sep(tokens, k + 1)
            if _word(tokens, k2) in _UNITS and _UNITS[_word(tokens, k2)] < 10:
                total += _UNITS[_word(tokens, k2)]
                last = k2 + 1
        elif _word(tokens, k) in _UNITS and 0 < _UNITS[_word(tokens, k)] < 10:  # "thirty-five"
            total += _UNITS[_word(tokens, k)]
            last = k + 1
    elif w in _UNITS:
        if used == 0 and w in _AMBIGUOUS:
            return None, start
        total += _UNITS[w]
        used, last = used + 1, i + 1
    if used == 0:
        return None, start
    return total, last


def _canon_number(raw: str) -> str:
    s = raw.strip()
    if re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?", s):      # "1,000,000" / "1,000.50"
        s = s.replace(",", "")
    elif re.fullmatch(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?", s):    # "1.000.000" / "1.000,50"
        s = s.replace(".", "").replace(",", ".")
    else:                                                      # "2.5" / "2,5" / "30"
        s = s.replace(",", ".")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s.lstrip("0") or "0"


_DATE_ES = re.compile(rf"\b(\d{{1,2}})\s+de\s+({_MONTH_RE})(?:\s+(?:de|del)\s+(\d{{4}}))?\b")
_DATE_EN_MDY = re.compile(rf"\b({_MONTH_RE})\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(\d{{4}}))?\b")
_DATE_EN_DMY = re.compile(rf"\b(\d{{1,2}})\s+({_MONTH_RE})(?:,?\s+(\d{{4}}))?\b")
_DATE_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_DATE_DMY = re.compile(r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{4})\b")
_PERCENT = re.compile(r"(\d+(?:[.,]\d+)?)\s*%")
_NUMBER = re.compile(r"(?<![\w.,])\d+(?:[.,]\d+)*(?![\w])")


def _date_tokens(y: str | None, m: int, d: int, expand: bool) -> set[str]:
    if not (1 <= m <= 12 and 1 <= d <= 31):
        return set()
    out = {f"DM:{m:02d}-{d:02d}"} if y is None else {f"D:{int(y):04d}-{m:02d}-{d:02d}"}
    if expand:
        out.add(f"DM:{m:02d}-{d:02d}")
        out.add(f"N:{d}")
        if y is not None:
            out.add(f"N:{int(y)}")
    return out


def facts(text: str, *, expand: bool = False) -> set[str]:
    """Canonical number / percentage / date tokens in ``text``.

    ``expand=True`` (for source texts) also yields the parts of each date, so a summary that cites
    only the year or the day and month still matches.
    """
    s = fold(_TAG.sub(" ", text or ""))
    s = re.sub(r"\bpor\s+ciento\b|\bper\s*cent\b|\bpercent\b", "%", s)   # before "ciento" becomes 100
    s = _words_to_digits(s)
    out: set[str] = set()

    def take(pattern: re.Pattern, build) -> None:
        nonlocal s
        for m in list(pattern.finditer(s)):
            out.update(build(m))
        s = pattern.sub(" ", s)

    take(_DATE_ISO, lambda m: _date_tokens(m.group(1), int(m.group(2)), int(m.group(3)), expand))
    take(_DATE_DMY, lambda m: _date_tokens(m.group(3), int(m.group(2)), int(m.group(1)), expand))
    take(_DATE_ES, lambda m: _date_tokens(m.group(3), _MONTHS[m.group(2)], int(m.group(1)), expand))
    take(_DATE_EN_MDY, lambda m: _date_tokens(m.group(3), _MONTHS[m.group(1)], int(m.group(2)), expand))
    take(_DATE_EN_DMY, lambda m: _date_tokens(m.group(3), _MONTHS[m.group(2)], int(m.group(1)), expand))
    take(_PERCENT, lambda m: {f"P:{_canon_number(m.group(1))}"} | ({f"N:{_canon_number(m.group(1))}"} if expand else set()))
    for m in _NUMBER.finditer(s):
        out.add(f"N:{_canon_number(m.group(0))}")
    return out


def unsupported(summary: str, sources: list[str]) -> list[str]:
    """Facts in ``summary`` that no source contains (sorted, human-readable)."""
    available: set[str] = set()
    for text in sources:
        available |= facts(text, expand=True)
    return sorted(facts(summary) - available)
