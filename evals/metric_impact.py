"""Metric impact eval (ADR-011): cases, validation and grading. No model here.

    python -m evals.metric_impact            # validate every case and print the label status

Rules: ``evals/data/metric_impact/RULES.md``; method: the ``metric-impact-eval`` skill.

* Unit: a pair (case, metric). Micro precision and recall on **direct** labels only.
* Negatives are reported apart: how many cases came back with nothing flagged.
* ``real`` and ``constructed`` are reported apart, never added.
* A case that reached ``needs_person`` counts as a miss: its labels are false negatives.
* Only cases a person confirmed (``labelled_by`` and ``labelled_on`` filled) are graded.
"""
from __future__ import annotations

import csv
import gzip
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "evals" / "data" / "metric_impact"
CATALOG = ROOT / "dbt" / "bank_metrics" / "seeds" / "metric_catalog.csv"

ORIGINS = ("real", "constructed")
SPLITS = ("dev", "held_out")
REQUIRED = ("id", "origin", "split", "source", "text", "direct", "rationale", "labelled_by", "labelled_on")


@dataclass(frozen=True)
class Case:
    id: str
    origin: str
    split: str
    text: str
    direct: frozenset[str]
    confirmed: bool
    text_sha256: str
    raw: dict = field(repr=False, compare=False, hash=False)


def catalogue(path: Path = CATALOG) -> frozenset[str]:
    with path.open(encoding="utf-8", newline="") as f:
        return frozenset(r["metric_id"] for r in csv.DictReader(f))


def _read(path: Path) -> dict:
    data = path.read_bytes()
    return json.loads(gzip.decompress(data) if path.suffix == ".gz" else data)


def validate(d: dict, metrics: frozenset[str]) -> list[str]:
    """Problems with one case file; empty when it is well formed."""
    problems = [f"missing field {k}" for k in REQUIRED if k not in d]
    if problems:
        return problems
    if d["origin"] not in ORIGINS:
        problems.append(f"origin {d['origin']!r} not in {ORIGINS}")
    if d["split"] not in SPLITS:
        problems.append(f"split {d['split']!r} not in {SPLITS}")
    unknown = sorted(set(d["direct"]) - metrics)
    if unknown:
        problems.append(f"labels not in the catalogue: {unknown}")
    if len(set(d["direct"])) != len(d["direct"]):
        problems.append("duplicate labels")
    if not d["text"].strip():
        problems.append("empty text")
    for k in ("url", "sha256"):
        if not d["source"].get(k):
            problems.append(f"source.{k} is empty")
    if bool(d["labelled_by"]) != bool(d["labelled_on"]):
        problems.append("labelled_by and labelled_on go together")
    if d["labelled_by"] and d["labelled_by"] == d.get("proposed_by"):
        problems.append("the person who confirms must not be the one who proposed")
    return problems


def load(folder: Path = DATA, *, metrics: frozenset[str] | None = None, confirmed_only: bool = True) -> list[Case]:
    """Every case in ``folder``. Raises on a malformed case or a text shared by two splits."""
    metrics = metrics if metrics is not None else catalogue()
    cases, splits_by_text = [], {}
    for path in sorted(folder.glob("*.json")) + sorted(folder.glob("*.json.gz")):
        d = _read(path)
        problems = validate(d, metrics)
        if problems:
            raise ValueError(f"{path.name}: " + "; ".join(problems))
        digest = d.get("text_sha256", "")
        splits_by_text.setdefault(digest, set()).add(d["split"])
        if len(splits_by_text[digest]) > 1:
            raise ValueError(f"{path.name}: the same text is in dev and held_out")
        c = Case(d["id"], d["origin"], d["split"], d["text"], frozenset(d["direct"]),
                 bool(d["labelled_by"]), digest, d)
        if c.confirmed or not confirmed_only:
            cases.append(c)
    ids = [c.id for c in cases]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate case ids")
    return cases


@dataclass
class Score:
    cases: int = 0
    positives: int = 0
    tp: int = 0
    fp: int = 0
    fn: int = 0
    negatives: int = 0
    negatives_clean: int = 0
    needs_person: int = 0
    cases_all_found: int = 0

    @property
    def precision(self) -> float | None:
        return self.tp / (self.tp + self.fp) if self.tp + self.fp else None

    @property
    def recall(self) -> float | None:
        return self.tp / (self.tp + self.fn) if self.tp + self.fn else None

    def summary(self) -> dict:
        return {"cases": self.cases, "positives": self.positives, "negatives": self.negatives,
                "tp": self.tp, "fp": self.fp, "fn": self.fn,
                "precision": self.precision, "recall": self.recall,
                "precision_counts": f"{self.tp} of {self.tp + self.fp}",
                "recall_counts": f"{self.tp} of {self.tp + self.fn}",
                "negatives_clean": f"{self.negatives_clean} of {self.negatives}",
                "positive_cases_all_found": f"{self.cases_all_found} of {self.positives}",
                "needs_person": self.needs_person}


def grade(cases: list[Case], predictions: dict[str, dict]) -> dict[str, dict]:
    """``predictions[case_id] = {"direct": [...], "needs_person": bool}``. A missing case is an empty
    prediction. Returns one summary per origin, never a sum of both."""
    scores = {o: Score() for o in ORIGINS}
    for c in cases:
        s = scores[c.origin]
        p = predictions.get(c.id, {})
        needs_person = bool(p.get("needs_person"))
        predicted = frozenset() if needs_person else frozenset(p.get("direct", ()))
        s.cases += 1
        s.needs_person += needs_person
        s.tp += len(predicted & c.direct)
        s.fp += len(predicted - c.direct)
        s.fn += len(c.direct - predicted)
        if c.direct:
            s.positives += 1
            s.cases_all_found += c.direct <= predicted
        else:
            s.negatives += 1
            s.negatives_clean += not predicted
    return {o: s.summary() for o, s in scores.items() if s.cases}


def status(cases: list[Case]) -> dict:
    out = {}
    for c in cases:
        key = f"{c.origin}/{c.split}/{'positive' if c.direct else 'negative'}"
        row = out.setdefault(key, {"cases": 0, "confirmed": 0})
        row["cases"] += 1
        row["confirmed"] += c.confirmed
    return dict(sorted(out.items()))


def main() -> int:
    cases = load(confirmed_only=False)
    print(json.dumps({"cases": len(cases), "by_group": status(cases)}, indent=1))
    pending = [c.id for c in cases if not c.confirmed]
    if pending:
        print(f"{len(pending)} of {len(cases)} cases wait for a person to confirm their labels "
              "(RULES.md, step 4); they are not graded.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
