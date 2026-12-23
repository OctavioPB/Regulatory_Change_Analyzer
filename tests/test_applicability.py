"""ADR-001: the deterministic applicability suggestion and the decision rules (no database)."""
from types import SimpleNamespace

import pytest

from src.models.applicability import Applicability, Decision
from src.services.applicability_service import (
    DecisionError,
    ProfileView,
    check_decision,
    entities_addressed,
    suggest,
)

SOFOM_MX = ProfileView(frozenset({"sofom"}), frozenset({"MX"}), frozenset({"R001", "R003", "R004", "R006"}), 1)
A, P, N = Applicability.applies, Applicability.partially_applies, Applicability.not_applicable


@pytest.mark.parametrize("source,text,expected", [
    ("SEC", "Investment advisers shall adopt written policies.", N),             # out of jurisdiction
    ("CNBV", "Las sociedades financieras de objeto múltiple deberán reportar.", A),
    ("DOF", "Se reforma la Ley de Instituciones de Seguros: las instituciones de seguros deberán…", N),
    ("DOF", "Las entidades financieras deberán identificar a sus clientes.", A),  # addresses everyone
    ("DOF", "Las casas de bolsa deberán reportar operaciones de crédito a la CNBV.", P),  # other entity, our domain
    ("DOF", "Se reforma el artículo 5 sin mencionar a ningún sujeto.", A),       # no signal: default applies
    ("CNBV", "Las instituciones de banca múltiple y las SOFOM deberán…", A),     # ours among others
])
def test_suggest(source, text, expected):
    s = suggest(source, text, SOFOM_MX)
    assert s.applicability == expected, s.reasons
    assert s.reasons, "every suggestion carries its reasons"


def test_unknown_source_never_drops():
    assert suggest("XYZ", "texto sin sujeto", SOFOM_MX).applicability == A


def test_no_rules_in_profile_means_all_rules_count():
    view = ProfileView(frozenset({"sofom"}), frozenset({"MX"}), frozenset())
    assert suggest("DOF", "Las casas de bolsa deberán otorgar crédito.", view).applicability == P


def test_entities_addressed():
    found, everyone = entities_addressed("Las SOFOMES y los fondos de pago electrónico")
    assert found == {"sofom", "itf"} and not everyone


def _a(suggestion=A, decision=Decision.pending):
    return SimpleNamespace(suggestion=suggestion, decision=decision)


def test_agreeing_with_suggestion_needs_no_rationale():
    check_decision(_a(), Decision.applies, None, None, is_officer=False)


@pytest.mark.parametrize("decision", [Decision.not_applicable, Decision.partially_applies])
def test_rationale_required(decision):
    with pytest.raises(DecisionError, match="rationale"):
        check_decision(_a(), decision, "short", "scope", is_officer=False)


def test_not_applicable_needs_rationale_even_when_suggested():
    with pytest.raises(DecisionError):
        check_decision(_a(N), Decision.not_applicable, None, None, is_officer=False)
    check_decision(_a(N), Decision.not_applicable, "Solo aplica a aseguradoras.", None, is_officer=False)


def test_partial_needs_scope_note():
    with pytest.raises(DecisionError, match="scope"):
        check_decision(_a(P), Decision.partially_applies, None, None, is_officer=False)


def test_pending_is_not_a_decision():
    with pytest.raises(DecisionError, match="reopen"):
        check_decision(_a(), Decision.pending, "x" * 20, None, is_officer=True)


def test_override_needs_officer_and_rationale():
    decided = _a(decision=Decision.applies)
    with pytest.raises(DecisionError, match="compliance officer"):
        check_decision(decided, Decision.applies, "x" * 20, None, is_officer=False)
    with pytest.raises(DecisionError, match="override"):
        check_decision(decided, Decision.applies, None, None, is_officer=True)
    check_decision(decided, Decision.not_applicable, "Revisado con jurídico.", None, is_officer=True)


def test_eval_never_drops_an_applicable_case():
    """The offline applicability eval (evals/applicability.py): nothing that applies is suggested not_applicable."""
    from evals.applicability import run

    rep = run()
    assert rep["dropped"] == [] and rep["recall"] == 1.0
    assert rep["positives"] >= 6 and rep["negatives_suggested_not_applicable"] >= 0.5
