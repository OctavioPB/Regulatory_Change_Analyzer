"""What the radar's sources hand to the agent, and how each source reports its outcome."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date

# A source failure is never "no news" (ADR-004): every source reports one of these.
OK, EMPTY, BLOCKED, FAILED = "ok", "empty", "blocked", "failed"


@dataclass
class Change:
    """One article or paragraph that changed (track A), written by code from the NLP diff."""
    ref: str
    type: str
    old: str
    new: str
    summary: str


@dataclass
class RadarItem:
    external_id: str
    track: str                    # "A" version diff | "B" new publication
    country: str                  # MX | US
    issuer: str
    title: str
    url: str                      # the official text
    published_on: date
    text: str = ""                # track B: the publication text
    changes: list[Change] = field(default_factory=list)   # track A
    document_id: object = None


@dataclass
class SourceOutcome:
    name: str
    status: str = EMPTY
    seen: int = 0                 # notes / documents / versions read
    candidates: int = 0           # passed the deterministic pre-filter
    items: list[RadarItem] = field(default_factory=list)
    detail: str = ""
    seconds: float = 0.0

    def as_dict(self) -> dict:
        return {"status": self.status, "seen": self.seen, "candidates": self.candidates,
                "new": len(self.items), "detail": self.detail[:500], "seconds": round(self.seconds, 1)}


def slugify(external_id: str) -> str:
    """URL-safe, stable slug for an entry page: "DOF-5808107" → "dof-5808107"."""
    folded = unicodedata.normalize("NFKD", external_id)
    folded = "".join(ch for ch in folded if not unicodedata.combining(ch)).lower()
    return re.sub(r"[^a-z0-9.]+", "-", folded).strip("-")[:200]
