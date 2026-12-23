"""Grader and case validation of the metric impact eval (ADR-011, phase 2). Offline."""
import json

import pytest

from evals import metric_impact as mi

METRICS = frozenset({"imor_total", "icor_total", "imor_housing"})


def _case(cid, direct, *, origin="real", split="dev", confirmed=True, text="texto"):
    return mi.Case(cid, origin, split, text, frozenset(direct), confirmed, cid, {})


CASES = [
    _case("pos-a", {"imor_total", "icor_total"}),
    _case("pos-b", {"imor_housing"}),
    _case("neg-a", set()),
    _case("con-a", {"imor_total"}, origin="constructed"),
]


def test_perfect_prediction():
    g = mi.grade(CASES, {c.id: {"direct": sorted(c.direct)} for c in CASES})
    assert g["real"]["precision"] == 1.0 and g["real"]["recall"] == 1.0
    assert g["real"]["negatives_clean"] == "1 of 1"
    assert g["real"]["positive_cases_all_found"] == "2 of 2"
    assert g["constructed"]["recall"] == 1.0


def test_empty_prediction():
    g = mi.grade(CASES, {})
    assert g["real"]["recall"] == 0.0 and g["real"]["recall_counts"] == "0 of 3"
    assert g["real"]["precision"] is None          # nothing predicted: precision undefined, not 0 or 1
    assert g["real"]["negatives_clean"] == "1 of 1"


def test_real_and_constructed_are_never_added():
    g = mi.grade(CASES, {})
    assert g["real"]["cases"] == 3 and g["constructed"]["cases"] == 1
    assert "all" not in g


def test_needs_person_counts_as_a_miss():
    g = mi.grade(CASES, {"pos-a": {"direct": ["imor_total", "icor_total"], "needs_person": True}})
    assert g["real"]["needs_person"] == 1
    assert g["real"]["tp"] == 0 and g["real"]["fn"] == 3


def test_false_positive_on_a_negative():
    g = mi.grade(CASES, {"neg-a": {"direct": ["imor_total"]}})
    assert g["real"]["fp"] == 1 and g["real"]["negatives_clean"] == "0 of 1"


def _file(tmp_path, name, **over):
    d = {"id": name, "origin": "real", "split": "dev", "source": {"url": "u", "sha256": "s"},
         "text": f"texto {name}", "direct": [], "rationale": "r", "proposed_by": "a",
         "labelled_by": "", "labelled_on": "", "text_sha256": name}
    d.update(over)
    (tmp_path / f"{name}.json").write_text(json.dumps(d), encoding="utf-8")


def test_unconfirmed_cases_are_not_graded(tmp_path):
    _file(tmp_path, "a")
    _file(tmp_path, "b", labelled_by="Revisora", labelled_on="2026-12-24")
    assert [c.id for c in mi.load(tmp_path, metrics=METRICS)] == ["b"]
    assert len(mi.load(tmp_path, metrics=METRICS, confirmed_only=False)) == 2


def test_label_outside_the_catalogue_is_refused(tmp_path):
    _file(tmp_path, "a", direct=["imor_invented"])
    with pytest.raises(ValueError, match="not in the catalogue"):
        mi.load(tmp_path, metrics=METRICS)


def test_the_proposer_cannot_confirm(tmp_path):
    _file(tmp_path, "a", labelled_by="a", labelled_on="2026-12-24")
    with pytest.raises(ValueError, match="must not be the one who proposed"):
        mi.load(tmp_path, metrics=METRICS)


def test_a_text_in_two_splits_is_refused(tmp_path):
    _file(tmp_path, "a", text_sha256="same")
    _file(tmp_path, "b", split="held_out", text_sha256="same")
    with pytest.raises(ValueError, match="dev and held_out"):
        mi.load(tmp_path, metrics=METRICS)


def test_the_committed_cases_are_well_formed():
    cases = mi.load(confirmed_only=False)
    assert len(cases) >= 27
    assert {c.split for c in cases} == {"dev", "held_out"}
    anchors = {c.id: c for c in cases if c.id in ("cub-ifrs9-2020", "cnbv-bulletin-note5-2023")}
    assert all(c.split == "dev" for c in anchors.values()) and len(anchors) == 2
