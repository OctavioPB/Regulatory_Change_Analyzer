"""Deadlines from the source text (ADR-002): transitory articles of Mexican decrees, SEC "DATES:" lines.

Deterministic, no model. Every result is a **proposal** carrying the verbatim sentence it came from; a person
confirms it before it becomes an action's due date. When a sentence states a period this module cannot
resolve to a calendar date (business days, a date set by a later regulation) the date stays ``None`` and
the sentence is still returned, so nothing is silently dropped.

Mexican consolidated laws (Cámara de Diputados) end with the transitory articles of every reform decree,
each block headed by "Publicado en el Diario Oficial de la Federación el <date>". ``decree_block`` picks the
block of one publication date; ``mx_law_text.clean`` removes these blocks from the analysed text, which is
why they are extracted here, from the raw text, and stored on their own.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date, timedelta

MONTHS_ES = {"enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7,
             "agosto": 8, "septiembre": 9, "setiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12}
MONTHS_EN = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july",
                                          "august", "september", "october", "november", "december"], 1)}

_UNITS = {"un": 1, "uno": 1, "una": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7,
          "ocho": 8, "nueve": 9, "diez": 10, "once": 11, "doce": 12, "trece": 13, "catorce": 14, "quince": 15,
          "dieciseis": 16, "diecisiete": 17, "dieciocho": 18, "diecinueve": 19, "veinte": 20,
          "veintiun": 21, "veintiuno": 21, "veintidos": 22, "veintitres": 23, "veinticuatro": 24,
          "veinticinco": 25, "veintiseis": 26, "veintisiete": 27, "veintiocho": 28, "veintinueve": 29}
_TENS = {"treinta": 30, "cuarenta": 40, "cincuenta": 50, "sesenta": 60, "setenta": 70, "ochenta": 80,
         "noventa": 90}
_HUNDREDS = {"cien": 100, "ciento": 100, "doscientos": 200, "doscientas": 200, "trescientos": 300,
             "trescientas": 300, "cuatrocientos": 400, "quinientos": 500, "seiscientos": 600,
             "setecientos": 700, "ochocientos": 800, "novecientos": 900}
_NUMBER_WORD = "|".join(sorted({*_UNITS, *_TENS, *_HUNDREDS, "y"}, key=len, reverse=True))


def _fold(s: str) -> str:
    """Lower case, no accents, single spaces: PDF text layers split words and drop accents."""
    s = unicodedata.normalize("NFKD", s)
    return " ".join("".join(c for c in s if not unicodedata.combining(c)).lower().split())


def spanish_number(words: str) -> int | None:
    """'noventa' → 90, 'ciento ochenta' → 180, 'trescientos sesenta y cinco' → 365, '90' → 90."""
    words = _fold(words)
    if words.isdigit():
        return int(words)
    total, seen = 0, False
    for w in words.split():
        if w == "y":
            continue
        for table in (_HUNDREDS, _TENS, _UNITS):
            if w in table:
                total += table[w]
                seen = True
                break
        else:
            return None
    return total if seen else None


@dataclass(frozen=True)
class Deadline:
    kind: str                 # entry_into_force | transitory | regulator_deadline | effective | compliance
    date: date | None         # None: stated but not resolvable here (business days, later regulation)
    quote: str                # the verbatim sentence
    article: str = ""         # "Primero", "Único", "DATES"
    note: str = ""


# ── Mexico: decree transitorios ───────────────────────────────────────────────

_PUBLISHED = re.compile(r"Publicad[oa]\s+en\s+el\s+Diario\s+Oficial\s+de\s+la\s+Federaci[oó]n\s+el\s+"
                        r"(\d{1,2})\s+de\s+([a-záéíóú]+)\s+de\s+(\d{4})", re.I)
_TRANS_HEAD = re.compile(r"(?m)^\s*(?:Art[íi]culos?\s+)?Transitorios?\s*\.?\s*$", re.I)
_SIGNATURE = re.compile(r"(?m)^\s*(?:Ciudad\s+de\s+M[ée]xico|M[ée]xico,\s*D\.\s*F\.|En\s+cumplimiento\s+de\s+lo\s+dispuesto)")
_ORDINAL = re.compile(r"(?m)^\s*(?:Art[íi]culo\s+)?(Primer[oa]?|Segund[oa]|Tercer[oa]?|Cuart[oa]|Quint[oa]|Sext[oa]|"
                      r"S[ée]ptim[oa]|Octav[oa]|Noven[oa]|D[ée]cim[oa](?:\s+\w+)?|[ÚU]nic[oa])\s*(?:\.\s*[-–—]?|[-–—])", re.I)


def decree_block(raw_text: str, published: date) -> str | None:
    """The transitory block of the decree published on ``published``, from a consolidated law text."""
    hits = [m for m in _PUBLISHED.finditer(raw_text)
            if MONTHS_ES.get(_fold(m.group(2))) == published.month
            and int(m.group(1)) == published.day and int(m.group(3)) == published.year]
    if not hits:
        return None
    start = hits[-1].end()
    nxt = re.compile(r"(?m)^\s*DECRETO\s+por\s+el\s+que", re.I).search(raw_text, start)
    return raw_text[start: nxt.start() if nxt else len(raw_text)]


def transitorios(block: str) -> str:
    """The transitory articles alone: from the 'Transitorios' heading to the signatures."""
    head = _TRANS_HEAD.search(block)
    body = block[head.end():] if head else block
    sig = _SIGNATURE.search(body)
    return body[: sig.start()].strip() if sig else body.strip()


def articles(trans: str) -> list[tuple[str, str]]:
    """[(ordinal, text)] — 'Primero.- …', 'Artículo Segundo.- …', 'Único.- …'."""
    marks = list(_ORDINAL.finditer(trans))
    out = []
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(trans)
        out.append((m.group(1).strip().capitalize(), " ".join(trans[m.end(): end].split())))
    return out


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.;])\s+(?=[A-ZÁÉÍÓÚÑ])", text) if s.strip()]


def _add_months(d: date, n: int) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    year, month = d.year + y, m + 1
    for day in (d.day, 30, 29, 28):
        try:
            return date(year, month, day)
        except ValueError:
            continue
    raise ValueError(d)


_ABS_ES = re.compile(r"(\d{1,2})(?:o\.?|º)?\s+de\s+(" + "|".join(MONTHS_ES) + r")\s+(?:de|del)\s+(?:a[ñn]o\s+)?(\d{4})")
_PERIOD = re.compile(r"(?:a\s+los|dentro\s+de\s+los|contara\s+con|contaran\s+con|tendra\s+un\s+plazo\s+de|"
                     r"tendran\s+un\s+plazo\s+de|(?:un|el)\s+plazo(?:\s+(?:no\s+)?(?:mayor|maximo))?\s+(?:a|d\s?e)|"
                     r"(?:un|el)\s+termino(?:\s+(?:no\s+)?(?:mayor|maximo))?\s+(?:a|d\s?e)|a\s+mas\s+tardar\s+(?:a\s+los|en))\s+"
                     r"((?:\d+|(?:" + _NUMBER_WORD + r")(?:\s+(?:" + _NUMBER_WORD + r"))*))\s+"
                     r"(dias?\s+naturales|dias?\s+habiles|dias?|meses|mes|anos?)")
# A date is the entry into force only when it follows the verb: "entrará en vigor el 1o. de enero de 2025",
# "a partir del 1o. de abril de 2027". A date merely cited in the sentence ("Decreto publicado el …") is not.
_ENTRY_DATE = re.compile(r"(?:en\s+vigor|automatica)\s+(?:el\s+|a\s+partir\s+del?\s+)(?:dia\s+)?" + _ABS_ES.pattern)


def _anchor(folded_after: str, published: date, entry: date | None) -> tuple[date | None, str]:
    """What a period counts from: the decree's entry into force or its publication. Anything else (the entry
    into office of a body, the publication of a later notice) cannot be dated here."""
    head = folded_after[:160]
    if re.search(r"(?:la|su)\s+(?:fecha\s+de\s+)?entrada\s+en\s+vigor(?!\s+de\s+(?:la|las|los|el)\s+(?!presente))|"
                 r"inicio\s+de\s+(?:la\s+)?vigencia", head):
        return entry, "from entry into force"
    if re.search(r"su\s+publicacion|publicacion\s+(?:del|de\s+este|de\s+el)\s+(?:presente\s+)?decreto", head):
        return published, "from publication"
    return None, "counts from an event this module cannot date"


def _resolve_period(n: int, unit: str, base: date | None) -> tuple[date | None, str]:
    if base is None:
        return None, ""
    if "habil" in unit:
        return None, f"{n} business days: depends on the official calendar"
    if unit.startswith("dia"):
        return base + timedelta(days=n), ""
    if unit.startswith("mes"):
        return _add_months(base, n), ""
    return _add_months(base, 12 * n), ""


def extract_mx(trans: str, published: date) -> list[Deadline]:
    """Entry into force and every dated or period-bound duty in a decree's transitory articles."""
    out: list[Deadline] = []
    entry: date | None = None
    arts = articles(trans) or [("", " ".join(trans.split()))]
    for ordinal, text in arts:
        for sent in _sentences(text):
            f = _fold(sent)
            if "entrara en vigor" in f or "entraran en vigor" in f:
                when, note = None, ""
                if re.search(r"(?:al\s+)?dia\s+siguiente\s+(?:al\s+de|de|a)\s+su\s+publicacion", f):
                    when = published + timedelta(days=1)
                elif re.search(r"(?:el\s+)?(?:mismo\s+)?dia\s+de\s+su\s+publicacion", f):
                    when = published
                elif m := _ENTRY_DATE.search(f):
                    when = date(int(m.group(3)), MONTHS_ES[m.group(2)], int(m.group(1)))
                elif m := _PERIOD.search(f):
                    n = spanish_number(m.group(1))
                    base, _ = _anchor(f[m.end():], published, None)
                    base = base or published
                    when, note = _resolve_period(n, m.group(2), base) if n else (None, "")
                else:
                    note = "entry into force stated without a resolvable date"
                is_main = entry is None and not re.search(r"\bexcepto\b|\bsalvo\b|\bcon\s+excepcion\b", f[:60])
                if is_main and when:
                    entry = when
                out.append(Deadline("entry_into_force", when, sent, ordinal, note))
                continue
            if "en vigor" in f and (m := _ENTRY_DATE.search(f)):
                out.append(Deadline("entry_into_force",
                                    date(int(m.group(3)), MONTHS_ES[m.group(2)], int(m.group(1))), sent, ordinal,
                                    "conditional or fallback entry into force"))
                continue
            if m := _PERIOD.search(f):
                n = spanish_number(m.group(1))
                base, anchor_note = _anchor(f[m.end():], published, entry)
                when, note = _resolve_period(n, m.group(2), base) if n else (None, "")
                out.append(Deadline("transitory", when, sent, ordinal, note or anchor_note))
            elif (m := _ABS_ES.search(f)) and re.search(r"\bdebera|\bderan\b|\bdeberan|a\s+mas\s+tardar|"
                                                         r"\bplazo|\bhasta\s+el", f):
                out.append(Deadline("transitory", date(int(m.group(3)), MONTHS_ES[m.group(2)], int(m.group(1))),
                                    sent, ordinal))
    return out


