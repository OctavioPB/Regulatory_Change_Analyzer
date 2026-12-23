"""Radar end to end on a real database (sources mocked at HTTP level, model scripted).

Covers ADR-004 to ADR-010 acceptance: overlapping runs are idempotent, a failed source is reported
and never reads as a quiet day, the radar publishes without a model, fallback entries are retried,
the gate decides what is published, retracted entries stay visible, track A diffs a law reform.
"""
import json
from datetime import date
from unittest.mock import patch

import httpx
import pytest
from sqlalchemy import func, select

from src.ingestion.dof_sidof import SidofClient
from src.radar import run as radar_run
from src.radar import sources
from src.radar.items import FAILED, SourceOutcome
from tests.integration.test_mx_law_watcher import NEW_389, OLD_389, law_pdf, site
from tests.test_agents import msg, scripted, text_block
from tests.test_radar_sidof import PAYLOAD, SEAL

pytestmark = pytest.mark.integration

DAY = date(2026, 12, 18)
NOTE_TEXT = (f"<p>{SEAL}</p><p>Las instituciones deberán remitir el reporte dentro de los treinta días "
             "naturales siguientes al cierre de cada trimestre.</p>")


@pytest.fixture(autouse=True)
def _radar_settings(tmp_path, monkeypatch):
    from src.config import settings

    monkeypatch.setattr(settings, "radar_site_dir", tmp_path / "site")
    monkeypatch.setattr(settings, "raw_dir", tmp_path / "raw")
    monkeypatch.setattr(settings, "processed_dir", tmp_path / "processed")
    monkeypatch.setattr(settings, "radar_pause_s", 0)


def sidof(hits: list | None = None) -> SidofClient:
    def handler(r: httpx.Request) -> httpx.Response:
        if hits is not None:
            hits.append(r.url.path)
        if r.url.path == "/robots.txt":
            return httpx.Response(200, text="Disallow: /notas/5808109\n")
        if r.url.path.endswith("/notas/18-12-2026"):
            return httpx.Response(200, json=PAYLOAD)
        if r.url.path.endswith("/nota/5808107"):
            return httpx.Response(200, json={"Nota": {"cadenaContenido": NOTE_TEXT}})
        return httpx.Response(404)
    return SidofClient(httpx.AsyncClient(transport=httpx.MockTransport(handler)), pause_s=0)


def dof_reader(session, client):
    return {"dof": lambda: sources.read_dof(session, DAY, DAY, client=client)}


def answer(**overrides) -> str:
    out = {"relevance": "high", "reason": "Crea una obligación de reporte para los bancos.", "affected": ["banks"],
           "summary_es": "La CNBV pide a los bancos remitir el reporte dentro de 30 días naturales [REG-1].",
           "summary_en": "Banks must file the report within thirty calendar days [REG-1].",
           "quotes": [{"tag": "REG-1", "text": "dentro de los treinta días naturales siguientes"}]}
    out.update(overrides)
    return json.dumps(out, ensure_ascii=False)


def model(client, monkeypatch):
    from src.config import settings

    monkeypatch.setattr(settings, "anthropic_api_key", "test-key")  # llm_enabled; the client is fake
    return [patch("src.agents.loop.get_client", return_value=client),
            patch("src.radar.agent.get_client", return_value=client)]


async def entries(session):
    from src.models.radar import RadarEntry
    return {e.external_id: e for e in (await session.execute(select(RadarEntry))).scalars()}


async def test_without_a_model_publishes_fallback_entries_and_the_site(session):
    from src.config import settings

    r = await radar_run.execute(session, names=("dof",), use_llm=False, readers=dof_reader(session, sidof()))
    got = await entries(session)
    # Two candidates: the CNBV resolution (text read) and the Banxico circular (robots.txt: title only)
    assert set(got) == {"DOF-5808107", "DOF-5808109"}
    cnbv = got["DOF-5808107"]
    assert cnbv.issuer == "CNBV" and cnbv.track == "B" and not cnbv.summarised and cnbv.document_id
    assert got["DOF-5808109"].document_id is None
    assert r.status == "ok" and r.counts["new"] == 2 and r.model is None
    assert r.sources["dof"]["status"] == "ok" and "robots.txt" in r.sources["dof"]["detail"]
    page = (settings.radar_site_dir / "e" / "dof-5808107" / "index.html").read_text(encoding="utf-8")
    assert "Sin resumen de IA" in page
    assert radar_run.exit_code(r) == 0


