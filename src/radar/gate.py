"""The radar's publication gate (ADR-008): a pure function, written by code, that the model's text
must pass before anything is published.

Checks, all of which must pass:

1. ``schema``    the output matches :class:`RadarOutput`;
2. ``tags``      every tag (in quotes and summaries) was shown to the model (``grounding.validate``);
3. ``quotes``    every quote exists verbatim in the text of its tag, after normalising spaces;
4. ``numbers``   every number, percentage and date in the summaries appears in the source text;
5. ``before_after``  a track B summary does not claim a before and after (track B only has the new
   publication: it cannot know what changed).

A failure gets one regeneration with :func:`feedback`, written here and never by a model; a second
failure publishes the fallback entry.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from src.radar.numbers import unsupported
from src.services import grounding

MAX_SUMMARY_WORDS = 80

Relevance = Literal["high", "medium", "low", "not_relevant"]

# Closed list of entity types an entry can affect (ADR-008). Keys are stored; labels are shown.
AFFECTED = {
    "banks": ("Banca múltiple y de desarrollo", "Banks"),
    "brokers": ("Casas de bolsa", "Broker-dealers"),
    "investment_funds": ("Fondos de inversión y sus operadoras", "Investment funds and advisers"),
    "insurers": ("Aseguradoras y afianzadoras", "Insurers and sureties"),
    "pension_funds": ("Afores y Siefores", "Pension fund managers"),
    "fintech": ("Instituciones de tecnología financiera", "Fintech institutions"),
    "popular_credit": ("Sector de ahorro y crédito popular", "Credit unions and popular savings"),
    "non_bank_lenders": ("Sofomes y otros otorgantes de crédito", "Non-bank lenders"),
    "issuers": ("Emisoras de valores", "Securities issuers"),
    "exchanges_infrastructure": ("Bolsas, depósito y contrapartes centrales", "Exchanges and market infrastructure"),
    "payments": ("Sistemas de pago y transmisores de dinero", "Payment systems and money transmitters"),
    "all_financial": ("Todo el sistema financiero", "The whole financial system"),
    "other": ("Otros", "Other"),
}

CHECKS = ("schema", "tags", "quotes", "numbers", "before_after")


class Quote(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tag: str = Field(pattern=r"^REG-\d+$")
    text: str = Field(min_length=8, max_length=600)


class RadarOutput(BaseModel):
    """What the agent must return (also sent to the model as its JSON schema)."""
    model_config = ConfigDict(extra="forbid")
    relevance: Relevance
    reason: str = Field(min_length=3, max_length=400)
    affected: list[Literal[tuple(AFFECTED)]] = Field(default_factory=list, max_length=6)  # type: ignore[valid-type]
    summary_es: str = Field(default="", max_length=900, description=f"Spanish, at most {MAX_SUMMARY_WORDS} words.")
    summary_en: str = Field(default="", max_length=900, description=f"English, at most {MAX_SUMMARY_WORDS} words.")
    quotes: list[Quote] = Field(default_factory=list, max_length=3,
                                description="1 to 3 verbatim fragments of the tagged passages.")

    @field_validator("summary_es", "summary_en")
    @classmethod
    def _short(cls, v: str) -> str:
        if len(v.split()) > MAX_SUMMARY_WORDS:
            raise ValueError(f"at most {MAX_SUMMARY_WORDS} words")
        return v.strip()


def output_schema() -> dict:
    """JSON schema for ``output_config.format``."""
    return {"type": "json_schema", "schema": RadarOutput.model_json_schema()}


@dataclass
class GateResult:
    output: RadarOutput | None
    failures: dict[str, list[str]] = field(default_factory=dict)

    @property
    def passed(self) -> bool:
        return self.output is not None and not self.failures

    def as_list(self) -> list[dict]:
        return [{"check": k, "details": v} for k, v in self.failures.items()]


def _spaces(text: str) -> str:
    """Normalise whitespace and typographic quotes / dashes for the verbatim comparison."""
    t = (text or "").replace("\u00a0", " ")
    t = t.translate(str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'", "–": "-", "—": "-"}))
    return re.sub(r"\s+", " ", t).strip().lower()


# A track B summary may not state what something was before. "Modifica las Disposiciones…" is the
# publication describing itself and passes; "el plazo pasa de 30 a 60 días" claims the old value and
# does not. "antes del 31 de marzo" is a deadline, so a bare "antes" is not flagged.
_BEFORE_AFTER = [
    r"\bantes (?:era|eran|se|estaba|establecia|exigia|permitia|de la reforma)\b", r"\banteriormente\b",
    r"\bpreviamente\b", r"\bya no\b", r"\bhasta ahora\b", r"\ben lugar de\b", r"\ben vez de\b",
    r"\bpasa(?:n|ra)? de\b", r"\bcambia(?:n)? de\b", r"\b(?:se )?(?:amplia|reduce|aumenta|disminuye)(?:n)? de\b",
    r"\bde \S+ a \S+ (?:dias|meses|anos|horas|%)", r"\bera\b.{0,80}\bahora\b",
    r"\bpreviously\b", r"\bno longer\b", r"\binstead of\b", r"\bused to\b", r"\bformerly\b",
    r"\buntil now\b", r"\bchanges? from\b", r"\b(?:increases?|reduces?|decreases?|extends?) \S* ?from\b",
    r"\bfrom \S+ to \S+ (?:days|months|years|hours|%)", r"\bwas\b.{0,80}\bnow\b",
]


def claims_before_after(text: str) -> list[str]:
    folded = grounding.fold(text)
    return [p for p in _BEFORE_AFTER if re.search(p, folded)]


def parse(raw: str) -> tuple[RadarOutput | None, list[str]]:
    """Parse the model's text into :class:`RadarOutput` (tolerating a ```json fence)."""
    text = (raw or "").strip()
    fence = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, re.S)
    if fence:
        text = fence.group(1)
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        return None, [f"not valid JSON: {exc.msg}"]
    try:
        return RadarOutput.model_validate(data), []
    except ValidationError as exc:
        return None, [f"{'.'.join(str(p) for p in e['loc']) or '(root)'}: {e['msg']}"
                      for e in exc.errors(include_url=False)][:10]


