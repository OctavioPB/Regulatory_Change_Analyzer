"""Operations signals for the radar (ADR-010): the dead-man's switch ping and one GitHub issue.

* Every run pings ``RADAR_HEARTBEAT_URL`` (``/fail`` appended when the run failed, the convention of
  healthchecks.io-style services). If no ping arrives, the external service alerts: that covers the
  case where the job never started at all.
* A failed run, or the same source failing two runs in a row, opens one issue titled
  ``Radar: <problem>`` or comments on it if it is already open. Needs ``GITHUB_TOKEN`` and
  ``GITHUB_REPOSITORY`` (both set by Actions; the job grants ``issues: write``).

Neither ever raises: an alert that cannot be sent is logged, the run's own status stays the record.
"""
from __future__ import annotations

import logging
import os

import httpx

logger = logging.getLogger(__name__)

API = "https://api.github.com"
UA = "regulatory-change-analyzer-radar"


async def heartbeat(url: str, *, failed: bool, transport: httpx.AsyncBaseTransport | None = None) -> bool:
    if not url:
        return False
    target = url.rstrip("/") + ("/fail" if failed else "")
    try:
        async with httpx.AsyncClient(timeout=15.0, transport=transport, headers={"User-Agent": UA}) as c:
            r = await c.get(target)
            return r.status_code < 400
    except httpx.HTTPError as exc:
        logger.warning("Heartbeat ping failed: %s", exc)
        return False


async def open_or_update_issue(title: str, body: str, *, transport: httpx.AsyncBaseTransport | None = None
                               ) -> str | None:
    """Open ``title`` or comment on the open issue with that exact title. Returns its URL."""
    token, repo = os.environ.get("GITHUB_TOKEN"), os.environ.get("GITHUB_REPOSITORY")
    if not token or not repo:
        logger.info("No GITHUB_TOKEN/GITHUB_REPOSITORY: alert not sent (%s)", title)
        return None
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
               "X-GitHub-Api-Version": "2022-11-28", "User-Agent": UA}
    try:
        async with httpx.AsyncClient(base_url=API, headers=headers, timeout=20.0, transport=transport) as c:
            r = await c.get(f"/repos/{repo}/issues", params={"state": "open", "labels": "radar", "per_page": 50})
            r.raise_for_status()
            existing = next((i for i in r.json() if i.get("title") == title and "pull_request" not in i), None)
            if existing:
                r = await c.post(f"/repos/{repo}/issues/{existing['number']}/comments", json={"body": body})
                r.raise_for_status()
                return existing.get("html_url")
            r = await c.post(f"/repos/{repo}/issues", json={"title": title, "body": body, "labels": ["radar"]})
            r.raise_for_status()
            return r.json().get("html_url")
    except httpx.HTTPError as exc:
        logger.warning("Could not open or update the radar issue: %s", exc)
        return None
