"""CNBV monthly bulletins for Banca Múltiple (``BE_BM_YYYYMM.xlsx``) → one long table.

Usage::

    python -m src.metric_impact.bulletins fetch 202112 202201          # to data/cache/cnbv (ignored by git)
    python -m src.metric_impact.bulletins sources                      # record files fetched before the manifest
    python -m src.metric_impact.bulletins build data/cache/cnbv --out data/cache/cnbv/bulletins_long.parquet
    python -m src.metric_impact.bulletins fixture data/cache/cnbv --out dbt/bank_metrics/fixtures/bulletins_long.csv
    python -m src.metric_impact.bulletins notes data/cache/cnbv/BE_BM_202303.xlsx

One row per printed number::

    bulletin, period, entity, sheet, portfolio, item, value, value_status, file_sha256

- ``item`` is a published metric (``balance_mdp``, ``imor``, ``icor``, ``expected_loss``) from a portfolio
  sheet (``CCT``, ``CCCTC``...), or a balance component (``stage1``, ``stage2``, ``stage3``, ``fair_value``,
  ``performing``, ``past_due``, ``provisions``, ``loan_portfolio``) from ``EF Resumen``, with ``portfolio``
  ``total``, ``commercial``, ``consumer`` or ``housing``.
- ``value_status`` keeps ``n. a.`` (``not_applicable``) and ``n. d.`` (``not_available``) apart from a reported
  value. **A missing value is never zero**: ``value`` stays null for both.
- ``bulletin`` and ``period`` are both kept: the CNBV restates, so a period can carry different values in
  different bulletins.
- ``provisions`` keeps the sign printed in the balance sheet (negative); staging turns it into a magnitude.

**Citation.** The bulletins are open data on the condition that every use cites the source with the date it
was collected. ``fetch`` records the URL, SHA-256 and collection date of each file in ``manifest.csv``;
``build`` and ``fixture`` refuse a file it does not cover and write ``bulletins_sources.csv`` beside their
output, one citation per bulletin used.

TLS: the CNBV server does not send its intermediate certificate. Verification is NOT disabled: the missing
GlobalSign intermediate is downloaded, checked against the SHA-256 pinned below and added to the trust store.
If the pin fails, look at the new certificate before updating it.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import logging
import re
import ssl
import sys
import time
from dataclasses import asdict, dataclass, fields
from pathlib import Path

logger = logging.getLogger(__name__)

BASE = "https://portafolioinfo.cnbv.gob.mx/PortafolioInformacion/"
# Some months were published with a stray space before the period
NAMES = ("BE_BM_{p}.xlsx", "BE_BM_%20{p}.xlsx")
AIA = "http://secure.globalsign.com/cacert/gsgccr46ovtlsca2025.crt"
AIA_SHA256 = "d160e2de4e56cb10b66c1cb0adcb79cf93c78dcd9db30c2018220262c04063f9"
USER_AGENT = "regulatory-change-analyzer/0.1 (regulatory monitoring)"
MONTHS = {m: i for i, m in enumerate("ene feb mar abr may jun jul ago sep oct nov dic".split(), 1)}

REPORTED, NOT_APPLICABLE, NOT_AVAILABLE = "reported", "not_applicable", "not_available"
SYSTEM = "Sistema"

# Portfolio sheets: the table's measure headers → item
MEASURES = (("imor", "imor"), ("icor", "icor"), ("pérdida esperada", "expected_loss"), ("(mdp)", "balance_mdp"),
            ("microcréditos", "balance_mdp"))
# EF Resumen: the product lines under each stage
PRODUCTS = {"créditos comerciales": "commercial", "créditos de consumo": "consumer",
            "créditos a la vivienda": "housing"}


@dataclass(frozen=True)
class Value:
    bulletin: str        # YYYYMM of the file
    period: str          # YYYYMM the figure refers to
    entity: str          # bank as printed, or "Sistema"
    sheet: str
    portfolio: str       # the sheet for published metrics; total/commercial/consumer/housing for balances
    item: str
    value: float | None
    value_status: str
    file_sha256: str


COLUMNS = [f.name for f in fields(Value)]


# ── download ──────────────────────────────────────────────────────────────────

def tls_context() -> ssl.SSLContext:
    import certifi
    import httpx

    der = httpx.get(AIA, timeout=30, headers={"User-Agent": USER_AGENT}).raise_for_status().content
    got = hashlib.sha256(der).hexdigest()
    if got != AIA_SHA256:
        raise SystemExit(f"intermediate certificate changed (sha256 {got}); review it before updating the pin")
    ctx = ssl.create_default_context(cafile=certifi.where())
    ctx.load_verify_locations(cadata=der)
    return ctx


# ── sources: every figure is cited with its collection date ──────────────────
#
# The bulletins are open data on the condition that every use cites the source **with the date it was
# collected** (the owner's legal review, 2026-12-23). The manifest records, per file, the exact URL, the
# SHA-256 and the collection date. `build` and `fixture` refuse a file the manifest does not cover.

MANIFEST = "manifest.csv"
SOURCE_COLUMNS = ["bulletin", "file", "url", "file_sha256", "collected_on", "citation"]


@dataclass(frozen=True)
class Source:
    bulletin: str
    file: str
    url: str
    file_sha256: str
    collected_on: str    # ISO date (UTC) the file was downloaded

    @property
    def citation(self) -> str:
        return citation(self.bulletin, self.url, self.collected_on)


def citation(bulletin: str, url: str, collected_on: str) -> str:
    return (f"Comisión Nacional Bancaria y de Valores (CNBV), Boletín estadístico de Banca Múltiple "
            f"{bulletin[:4]}-{bulletin[4:]}, Portafolio de Información, {url}. Recolectado el {collected_on}.")


def read_manifest(folder: Path) -> dict[str, Source]:
    path = folder / MANIFEST
    if not path.exists():
        return {}
    with path.open(encoding="utf-8", newline="") as f:
        return {r["file"]: Source(r["bulletin"], r["file"], r["url"], r["file_sha256"], r["collected_on"])
                for r in csv.DictReader(f)}


def write_sources(sources: list[Source], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=SOURCE_COLUMNS, lineterminator="\n")
        w.writeheader()
        for s in sorted(sources, key=lambda s: s.bulletin):
            w.writerow({**asdict(s), "citation": s.citation})


def record(folder: Path, source: Source) -> None:
    sources = read_manifest(folder)
    sources[source.file] = source
    write_sources(list(sources.values()), folder / MANIFEST)


def today_utc() -> str:
    return dt.datetime.now(dt.timezone.utc).date().isoformat()


def fetch(periods: list[str], out: Path, pause_s: float = 1.0) -> int:
    """Download each month once, one request at a time, and record URL, digest and collection date.
    Returns how many months are missing."""
    import httpx

    out.mkdir(parents=True, exist_ok=True)
    known = read_manifest(out)
    missing = 0
    with httpx.Client(verify=tls_context(), timeout=60, headers={"User-Agent": USER_AGENT}) as client:
        for p in periods:
            target = out / f"BE_BM_{p}.xlsx"
            if target.exists():
                note = "" if target.name in known else " (not in the manifest: run `sources` to record it)"
                print(p, "cached", sha256(target) + note)
                continue
            for name in NAMES:
                url = BASE + name.format(p=p)
                r = client.get(url)
                time.sleep(pause_s)
                if r.status_code in (403, 429):
                    raise SystemExit(f"{p}: HTTP {r.status_code}. The site refused; stop, do not retry around it")
                if r.status_code == 200 and r.content[:2] == b"PK":
                    target.write_bytes(r.content)
                    digest = hashlib.sha256(r.content).hexdigest()
                    record(out, Source(p, target.name, url, digest, today_utc()))
                    print(p, len(r.content), digest)
                    break
            else:
                missing += 1
                print(p, "MISSING")
    return missing


def backfill_sources(folder: Path, pause_s: float = 1.0) -> int:
    """Record files downloaded before the manifest existed: the URL is found again with a HEAD request (no
    download), the collection date is the file's modification date. Returns how many could not be found."""
    import httpx

    known = read_manifest(folder)
    todo = [p for p in sorted(folder.glob("BE_BM_*.xlsx")) if p.name not in known]
    lost = 0
    with httpx.Client(verify=tls_context(), timeout=60, headers={"User-Agent": USER_AGENT}) as client:
        for path in todo:
            bulletin = bulletin_of(path)
            for name in NAMES:
                url = BASE + name.format(p=bulletin)
                r = client.head(url)
                time.sleep(pause_s)
                if r.status_code in (403, 429):
                    raise SystemExit(f"{bulletin}: HTTP {r.status_code}. The site refused; stop")
                if r.status_code == 200:
                    collected = dt.datetime.fromtimestamp(path.stat().st_mtime, dt.timezone.utc).date().isoformat()
                    record(folder, Source(bulletin, path.name, url, sha256(path), collected))
                    print(bulletin, url, collected)
                    break
            else:
                lost += 1
                print(bulletin, "URL NOT FOUND: not recorded")
    return lost


