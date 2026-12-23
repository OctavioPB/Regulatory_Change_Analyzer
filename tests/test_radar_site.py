"""Static site rendering (ADR-009): escaping, CSP, quiet days, set-aside list, feed, open data."""
import json
import uuid
from datetime import date, datetime, timedelta, timezone
from xml.etree import ElementTree

import pytest

from src.models.radar import RadarEntry, RadarRun
from src.radar import site

NOW = datetime(2026, 12, 22, 15, 0, tzinfo=timezone.utc)
EVIL = '<script>alert("x")</script>'


def entry(external_id="DOF-1", **kw) -> RadarEntry:
    base = dict(
        id=uuid.uuid4(), external_id=external_id, slug=external_id.lower(), track="B", country="MX", issuer="CNBV",
        title="Resolución que modifica las Disposiciones", official_url="https://www.dof.gob.mx/x",
        published_on=date(2026, 12, 18), relevance="high", reason="Obligación nueva.", affected=["banks"],
        summary_es="Resumen en español [REG-1].", summary_en="English summary [REG-1].",
        quotes=[{"tag": "REG-1", "text": "texto citado literal"}], changes=[], summarised=True,
        status="published", model="gemini-test", prompt_version="radar-v1", steps=[], gate_failures=[],
        attempts=1, created_at=NOW, updated_at=NOW,
    )
    base.update(kw)
    return RadarEntry(**base)


def run(status="ok", new=1, sources=None, hours_ago=1) -> RadarRun:
    started = NOW - timedelta(hours=hours_ago)
    return RadarRun(id=uuid.uuid4(), started_at=started, finished_at=started + timedelta(minutes=4), status=status,
                    sources=sources or {n: {"status": "ok", "seen": 3, "candidates": 1, "new": 0, "detail": ""}
                                        for n in ("dof", "fr", "ecfr", "mx_laws")},
                    counts={"new": new, "fallbacks": 0}, model_requests=3, errors=[])


def render(tmp_path, entries, runs):
    out = tmp_path / "site"
    site.render_files(out, entries, runs, now=NOW)
    return out


def test_dynamic_text_is_escaped_everywhere(tmp_path):
    e = entry(title=f"Título {EVIL}", summary_es=f"Resumen {EVIL} [REG-1]", reason=EVIL, issuer=EVIL,
              quotes=[{"tag": "REG-1", "text": EVIL}])
    out = render(tmp_path, [e], [run()])
    for page in ("index.html", "e/dof-1/index.html", "feed.xml"):
        text = (out / page).read_text(encoding="utf-8")
        assert EVIL not in text, page
    assert "&lt;script&gt;" in (out / "e/dof-1/index.html").read_text(encoding="utf-8")
    ElementTree.fromstring((out / "feed.xml").read_bytes())  # escaped feed is well-formed XML


def test_every_page_has_a_strict_csp_and_no_third_party_assets(tmp_path):
    out = render(tmp_path, [entry()], [run()])
    for html in out.rglob("*.html"):
        text = html.read_text(encoding="utf-8")
        assert "script-src 'self'" in text and "default-src 'none'" in text
        assert "googleapis" not in text and "http://" not in text.replace("http://www.w3.org", "")
        assert 'src="https://' not in text


def test_relative_links_work_under_a_subpath(tmp_path):
    out = render(tmp_path, [entry()], [run()])
    assert 'href="../../static/site.css"' in (out / "e/dof-1/index.html").read_text(encoding="utf-8")
    assert 'href="./static/site.css"' in (out / "index.html").read_text(encoding="utf-8")
    assert (out / "static/site.js").exists() and (out / ".nojekyll").exists()


def test_quiet_day_says_how_many_sources_were_read(tmp_path):
    out = render(tmp_path, [], [run(new=0)])
    assert "4 fuentes leídas" in (out / "index.html").read_text(encoding="utf-8")
    assert "nada nuevo" in (out / "index.html").read_text(encoding="utf-8")


