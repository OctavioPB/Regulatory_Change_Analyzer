"""Radar publication gate (ADR-008) and the number normaliser behind check 4.

The gate set: hand-made bad outputs (invented tag, altered quote, wrong figure, false "before")
must all be blocked; a faithful output must pass.
"""
import json

import pytest

from src.radar import gate
from src.radar.numbers import facts, unsupported

SOURCE = {
    "REG-1": ("RESOLUCIÓN que modifica las Disposiciones de carácter general aplicables a las "
              "instituciones de crédito. Las instituciones deberán remitir el reporte dentro de los "
              "treinta días naturales siguientes al cierre de cada trimestre."),
    "REG-2": "La presente Resolución entrará en vigor el 1 de marzo de 2027. El coeficiente mínimo será de 10.5%.",
}


def good(**overrides) -> str:
    out = {
        "relevance": "high",
        "reason": "Crea una obligación de reporte para los bancos.",
        "affected": ["banks"],
        "summary_es": ("La CNBV exige a los bancos remitir el reporte dentro de 30 días naturales tras cada "
                       "trimestre [REG-1]. Entra en vigor el 1 de marzo de 2027, con un coeficiente mínimo "
                       "de 10.5% [REG-2]."),
        "summary_en": ("Banks must file the report within thirty calendar days after each quarter [REG-1]. "
                       "Effective March 1, 2027, with a 10.5% minimum ratio [REG-2]."),
        "quotes": [{"tag": "REG-1", "text": "dentro de los treinta días naturales siguientes"},
                   {"tag": "REG-2", "text": "entrará en vigor el 1 de marzo de 2027"}],
    }
    out.update(overrides)
    return json.dumps(out, ensure_ascii=False)


# ── numbers ────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text, token", [
    ("treinta días", "N:30"),
    ("30 días", "N:30"),
    ("quince por ciento", "P:15"),
    ("15 %", "P:15"),
    ("15 percent", "P:15"),
    ("18 de diciembre de 2026", "D:2026-12-18"),
    ("December 18, 2026", "D:2026-12-18"),
    ("18/12/2026", "D:2026-12-18"),
    ("2026-12-18", "D:2026-12-18"),
    ("1,000,000", "N:1000000"),
    ("1.000.000", "N:1000000"),
    ("2,5", "N:2.5"),
    ("cuarenta y cinco", "N:45"),
    ("ciento veinte", "N:120"),
    ("veintidós", "N:22"),
    ("thirty-five", "N:35"),
])
def test_number_forms_normalise_to_one_token(text, token):
    assert token in facts(text)


def test_tags_and_ambiguous_words_are_not_numbers():
    assert facts("Artículo [REG-12]") == set()
    assert facts("una vez al año, once a year") == set()


def test_source_dates_expand_to_their_parts():
    src = ["publicado el 18 de diciembre de 2026"]
    assert unsupported("en 2026", src) == []
    assert unsupported("el 18 de diciembre", src) == []
    assert unsupported("el 19 de diciembre", src) == ["DM:12-19"]


def test_spelled_and_digit_figures_match_each_other():
    assert unsupported("plazo de 30 días", ["dentro de los treinta días"]) == []
    assert unsupported("plazo de treinta días", ["dentro de 30 días"]) == []
    assert unsupported("plazo de 60 días", ["dentro de los treinta días"]) == ["N:60"]


# ── gate: a faithful output passes ────────────────────────────────────────────

def test_faithful_output_passes():
    result = gate.check(good(), SOURCE, "B")
    assert result.passed, result.failures


def test_fenced_json_is_accepted():
    assert gate.check(f"```json\n{good()}\n```", SOURCE, "B").passed


def test_not_relevant_needs_only_a_reason():
    raw = json.dumps({"relevance": "not_relevant", "reason": "Es un nombramiento, no una regla."})
    assert gate.check(raw, SOURCE, "B").passed


# ── gate set: every bad output is blocked ─────────────────────────────────────

