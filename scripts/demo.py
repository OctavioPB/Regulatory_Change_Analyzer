"""Build a demo database with every workflow in a believable state, in one command.

    DATABASE_URL=postgresql+asyncpg://rca_user:rca_pass@localhost:5433/regulatory_demo \\
    python -X utf8 scripts/demo.py [--reset] [--no-llm]

What it loads:
- Real texts from the eval fixtures, with their previous version as the baseline, so the diff shows the
  reform and nothing else: the January 2024 reform of the Ley de Instituciones de Crédito (DOF), and two
  SEC rules (T+1 settlement, 2023; the Marketing Rule, 2021, from the eCFR).
- The three synthetic CNBV circulars of `scripts/seed_cnbv.py` and the six demo contracts.
- Fictional people (`@example.com`) who triage, review, own and verify the work, through the real API.

The decisions are made through the HTTP API in process (ASGITransport waits for background work), so every
rule the app enforces applies: roles, signed decisions, four-eyes verification. Obligations are extracted
only with a local model (`LLM_PROVIDER=ollama`); otherwise that step is skipped and said so. It never calls
a billed API.

Safety: the database name must end in `_demo`. `--reset` truncates every table of that database.
The keys of the demo users go to `data/cache/demo_keys_<database>.txt` (ignored by git) and are printed.
"""
import argparse
import asyncio
import gzip
import json
import sys
import tempfile
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.config import settings  # noqa: E402

API = "/api/v1"
PROFILE = {"name": "Financiera Ejemplo, S.A. de C.V., SOFOM, E.N.R.", "jurisdictions": ["MX"],
           "products": ["crédito simple", "arrendamiento financiero"]}
PEOPLE = [  # name, email, role, short handle
    ("Ana Pérez", "ana.perez@example.com", "admin", "ana"),
    ("Luis Gómez", "luis.gomez@example.com", "analyst", "luis"),
    ("Marta Ruiz", "marta.ruiz@example.com", "compliance_officer", "marta"),
    ("Jorge Silva", "jorge.silva@example.com", "analyst", "jorge"),
    ("Sofía Reyes", "sofia.reyes@example.com", "viewer", "sofia"),
]
CONTROLS_CSV = """external_id,name,description,owner,department,frequency
CTL-PLD-01,Verificación de identidad del cliente,Cotejo de identificación oficial en cada reclamación o alta,Jorge Silva,PLD,por evento
CTL-OPS-07,Atención de reclamaciones por billetes falsos,Recepción y respuesta a reclamaciones de billetes presuntamente falsos,Luis Gómez,Operaciones,por evento
CTL-FIN-03,Pago de multas regulatorias,Seguimiento de multas impuestas por autoridades y su pago en plazo,Ana Pérez,Finanzas,mensual
CTL-REG-02,Envío de información a Banco de México,Entrega de información requerida por Banxico,Luis Gómez,Cumplimiento,por requerimiento
"""
LIC_ARTICLES = ["artículo 48 bis 1", "artículo 107 bis", "artículo 109 bis 1"]


def say(msg: str) -> None:
    print(f"  {msg}", flush=True)


def _norm(s: str) -> str:
    """Same comparison as frontend/src/pages/quote.ts: lowercase NFC, no whitespace, no end punctuation."""
    s = "".join(unicodedata.normalize("NFC", s or "").lower().split())
    return s.rstrip(".,;:")


def in_quote(field: str | None, span: str) -> bool:
    return not field or _norm(field) in _norm(span)


def _load_json(path: Path) -> dict:
    """Read a JSON file from the repo, gzipped when the name ends in .gz, and close it."""
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as f:
        return json.load(f)


def _transitory(case_id: str) -> str | None:
    cases = _load_json(ROOT / "evals/data/deadlines.json")["cases"]
    return next((c["text"] for c in cases if c["id"] == case_id), None)


def _paragraphs(version: dict) -> str:
    return "\n".join(p for _, p in version["paragraphs"])


async def check_database(reset: bool) -> None:
    from sqlalchemy import text

    from src.database import Base, engine, init_db

    url = urlparse(settings.database_url)
    name = url.path.lstrip("/")
    if not name.endswith("_demo"):
        sys.exit(f"Refusing: the database name must end in _demo (got {name!r}).")
    import asyncpg

    admin = await asyncpg.connect(user=url.username, password=url.password, host=url.hostname,
                                  port=url.port or 5432, database="postgres", ssl=False)
    try:
        if not await admin.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", name):
            await admin.execute(f'CREATE DATABASE "{name}"')
            say(f"created database {name}")
    finally:
        await admin.close()
    await init_db()
    async with engine.begin() as conn:
        if reset:
            tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
            await conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
        elif (await conn.execute(text("SELECT count(*) FROM users"))).scalar():
            sys.exit(f"{name} already has users. Run again with --reset to rebuild it from zero.")