def test_a_failed_source_is_named_never_hidden_as_quiet(tmp_path):
    srcs = {"dof": {"status": "failed", "detail": "timeout"}, "fr": {"status": "ok"}}
    out = render(tmp_path, [], [run(status="degraded", new=0, sources=srcs)])
    text = (out / "index.html").read_text(encoding="utf-8")
    assert "1 fuente leída" in text and "Diario Oficial de la Federación (SIDOF) no respondió" in text


def test_last_run_time_is_exposed_for_the_stale_warning(tmp_path):
    r = run()
    out = render(tmp_path, [], [r])
    text = (out / "index.html").read_text(encoding="utf-8")
    assert f'data-last-run="{r.finished_at.isoformat()}"' in text and 'data-stale-hours="36"' in text
    assert 'id="stale"' in text and "hidden" in text


def test_not_relevant_items_go_to_the_set_aside_page_with_their_reason(tmp_path):
    keep = entry("DOF-1")
    aside = entry("DOF-2", relevance="not_relevant", reason="Es un nombramiento.", summary_es=None, quotes=[])
    out = render(tmp_path, [keep, aside], [run()])
    assert "DOF-2".lower() not in (out / "index.html").read_text(encoding="utf-8")
    assert "Es un nombramiento." in (out / "set-aside/index.html").read_text(encoding="utf-8")
    assert (out / "e/dof-2/index.html").exists()


def test_fallback_and_retracted_entries_say_so(tmp_path):
    fb = entry("FR-2026-1", summarised=False, relevance=None, summary_es=None, summary_en=None, quotes=[],
               model=None, country="US", issuer="SEC")
    rt = entry("DOF-3", status="retracted", retract_reason="La cifra del resumen era incorrecta.",
               retracted_at=NOW)
    out = render(tmp_path, [fb, rt], [run()])
    assert "Sin resumir" in (out / "index.html").read_text(encoding="utf-8")
    page = (out / "e/dof-3/index.html").read_text(encoding="utf-8")
    assert "Entrada retirada" in page and "La cifra del resumen era incorrecta." in page


def test_track_a_shows_the_code_written_before_and_after(tmp_path):
    e = entry("CFR-240.15c6-1-2026-11-30", track="A", country="US", issuer="SEC",
              changes=[{"ref": "(a)", "type": "modification", "old": "two business days",
                        "new": "one business day", "summary": "Paragraph (a) amended."}])
    out = render(tmp_path, [e], [run()])
    page = (out / f"e/{e.slug}/index.html").read_text(encoding="utf-8")
    assert "two business days" in page and "one business day" in page and "calculados por código" in page


def test_open_data_has_every_entry(tmp_path):
    out = render(tmp_path, [entry("DOF-1"), entry("DOF-2", relevance="not_relevant")], [run()])
    data = json.loads((out / "data/entries.json").read_text(encoding="utf-8"))
    assert {e["id"] for e in data["entries"]} == {"DOF-1", "DOF-2"}


def test_refuses_to_empty_a_directory_that_is_not_a_radar_site(tmp_path):
    target = tmp_path / "precious"
    target.mkdir()
    (target / "thesis.pdf").write_text("x")
    with pytest.raises(RuntimeError, match="not a radar site"):
        site.render_files(target, [], [], now=NOW)
    assert (target / "thesis.pdf").exists()


def test_rerender_replaces_a_previous_site(tmp_path):
    out = render(tmp_path, [entry("DOF-1")], [run()])
    site.render_files(out, [], [run()], now=NOW)
    assert not (out / "e/dof-1").exists()


def test_status_page_lists_runs_and_measures(tmp_path):
    out = render(tmp_path, [entry()], [run(), run(status="failed", hours_ago=25)])
    text = (out / "status/index.html").read_text(encoding="utf-8")
    assert "correcta" in text and "fallida" in text and "1 / 0 / 1" in text