def sources_for(folder: Path) -> list[Source]:
    """The manifest rows for every workbook in the folder. A file without one, or whose content changed
    since it was recorded, stops the build: an uncited figure is never published."""
    known = read_manifest(folder)
    out, problems = [], []
    for path in sorted(folder.glob("BE_BM_*.xlsx")):
        s = known.get(path.name)
        if s is None:
            problems.append(f"{path.name}: not in {MANIFEST}")
        elif s.file_sha256 != sha256(path):
            problems.append(f"{path.name}: content differs from the recorded SHA-256")
        else:
            out.append(s)
    if problems:
        raise SystemExit("Uncited source files (run `fetch` or `sources`):\n  " + "\n  ".join(problems))
    return out


# ── cells ─────────────────────────────────────────────────────────────────────

def period(cell) -> str | None:
    """'Dic 2021', a date cell or 202201 → '202112' / '202201'."""
    if isinstance(cell, dt.datetime):
        return cell.strftime("%Y%m")
    s = str(cell or "").strip()
    if re.fullmatch(r"20\d{4}", s):
        return s
    m = re.fullmatch(r"([A-Za-zé]{3})\w*\.? (?:de )?(20\d{2})", s)
    if m and m[1].lower() in MONTHS:
        return f"{m[2]}{MONTHS[m[1].lower()]:02d}"
    return None


