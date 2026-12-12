"""Federal-law watcher: index parsing, version dates, blocks — offline, no database."""
from datetime import date
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from src.ingestion.mx_federal_laws import FEDERAL_FINANCIAL_LAWS, IndexLayoutError, parse_index
from src.ingestion.mx_law_text import parse_reform_links, version_date
from src.services import mx_law_watcher


def index_page(rows: dict[str, tuple[str, str, str | None]], filler: int = 210) -> str:
    """A LeyesBiblio index: {slug: (pdf, title, last reform dd/mm/yyyy or None)} plus filler laws."""
    out = ["<html><table>"]
    for slug, (pdf, title, last) in rows.items():
        reform = f"DOF {last}" if last else "Sin reforma"
        out.append(f'<tr><td>> 001</td><td><a href="ref/{slug}.htm">{title}</a></td><td>DOF 30/12/2005</td>'
                   f'<td>{reform}</td><td><a href="pdf/{pdf}.pdf">PDF</a></td></tr>')
    for i in range(filler):
        out.append(f'<tr><td><a href="ref/law{i}.htm">LEY {i}</a> DOF 01/01/2000 Sin reforma'
                   f'<a href="pdf/L{i}.pdf">x</a></td></tr>')
    return "".join(out) + "</table></html>"


def test_index_rows_carry_file_title_and_last_reform():
    idx = parse_index(index_page({"lmv": ("LMV", "LEY del Mercado de Valores", "14/11/2025"),
                                  "lbm": ("74", "LEY del Banco de M&eacute;xico", None)}))
    assert idx["lmv"].pdf == "LMV" and idx["lmv"].last_reform == date(2025, 11, 14)
    assert idx["lmv"].published == date(2005, 12, 30) and idx["lmv"].title == "LEY del Mercado de Valores"
    assert idx["lbm"].pdf == "74" and idx["lbm"].last_reform is None and idx["lbm"].title == "LEY del Banco de México"


def test_an_index_with_too_few_rows_fails_instead_of_dropping_laws():
    with pytest.raises(IndexLayoutError):
        parse_index(index_page({}, filler=12))


def test_registry_slugs_and_files_are_unique():
    assert len({s.slug for s in FEDERAL_FINANCIAL_LAWS}) == len(FEDERAL_FINANCIAL_LAWS)
    assert len({s.pdf for s in FEDERAL_FINANCIAL_LAWS}) == len(FEDERAL_FINANCIAL_LAWS)


def test_version_date_and_reform_links():
    assert version_date("LEY X\nTEXTO VIGENTE\nÚltima reforma publicada DOF 14-11-2025\n") == date(2025, 11, 14)
    assert version_date("no date here") is None
    page = ('<a href="lmv/LMV_ref07_28dic23.pdf">x</a><a href="lmv/LMV_ref08_14nov25.pdf">y</a>'
            '<a href="lmv/LMV_orig_30dic05.pdf">o</a>')
    assert parse_reform_links(page) == [(date(2023, 12, 28), "lmv/LMV_ref07_28dic23.pdf"),
                                       (date(2025, 11, 14), "lmv/LMV_ref08_14nov25.pdf")]


@pytest.mark.asyncio
async def test_a_blocked_index_is_recorded_and_nothing_else_is_requested():
    requests = []

    def handler(req: httpx.Request):
        requests.append(str(req.url))
        return httpx.Response(403, text="Forbidden")

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    with patch.object(mx_law_watcher.audit_repo, "log", new=AsyncMock()) as log:
        result = await mx_law_watcher.run(AsyncMock(), client=client, pause_s=0)
    assert result.blocked and "403" in result.blocked and result.checked == 0
    assert len(requests) == 1  # no retry, no other law fetched
    assert log.await_args.kwargs["action"] == "mx_laws_watch_failed"


def test_user_agent_carries_no_personal_contact():
    assert "@" not in mx_law_watcher.USER_AGENT