async def seed_documents() -> None:
    """Real texts with their previous version as baseline, plus the synthetic CNBV circulars."""
    from scripts.seed_cnbv import _CNBV_SAMPLES
    from src.database import AsyncSessionLocal
    from src.ingestion.base import RawDocument
    from src.repositories import audit_repo, document_repo

    def at(day: str) -> datetime:
        return datetime.fromisoformat(day[:10]).replace(tzinfo=timezone.utc)

    async with AsyncSessionLocal() as db:
        async def add(ext, source, title, url, published, text, *, baseline=False, transitory=None):
            doc = await document_repo.create_from_raw(db, RawDocument(
                external_id=ext, source=source, title=title, url=url, publication_date=published, raw_text=text),
                raw_text=text)
            doc.is_baseline = baseline
            doc.transitory_text = transitory
            await db.flush()
            await audit_repo.log(db, action="demo_seed", entity_type="RegulatoryDocument", entity_id=str(doc.id),
                                 detail=f"{ext} baseline={baseline}")

        lic = _load_json(ROOT / "evals/data/mx/mx-lic-procedimiento-2024.json.gz")
        name = "Ley de Instituciones de Crédito"
        await add("MXLAW-lic-before-2024", "DOF", f"{name} — texto vigente antes de la reforma DOF 24-01-2024",
                  lic["sources"]["before"], datetime(2023, 1, 1, tzinfo=timezone.utc), _paragraphs(lic["before"]),
                  baseline=True)
        await add("MXLAW-lic-2024-01-24", "DOF", f"{name} — texto vigente, última reforma DOF 24-01-2024",
                  lic["decree"]["file"], datetime(2024, 1, 24, tzinfo=timezone.utc), _paragraphs(lic["after"]),
                  transitory=_transitory("mx-lic-procedimiento-2024"))

        for cid in ("tplus1-2023", "marketing-rule-2021"):
            d = _load_json(ROOT / f"evals/data/ecfr/{cid}.json")
            title = f"{d['citation']} — {d['federal_register']['title']}"
            await add(f"SEC-demo-{cid}-before", "SEC", f"{title} (previous text)", d["sources"]["before"],
                      at(d["before"]["on"]), _paragraphs(d["before"]), baseline=True)
            await add(f"SEC-demo-{cid}", "SEC", title, d["sources"]["after"], at(d["after"]["on"]),
                      _paragraphs(d["after"]), transitory=_transitory(cid))

        for raw in _CNBV_SAMPLES:
            await add(raw.external_id, raw.source, raw.title, raw.url, raw.publication_date, raw.raw_text)
        await db.commit()
    say("documents: LIC (baseline + 2024 reform), 2 SEC rules (baseline + amendment), 3 synthetic CNBV circulars")


def _pdf(path: Path, title: str, body: str) -> Path:
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate

    styles = getSampleStyleSheet()
    SimpleDocTemplate(str(path), pagesize=letter).build(
        [Paragraph(title, styles["Title"]), Paragraph(body, styles["Normal"]),
         Paragraph("Documento ficticio generado para la demostración.", styles["Italic"])])
    return path


