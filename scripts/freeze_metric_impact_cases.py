"""Freeze the metric impact eval cases (ADR-011, phase 2) into ``evals/data/metric_impact/``.

Labels written here are **proposals**: ``labelled_by`` stays empty until a person confirms each case
(``evals/data/metric_impact/RULES.md``, step 4), and the grader refuses unconfirmed cases. Written before any
model run, from the text and the catalogue only.

    python -X utf8 scripts/freeze_metric_impact_cases.py            # fetches the DOF texts (sequential, paused)
    python -X utf8 scripts/freeze_metric_impact_cases.py --cache DIR  # reuse files already downloaded to DIR

Sources: SIDOF open data (``src/ingestion/dof_sidof.py``: generic User-Agent, robots.txt honoured, one
request at a time) and DOF PDFs (not disallowed by dof.gob.mx/robots.txt). CNBV bulletin footnotes are read
from ``data/cache/cnbv`` through ``src.metric_impact.bulletins`` and carry its citation with the collection date.
"""
from __future__ import annotations

import argparse
import asyncio
import gzip
import hashlib
import io
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

OUT = ROOT / "evals" / "data" / "metric_impact"
USER_AGENT = "regulatory-change-analyzer/0.1 (regulatory monitoring)"
PROPOSED_BY = "assistant (Claude), from the text and the catalogue, before any model run"

V2 = sorted("""expected_loss_total icor_auto icor_cards icor_companies icor_consumer icor_durable_goods
icor_financial_entities icor_government icor_housing icor_leasing icor_microcredit icor_other_consumer icor_payroll
icor_personal icor_total imor_auto imor_cards imor_commercial imor_companies imor_consumer imor_durable_goods
imor_financial_entities imor_government imor_housing imor_leasing imor_microcredit imor_other_consumer
imor_other_government imor_payroll imor_personal imor_states_municipalities imor_total""".split())
IMOR_ALL = sorted(m for m in V2 if m.startswith("imor_"))
STAGE_BASED = sorted([m for m in V2 if m.startswith(("imor_", "icor_"))]
                     + ["stage2_share_commercial", "stage2_share_consumer", "stage2_share_housing", "stage2_share_total"])
COMMERCIAL_V1 = ["icor_companies", "icor_financial_entities", "icor_government", "icor_total", "imor_commercial",
                 "imor_companies", "imor_financial_entities", "imor_government", "imor_other_government",
                 "imor_states_municipalities", "imor_total"]

