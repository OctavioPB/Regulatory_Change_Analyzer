"""Obligation extraction eval (ADR-003), grounding part: local models only, no gold set yet.

What it measures, on a fixed sample of deontic candidates from real Mexican laws in ``evals/data/mx`` (the
articles each reform touched, so the sample is not cherry-picked):
- how many candidates come back structured, "not an obligation", or discarded;
- the **grounding failure rate**: answers whose span is not verbatim in the article (first attempt), and
  candidates discarded after the one regeneration;
- tokens and wall time per candidate.

What it does **not** measure: whether the paraphrase is right, or whether a discarded/"not an obligation"
sentence was in fact a duty. That needs the lawyer-annotated gold set ADR-003 asks for. Every output is kept
in ``report.json`` so a person can grade it later.

    python -m evals.obligations --model ollama:qwen3:4b-instruct-2507-q4_K_M [--limit 30]

Only ``ollama:`` models: no billed API from this script.
"""
from __future__ import annotations

import argparse
import asyncio
import gzip
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from src.nlp.section_splitter import split_into_sections
from src.obligations import structure as st
from src.obligations.candidates import article_candidates

DATA = Path(__file__).parent / "data" / "mx"
RUNS = Path(__file__).parent / "runs"
# The articles each reform modified (the cases' ``truth``), from laws an institution actually follows
CASES = ["mx-lic-procedimiento-2024", "mx-lgoaac-almacenes-2024", "mx-lritf-homologacion-2025",
         "mx-lmv-homologacion-2025", "mx-cff-improcedencia-2025"]


def sample(limit: int) -> list[tuple[str, str, object]]:
    """[(case, article_text, candidate)], round-robin over cases so no single law dominates."""
    per_case = []
    for cid in CASES:
        d = json.load(gzip.open(DATA / f"{cid}.json.gz", "rt", encoding="utf-8"))
        text = "\n".join(p for _, p in d["after"]["paragraphs"])
        sections = split_into_sections(text)
        items = []
        for art in sorted(d["truth"]["modified"] + d["truth"]["added"]):
            key = f"artículo {art}"
            body = sections.get(key)
            if body and len(body) < 12000:
                items += [(cid, body, c) for c in article_candidates(key, body)]
        per_case.append(items)
    out, i = [], 0
    while len(out) < limit and any(i < len(x) for x in per_case):
        for items in per_case:
            if i < len(items) and len(out) < limit:
                out.append(items[i])
        i += 1
    return out


async def run(model_spec: str, limit: int, url: str) -> dict:
    from src.services.ollama_client import AsyncOllama

    provider, _, model = model_spec.partition(":")
    if provider != "ollama":
        raise SystemExit("only ollama:<model> is allowed here (no billed API)")
    client = AsyncOllama(url, num_ctx=16384, timeout_s=600)
    rows, t_all = [], time.perf_counter()
    first_attempt_span_failures = 0
    for cid, body, cand in sample(limit):
        t = time.perf_counter()
        out = await st.structure(client, model, cand, body)
        if out.attempts == 2 or out.status == "discarded":
            first_attempt_span_failures += 1
        rows.append({"case": cid, "article": cand.article_key, "kind": cand.kind, "sentence": cand.sentence,
                     "status": out.status, "attempts": out.attempts, "tokens": out.tokens,
                     "seconds": round(time.perf_counter() - t, 1),
                     "structured": out.structured.model_dump() if out.structured else None,
                     "not_obligation": out.not_obligation, "discarded": out.discarded})
    n = len(rows)
    count = {s: sum(r["status"] == s for r in rows) for s in ("structured", "not_obligation", "discarded")}
    return {"model": model_spec, "prompt_version": st.PROMPT_VERSION, "when": datetime.now(timezone.utc).isoformat(),
            "candidates": n, **count,
            "first_attempt_failure_rate": round(first_attempt_span_failures / n, 3) if n else None,
            "discard_rate": round(count["discarded"] / n, 3) if n else None,
            "regenerations": sum(r["attempts"] - 1 for r in rows),
            "seconds_per_candidate": round((time.perf_counter() - t_all) / n, 1) if n else None,
            "rows": rows}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--model", action="append", required=True)
    ap.add_argument("--limit", type=int, default=30)
    ap.add_argument("--url", default="http://localhost:11434")
    args = ap.parse_args()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_dir = RUNS / f"{stamp}-obligations"
    out_dir.mkdir(parents=True, exist_ok=True)
    reports = []
    for spec in args.model:
        rep = asyncio.run(run(spec, args.limit, args.url))
        reports.append(rep)
        print(f'{spec}: {rep["candidates"]} candidates → structured {rep["structured"]}, not an obligation '
              f'{rep["not_obligation"]}, discarded {rep["discarded"]}; first-attempt failures '
              f'{rep["first_attempt_failure_rate"]}, {rep["seconds_per_candidate"]} s/candidate')
    (out_dir / "report.json").write_text(json.dumps(reports, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"→ {out_dir / 'report.json'}")


if __name__ == "__main__":
    main()