async def run(use_llm: bool) -> dict:
    import httpx

    from src.api.main import app

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://demo", timeout=None) as http:
        keys: dict[str, str] = {}

        async def call(who: str | None, method: str, path: str, **kw):
            headers = {"X-API-Key": keys[who]} if who else {}
            r = await http.request(method, API + path, headers=headers, **kw)
            if r.status_code >= 400:
                sys.exit(f"{method} {path} -> {r.status_code}: {r.text[:300]}")
            return r.json() if r.content else None

        # People: the first user is created while auth is off and turns it on
        for name, email, role, handle in PEOPLE:
            u = await call("ana" if keys else None, "POST", "/users/", json={"name": name, "email": email, "role": role})
            keys[handle] = u["api_key"]
        say(f"people: {', '.join(p[0] + ' (' + p[2] + ')' for p in PEOPLE)}")

        await call("luis", "POST", "/contracts/seed")
        options = await call("marta", "GET", "/applicability/options")
        await call("marta", "PUT", "/applicability/profile", json={
            **PROFILE, "entity_types": ["sofom"] if "sofom" in options["entity_types"] else options["entity_types"][:1]})
        await call("luis", "POST", "/ingest/analyze")
        await call("luis", "POST", "/ingest/map")
        say("contracts seeded, institution profile set, analysis and mapping run")

        # ADR-001 triage: decide four, leave T+1 pending so the inbox shows a suggestion waiting for a person
        items = (await call("luis", "GET", "/applicability/"))["items"]

        def by(fragment: str) -> str:
            return next(a["id"] for a in items if fragment in a["document_title"])

        decisions = [
            ("luis", "Ley de Instituciones", {"decision": "applies"}),
            ("luis", "Circular 12/2025", {"decision": "applies"}),
            ("luis", "Circular 15/2025", {"decision": "partially_applies",
                                          "scope_note": "Solo el crédito simple originado por canales digitales."}),
            ("marta", "Circular 18/2025", {"decision": "not_applicable", "rationale":
                "Coeficiente de capital Basilea III para banca múltiple; una SOFOM ENR no está sujeta a él."}),
            ("luis", "Marketing", {"decision": "not_applicable", "rationale":
                "Regla de la SEC para asesores de inversión en EE. UU.; no operamos en esa jurisdicción."}),
        ]
        for who, fragment, body in decisions:
            await call(who, "POST", f"/applicability/{by(fragment)}/decide", json=body)
        await call("luis", "POST", "/ingest/map")
        say(f"triage: {len(decisions)} decided, {len(items) - len(decisions)} left pending")

        # Impact review: approve up to two items per applicable document, reject one, leave the rest pending
        alerts, page = [], 1
        while True:
            got = (await call("marta", "GET", "/alerts/", params={"page_size": 100, "page": page}))["items"]
            alerts += got
            if len(got) < 100:
                break
            page += 1
        approved, rejected = 0, 0
        for fragment in ("Circular 12/2025", "Circular 15/2025", "Ley de Instituciones"):
            for a in [a for a in alerts if fragment in a["title"]][:2]:
                item = (await call("marta", "GET", f"/alerts/{a['id']}"))["items"][0]
                await call("marta", "POST", f"/alerts/{a['id']}/items/{item['id']}/review",
                           json={"status": "approved", "reviewer_notes": "Aprobado en comité de cumplimiento."})
                approved += 1
        rest = [a for a in alerts if not any(f in a["title"] for f in ("Circular 12/2025", "Circular 15/2025"))]
        if len(rest) > 2:
            a = rest[-1]
            item = (await call("marta", "GET", f"/alerts/{a['id']}"))["items"][0]
            if item.get("status") == "pending":
                await call("marta", "POST", f"/alerts/{a['id']}/items/{item['id']}/review",
                           json={"status": "rejected", "reviewer_notes": "La cláusula no se ve afectada por el cambio."})
                rejected += 1
        say(f"impact review: {len(alerts)} alerts, {approved} items approved, {rejected} rejected, the rest pending")

        # ADR-002 remediation: owners, confirmed dates, evidence, four-eyes verification
        users = {u["name"]: u["id"] for u in await call("ana", "GET", "/users/")}
        acts = (await call("marta", "GET", "/actions/", params={"page_size": 50}))["items"]
        today = datetime.now(timezone.utc).date()
        tmp = Path(tempfile.mkdtemp(prefix="rca-demo-"))
        plan = [
            (users["Jorge Silva"], "Riesgos", today + timedelta(days=9)),
            (users["Luis Gómez"], "Cumplimiento", today + timedelta(days=40)),
            (users["Jorge Silva"], "PLD", None),
            (users["Luis Gómez"], "Jurídico", today - timedelta(days=3)),   # overdue, to show the flag
        ]
        for a, (owner, dept, due) in zip(acts, plan):
            body = {"owner_id": owner, "department": dept}
            if due:
                body |= {"due_date": str(due), "confirm_due_date": True}
            await call("marta", "PATCH", f"/actions/{a['id']}", json=body)
        if len(acts) >= 2:
            a1, a2 = acts[0], acts[1]
            await call("jorge", "POST", f"/actions/{a1['id']}/status", json={"status": "in_progress"})
            pdf = _pdf(tmp / "politica_limites_v2.pdf", "Política de límites de exposición v2",
                       "Límite de contraparte con SOFOM: 15% del capital neto. Aprobada por el consejo.")
            with open(pdf, "rb") as f:
                await call("jorge", "POST", f"/actions/{a1['id']}/evidence",
                           files={"file": (pdf.name, f, "application/pdf")},
                           data={"note": "Política actualizada y aprobada por el consejo."})
            await call("jorge", "POST", f"/actions/{a1['id']}/status",
                       json={"status": "implemented", "note": "Política publicada en la intranet."})
            r = await http.post(f"{API}/actions/{a1['id']}/status", headers={"X-API-Key": keys["jorge"]},
                                json={"status": "verified"})
            say(f"four-eyes: Jorge verifying his own action -> {r.status_code} ({r.json().get('detail')})")
            await call("marta", "POST", f"/actions/{a1['id']}/status",
                       json={"status": "verified", "note": "Revisé la política y el acta del consejo."})
            await call("luis", "POST", f"/actions/{a2['id']}/status", json={"status": "in_progress"})
            pdf = _pdf(tmp / "adenda_contrato_fintech.pdf", "Adenda al contrato de servicios",
                       "Se incorpora la cláusula de ajuste del límite de exposición.")
            with open(pdf, "rb") as f:
                await call("luis", "POST", f"/actions/{a2['id']}/evidence",
                           files={"file": (pdf.name, f, "application/pdf")}, data={"note": "Adenda firmada."})
            await call("luis", "POST", f"/actions/{a2['id']}/status",
                       json={"status": "implemented", "note": "Adenda firmada, falta verificación."})
        stats = await call("marta", "GET", "/actions/stats")
        say(f"remediation: {len(acts)} actions; {stats}")

        # ADR-003 obligations: a local model proposes, a person confirms; a proposal whose action is not in
        # its quote is left for review, where the screen flags it
        coverage = None
        await call("marta", "POST", "/obligations/controls/import",
                   files={"file": ("controles.csv", CONTROLS_CSV.encode("utf-8"), "text/csv")})
        if use_llm:
            docs = (await call("luis", "GET", "/documents/", params={"page_size": 50}))["items"]
            reform = next(d for d in docs if d["title"].startswith("Ley de Instituciones") and "última reforma" in d["title"])
            say(f"obligations: extracting with {settings.llm_model} (local, a minute or two)...")
            await call("luis", "POST", f"/obligations/extract/{reform['id']}",
                       json={"articles": LIC_ARTICLES, "max_candidates": 20})
            run_ = (await call("luis", "GET", "/obligations/runs"))[0]
            proposed = (await call("marta", "GET", "/obligations/",
                                   params={"status": "proposed", "page_size": 50}))["items"]
            controls = await call("marta", "GET", "/obligations/controls")
            controls = controls if isinstance(controls, list) else controls["items"]
            ctrl = {c["external_id"]: c["id"] for c in controls}
            clean = [o for o in proposed if in_quote(o.get("action"), o["span"])]
            confirmed = clean[:3]
            for o in confirmed:
                await call("marta", "POST", f"/obligations/{o['id']}/confirm", json={})
            for o, ext in zip(confirmed, ("CTL-PLD-01", "CTL-FIN-03")):
                await call("marta", "POST", f"/obligations/{o['id']}/links", json={"kind": "control", "control_id": ctrl[ext]})
            coverage = await call("marta", "GET", "/obligations/coverage")
            say(f"obligations: run {run_.get('status')}, {run_.get('structured')} structured, "
                f"{run_.get('discarded')} discarded; {len(confirmed)} confirmed, "
                f"{len(proposed) - len(confirmed)} left to review; coverage {coverage}")
        else:
            say("obligations: skipped (needs LLM_PROVIDER=ollama and a running Ollama); controls imported")

        # The daily worker job sets the due-soon / overdue flags the dashboard reads; run it once now
        from src.database import AsyncSessionLocal
        from src.services import remediation_service

        async with AsyncSessionLocal() as db:
            flagged = await remediation_service.flag_due(db)
            await db.commit()
        say(f"daily reminder job: {flagged}")

        dash = await call("sofia", "GET", "/dashboard/stats")
        return {"keys": keys, "dashboard": dash, "coverage": coverage}


