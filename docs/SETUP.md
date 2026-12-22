# Installation and troubleshooting

> Technical reference for [Regulatory Change Analyzer](../README.md).

## Requirements

- Python 3.11+
- Docker (for PostgreSQL + Redis) — Docker Desktop v2+ uses `docker compose` (no hyphen)
- Node.js 18+ (for the React frontend)

## Installation

### 1. Clone and create environment

```bash
git clone https://github.com/OctavioPB/Regulatory_Change_Analyzer.git
cd Regulatory_Change_Analyzer

python -m venv .venv
# Windows (PowerShell — run once if needed: Set-ExecutionPolicy RemoteSigned -Scope CurrentUser)
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

# Core app + test tooling (~250 MB)
pip install -e ".[dev]"

# Semantic features: bge-m3 through Ollama (multilingual es/en, 1024 dims, no torch)
ollama pull bge-m3
```

| Embeddings | Impact mapping | Chat / agent retrieval | Cross-jurisdiction |
|---|---|---|---|
| unavailable (`EMBEDDING_PROVIDER=none`, or Ollama down) | keyword rules engine (R001–R008) | keyword search | rules-only (shared domains) |
| `bge-m3` via Ollama (default) | rules **+** clause-level semantic similarity | **hybrid**: semantic + keyword, rank-fused (RRF) | embeddings + shared domains |

bge-m3 is multilingual, so an English question finds a Spanish circular; keyword search cannot.
`EMBEDDING_PROVIDER=sentence-transformers` (with `pip install -e ".[dev,ml]"`, `all-MiniLM-L6-v2`, `EMBEDDING_DIM=384`)
is the English-only alternative.

`GET /health` reports `"embeddings": "available"` or `"disabled"`. Rows embedded while embeddings were
unavailable keep a `NULL` vector: `python scripts/reembed.py` fills them. **Switching model or dimension**
(e.g. an existing 384-dim database): `alembic upgrade head` (resizes the columns, emptying old vectors),
then `python scripts/reembed.py`. Until then the startup check disables embeddings instead of failing inserts.

### 2. Configure environment variables

```bash
cp .env.example .env
```

Edit `.env`:

```dotenv
DATABASE_URL=postgresql+asyncpg://rca_user:rca_pass@localhost:5432/regulatory_db
REDIS_URL=redis://localhost:6379/0
LLM_PROVIDER=anthropic                 # anthropic | ollama (local models, no key needed)
ANTHROPIC_API_KEY=sk-ant-...          # needed for chat, agents and addenda when LLM_PROVIDER=anthropic
EMBEDDING_PROVIDER=ollama              # bge-m3 via Ollama; none = keyword only
EMBEDDING_MODEL=bge-m3
EMBEDDING_DIM=1024
LOG_LEVEL=INFO

# Service keys for automation (JSON key → role). They cannot sign review decisions.
# People get personal keys instead: see "Sign in and add people" in USAGE.md.
# With "{}" and no user created yet, auth is off (development mode).
API_KEYS={}

# Rate limiting — max POST requests to /ingest/* per minute per IP
INGEST_RATE_LIMIT=10

# Task integration (optional)
TASK_MANAGER=none    # jira | asana | none
JIRA_BASE_URL=https://yourorg.atlassian.net
JIRA_EMAIL=you@example.com
JIRA_API_TOKEN=...
JIRA_PROJECT_KEY=COMP
# ASANA_ACCESS_TOKEN=...
# ASANA_PROJECT_GID=...
```

### 3. Start infrastructure

```bash
docker compose up -d
```

This starts:
- PostgreSQL 16 with the `pgvector` extension on port **5432**
- Redis 7 on port **6379**

To also run the API and the Celery worker (with the beat scheduler) in containers:
`docker compose --profile app up -d --build`.

### 4. Initialize the database schema

```bash
python -c "import asyncio; from src.database import init_db; asyncio.run(init_db())"
```

This creates all tables (including `cross_jurisdiction_links`) and enables the `pgvector` extension.

### 5. Run database migrations

```bash
alembic upgrade head
```

This applies performance indexes (B-tree on FK columns, HNSW vector index on clause embeddings) and resizes
the embedding columns to `EMBEDDING_DIM` if needed (then run `python scripts/reembed.py`).

### 6. Start the API server

```bash
uvicorn src.api.main:app --reload --port 8000
```

The interactive API docs are at `http://localhost:8000/docs`.

### 7. Start the frontend

```bash
cd frontend
npm install
npm run dev
```

Dashboard available at `http://localhost:5173`.

## Troubleshooting

**`python -m json.tool` says "Expecting value" when piping `curl` output on Windows**

PowerShell's `curl` is an alias for `Invoke-WebRequest`, not the real curl binary. Its output is a structured object, not raw text. Use instead:

```powershell
Invoke-WebRequest http://localhost:8000/api/v1/dashboard/stats | Select-Object -ExpandProperty Content
```

Or install the real curl (ships with Windows 10+, available in Git Bash and WSL) and call it explicitly.

**`Invoke-WebRequest -Method POST` returns "connection was closed unexpectedly"**

PowerShell's WinHTTP stack sometimes drops the connection on POST requests with no body against uvicorn. Use the CLI script instead — it bypasses HTTP entirely:

```bash
python scripts/ingest_source.py --source cnbv
```

**`alembic upgrade head` fails with "relation does not exist"**

Alembic migrations assume tables already exist (they only add indexes). Run `init_db()` first:

```bash
python -c "import asyncio; from src.database import init_db; asyncio.run(init_db())"
alembic upgrade head
```

**Docker Desktop not running — `docker compose up -d` fails**

Start Docker Desktop from the Start menu and wait for the whale icon in the taskbar to stop animating before retrying. On first launch this can take 30–60 seconds.

**PowerShell execution policy blocks `.venv\Scripts\activate`**

Run once per user profile:

```powershell
Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser
```

**DOF RSS returns 404 (CNBV scraper gets zero documents)**

The DOF restructured its website. Use the development seed script:

```bash
python scripts/seed_cnbv.py
```

Update `DOF_RSS_URL` in `src/ingestion/cnbv.py` when the DOF restores the feed.

**Dashboard shows documents and changes but zero alerts**

The impact mapper requires contracts in the database to match against. An empty contracts table causes every change to be skipped silently. Run the seed endpoint once:

```bash
curl -X POST http://localhost:8000/api/v1/contracts/seed
# or: open /pipeline in the dashboard → Step 00 · Setup → "Seed demo contracts"
```

After seeding, re-run impact mapping (`POST /api/v1/ingest/map` or Pipeline Step 03) to generate alerts from any already-analyzed documents.

**`POST /api/v1/ingest/analyze` returns 400 "Unknown source 'analyze'"**

The `/{source}` wildcard route was matching before the static `/analyze` route. Fixed by registering `/`, `/analyze`, and `/map` before `/{source}` in `src/api/routers/ingestion.py`. If you see this error, ensure you are running the latest version of the file.
