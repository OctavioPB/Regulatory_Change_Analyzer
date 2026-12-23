"""Source reachability spike (ADR-004, step 1): ``python -m src.radar.spike``.

Government sites sometimes block cloud IP ranges. Before anything else depends on it, this makes one
polite request to each source from where it runs (a GitHub Actions runner, via ``radar-spike.yml``)
and prints what came back. No database, no model, nothing stored.

Exit code 0 when every source answered with usable content, 1 otherwise.
"""
from __future__ import annotations

import asyncio
import logging
import sys
import time
from datetime import timedelta

import httpx

from src.ingestion import dof_sidof
from src.ingestion.ecfr import BASE as ECFR, USER_AGENT
from src.ingestion.federal_register import FR_API, SEC_AGENCY
from src.ingestion.mx_federal_laws import INDEX_URL
from src.radar.run import today_mx


async def probe(client: httpx.AsyncClient, name: str, url: str, params=None, check=None) -> tuple[str, bool, str]:
    started = time.monotonic()
    try:
        r = await client.get(url, params=params)
        ok = r.status_code == 200 and (check(r) if check else True)
        detail = f"HTTP {r.status_code}, {len(r.content)} bytes, {time.monotonic() - started:.1f}s"
        return name, ok, detail
    except Exception as exc:
        return name, False, f"{type(exc).__name__}: {exc}"[:200]


async def main() -> int:
    logging.getLogger("httpx").setLevel(logging.WARNING)
    day = today_mx()
    # The latest weekday: the DOF does not publish on weekends
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    since = (day - timedelta(days=7)).isoformat()
    async with httpx.AsyncClient(headers={"User-Agent": USER_AGENT, "Accept-Encoding": "gzip"},
                                 timeout=60.0, follow_redirects=True) as c:
        results = []
        for args in (
            ("dof", f"{dof_sidof.SIDOF}/dof/sidof/notas/{day:%d-%m-%Y}", None,
             lambda r: str(r.json().get("messageCode")) == "200"),
            ("dof robots.txt", f"{dof_sidof.SIDOF}/robots.txt", None, None),
            ("fr", FR_API, [("conditions[agencies][]", SEC_AGENCY), ("conditions[publication_date][gte]", since),
                            ("per_page", "5")], lambda r: "results" in r.json()),
            ("ecfr", f"{ECFR}/versions/title-17.json", {"issue_date[gte]": since},
             lambda r: "content_versions" in r.json()),
            ("mx_laws", INDEX_URL, None, lambda r: b"LeyesBiblio" in r.content or b"ref/" in r.content),
        ):
            results.append(await probe(c, *args))
            await asyncio.sleep(1.0)
    width = max(len(n) for n, _, _ in results)
    for name, ok, detail in results:
        print(f"{name.ljust(width)}  {'OK  ' if ok else 'FAIL'}  {detail}")
    return 0 if all(ok for _, ok, _ in results) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
