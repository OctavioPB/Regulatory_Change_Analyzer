"""Federal-law watcher end to end: index → baseline → reform → diff by article (HTTP mocked, real DB)."""
import io

import httpx
import pytest
from sqlalchemy import select

from tests.test_mx_law_watcher import index_page

pytestmark = pytest.mark.integration

LMV = ("lmv", "LMV", "Ley del Mercado de Valores")


MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre"]


def reform_es(reform: str) -> str:
    d, m, y = reform.split("-")
    return f"{int(d)} de {MESES[int(m) - 1]} de {y}"


def law_pdf(reform: str, art_389: str) -> bytes:
    """A small consolidated-law PDF laid out like Diputados' (header, notes, articles, transitorios)."""
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    lines = [
        "LEY DEL MERCADO DE VALORES", "CÁMARA DE DIPUTADOS DEL H. CONGRESO DE LA UNIÓN",
        f"Última Reforma DOF {reform}", "1 de 2", "LEY DEL MERCADO DE VALORES",
        "TEXTO VIGENTE", f"Última reforma publicada DOF {reform}",
        "Artículo 1.- La presente Ley es de orden público y observancia general.",
        "Artículo 2.- Para efectos de esta Ley se entenderá por valores los títulos de crédito.",
        f"Artículo 389.- {art_389}", "Párrafo reformado DOF 28-12-2023",
        "Artículo 390.- La Comisión podrá imponer las sanciones administrativas.",
        "TRANSITORIOS", "Artículo Primero.- El presente Decreto entrará en vigor al día siguiente.",
        "DECRETO por el que se reforman diversas leyes.",
        f"Publicado en el Diario Oficial de la Federación el {reform_es(reform)}",
        "Transitorios",
        "Primero.- El presente Decreto entrará en vigor el día siguiente al de su publicación.",
        "Ciudad de México, a 1 de enero de 2020.- Rúbrica.",
    ]
    y = 800
    for line in lines:
        c.drawString(40, y, line)
        y -= 18
    c.save()
    return buf.getvalue()


OLD_389 = "Se aplicará supletoriamente el Código Federal de Procedimientos Civiles."
NEW_389 = "Se aplicará supletoriamente el Código Nacional de Procedimientos Civiles y Familiares."


def site(index_reform: str, pdf: bytes, *, refs: str = "", hits: list | None = None):
    def handler(req: httpx.Request):
        url = str(req.url)
        if hits is not None:
            hits.append(url)
        if url.endswith("/index.htm"):
            return httpx.Response(200, content=index_page({"lmv": ("LMV", "LEY del Mercado de Valores", index_reform)})
                                  .encode("latin-1", "xmlcharrefreplace"))
        if url.endswith("/pdf/LMV.pdf"):
            return httpx.Response(200, content=pdf)
        if url.endswith("/ref/lmv.htm"):
            return httpx.Response(200, content=refs.encode("latin-1"))
        return httpx.Response(404)
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


@pytest.fixture(autouse=True)
def _tmp_storage(tmp_path, monkeypatch):
    from src.config import settings

    monkeypatch.setattr(settings, "raw_dir", tmp_path / "raw")
    monkeypatch.setattr(settings, "processed_dir", tmp_path / "processed")


async def test_baseline_then_reform_is_diffed_article_by_article(session):
    from src.ingestion.mx_federal_laws import LawSpec
    from src.models.document import RegulatoryChange, RegulatoryDocument
    from src.services import mx_law_watcher, nlp_service

    laws = (LawSpec(*LMV),)

    # 1st run: the law is new to the app → baseline, never analysed
    r1 = await mx_law_watcher.run(session, client=site("28/12/2023", law_pdf("28-12-2023", OLD_389)),
                                  laws=laws, pause_s=0)
    await session.commit()
    assert (r1.baselines, r1.new_versions) == (1, 0)
    base = (await session.execute(select(RegulatoryDocument))).scalar_one()
    assert base.is_baseline and base.external_id == "MX-LEY-LMV-20231228"
    assert "CÁMARA DE DIPUTADOS" not in base.raw_text and "entrará en vigor" not in base.raw_text
    assert (await nlp_service.analyze_all_pending(session))["analyzed"] == 0

    # 2nd run, nothing changed in the index → no download at all
    hits: list[str] = []
    r2 = await mx_law_watcher.run(session, client=site("28/12/2023", b"", hits=hits), laws=laws, pause_s=0)
    assert r2.unchanged == 1 and hits == [mx_law_watcher.INDEX_URL]

    # 3rd run: the index lists a reform, the PDF still shows the old date → pending, retried next week
    r3 = await mx_law_watcher.run(session, client=site("14/11/2025", law_pdf("28-12-2023", OLD_389)),
                                  laws=laws, pause_s=0)
    assert r3.pending == 1 and r3.new_versions == 0

    # 4th run: reform published → new version, linked to its DOF decree, diffed against the baseline
    refs = '<a href="lmv/LMV_ref07_28dic23.pdf">a</a><a href="lmv/LMV_ref08_14nov25.pdf">b</a>'
    r4 = await mx_law_watcher.run(session, client=site("14/11/2025", law_pdf("14-11-2025", NEW_389), refs=refs),
                                  laws=laws, pause_s=0)
    await session.commit()
    assert r4.new_versions == 1
    new = (await session.execute(select(RegulatoryDocument).where(RegulatoryDocument.is_baseline.is_(False)))).scalar_one()
    assert new.url.endswith("/ref/lmv/LMV_ref08_14nov25.pdf")
    assert new.title.startswith("Ley del Mercado de Valores — texto vigente, última reforma DOF 14-11-2025")
    # ADR-002: the decree's transitorios are kept apart (the analysed text drops them)
    assert new.transitory_text.startswith("Primero.- El presente Decreto entrará en vigor")
    assert "Rúbrica" not in new.transitory_text and "Decreto entrará" not in new.raw_text

    totals = await nlp_service.analyze_all_pending(session)
    await session.commit()
    assert totals["analyzed"] == 1
    changes = (await session.execute(select(RegulatoryChange))).scalars().all()
    assert [c.article_ref for c in changes] == ["artículo 389"]
    assert "Código Federal" in changes[0].old_text and "Código Nacional" in changes[0].new_text
    assert changes[0].change_type.value == "other"  # a reference update, not a new requirement


async def test_an_unknown_law_and_a_broken_pdf_do_not_stop_the_others(session):
    from src.ingestion.mx_federal_laws import LawSpec
    from src.services import mx_law_watcher

    laws = (LawSpec("gone", "GONE", "Ley Derogada"), LawSpec(*LMV))
    r = await mx_law_watcher.run(session, client=site("28/12/2023", b"not a pdf"), laws=laws, pause_s=0)
    assert [o.action for o in r.outcomes] == ["missing", "error"]
    assert r.errors and r.baselines == 0


async def test_endpoint_queues_the_check(db_ready, monkeypatch):
    from src.api.main import app
    from src.services import mx_law_watcher

    calls = []

    async def fake_run(db, **kw):
        calls.append(kw)
        return mx_law_watcher.WatchResult()

    monkeypatch.setattr(mx_law_watcher, "run", fake_run)
    # own client IP: the ingest rate limiter counts per IP and the rest of the suite uses the default one
    transport = httpx.ASGITransport(app=app, client=("203.0.113.7", 40000))
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        resp = await c.post("/api/v1/ingest/mx-laws")  # static route: not captured by /ingest/{source}
    assert resp.status_code == 202 and calls == [{}]