def cell_value(cell) -> tuple[float | None, str] | None:
    """A number, or a missing marker kept as its status. None when the cell is not a value at all."""
    if isinstance(cell, bool):
        return None
    if isinstance(cell, (int, float)):
        return float(cell), REPORTED
    if isinstance(cell, str):
        key = re.sub(r"[\s.]", "", cell).lower()
        if key == "na":
            return None, NOT_APPLICABLE
        if key == "nd":
            return None, NOT_AVAILABLE
    return None


def _label(cell) -> str:
    return re.sub(r"\s+", " ", cell).strip().lower() if isinstance(cell, str) else ""


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def bulletin_of(path: Path) -> str:
    m = re.search(r"(20\d{4})", path.name)
    if not m:
        raise ValueError(f"not a bulletin file name: {path.name}")
    return m[1]


def _open(path: Path):
    import openpyxl

    return openpyxl.load_workbook(path, read_only=True, data_only=True)


# ── sheets ────────────────────────────────────────────────────────────────────

def notes(path: Path) -> list[str]:
    """Methodology footnotes ('5/ IMOR = ...') in 'Portadilla II'. A change here is a definition change."""
    out = []
    for row in _open(path)["Portadilla II"].iter_rows(values_only=True):
        out += [re.sub(r"\s+", " ", c).strip() for c in row if isinstance(c, str) and re.match(r"\s*\d+/", c)]
    return out


