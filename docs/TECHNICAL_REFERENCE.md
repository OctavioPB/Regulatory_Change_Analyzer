# Technical reference

> Technical reference for [Regulatory Change Analyzer](../README.md).

## Tech stack

| Layer | Technologies |
|-------|-------------|
| API | FastAPI, Pydantic v2, uvicorn |
| Auth | Named users with personal API keys (digest stored) + service keys; RBAC viewer / analyst / compliance_officer / admin |
| Database | PostgreSQL 16 + pgvector (cosine similarity search) |
| ORM | SQLAlchemy 2.x async, Alembic migrations |
| NLP | difflib (section comparison), regex patterns (entity extraction), `bge-m3` via Ollama (multilingual embeddings; sentence-transformers optional) |
| Scraping | httpx, feedparser, BeautifulSoup4, pypdf, python-docx |
| Task queue | Celery + Redis (scheduled scraping) |
| Task integration | Jira REST API v3, Asana REST API |
| Export | reportlab (PDF), openpyxl (Excel) |
| Frontend | React 18 + TypeScript + Vite + Tailwind CSS |
| Testing | pytest, pytest-asyncio, hypothesis, Vitest — 249 unit + 18 integration + 10 frontend tests |
| Infrastructure | Docker, docker compose (PostgreSQL + pgvector, Redis) |

## Project structure

```
├── src/
│   ├── api/                    # FastAPI app and routers
│   │   ├── middleware/         # rate_limit (sliding window on ingest endpoints)
│   │   └── routers/            # alerts, audit, contracts, cross_mapping,
│   │                           # dashboard, documents, export, health,
│   │                           # ingestion, tasks, chat, addendum, agents
│   ├── agents/                 # Claude tool-use loop, read-only DB tools,
│   │                           # research agent, drafting team
│   ├── ingestion/              # CNBV and SEC scrapers
│   ├── integrations/           # task manager adapters (Jira, Asana)
│   ├── mapping/                # embedder, semantic_mapper, rules_engine,
│   │                           # cross_mapper
│   ├── models/                 # SQLAlchemy ORM models (incl. cross_mapping)
│   ├── nlp/                    # section_splitter, comparator, extractor,
│   │                           # classifier, pipeline, regulation_id
│   ├── parsing/                # PDF and DOCX text extractors
│   ├── recommendations/        # suggestion template engine
│   ├── repositories/           # DB access (audit, contract, cross_mapping,
│   │                           # document, impact)
│   ├── services/               # ingestion, nlp, impact, export, cross_mapping,
│   │                           # task, rag, retrieval (hybrid), grounding,
│   │                           # addendum, llm + ollama_client
│   └── storage/                # local file storage (raw + processed)
├── frontend/                   # React dashboard (Vite + Tailwind + OPB brand)
│   └── src/
│       ├── pages/              # Dashboard, Alerts, Reviews, Documents,
│       │                       # AuditLog, Pipeline
│       └── components/         # AlertDrawer, AlertsTable, StatsCard, badges,
│                               # Navbar, Footer
├── scripts/                    # CLI runners
│   ├── ingest_source.py        # scrape one or all sources
│   ├── seed_cnbv.py            # insert synthetic CNBV docs (dev — DOF RSS offline)
│   ├── run_analysis.py         # run NLP pipeline on pending documents
│   ├── map_impacts.py          # map changes to contract impacts
│   └── reembed.py              # fill/refresh embeddings after a model change
├── evals/                      # model evals: cases, runner, stored runs
├── docs/                       # architecture, engineering, applied AI,
│                               # business value, knowledge learned, screenshots
├── tests/                      # 249 unit + 18 integration tests
├── alembic/                    # DB migrations
│   └── versions/
│       ├── 001_performance_indexes.py    # B-tree + HNSW vector indexes
│       ├── 002_cross_jurisdiction_links.py
│       ├── 003_trend_signals.py
│       └── 004_embedding_dimension.py    # resize vectors to EMBEDDING_DIM
├── docker-compose.yml
└── pyproject.toml
```

## Running tests

```bash
# Full suite
pytest tests/ -v

# Specific module
pytest tests/test_nlp_pipeline.py -v
pytest tests/test_cross_mapping.py -v
pytest tests/test_rbac.py -v

# With coverage
pytest tests/ --cov=src --cov-report=term-missing

# Integration tests: real Postgres + pgvector through the HTTP API.
# The DB name MUST end in _test — every test truncates all tables.
docker run -d --rm --name rca-it-db -e POSTGRES_USER=rca_user -e POSTGRES_PASSWORD=rca_pass \
  -e POSTGRES_DB=regulatory_test -p 55432:5432 pgvector/pgvector:pg16
DATABASE_URL=postgresql+asyncpg://rca_user:rca_pass@localhost:55432/regulatory_test \
  pytest -m integration

# Frontend
cd frontend && npm test && npm run build
```