# kind: sidof (note id) | pdf (url) | bulletin (two bulletins, note number) | frozen (evals/data/ecfr|mx case)
CASES: list[dict] = [
    # ---- dev: the anchor rule (IFRS 9 in the CUB) and everything that belongs to it -------------------------
    {"id": "cub-ifrs9-2020", "split": "dev", "kind": "pdf", "published": "2020-03-13",
     "url": "https://dof.gob.mx/2020/SHCP/Resolucion_Instituciones_Credito.pdf", "sidof": 5589411,
     "title": "Resolución que modifica las Disposiciones de carácter general aplicables a las instituciones de "
              "crédito (Anexo 33, criterio B-6: cartera por etapas de riesgo de crédito)",
     "direct": V2,
     "rationale": "B-6 replaces performing/past-due ('vigente'/'vencida') with 'cartera con riesgo de crédito "
                  "etapa 1/2/3' and adds loans valued at fair value: every IMOR, ICOR and the expected-loss "
                  "denominator change components (catalogue v1 → v2). DOUBT: the stage 2 share metrics are not "
                  "labelled; the text creates stage 2 but does not change a definition that existed before "
                  "(they start in 2022). DOUBT: the text is the whole 689-page resolution; the B-6 part is what "
                  "supports the labels."},
    {"id": "cub-ifrs9-postponement-2020", "split": "dev", "kind": "sidof", "sidof": 5606777,
     "published": "2020-12-04", "direct": [],
     "rationale": "Moves the entry into force of the 13 March 2020 resolution to 1 January 2022 and sets "
                  "transition options for reserves ('PRIMERO.- La presente Resolución entrará en vigor el 1 de "
                  "enero de 2022'). Postpones a change without changing its content: not direct (RULES.md). Same "
                  "rule as cub-ifrs9-2020, so same split."},
    {"id": "cub-ifrs9-precisions-2021", "split": "dev", "kind": "pdf", "published": "2021-12-30",
     "url": "https://dof.gob.mx/2021/SHCP/SHCP_301221_02.pdf", "sidof": 5639750, "direct": STAGE_BASED,
     "title": "Resolución modificatoria de la resolución publicada el 13 de marzo de 2020 (sustituye A-2, A-3, "
              "B-1, B-6, B-7 y la serie D del Anexo 33)",
     "rationale": "Substitutes B-6 before it enters into force. Compared with the 2020 B-6, it adds an exception to "
                  "the minimum three months a restructured loan must stay in the higher-risk stage: 'excepto cuando "
                  "se trate de créditos reestructurados o renovados que se hubieren otorgado por un plazo menor o "
                  "igual a 6 meses y que no sean reestructurados o renovados consecutivamente por el mismo plazo'. "
                  "A criterion that moves balances between stages: every IMOR (stage 3 numerator), every ICOR "
                  "(stage 3 denominator) and the stage 2 shares. expected_loss_total is not labelled: its "
                  "denominator is the sum of the stages. It also changes how a renegotiation gain or loss is "
                  "recognised (párrafos 79-82), which is not a component. DOUBT: both texts precede the first "
                  "period of the stage metrics (2022-01), so the published v2 already includes this change. "
                  "Corrected on 2026-12-24, before any model run: see CHANGES.md. Same rule as cub-ifrs9-2020."},
    {"id": "cnbv-bulletin-note5-2023", "split": "dev", "kind": "bulletin", "before": "202302",
     "after": "202303", "note": "5/", "published": "2023-03-01", "direct": IMOR_ALL,
     "title": "CNBV, Boletín estadístico de Banca Múltiple: nota 5/ de Portadilla II, 2023-02 frente a 2023-03",
     "rationale": "Note 5/ drops 'cartera de crédito valuada a valor razonable' from the IMOR denominator "
                  "('cartera de crédito con riesgo de crédito en etapa 3 / (Cartera de crédito con riesgo de "
                  "crédito en etapa 1 + 2 + 3)'): every IMOR changes its denominator (catalogue v2 → v3). Notes 6/ "
                  "and 7/ change wording only. A publisher's change, with no announcement found."},
    # ---- held out --------------------------------------------------------------------------------------------
    {"id": "cub-b6-roa-housing-2024", "split": "held_out", "kind": "sidof", "sidof": 5746329,
     "published": "2024-12-30",
     "direct": ["icor_housing", "icor_total", "imor_housing", "imor_total", "stage2_share_housing",
                "stage2_share_total"],
     "rationale": "Párrafo 93 of B-6: housing loans bought from INFONAVIT/FOVISSSTE under ROA 'no podrán exceder "
                  "de 180 días naturales vencidos para el traspaso a cartera de crédito con riesgo de crédito "
                  "etapa 3'. A threshold that moves balances between stages: housing and total IMOR, ICOR and stage "
                  "2 share. expected_loss_total is not labelled: its denominator is the sum of the stages, which "
                  "does not change. The 2021 B-6 already gave REA and ROA loans an exceptional 180 days counted from "
                  "the start of non-payment; this text keeps 180 days for ROA only and changes the events the days "
                  "are counted from (new origination, a new employer, a partial payment of at least 5 %). REA loans "
                  "fall back to the general 90 days. Doubt resolved on 2026-12-24 by comparing the 2021 and 2025 "
                  "B-6 (see CHANGES.md)."},
    {"id": "cub-b6-concurso-2014", "split": "held_out", "kind": "sidof", "sidof": 5361350,
     "published": "2014-09-24", "direct": COMMERCIAL_V1,
     "rationale": "Substitutes B-6 so that a commercial loan is recorded as past due when the borrower is "
                  "declared in 'concurso mercantil' ('Traspaso a cartera vencida 52 … será registrado como "
                  "cartera vencida cuando: 1. Se tenga conocimiento de que el acreditado es declarado en concurso "
                  "mercantil'). Moves balances from performing to past due in commercial portfolios (catalogue v1). "
                  "DOUBT: the catalogue starts in 2019-07, five years later; DOUBT: which commercial sub-portfolios "
                  "it reaches."},
    {"id": "cub-provisions-financial-entities-2026", "split": "held_out", "kind": "sidof", "sidof": 5789644,
     "published": "2026-06-05", "direct": [],
     "rationale": "Changes the reserve methodology; it names 'Índice de Morosidad (IMOR)' only as a risk factor of "
                  "the borrower in the rating table. Names the metric without changing how it is computed: not "
                  "direct. DOUBT: a methodology change moves the provisions in the ICOR numerator, but through "
                  "behaviour (amounts), not through the definition."},
    {"id": "cub-capital-2021", "split": "held_out", "kind": "sidof", "sidof": 5639748, "published": "2021-12-30",
     "direct": [], "rationale": "Capital requirements (arts. 2 Bis 69 to 2 Bis 98, Anexos 15 and 15 Bis). No "
                                "portfolio, stage or provisions definition. Not direct."},
    {"id": "cub-reports-r27-2024", "split": "held_out", "kind": "sidof", "sidof": 5730493,
     "published": "2024-06-14", "direct": [],
     "rationale": "Reporting series R27 and other articles on claims and reports. Changes forms and reports: not "
                  "direct."},
    {"id": "cub-reports-r27-postponement-2025", "split": "held_out", "kind": "sidof", "sidof": 5753349,
     "published": "2025-03-31", "direct": [],
     "rationale": "Extends the deadlines of the 14 June 2024 resolution. A deadline: not direct. Same rule as "
                  "cub-reports-r27-2024, so same split."},
    {"id": "cub-b6-reserves-recoveries-2017", "split": "held_out", "kind": "sidof", "sidof": 5509116,
     "published": "2017-12-27", "direct": [],
     "rationale": "Reforms B-6 so that excess reserves are cancelled in the period they occur and recoveries of "
                  "written-off loans are recognised against 'estimaciones preventivas para riesgos crediticios' "
                  "(considerandos), plus capital instruments. It changes how reserve amounts are booked, not which "
                  "balances count as past due or as provisions. Not direct. DOUBT: the provisions balance is the "
                  "ICOR and expected-loss numerator; a reviewer may read the recovery treatment as changing it."},
    {"id": "cub-annex33-substitution-2025", "split": "held_out", "kind": "pdf", "published": "2025-09-11",
     "url": "https://dof.gob.mx/2025/SHCP/SHCP_110925.pdf", "sidof": 5767724, "direct": [],
     "title": "Resolución que modifica las Disposiciones de carácter general aplicables a las instituciones de "
              "crédito (sustituye el Anexo 33 y series R01, R10, R12 y R13 del Anexo 36)",
     "rationale": "Substitutes the whole Anexo 33. A space-blind comparison of its B-6 with the 2021 B-6 found "
                  "wording changes only ('para cobrar o vender' → 'para cobrar y vender', punctuation, "
                  "cross-references) and the párrafo 93 of 30 December 2024 already in force. Purpose: valuation of "
                  "equity investments and report formats. Not direct. Same split as cub-b6-roa-housing-2024, whose "
                  "text it contains."},
    {"id": "cub-reports-r28-2024", "split": "held_out", "kind": "sidof", "sidof": 5746251,
     "published": "2024-12-27", "direct": [],
     "rationale": "Operational risk report series R28. A form: not direct."},
]