# ── United States: Federal Register "DATES:" ──────────────────────────────────

_ABS_EN = re.compile(r"(" + "|".join(MONTHS_EN) + r")\s+(\d{1,2}),\s+(\d{4})", re.I)


def extract_fr_dates(dates_text: str) -> list[Deadline]:
    """'Effective Date: May 30, 2017. Compliance Date: September 5, 2017.' → two deadlines. A compliance
    date deferred to the body of the release ('See Section III') is returned with date None."""
    out: list[Deadline] = []
    text = " ".join(dates_text.split())
    parts = re.split(r"(?=(?:Effective|Compliance)\s+dates?\s*:)", text, flags=re.I)
    for part in parts:
        part = part.strip()
        if not part:
            continue
        kind = "compliance" if part.lower().startswith("compliance") else "effective"
        found = list(_ABS_EN.finditer(part))
        if not found:
            note = "dates deferred to the body of the release" if re.search(r"\bsee\b|discussed", part, re.I) else ""
            out.append(Deadline(kind, None, part, "DATES", note))
            continue
        for m in found:
            out.append(Deadline(kind, date(int(m.group(3)), MONTHS_EN[m.group(1).lower()], int(m.group(2))),
                                part, "DATES"))
    return out


def fr_dates_section(text: str) -> str | None:
    m = re.search(r"\bDATES:(.*?)(?:\n\s*\n|\bFOR FURTHER INFORMATION|\bADDRESSES:|\bSUPPLEMENTARY)", text, re.S)
    return " ".join(m.group(1).split()) if m else None


def due_date_proposal(deadlines: list[Deadline], *, lead_days: int = 30) -> tuple[date | None, str, str]:
    """(due date, source, quote) for a new action: the earliest dated duty in the transitorios, else
    ``lead_days`` before entry into force (ADR-002 default), else nothing. A compliance date wins over an
    effective date for SEC rules."""
    duties = [d for d in deadlines if d.kind in ("transitory", "compliance") and d.date]
    if duties:
        d = min(duties, key=lambda x: x.date)
        source = "regulator_deadline" if d.kind == "compliance" else "transitory"
        return d.date, source, d.quote
    entries = [d for d in deadlines if d.kind in ("entry_into_force", "effective") and d.date]
    if entries:
        d = min(entries, key=lambda x: x.date)
        return d.date - timedelta(days=lead_days), "entry_into_force", d.quote
    return None, "manual", ""
