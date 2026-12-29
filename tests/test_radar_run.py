"""Radar runner pieces that need no database: status, exit code, slugs, eCFR diff, alerts."""
from datetime import date
from types import SimpleNamespace

import httpx
import pytest

from src.ingestion.ecfr import SectionText
from src.radar import alerts, run
from src.radar.items import BLOCKED, EMPTY, FAILED, OK, SourceOutcome, slugify
from src.radar.sources import ecfr_changes


def outcomes(*statuses):
    return [SourceOutcome(f"s{i}", s) for i, s in enumerate(statuses)]


@pytest.mark.parametrize("statuses, fallbacks, published, expected", [
    ((OK, OK, EMPTY, OK), 0, True, "ok"),
    ((OK, FAILED, OK, OK), 0, True, "degraded"),
    ((OK, OK, OK, OK), 2, True, "degraded"),
    ((BLOCKED, FAILED, FAILED, FAILED), 0, True, "failed"),
    ((OK, OK, OK, OK), 0, False, "failed"),
])
def test_run_status(statuses, fallbacks, published, expected):
    assert run.run_status(outcomes(*statuses), fallbacks=fallbacks, published_ok=published) == expected


def test_exit_code_is_non_zero_when_a_source_failed_even_if_published():
    ok = SimpleNamespace(status="ok", sources={"dof": {"status": "ok"}})
    partial = SimpleNamespace(status="degraded", sources={"dof": {"status": "blocked"}, "fr": {"status": "ok"}})
    fallback_only = SimpleNamespace(status="degraded", sources={"dof": {"status": "ok"}})
    assert run.exit_code(ok) == 0 and run.exit_code(fallback_only) == 0
    assert run.exit_code(partial) == 1
    assert run.exit_code(SimpleNamespace(status="failed", sources={})) == 1


@pytest.mark.parametrize("ext, slug", [
    ("DOF-5808107", "dof-5808107"),
    ("CFR-240.15c6-1-2026-11-30", "cfr-240.15c6-1-2026-11-30"),
    ("MX-LEY-LIC-20261121", "mx-ley-lic-20261121"),
    ("FR-2026/25756 ñ", "fr-2026-25756-n"),
])
def test_slugs_are_stable_and_url_safe(ext, slug):
    assert slugify(ext) == slug


def test_ecfr_changes_by_official_label():
    before = SectionText("17 CFR 240.1", "§ 240.1 Test.", "2026-11-29",
                         [("(a)", "two business days"), ("(b)", "unchanged"), ("(c)", "gone")])
    after = SectionText("17 CFR 240.1", "§ 240.1 Test.", "2026-11-30",
                        [("(a)", "one business day"), ("(b)", "unchanged"), ("(d)", "new text")])
    changes = {c.ref: c for c in ecfr_changes(before, after)}
    assert set(changes) == {"(a)", "(c)", "(d)"}
    assert changes["(a)"].type == "modification" and changes["(a)"].old == "two business days"
    assert changes["(c)"].type == "deletion" and changes["(d)"].type == "new_requirement"
    assert ecfr_changes(None, after)[0].type == "new_requirement"


def test_today_mx_is_a_date():
    assert isinstance(run.today_mx(), date)


async def test_heartbeat_appends_fail_on_a_failed_run():
    seen = []
    transport = httpx.MockTransport(lambda r: (seen.append(str(r.url)), httpx.Response(200))[1])
    assert await alerts.heartbeat("https://hc.example/ping/abc", failed=False, transport=transport)
    assert await alerts.heartbeat("https://hc.example/ping/abc/", failed=True, transport=transport)
    assert seen == ["https://hc.example/ping/abc", "https://hc.example/ping/abc/fail"]
    assert await alerts.heartbeat("", failed=True) is False


async def test_issue_is_opened_once_then_commented(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    monkeypatch.setenv("GITHUB_REPOSITORY", "owner/repo")
    open_issues: list[dict] = []
    calls: list[tuple[str, str]] = []

    def handler(r: httpx.Request) -> httpx.Response:
        calls.append((r.method, r.url.path))
        assert r.headers["Authorization"] == "Bearer t"
        if r.method == "GET":
            return httpx.Response(200, json=open_issues)
        if r.url.path.endswith("/issues"):
            open_issues.append({"number": 7, "title": "Radar: run failed", "html_url": "https://gh/7"})
            return httpx.Response(201, json=open_issues[-1])
        return httpx.Response(201, json={})

    transport = httpx.MockTransport(handler)
    assert await alerts.open_or_update_issue("Radar: run failed", "x", transport=transport) == "https://gh/7"
    assert await alerts.open_or_update_issue("Radar: run failed", "y", transport=transport) == "https://gh/7"
    assert ("POST", "/repos/owner/repo/issues") in calls
    assert ("POST", "/repos/owner/repo/issues/7/comments") in calls


async def test_issue_is_skipped_without_a_token(monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    assert await alerts.open_or_update_issue("Radar: run failed", "x") is None


async def test_an_empty_database_url_fails_cleanly_with_heartbeat_and_issue(monkeypatch):
    # An unset RADAR_DATABASE_URL secret arrives as "": the run must not crash at import (exit 1, no alert)
    calls = []

    async def heartbeat(url, *, failed):
        calls.append(("heartbeat", failed))
        return True

    async def issue(title, body):
        calls.append(("issue", title, body))
        return None

    monkeypatch.setattr(run.settings, "database_url", "")
    monkeypatch.setattr(run.settings, "llm_provider", "ollama")
    monkeypatch.setattr(alerts, "heartbeat", heartbeat)
    monkeypatch.setattr(alerts, "open_or_update_issue", issue)
    assert await run.main(["--no-site"]) == 2
    assert calls[0] == ("heartbeat", True)
    assert calls[1][1] == "Radar: run failed" and "RADAR_DATABASE_URL" in calls[1][2]
