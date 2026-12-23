"""eCFR loader for the change-detection eval: the shared client in ``src/ingestion/ecfr.py``, with an
on-disk cache (``evals/.cache/ecfr``). The API asks for compression and is not meant for repeated
identical requests, so fixtures are built once and re-read from the cache.
"""
from __future__ import annotations

from pathlib import Path

import httpx

from src.ingestion import ecfr as _shared
from src.ingestion.ecfr import (  # noqa: F401 — re-exported for the eval and its tests
    BASE, USER_AGENT, SectionText, Version, compare, parse_fr_date, parse_section_xml,
)

CACHE_DIR = Path(__file__).resolve().parents[1] / ".cache" / "ecfr"


class EcfrClient(_shared.EcfrClient):
    def __init__(self, cache_dir: Path = CACHE_DIR, transport: httpx.BaseTransport | None = None):
        super().__init__(cache_dir=cache_dir, transport=transport)