# The 16 frozen cases of the change-detection eval: no portfolio metric in scope. Split by rule: a control
# (no change) shares its text with the amendment it controls, so both stay in one split
# (control-reissue-2022 = marketing-rule-2021; mx-control-lgoaac-2024a/b = mx-lgoaac-almacenes-2024).
FROZEN = {
    "dev": ["tplus1-2023", "tplus2-2017", "marketing-rule-2021", "control-reissue-2022", "mx-lic-procedimiento-2024",
            "mx-lmv-homologacion-2025", "mx-lritf-homologacion-2025", "control-stable-15c6-1"],
    "held_out": ["rule-10b5-1-2023", "schedule-13d-2024", "electronic-records-2023", "names-rule-2023",
                 "mx-cff-improcedencia-2025", "mx-lgoaac-almacenes-2024", "mx-control-lgoaac-2024a",
                 "mx-control-lgoaac-2024b"],
}
FROZEN_RATIONALE = ("Amendment from the change-detection eval ({note}). No portfolio balance, stage, provision or "
                    "perimeter of a catalogued metric is changed. Not direct.")


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def pdf_text(data: bytes) -> str:
    import pypdf
    return "\n".join(p.extract_text() or "" for p in pypdf.PdfReader(io.BytesIO(data)).pages)


def fetch_pdf(url: str, cache: Path | None) -> bytes:
    name = url.rsplit("/", 1)[-1]
    if cache and (cache / name).exists():
        return (cache / name).read_bytes()
    import httpx
    time.sleep(1.0)
    r = httpx.get(url, headers={"User-Agent": USER_AGENT}, timeout=120, follow_redirects=True)
    r.raise_for_status()
    return r.content


async def fetch_sidof(ids: list[int]) -> dict[int, tuple[str, str]]:
    from src.ingestion.dof_sidof import SidofClient
    client = SidofClient()
    try:
        banned = await client.disallowed()
        out = {}
        for cod in ids:
            if cod in banned:
                raise SystemExit(f"SIDOF note {cod} is disallowed by robots.txt; not fetched")
            out[cod] = await client.note_text(cod), ""
        return out
    finally:
        await client.close()


