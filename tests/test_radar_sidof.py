"""SIDOF (DOF) client: day listing, pre-filter, issuer from the seal, robots.txt — no network."""
from datetime import date

import httpx
import pytest

from src.ingestion import dof_sidof
from src.ingestion.dof_sidof import DofNote, SidofBlocked, SidofClient, SidofLayoutError

DAY = date(2026, 12, 18)

PAYLOAD = {
    "messageCode": 200,
    "response": "OK",
    "NotasMatutinas": [
        {"codNota": 1, "fecha": "18-12-2026", "codOrgaUno": "PE", "codOrgaDos": "SECRETARIA DE HACIENDA Y CREDITO PUBLICO"},
        {"codNota": 5808107, "titulo": "RESOLUCIÓN que modifica las Disposiciones de carácter general aplicables "
         "a las instituciones de crédito.", "fecha": "18-12-2026", "codOrgaUno": "PE",
         "codOrgaDos": "SECRETARIA DE HACIENDA Y CREDITO PUBLICO", "pagina": 12},
        {"codNota": 5808108, "titulo": "ACUERDO por el que se da a conocer el calendario de presupuesto.",
         "codOrgaUno": "PE", "codOrgaDos": "SECRETARIA DE HACIENDA Y CREDITO PUBLICO"},
        {"codNota": 5808109, "titulo": "CIRCULAR 12/2026 dirigida a las instituciones de crédito.",
         "codOrgaUno": "OA", "codOrgaDos": "BANCO DE MEXICO"},
        {"codNota": 5808110, "titulo": "NORMA Oficial Mexicana sobre etiquetado.",
         "codOrgaUno": "PE", "codOrgaDos": "SECRETARIA DE ECONOMIA"},
    ],
    "NotasVespertinas": [],
    "NotasExtraordinarias": None,
}

SEAL = ("Al margen un sello con el Escudo Nacional, que dice: Estados Unidos Mexicanos.- Hacienda.- "
        "Secretaría de Hacienda y Crédito Público.- Comisión Nacional Bancaria y de Valores. "
        "La Comisión Nacional Bancaria y de Valores, con fundamento en … y la Comisión Nacional de "
        "Seguros y Fianzas …")


def test_parse_day_keeps_titled_notes_from_every_edition():
    notes = dof_sidof.parse_day(PAYLOAD, DAY)
    assert [n.cod for n in notes] == [5808107, 5808108, 5808109, 5808110]
    n = notes[0]
    assert n.edition == "MAT" and n.page == 12 and n.external_id == "DOF-5808107"
    assert n.url == "https://www.dof.gob.mx/nota_detalle.php?codigo=5808107&fecha=18/12/2026"


@pytest.mark.parametrize("payload", [
    {"messageCode": 500},
    {"messageCode": 200, "response": "OK"},          # no edition keys: layout changed
    ["not", "a", "dict"],
])
def test_unexpected_payload_fails_loudly(payload):
    with pytest.raises(SidofLayoutError):
        dof_sidof.parse_day(payload, DAY)


def test_prefilter_needs_financial_issuer_and_rule_title():
    by_cod = {n.cod: n for n in dof_sidof.parse_day(PAYLOAD, DAY)}
    assert dof_sidof.is_candidate(by_cod[5808107])       # SHCP + "disposiciones de carácter general"
    assert not dof_sidof.is_candidate(by_cod[5808108])   # SHCP, but a budget calendar
    assert dof_sidof.is_candidate(by_cod[5808109])       # Banxico circular
    assert not dof_sidof.is_candidate(by_cod[5808110])   # not a financial issuer


def test_prefilter_tolerates_accents_in_the_issuer():
    note = DofNote(1, "Reglas de carácter general", DAY, "MAT", "PE", "SECRETARÍA DE HACIENDA Y CRÉDITO PÚBLICO")
    assert dof_sidof.is_candidate(note)


def test_issuer_is_the_last_body_named_in_the_seal_not_in_the_body():
    assert dof_sidof.issuer_from_text(SEAL, "SECRETARIA DE HACIENDA Y CREDITO PUBLICO") == "CNBV"


def test_issuer_falls_back_to_the_secretariat():
    assert dof_sidof.issuer_from_text("Texto sin sello.", "SECRETARIA DE HACIENDA Y CREDITO PUBLICO") == "SHCP"
    assert dof_sidof.issuer_from_text("", "BANCO DE MEXICO") == "Banxico"


def test_html_to_text_drops_markup():
    text = dof_sidof.html_to_text("<html><head><style>p{}</style></head><body><p>Uno</p><p> Dos  tres</p>"
                                  "<script>alert(1)</script></body></html>")
    assert text == "Uno\nDos tres"


def test_parse_robots_reads_disallowed_notes():
    robots = "User-agent: *\nDisallow: /notas/5808107\nDisallow: /notas/docFuente/42\nDisallow: /admin\n"
    assert dof_sidof.parse_robots(robots) == frozenset({5808107, 42})


def _client(handler) -> SidofClient:
    return SidofClient(httpx.AsyncClient(transport=httpx.MockTransport(handler)), pause_s=0)


async def test_client_respects_robots_and_reads_note_text():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="Disallow: /notas/99\n")
        if request.url.path.endswith("/notas/18-12-2026"):
            return httpx.Response(200, json=PAYLOAD)
        if request.url.path.endswith("/nota/5808107"):
            return httpx.Response(200, json={"Nota": {"cadenaContenido": f"<p>{SEAL}</p>"}})
        return httpx.Response(404)

    client = _client(handler)
    assert len(await client.notes_for_day(DAY)) == 4
    assert "Comisión Nacional Bancaria" in await client.note_text(5808107)
    with pytest.raises(PermissionError):
        await client.note_text(99)


@pytest.mark.parametrize("status", [401, 403, 429])
async def test_client_reports_a_block(status):
    client = _client(lambda r: httpx.Response(status))
    with pytest.raises(SidofBlocked):
        await client.notes_for_day(DAY)