def portfolio_sheet(rows: list[tuple], bulletin: str, sheet: str, digest: str) -> list[Value]:
    """A ``CC…`` sheet: per entity, each measure for the three periods (a year before, previous, current)."""
    head = next((i for i, r in enumerate(rows) if len(r) > 4 and period(r[2]) and period(r[3])), None)
    if head is None or head == 0:
        raise ValueError(f"{bulletin} {sheet}: no period header")
    # Period columns come in blocks of three (a year before, previous, current), one block per measure. The
    # measure header sits one row above, somewhere inside its block: it is not always over the first column.
    cols = [j for j, c in enumerate(rows[head]) if period(c)]
    labels = rows[head - 1]
    measures: dict[int, str] = {}
    for k in range(0, len(cols) - len(cols) % 3, 3):
        block = cols[k:k + 3]
        found = [item for j in range(block[0], block[-1] + 1) if j < len(labels)
                 for key, item in MEASURES if key in _label(labels[j])]
        if found:
            measures.update({j: found[0] for j in block})
    if "balance_mdp" not in measures.values():
        raise ValueError(f"{bulletin} {sheet}: no balance column")
    out = []
    for r in rows[head + 1:]:
        if not isinstance(r[1], str) or not r[1].strip():
            continue
        cells = {j: cell_value(r[j]) for j in measures if j < len(r)}
        if not any(c is not None for c in cells.values()):
            continue      # a footnote or a title, not an entity
        entity = SYSTEM if r[1].strip().startswith(SYSTEM) else re.sub(r"\s+", " ", r[1]).strip()
        for j, got in cells.items():
            if got is None:
                continue
            out.append(Value(bulletin, period(rows[head][j]), entity, sheet, sheet, measures[j], got[0], got[1],
                             digest))
    return out


def balances_sheet(rows: list[tuple], bulletin: str, digest: str) -> list[Value]:
    """``EF Resumen``: balances by product, banks in columns, the bulletin's month only. Stages 1–3 and fair
    value from 202201; performing (vigente) and past due (vencida) in the earlier bulletins that carry it.

    Rows are found by label: the sheet starts one row lower in some months, and the stage labels repeat
    further down as interest income, so only the first block counts.
    """
    head = next((i for i, r in enumerate(rows) if any(_label(c) == "sistema" for c in r)), None)
    if head is None:
        raise ValueError(f"{bulletin} EF Resumen: no entity header")
    label_col = next(j for j, c in enumerate(rows[head]) if _label(c) == "sistema") - 1
    entities = {j: (SYSTEM if _label(c) == "sistema" else re.sub(r"\s+", " ", c).strip())
                for j, c in enumerate(rows[head]) if j > label_col and isinstance(c, str) and c.strip()}
    found: dict[tuple[str, str], tuple] = {}
    stage = None
    for r in rows[head + 1:]:
        lab = _label(r[label_col] if label_col < len(r) else None)
        if not lab:
            continue
        m = re.match(r"cartera de crédito con riesgo de crédito etapa (\d)$", lab)
        old = re.match(r"cartera de crédito (vigente|vencida)$", lab)
        if m or old:
            stage = f"stage{m[1]}" if m else ("performing" if old[1] == "vigente" else "past_due")
            found.setdefault(("total", stage), r)
            continue
        if stage and lab in PRODUCTS:
            found.setdefault((PRODUCTS[lab], stage), r)
            continue
        stage = None
        if lab == "cartera de crédito valuada a valor razonable":
            found.setdefault(("total", "fair_value"), r)
        elif lab == "cartera de crédito":
            found.setdefault(("total", "loan_portfolio"), r)
        elif lab.startswith("estimación preventiva para riesgos crediticios"):
            found.setdefault(("total", "provisions"), r)
    ifrs9 = {("total", s) for s in ("stage1", "stage2", "stage3", "fair_value", "provisions")}
    before = {("total", s) for s in ("performing", "past_due", "provisions")}
    if not (ifrs9 <= found.keys() or before <= found.keys()):
        raise ValueError(f"{bulletin} EF Resumen: missing rows {sorted(ifrs9 - found.keys())}")
    out = []
    for (portfolio, item), r in sorted(found.items()):
        for j, entity in entities.items():
            got = cell_value(r[j]) if j < len(r) else None
            if got is not None:
                out.append(Value(bulletin, bulletin, entity, "EF Resumen", portfolio, item, got[0], got[1], digest))
    return out