Current status: **249 unit + 18 integration + 10 frontend tests passing**.

### Continuous integration (`.github/workflows/`)

| Workflow | Runs on | What it does |
|---|---|---|
| `ci.yml` | every push / PR | ruff lint, unit tests with coverage, integration tests against a pgvector service, frontend tests + production build |
| `docker.yml` | changes to Dockerfile / deps | builds the image, smoke-tests the import, validates compose |
| `codeql.yml` | push, PR, weekly | security analysis for Python and TypeScript |
| `claude.yml` | `@claude` in an issue / PR comment (owner & collaborators only) | Claude answers or pushes a fix |

The Claude workflow needs the [Claude GitHub App](https://github.com/apps/claude) installed and an `ANTHROPIC_API_KEY` (or `CLAUDE_CODE_OAUTH_TOKEN`) repository secret; without it, it is skipped unless someone mentions `@claude`. Dependabot (`.github/dependabot.yml`) opens weekly grouped updates for pip and npm.

## Architecture decisions

The main ones are summarised here. The complete log (ED-01 – ED-12, with context and consequences) is in
[docs/ENGINEERING.md](ENGINEERING.md#7-engineering-decisions), and the component view in
[docs/ARCHITECTURE.md](ARCHITECTURE.md).

**Why positional matching for numeric changes?**
When "20% … 30%" appears in a 60-character sentence, both percentages share the same 80-character context window, making context-based matching ambiguous. Positional zip (`N`-th percentage in old ↔ `N`-th in new) is simpler and correct for amended provisions where sentence structure stays the same.

**Why `_SIMILARITY_THRESHOLD = 0.02` instead of 0.30?**
A single word change ("20%" → "15%") in a 40-character section produces a change ratio of ≈ 0.05. In compliance, every change matters — a higher threshold silently dropped real regulatory changes.

**Why bge-m3 via Ollama instead of all-MiniLM-L6-v2?**
The circulars are in Spanish and questions often come in English; `all-MiniLM-L6-v2` is English-only, so those
questions retrieved nothing (evals, 2026-11-25). `bge-m3` is multilingual, has an 8192-token window, runs in the
Ollama runtime the local LLMs already use (no torch, ~2 GB less to install) and is the embedder of the sibling
Legal_AI_Assistant project. Similarity floors were re-calibrated for it on the eval corpus (see
`src/services/retrieval.py`, `src/mapping/semantic_mapper.py`); the cross-jurisdiction floor still needs a
CNBV+SEC corpus to be re-measured.

**Why validate citations and let code write the refusal?**
Lessons from Legal_AI_Assistant (ADR-007): a model asked to "say you don't know" explains and still answers,
and small models cite tags they never saw. So every chat/agent answer goes through a pure validator
([src/services/grounding.py](../src/services/grounding.py)): each `[REG-n]`/`[CON-n]` must be a source the model
was shown, example markers are rejected, at least one citation is required. A failing answer is regenerated
once with feedback written by code; if it still fails, or nothing was retrieved (no model call at all), the
system returns a fixed refusal. The validator proves provenance, not faithfulness.

**Why two mapping paths (semantic + rules engine)?**
Semantic similarity catches clauses that are conceptually related but don't share keywords (e.g. "exposure limit" ≈ "límite de contraparte"). The keyword rules engine catches contracts by type/area even before they've been embedded — useful when a new contract type is uploaded without re-running the full pipeline.

**Why two-stage cross-mapping instead of similarity alone?**
Stage 1 (pgvector cosine, threshold 0.60) retrieves candidates efficiently. Stage 2 (shared regulatory domain R001–R008) rejects false positives where documents are superficially similar but cover different regulatory domains (e.g. both mention "effective date" but one is AML and the other is data privacy). The combination achieves precision without any LLM call — zero API cost for the cross-mapping feature.

**Why hybrid `init_db()` + Alembic instead of pure Alembic?**
`CREATE EXTENSION IF NOT EXISTS vector` requires superuser privileges and runs in a raw connection, not a migration transaction. `init_db()` handles extension creation and table schema; Alembic handles indexes and schema evolution. All migrations use `IF NOT EXISTS` raw SQL to be safe whether or not `init_db()` has already run.

**Why in-memory rate limiting instead of Redis-backed?**
The ingest endpoints are low-volume (manual triggers or beat tasks), not a high-concurrency SaaS endpoint. A sliding-window in-memory dict is sufficient and adds zero infrastructure dependency. Redis-backed limiting (e.g. via `slowapi`) is the right choice if multiple API workers run in parallel.