GATE_SET = {
    "not json": ("Here is my answer: high relevance", "schema"),
    "extra field": (good(confidence=0.9), "schema"),
    "unknown relevance": (good(relevance="critical"), "schema"),
    "unknown affected": (good(affected=["crypto_whales"]), "schema"),
    "summary too long": (good(summary_es="palabra " * 81), "schema"),
    "relevant without quotes": (good(quotes=[]), "schema"),
    "four quotes": (good(quotes=[{"tag": "REG-1", "text": "dentro de los treinta días"}] * 4), "schema"),
    "invented tag in summary": (good(summary_es="Los bancos reportan [REG-9]."), "tags"),
    "invented quote tag": (good(quotes=[{"tag": "REG-7", "text": "dentro de los treinta días"}]), "tags"),
    "altered quote": (good(quotes=[{"tag": "REG-1", "text": "dentro de los sesenta días naturales"}]), "quotes"),
    "quote from the other passage": (
        good(quotes=[{"tag": "REG-1", "text": "entrará en vigor el 1 de marzo de 2027"}]), "quotes"),
    "wrong figure": (good(summary_es="Los bancos tienen 60 días para reportar [REG-1]."), "numbers"),
    "wrong percentage": (good(summary_en="The minimum ratio is 12% [REG-2]."), "numbers"),
    "wrong date": (good(summary_es="Entra en vigor el 1 de abril de 2027 [REG-2]."), "numbers"),
    "computed figure": (good(summary_en="Banks get one month, about 4 weeks [REG-1]."), "numbers"),
    "false before (es)": (good(summary_es="El plazo pasa de 15 a 30 días naturales [REG-1]."), "before_after"),
    "false before (en)": (good(summary_en="Banks previously had more time; now thirty days [REG-1]."),
                          "before_after"),
    "instead of": (good(summary_es="Ahora reportan trimestralmente en lugar de cada mes [REG-1]."),
                   "before_after"),
    "no longer": (good(summary_en="Banks no longer file monthly [REG-1]."), "before_after"),
}


@pytest.mark.parametrize("name", GATE_SET)
def test_gate_set_blocks_every_bad_output(name):
    raw, check = GATE_SET[name]
    result = gate.check(raw, SOURCE, "B")
    assert not result.passed
    assert check in result.failures, result.failures


def test_before_and_after_is_allowed_on_track_a():
    raw = good(summary_es="El plazo pasa de 15 a 30 días naturales [REG-1].")
    src = {**SOURCE, "REG-1": SOURCE["REG-1"] + " TEXTO ANTERIOR: quince días."}
    assert "before_after" not in gate.check(raw, src, "A").failures


def test_a_deadline_with_antes_is_not_a_before_claim():
    raw = good(summary_es="Los bancos deben reportar antes del 1 de marzo de 2027 [REG-2].")
    assert "before_after" not in gate.check(raw, SOURCE, "B").failures


def test_quotes_compare_after_normalising_spaces_and_quotes():
    src = {"REG-1": "El  plazo\nserá de “treinta”  días."}
    raw = good(summary_es="Plazo de treinta días [REG-1].", summary_en="A thirty-day period [REG-1].",
               quotes=[{"tag": "REG-1", "text": 'el plazo será de "treinta" días'}])
    assert gate.check(raw, src, "B").passed


def test_feedback_is_written_by_code_and_lists_valid_tags():
    result = gate.check(GATE_SET["wrong figure"][0], SOURCE, "B")
    text = gate.feedback(result, list(SOURCE))
    assert "[numbers]" in text and "REG-1, REG-2" in text and "JSON" in text


def test_radar_gate_eval_blocks_every_bad_case():
    from evals.radar import run_gate

    result = run_gate()
    assert result["ok"], [r for r in result["rows"] if not r["ok"]]


def test_output_schema_is_strict():
    schema = gate.output_schema()["schema"]
    assert schema["additionalProperties"] is False
    assert set(schema["properties"]) == {"relevance", "reason", "affected", "summary_es", "summary_en", "quotes"}