def read_bulletin(path: Path) -> list[Value]:
    bulletin, digest = bulletin_of(path), sha256(path)
    wb = _open(path)
    out: list[Value] = []
    for sheet in wb.sheetnames:
        if sheet.startswith("CC"):
            out += portfolio_sheet(list(wb[sheet].iter_rows(values_only=True)), bulletin, sheet, digest)
    if "EF Resumen" in wb.sheetnames:
        out += balances_sheet(list(wb["EF Resumen"].iter_rows(values_only=True)), bulletin, digest)
    return out


def read_dir(folder: Path) -> list[Value]:
    out: list[Value] = []
    for path in sorted(folder.glob("BE_BM_*.xlsx")):
        rows = read_bulletin(path)
        logger.info("%s: %d values", path.name, len(rows))
        out += rows
    return out


# ── output ────────────────────────────────────────────────────────────────────

def write_csv(rows: list[Value], out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        for v in rows:
            d = asdict(v)
            d["value"] = "" if v.value is None else repr(v.value)
            w.writerow(d)


def write_parquet(rows: list[Value], out: Path) -> None:
    try:
        import duckdb
    except ImportError as exc:  # pragma: no cover - depends on the extra
        raise SystemExit("Parquet output needs duckdb: pip install -e '.[metrics]'") from exc
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".csv.tmp")
    write_csv(rows, tmp)
    try:
        con = duckdb.connect()
        con.execute(
            "copy (select * from read_csv(?, header=true, columns={"
            "'bulletin':'varchar','period':'varchar','entity':'varchar','sheet':'varchar','portfolio':'varchar',"
            "'item':'varchar','value':'double','value_status':'varchar','file_sha256':'varchar'}))"
            " to '" + str(out).replace("'", "''") + "' (format parquet)", [str(tmp)])
    finally:
        tmp.unlink(missing_ok=True)


def fixture_rows(rows: list[Value]) -> list[Value]:
    """The frozen fixture for offline builds and tests: the system rows only."""
    return [v for v in rows if v.entity == SYSTEM]


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)   # every request is printed by this module already
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch", help="download bulletins")
    f.add_argument("periods", nargs="+")
    f.add_argument("--out", type=Path, default=Path("data/cache/cnbv"))
    for name, default in (("build", "data/cache/cnbv/bulletins_long.parquet"),
                          ("fixture", "dbt/bank_metrics/fixtures/bulletins_long.csv")):
        b = sub.add_parser(name)
        b.add_argument("folder", type=Path)
        b.add_argument("--out", type=Path, default=Path(default))
    sub.add_parser("sources", help="record files downloaded before the manifest existed").add_argument(
        "folder", type=Path, nargs="?", default=Path("data/cache/cnbv"))
    sub.add_parser("notes").add_argument("files", nargs="+", type=Path)
    a = ap.parse_args(argv)
    if a.cmd == "fetch":
        return 1 if fetch(a.periods, a.out) else 0
    if a.cmd == "sources":
        return 1 if backfill_sources(a.folder) else 0
    if a.cmd == "notes":
        for path in a.files:
            for line in notes(path):
                print(path.name, line)
        return 0
    sources = sources_for(a.folder)          # before reading anything: no figure without its citation
    rows = read_dir(a.folder)
    if not rows:
        raise SystemExit(f"no BE_BM_*.xlsx in {a.folder}")
    if a.cmd == "fixture":
        rows = fixture_rows(rows)
        write_csv(rows, a.out)
    elif a.out.suffix == ".csv":
        write_csv(rows, a.out)
    else:
        write_parquet(rows, a.out)
    used = {v.file_sha256 for v in rows}
    sources_out = a.out.with_name("bulletins_sources.csv")
    write_sources([s for s in sources if s.file_sha256 in used], sources_out)
    print(f"{len(rows)} values from {len({v.bulletin for v in rows})} bulletins → {a.out}; citations → {sources_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