async def test_overlapping_runs_are_idempotent(session):
    from src.models.radar import RadarEntry, RadarRun

    await radar_run.execute(session, names=("dof",), use_llm=False, readers=dof_reader(session, sidof()),
                            render=False)
    hits: list[str] = []
    r2 = await radar_run.execute(session, names=("dof",), use_llm=False, readers=dof_reader(session, sidof(hits)),
                                 render=False)
    assert r2.counts["new"] == 0
    assert (await session.execute(select(func.count()).select_from(RadarEntry))).scalar_one() == 2
    assert (await session.execute(select(func.count()).select_from(RadarRun))).scalar_one() == 2
    assert not any("/nota/" in h for h in hits)   # known notes are not downloaded again


async def test_failed_sources_fail_the_run_and_are_not_a_quiet_day(session):
    from src.config import settings

    def broken(name):
        async def read():
            raise RuntimeError("layout changed?api_key=SECRET")
        return read

    readers = {n: broken(n) for n in radar_run.SOURCE_NAMES}
    r = await radar_run.execute(session, readers=readers, use_llm=False)
    assert r.status == "failed" and radar_run.exit_code(r) == 1
    assert all(s["status"] == FAILED for s in r.sources.values())
    assert "SECRET" not in json.dumps(r.sources) and "SECRET" not in json.dumps(r.errors)
    index = (settings.radar_site_dir / "index.html").read_text(encoding="utf-8")
    assert "0 fuentes leídas" in index and "no respondió" in index


async def test_one_failed_source_degrades_but_still_publishes(session):
    async def fr_down():
        return SourceOutcome("fr", FAILED, detail="timeout")

    readers = {**dof_reader(session, sidof()), "fr": fr_down}
    r = await radar_run.execute(session, names=("dof", "fr"), readers=readers, use_llm=False, render=False)
    assert r.status == "degraded" and radar_run.exit_code(r) == 1
    assert len(await entries(session)) == 2


async def test_model_summary_passes_the_gate_and_is_published(session, monkeypatch):
    client = scripted(msg(text_block(answer())))
    p1, p2 = model(client, monkeypatch)
    with p1, p2:
        r = await radar_run.execute(session, names=("dof",), readers=dof_reader(session, sidof()), render=False)
    got = await entries(session)
    cnbv = got["DOF-5808107"]
    assert cnbv.summarised and cnbv.relevance == "high" and cnbv.affected == ["banks"]
    assert cnbv.quotes[0]["text"].startswith("dentro de los treinta")
    assert cnbv.prompt_version == "radar-v1" and cnbv.attempts == 1
    # The robots.txt note has no text: it is never sent to the model
    assert not got["DOF-5808109"].summarised and len(client.calls) == 1
    assert r.counts["summarised"] == 1 and r.model_requests == 1
    assert r.status == "degraded"    # one entry needed a fallback


async def test_gate_failure_twice_publishes_the_fallback_with_the_reasons(session, monkeypatch):
    bad = answer(summary_es="Los bancos tienen 90 días para reportar [REG-1].")
    client = scripted(msg(text_block(bad)), msg(text_block(bad)))
    p1, p2 = model(client, monkeypatch)
    with p1, p2:
        r = await radar_run.execute(session, names=("dof",), readers=dof_reader(session, sidof()), render=False)
    cnbv = (await entries(session))["DOF-5808107"]
    assert not cnbv.summarised and cnbv.summary_es is None
    assert [g["attempt"] for g in cnbv.gate_failures] == [1, 2]
    assert r.counts["gate_checks"] == {"numbers": 2} and r.counts["gate_failed"] == 1