def check(raw: str, shown: dict[str, str], track: str) -> GateResult:
    """Run every check. ``shown`` maps each tag shown to the model to its text."""
    output, errors = parse(raw)
    if output is None:
        return GateResult(None, {"schema": errors})

    failures: dict[str, list[str]] = {}
    relevant = output.relevance != "not_relevant"

    # 1. schema rules that depend on the relevance
    schema: list[str] = []
    if relevant:
        if not output.summary_es or not output.summary_en:
            schema.append("summary_es and summary_en are required unless relevance is not_relevant")
        if not output.quotes:
            schema.append("1 to 3 quotes are required unless relevance is not_relevant")
        # An empty "affected" is allowed (ADR-008 only fixes the list): the entry then names no
        # entity type, which is better than a guessed one
    if schema:
        failures["schema"] = schema

    # 2. tags: every tag anywhere in the output must have been shown
    cited_text = " ".join([output.reason, output.summary_es, output.summary_en]
                          + [q.tag for q in output.quotes])
    verdict = grounding.validate(cited_text, shown.keys())
    bad = list(verdict.invalid) + list(verdict.placeholders)
    if bad:
        failures["tags"] = [f"tag not shown: {t}" for t in bad]

    # 3. quotes verbatim in the text of their tag
    quotes: list[str] = []
    for q in output.quotes:
        source = shown.get(q.tag)
        if source is not None and _spaces(q.text) not in _spaces(source):
            quotes.append(f"{q.tag}: quote not found verbatim: {q.text[:120]!r}")
    if quotes:
        failures["quotes"] = quotes

    # 4. numbers, percentages and dates must come from the source
    sources = list(shown.values())
    numbers = [f"{field_}: {fact}" for field_ in ("summary_es", "summary_en", "reason")
               for fact in unsupported(getattr(output, field_), sources)]
    if numbers:
        failures["numbers"] = numbers

    # 5. track B cannot know what changed
    if track == "B":
        claims = [f"{field_}: {p}" for field_ in ("summary_es", "summary_en")
                  for p in claims_before_after(getattr(output, field_))]
        if claims:
            failures["before_after"] = claims

    return GateResult(output, failures)


def feedback(result: GateResult, shown_tags: list[str]) -> str:
    """Correction for the one regeneration, written by code from the gate's verdict."""
    lines = ["Your previous output did not pass the publication checks. Fix only what is listed:"]
    for name in CHECKS:
        for detail in result.failures.get(name, [])[:6]:
            lines.append(f"- [{name}] {detail}")
    if "numbers" in result.failures:
        lines.append("- Every number, percentage and date you write must appear in the source text. "
                     "Leave a figure out rather than compute or guess it.")
    if "before_after" in result.failures:
        lines.append("- This is a new publication, not a comparison: describe what it says, never what "
                     "it changes, replaces or how things were before.")
    if "quotes" in result.failures:
        lines.append("- Copy quotes character for character from the tagged text; do not shorten or "
                     "translate them.")
    lines.append("Valid tags: " + (", ".join(shown_tags) or "(none)") + ".")
    lines.append("Return the complete JSON object again.")
    return "\n".join(lines)
