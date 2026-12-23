"""Deadline extraction eval (ADR-002): exact dates from real decree transitorios and SEC DATES sections.

Offline and deterministic (``src/nlp/deadlines.py``, no model). The texts are frozen in
``evals/data/deadlines.json`` with their source URLs.

Expected dates were read off the verbatim sentences by the developer; **not lawyer-reviewed** (ADR-002 asks
for a sample past a lawyer). A sentence whose period runs from an event this code cannot date (business
days, a later notice, a body taking office) is expected **undated**: returning it without a date is right,
inventing one is wrong.

These texts were also the development set: the extractor was written and fixed while reading them, so the
score below is an upper bound, not a held-out measure. New decrees must be added before the code is changed.

    python -m evals.deadlines
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from src.nlp.deadlines import extract_fr_dates, extract_mx

DATA = Path(__file__).parent / "data" / "deadlines.json"

# id → expected dated deadlines {(group, date)} and the number of stated-but-undated ones.
# group: "entry" (entry into force / effective) or "duty" (a transitory deadline / compliance date).
EXPECTED: dict[str, tuple[set[tuple[str, date]], int]] = {
    "mx-cff-improcedencia-2025": ({("entry", date(2025, 10, 17)),
                                   ("duty", date(2026, 4, 15))},          # Quinto: 180 natural days from entry
                                  2),                                     # Cuarto: from entry into office; Aviso
    "mx-lgoaac-almacenes-2024": ({("entry", date(2024, 3, 27)),
                                  ("duty", date(2025, 9, 27))},           # Cuarto: 18 months from entry
                                 2),                                      # Segundo, Tercero: 180 business days
    "mx-lic-procedimiento-2024": ({("entry", date(2024, 1, 25))}, 0),
    "mx-lmv-homologacion-2025": ({("entry", date(2025, 11, 15)),
                                  ("entry", date(2027, 4, 1))},           # automatic fallback
                                 2),                                      # states and federal order: declaratorias
    "mx-lritf-homologacion-2025": ({("entry", date(2025, 11, 15)),
                                    ("entry", date(2027, 4, 1))}, 2),     # states and federal order: declaratorias
    "tplus2-2017": ({("entry", date(2017, 5, 30)), ("duty", date(2017, 9, 5))}, 0),
    "rule-10b5-1-2023": ({("entry", date(2023, 2, 27))}, 1),
    "names-rule-2023": ({("entry", date(2023, 12, 11))}, 0),
    "electronic-records-2023": ({("entry", date(2023, 1, 3)), ("duty", date(2023, 5, 3)),
                                 ("duty", date(2023, 11, 3))}, 0),
    "schedule-13d-2024": ({("entry", date(2024, 2, 5))}, 1),
    "marketing-rule-2021": ({("entry", date(2021, 5, 4))}, 1),
    "tplus1-2023": ({("entry", date(2023, 5, 5))}, 1),     # compliance date 2024-05-28 is in Part VII, not DATES
}
GROUP = {"entry_into_force": "entry", "effective": "entry", "transitory": "duty", "compliance": "duty",
         "regulator_deadline": "duty"}


def run() -> dict:
    cases = json.loads(DATA.read_text(encoding="utf-8"))["cases"]
    rows, tp, fp, fn = [], 0, 0, 0
    undated_ok = undated_total = 0
    for c in cases:
        published = date.fromisoformat(c["published"])
        found = (extract_mx(c["text"], published) if c["jurisdiction"] == "MX" else extract_fr_dates(c["text"]))
        got = {(GROUP[d.kind], d.date) for d in found if d.date}
        undated = sum(1 for d in found if d.date is None)
        want, want_undated = EXPECTED[c["id"]]
        tp += len(got & want)
        fp += len(got - want)
        fn += len(want - got)
        undated_total += want_undated
        undated_ok += min(undated, want_undated)
        rows.append({"id": c["id"], "missing": sorted(f"{g} {d}" for g, d in want - got),
                     "wrong": sorted(f"{g} {d}" for g, d in got - want),
                     "undated": undated, "expected_undated": want_undated,
                     "quotes": [d.quote for d in found]})
    return {"rows": rows, "true_positives": tp, "false_positives": fp, "false_negatives": fn,
            "precision": round(tp / (tp + fp), 3) if tp + fp else None,
            "recall": round(tp / (tp + fn), 3) if tp + fn else None,
            "undated_kept": f"{undated_ok}/{undated_total}"}


def main() -> None:
    rep = run()
    for r in rep["rows"]:
        flag = "" if not (r["missing"] or r["wrong"]) else f'  missing={r["missing"]} wrong={r["wrong"]}'
        print(f'{r["id"]:28} undated {r["undated"]}/{r["expected_undated"]}{flag}')
    print(f'\nexact dates: precision {rep["precision"]}, recall {rep["recall"]} '
          f'({rep["true_positives"]} right, {rep["false_positives"]} wrong, {rep["false_negatives"]} missed); '
          f'stated-but-undated sentences kept {rep["undated_kept"]}')


if __name__ == "__main__":
    main()