async def test_fallback_entries_are_retried_by_the_next_run(session, monkeypatch):
    await radar_run.execute(session, names=("dof",), use_llm=False, readers=dof_reader(session, sidof()),
                            render=False)
    client = scripted(msg(text_block(answer(relevance="not_relevant", reason="Prueba de descarte.",
                                            affected=[], summary_es="", summary_en="", quotes=[]))))
    p1, p2 = model(client, monkeypatch)
    with p1, p2:
        r = await radar_run.execute(session, names=("dof",), readers=dof_reader(session, sidof()),
                                    since=DAY, render=False)
    cnbv = (await entries(session))["DOF-5808107"]
    assert cnbv.summarised and cnbv.relevance == "not_relevant"
    assert r.counts["retried"] == 1 and r.counts["set_aside"] == 1 and r.counts["new"] == 0


async def test_retracted_entry_stays_visible_with_its_reason(session):
    from src.config import settings
    from src.radar import site
    from src.radar.retract import retract

    await radar_run.execute(session, names=("dof",), use_llm=False, readers=dof_reader(session, sidof()),
                            render=False)
    with pytest.raises(ValueError):
        await retract(session, "DOF-5808107", "short")
    e = await retract(session, "DOF-5808107", "El emisor estaba mal identificado.")
    assert e.status == "retracted" and e.retracted_at is not None
    await site.render(session, settings.radar_site_dir)
    page = (settings.radar_site_dir / "e" / "dof-5808107" / "index.html").read_text(encoding="utf-8")
    assert "Entrada retirada" in page and "El emisor estaba mal identificado." in page


async def test_a_law_reform_becomes_a_track_a_entry_with_the_code_diff(session):
    from src.models.document import RegulatoryDocument

    r1 = await sources.read_mx_laws(session, client=site("28/12/2023", law_pdf("28-12-2023", OLD_389)))
    await session.commit()
    assert r1.status == "ok" and r1.items == []          # first sight of a law is a baseline, not news
    refs = '<a href="lmv/LMV_ref08_14nov25.pdf">b</a>'
    r2 = await sources.read_mx_laws(session, client=site("14/11/2025", law_pdf("14-11-2025", NEW_389), refs=refs))
    await session.commit()
    assert r2.status == "ok" and len(r2.items) == 1
    item = r2.items[0]
    assert item.track == "A" and item.external_id == "MX-LEY-LMV-20251114"
    assert [c.ref for c in item.changes] == ["artículo 389"]
    assert "Código Federal" in item.changes[0].old and "Código Nacional" in item.changes[0].new
    doc = (await session.execute(select(RegulatoryDocument).where(
        RegulatoryDocument.external_id == "MX-LEY-LMV-20251114"))).scalar_one()
    assert doc.file_path is None and len(doc.content_sha256) == 64   # no file kept on the runner


async def test_agent_tools_read_a_stored_law_article_and_earlier_entries(session):
    from src.radar.agent import LawArticleInput, RadarContext, SearchEntriesInput, _get_law_article, _search_entries
    from src.radar.items import RadarItem

    await sources.read_mx_laws(session, client=site("28/12/2023", law_pdf("28-12-2023", OLD_389)))
    await radar_run.execute(session, names=("dof",), use_llm=False, readers=dof_reader(session, sidof()),
                            render=False)
    ctx = RadarContext(session, RadarItem("X-1", "B", "MX", "CNBV", "t", "u", DAY, text="hola"))
    art = await _get_law_article(ctx, LawArticleInput(law="LMV", article="389"))
    assert "Código Federal" in art["text"] and art["tag"] in ctx.shown
    found = await _search_entries(ctx, SearchEntriesInput(query="Disposiciones"))
    assert found["entries"] and found["entries"][0]["external_id"] == "DOF-5808107"
    with pytest.raises(LookupError):
        await _get_law_article(ctx, LawArticleInput(law="LMV", article="9999"))
