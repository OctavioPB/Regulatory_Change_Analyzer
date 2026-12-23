"""Download and inspect CNBV monthly bulletins (Banca Múltiple, BE_BM_YYYYMM.xlsx).

Usage:
    python cnbv_bulletin.py fetch 202112 202201 --out data/cache/cnbv
    python cnbv_bulletin.py notes data/cache/cnbv/BE_BM_202201.xlsx
    python cnbv_bulletin.py system data/cache/cnbv/BE_BM_202201.xlsx
    python cnbv_bulletin.py recompute data/cache/cnbv/BE_BM_202201.xlsx

The parser and the TLS handling live in ``src/metric_impact/bulletins.py``; this script is a thin wrapper
for quick inspection, so there is one parser to keep right. Run it from the repository root.

TLS: the CNBV server does not send its intermediate certificate, so a normal client fails with
"unable to get local issuer certificate". Verification is NOT disabled: the missing GlobalSign
intermediate is downloaded, checked against a pinned SHA-256, and added to the trust store.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from src.metric_impact import bulletins as b  # noqa: E402

period, notes, fetch = b.period, b.notes, b.fetch


def system(path: Path, sheets=("CCT", "CCCTC")) -> list[dict]:
    """Published system row: portfolio and IMOR for the three periods each sheet carries."""
    rows = [v for v in b.read_bulletin(path) if v.entity == b.SYSTEM and v.sheet in sheets]
    out = []
    for sheet in sheets:
        for p in sorted({v.period for v in rows if v.sheet == sheet}):
            got = {v.item: v.value for v in rows if v.sheet == sheet and v.period == p}
            out.append({"sheet": sheet, "period": p, "portfolio_mdp": got.get("balance_mdp"), "imor": got.get("imor")})
    return out


def stages(path: Path) -> dict[str, float]:
    """System balances by stage from 'EF Resumen' (bulletins from 202201 on)."""
    return {v.item: v.value for v in b.read_bulletin(path)
            if v.sheet == "EF Resumen" and v.entity == b.SYSTEM and v.portfolio == "total"}


def recompute(path: Path) -> dict:
    s = stages(path)
    base = s["stage1"] + s["stage2"] + s["stage3"]
    now = system(path, ("CCT",))[-1]
    v2, v3 = 100 * s["stage3"] / (base + s["fair_value"]), 100 * s["stage3"] / base
    pub = now["imor"]
    return {"period": now["period"], "published": pub, "with_fair_value": v2, "without_fair_value": v3,
            "matches": "with_fair_value" if abs(pub - v2) < abs(pub - v3) else "without_fair_value",
            "residual_pp": min(abs(pub - v2), abs(pub - v3))}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch")
    f.add_argument("periods", nargs="+")
    f.add_argument("--out", type=Path, default=Path("data/cache/cnbv"))
    for name in ("notes", "system", "recompute"):
        sub.add_parser(name).add_argument("files", nargs="+", type=Path)
    a = ap.parse_args()
    if a.cmd == "fetch":
        return 1 if fetch(a.periods, a.out) else 0
    for path in a.files:
        result = {"notes": notes, "system": system, "recompute": recompute}[a.cmd](path)
        for line in result if isinstance(result, list) else [result]:
            print(path.name, line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