def ollama_ready() -> bool:
    import httpx

    if settings.llm_provider != "ollama":
        return False
    try:
        tags = httpx.get(f"{settings.ollama_url}/api/tags", timeout=3).json()
    except (httpx.HTTPError, ValueError):
        return False
    return any(m.get("name") == settings.llm_model for m in tags.get("models", []))


async def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--reset", action="store_true", help="truncate every table of the *_demo database first")
    p.add_argument("--no-llm", action="store_true", help="skip obligation extraction")
    args = p.parse_args()

    use_llm = not args.no_llm and ollama_ready()
    print("Building the demo database")
    await check_database(args.reset)
    await seed_documents()
    out = await run(use_llm)

    lines = [f"{name} ({role}): {out['keys'][h]}" for name, _, role, h in PEOPLE]
    path = ROOT / f"data/cache/demo_keys_{urlparse(settings.database_url).path.lstrip('/')}.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("Demo users (fictional). Paste a key at the sign-in screen.\n" + "\n".join(lines) + "\n",
                    encoding="utf-8")
    print("\nDone. Dashboard:", json.dumps(out["dashboard"], ensure_ascii=False))
    print(f"Keys written to {path.relative_to(ROOT)}:")
    for line in lines:
        print("  " + line)


if __name__ == "__main__":
    asyncio.run(main())
