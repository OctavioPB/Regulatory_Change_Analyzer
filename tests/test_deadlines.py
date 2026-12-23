"""ADR-002: deadlines from decree transitorios and Federal Register DATES (no network, no model)."""
from datetime import date

import pytest

from src.nlp.deadlines import (
    articles,
    decree_block,
    due_date_proposal,
    extract_fr_dates,
    extract_mx,
    spanish_number,
    transitorios,
)

PUB = date(2024, 3, 26)


@pytest.mark.parametrize("words,n", [("noventa", 90), ("ciento ochenta", 180), ("trescientos sesenta y cinco", 365),
                                     ("treinta", 30), ("180", 180), ("dieciocho", 18), ("perro", None)])
def test_spanish_number(words, n):
    assert spanish_number(words) == n


def test_entry_into_force_variants():
    t = "Primero.- El presente Decreto entrará en vigor al día siguiente de su publicación en el Diario Oficial."
    assert extract_mx(t, PUB)[0].date == date(2024, 3, 27)
    t = "Único.- El presente Decreto entrará en vigor el 1o. de enero de 2025."
    assert extract_mx(t, PUB)[0].date == date(2025, 1, 1)
    t = "Primero. El presente Decreto entrará en vigor a los noventa días naturales siguientes al de su publicación."
    assert extract_mx(t, PUB)[0].date == date(2024, 6, 24)


def test_periods_from_entry_into_force_and_unresolvable_ones():
    t = ("Primero.- El presente Decreto entrará en vigor el día siguiente al de su publicación.\n"
         "Segundo.- La Comisión contará con un plazo de 180 días hábiles a partir de la entrada en vigor de este Decreto.\n"
         "Tercero.- Las entidades deberán ajustarse a más tardar a los 18 meses siguientes a la fecha de entrada en "
         "vigor del presente Decreto.\n"
         "Cuarto.- El Órgano contará con trescientos sesenta días naturales a partir de su entrada en funciones.")
    got = [(d.kind, d.date, d.article) for d in extract_mx(t, PUB)]
    assert ("entry_into_force", date(2024, 3, 27), "Primero") in got
    assert ("transitory", None, "Segundo") in got            # business days: never guessed
    assert ("transitory", date(2025, 9, 27), "Tercero") in got
    assert ("transitory", None, "Cuarto") in got             # counts from an event we cannot date


def test_cited_date_is_not_entry_into_force():
    t = ("Segundo. La aplicación entrará en vigor al mismo tiempo que la Declaratoria, de conformidad con el "
         "Decreto publicado en el Diario Oficial de la Federación el 7 de junio de 2023.")
    assert extract_mx(t, PUB)[0].date is None


def test_decree_block_and_articles():
    raw = ("DECRETO por el que se reforma A.\nPublicado en el Diario Oficial de la Federación el 1 de enero de 2020\n"
           "Transitorio\nÚnico.- Entrará en vigor el día de su publicación.\n"
           "DECRETO por el que se reforma B.\nPublicado en el Diario Oficial de la Federación el 26 de marzo de 2024\n"
           "Transitorios\nPrimero.- El presente Decreto entrará en vigor el día siguiente al de su publicación.\n"
           "Segundo.- Se derogan las disposiciones que se opongan.\nCiudad de México, a 5 de marzo de 2024.- Firma.")
    block = decree_block(raw, PUB)
    trans = transitorios(block)
    assert "Firma" not in trans and "reforma A" not in block
    assert [o for o, _ in articles(trans)] == ["Primero", "Segundo"]
    assert decree_block(raw, date(2023, 1, 1)) is None


def test_fr_dates():
    got = extract_fr_dates("Effective date: January 3, 2023. Compliance date: The compliance date for the amendments "
                           "to 17 CFR 240.17a-4 is May 3, 2023.")
    assert [(d.kind, d.date) for d in got] == [("effective", date(2023, 1, 3)), ("compliance", date(2023, 5, 3))]
    deferred = extract_fr_dates("Effective date: May 5, 2023. Compliance date: discussed in Part VII.")
    assert deferred[-1].date is None and "deferred" in deferred[-1].note


def test_due_date_proposal():
    entry_only = extract_mx("Primero.- El presente Decreto entrará en vigor el 1o. de julio de 2025.", PUB)
    assert due_date_proposal(entry_only)[:2] == (date(2025, 6, 1), "entry_into_force")   # 30 days before
    sec = extract_fr_dates("Effective Date: May 30, 2017. Compliance Date: September 5, 2017.")
    assert due_date_proposal(sec)[:2] == (date(2017, 9, 5), "regulator_deadline")
    assert due_date_proposal([]) == (None, "manual", "")


def test_eval_scores_do_not_regress():
    from evals.deadlines import run

    rep = run()
    assert rep["false_positives"] == 0 and rep["false_negatives"] == 0