def bulletin_note(period: str, note: str) -> tuple[str, dict]:
    from src.metric_impact import bulletins as b
    folder = ROOT / "data" / "cache" / "cnbv"
    src = b.read_manifest(folder).get(f"BE_BM_{period}.xlsx")
    if src is None:
        raise SystemExit(f"BE_BM_{period} is not in data/cache/cnbv/manifest.csv; fetch it with bulletins.fetch")
    text = next(n for n in b.notes(folder / src.file) if n.lstrip().startswith(note))
    return text, {"url": src.url, "sha256": src.file_sha256, "collected_on": src.collected_on, "citation": src.citation}


def frozen_text(cid: str) -> tuple[str, dict]:
    path = ROOT / "evals" / "data" / ("mx" if cid.startswith("mx-") else "ecfr") / (
        f"{cid}.json.gz" if cid.startswith("mx-") else f"{cid}.json")
    raw = path.read_bytes()
    d = json.loads(gzip.decompress(raw) if path.suffix == ".gz" else raw)
    after = dict(map(tuple, d["after"]["paragraphs"]))
    keys = d["truth"]["modified"] + d["truth"]["added"]
    if d["unit"] == "article":
        from src.nlp.section_splitter import split_into_sections
        sections = split_into_sections("\n".join(after.values()))
        parts = [sections.get(f"artículo {k}", "") for k in keys]
    else:
        parts = [after.get(k, "") for k in keys]
    text = "\n\n".join(p for p in parts if p) or "\n\n".join(after.values())
    return text, {"url": d["sources"]["after"], "note": d.get("note", ""), "citation": d.get("citation", ""),
                  "frozen_file": str(path.relative_to(ROOT)).replace("\\", "/"), "file_sha256": sha(raw)}


def write(case: dict) -> None:
    case["text_sha256"] = sha(case["text"].encode("utf-8"))
    body = json.dumps(case, ensure_ascii=False, indent=1).encode("utf-8")
    if len(case["text"]) > 200_000:
        (OUT / f"{case['id']}.json.gz").write_bytes(gzip.compress(body, mtime=0))
    else:
        (OUT / f"{case['id']}.json").write_bytes(body + b"\n")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", type=Path, help="folder with PDFs already downloaded")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    collected = today()
    sidof = asyncio.run(fetch_sidof([c["sidof"] for c in CASES if c["kind"] == "sidof"]))

    for c in CASES:
        source = {"title": c.get("title", ""), "published": c["published"], "collected_on": collected}
        if c["kind"] == "sidof":
            text = sidof[c["sidof"]][0]
            source["title"] = source["title"] or text.split("\n", 1)[0].strip()
            source.update(url=f"https://sidof.segob.gob.mx/dof/sidof/notas/nota/{c['sidof']}",
                          sha256=sha(text.encode("utf-8")), sha256_of="text as returned by SIDOF, HTML stripped")
        elif c["kind"] == "pdf":
            data = fetch_pdf(c["url"], args.cache)
            text = pdf_text(data)
            source.update(url=c["url"], sidof_note=c["sidof"], sha256=sha(data), sha256_of="PDF bytes")
        else:
            before, meta_b = bulletin_note(c["before"], c["note"])
            after, meta_a = bulletin_note(c["after"], c["note"])
            text = f"Nota {c['note']} (boletín {c['before']}):\n{before}\n\nNota {c['note']} (boletín {c['after']}):\n{after}"
            source.update(url=meta_a["url"], sha256=meta_a["sha256"], sha256_of="bulletin xlsx bytes",
                          collected_on=meta_a["collected_on"],
                          citation=f"{meta_b['citation']} {meta_a['citation']}")
        write({"id": c["id"], "origin": "real", "split": c["split"], "source": source, "text": text,
               "direct": c["direct"], "rationale": c["rationale"], "proposed_by": PROPOSED_BY,
               "proposed_on": collected, "labelled_by": "", "labelled_on": ""})
        print(c["id"], c["split"], len(text), "chars,", len(c["direct"]), "direct")

    for split, ids in FROZEN.items():
        for cid in ids:
            text, meta = frozen_text(cid)
            write({"id": cid, "origin": "real", "split": split,
                   "source": {"title": meta["citation"], "url": meta["url"], "published": "",
                              "collected_on": "", "sha256": meta["file_sha256"],
                              "sha256_of": f"frozen case file {meta['frozen_file']}"},
                   "text": text, "direct": [], "rationale": FROZEN_RATIONALE.format(note=meta["note"]),
                   "proposed_by": PROPOSED_BY, "proposed_on": collected, "labelled_by": "", "labelled_on": ""})
            print(cid, split, len(text), "chars, negative")


if __name__ == "__main__":
    main()
