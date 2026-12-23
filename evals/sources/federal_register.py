"""Federal Register loader for the change-detection eval: the shared client in
``src/ingestion/federal_register.py``, with an on-disk cache (``evals/.cache/federal_register``).
"""
from __future__ import annotations

from pathlib import Path

import httpx

from src.ingestion import federal_register as _shared
from src.ingestion.federal_register import (  # noqa: F401 — re-exported for the eval and its tests
    FR_API, GOVINFO, FrDocument, amendatory_instruction, published_iso,
)

CACHE_DIR = Path(__file__).resolve().parents[1] / ".cache" / "federal_register"


class FederalRegisterClient(_shared.FederalRegisterClient):
    def __init__(self, cache_dir: Path = CACHE_DIR, transport: httpx.BaseTransport | None = None,
                 govinfo_key: str | None = None):
        super().__init__(cache_dir=cache_dir, transport=transport, govinfo_key=govinfo_key)
