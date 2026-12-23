"""Applicability eval (ADR-001): does the deterministic suggestion drop anything that applies?

Offline: the text of each real amendment in ``evals/data`` (the articles or paragraphs it changed, plus the
law's heading and the decree clause) goes through ``applicability_service.suggest`` under a profile.

Graded on the decision that matters: a document that applies (fully or partially) must never be suggested
``not_applicable``. ADR-001's target is recall >= 0.95 on that set. Reported beside it: the share of
out-of-scope documents the suggestion already marks ``not_applicable`` (triage work saved).

**Labels are proposed by the developer, not reviewed by a compliance officer**, the same status as
``change_types`` in the change-detection cases. Each carries its reason. They were written before the
first run and are not to be changed after a run without a written reason in ``LABEL_CHANGES``. Control
cases (no change between the two texts) are left out: triage runs on documents with changes.

    python -m evals.applicability          # prints the table; --out writes report.json
"""
from __future__ import annotations

import argparse
import gzip
import json
from dataclasses import dataclass
from pathlib import Path

from src.models.applicability import Applicability
from src.services.applicability_service import ProfileView, suggest

DATA = Path(__file__).parent / "data"
A, P, N = Applicability.applies, Applicability.partially_applies, Applicability.not_applicable

PROFILES = {
    # ADR-001: "a SOFOM ENR profile". Unregulated multi-purpose lender: credit, AML, privacy, reporting.
    "sofom_enr_mx": ProfileView(frozenset({"sofom"}), frozenset({"MX"}),
                                frozenset({"R001", "R003", "R004", "R006"})),
    # A second profile so the US cases have positives: a broker-dealer, every domain of interest.
    "broker_dealer_us": ProfileView(frozenset({"broker_dealer"}), frozenset({"US"}), frozenset()),
}


@dataclass(frozen=True)
class Label:
    case: str
    source: str          # the app's document source for this kind of text
    truth: dict[str, tuple[Applicability, str]]   # profile → (label, reason)


def _na_us(reason="US rule; the profile covers Mexico only") -> tuple[Applicability, str]:
    return (N, reason)


LABELS: list[Label] = [
    Label("mx-cff-improcedencia-2025", "DOF", {
        "sofom_enr_mx": (A, "Tax procedure (CFF art. 124): binds every taxpayer, a SOFOM included"),
        "broker_dealer_us": (N, "Mexican law; the profile covers the US only")}),
    Label("mx-lgoaac-almacenes-2024", "DOF", {
        "sofom_enr_mx": (N, "LGOAAC reform limited to general deposit warehouses"),
        "broker_dealer_us": (N, "Mexican law")}),
    Label("mx-lic-procedimiento-2024", "DOF", {
        "sofom_enr_mx": (N, "LIC procedure for credit institutions; a SOFOM ENR is not one"),
        "broker_dealer_us": (N, "Mexican law")}),
    Label("mx-lmv-homologacion-2025", "DOF", {
        "sofom_enr_mx": (N, "LMV reference update; a SOFOM ENR is not a market intermediary"),
        "broker_dealer_us": (N, "Mexican law")}),
    Label("mx-lritf-homologacion-2025", "DOF", {
        "sofom_enr_mx": (N, "Ley Fintech reference update; the profile is not an ITF"),
        "broker_dealer_us": (N, "Mexican law")}),
    Label("tplus1-2023", "SEC", {"sofom_enr_mx": _na_us(),
                                 "broker_dealer_us": (A, "Settlement cycle binds every broker or dealer")}),
    Label("tplus2-2017", "SEC", {"sofom_enr_mx": _na_us(),
                                 "broker_dealer_us": (A, "Settlement cycle binds every broker or dealer")}),
    Label("electronic-records-2023", "SEC", {"sofom_enr_mx": _na_us(),
                                             "broker_dealer_us": (A, "Rule 17a-4 records of brokers and dealers")}),
    Label("rule-10b5-1-2023", "SEC", {"sofom_enr_mx": _na_us(),
                                      "broker_dealer_us": (P, "Insider-trading plans: the firm's own trading and "
                                                              "its insiders' plans")}),
    Label("schedule-13d-2024", "SEC", {"sofom_enr_mx": _na_us(),
                                       "broker_dealer_us": (P, "Beneficial-ownership filings: only above 5% of a "
                                                               "class; broker-dealers file 13G as QIIs")}),
    Label("marketing-rule-2021", "SEC", {"sofom_enr_mx": _na_us(),
                                         "broker_dealer_us": (N, "Investment adviser rule; not a dual registrant")}),
    Label("names-rule-2023", "SEC", {"sofom_enr_mx": _na_us(),
                                     "broker_dealer_us": (N, "Investment company names rule")}),
]

LABEL_CHANGES: list[str] = []   # "<date> <case>/<profile>: <old> → <new>, because …"


def _load(case: str) -> dict:
    mx = DATA / "mx" / f"{case}.json.gz"
    if mx.exists():
        return json.load(gzip.open(mx, "rt", encoding="utf-8"))
    return json.loads((DATA / "ecfr" / f"{case}.json").read_text(encoding="utf-8"))


def case_text(d: dict) -> str:
    """Heading, decree clause or amendatory instruction, and the changed units' new text."""
    changed = {u.lower() for k in ("added", "modified") for u in d["truth"].get(k, [])}
    units = [text for label, text in d["after"]["paragraphs"] if str(label).lower() in changed]
    clause = (d.get("decree") or {}).get("clause") or d.get("amendatory_instruction") or ""
    return "\n".join([d["heading"], clause, *units])


def run() -> dict:
    rows = []
    for lab in LABELS:
        text = case_text(_load(lab.case))
        for profile, view in PROFILES.items():
            truth, why = lab.truth[profile]
            s = suggest(lab.source, text, view)
            rows.append({"case": lab.case, "profile": profile, "truth": truth.value, "truth_reason": why,
                         "suggestion": s.applicability.value, "reasons": s.reasons})
    positives = [r for r in rows if r["truth"] != N.value]
    negatives = [r for r in rows if r["truth"] == N.value]
    dropped = [r for r in positives if r["suggestion"] == N.value]
    saved = [r for r in negatives if r["suggestion"] == N.value]
    return {
        "rows": rows,
        "positives": len(positives), "negatives": len(negatives),
        "recall": round(1 - len(dropped) / len(positives), 3) if positives else None,
        "dropped": [f'{r["case"]}/{r["profile"]}' for r in dropped],
        "negatives_suggested_not_applicable": round(len(saved) / len(negatives), 3) if negatives else None,
        "exact": round(sum(r["truth"] == r["suggestion"] for r in rows) / len(rows), 3),
        "label_changes": LABEL_CHANGES,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, help="write report.json here")
    args = ap.parse_args()
    rep = run()
    for r in rep["rows"]:
        mark = "DROPPED" if r["truth"] != "not_applicable" and r["suggestion"] == "not_applicable" else ""
        print(f'{r["case"]:28} {r["profile"]:17} truth={r["truth"]:18} suggested={r["suggestion"]:18} {mark}')
    print(f'\npositives {rep["positives"]}, negatives {rep["negatives"]}; recall {rep["recall"]} (target 0.95); '
          f'out-of-scope already marked not_applicable {rep["negatives_suggested_not_applicable"]}; '
          f'exact {rep["exact"]}')
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
