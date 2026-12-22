# User guide

> Technical reference for [Regulatory Change Analyzer](../README.md).

## Usage

### Sign in and add people

Each person who reviews needs their own key, so every decision carries their name.

1. **First admin.** On a fresh install auth is off. Either open **Users** in the dashboard and add
   yourself as an admin, or run:

   ```bash
   python scripts/create_user.py --name "Ana Pérez" --email ana@example.com --role admin
   ```

   Keep the key it shows: it is not shown again. From then on, the dashboard asks for a key.
2. **Everyone else.** As admin, open **Users**, add each person with their role
   (`compliance_officer` to review, `analyst` to run the pipeline, `viewer` to read), and send them
   their key through a private channel.
3. **Lost key.** Use **New key** on the Users page. If the admin key itself is lost, run
   `python scripts/create_user.py --email <admin email> --rotate-key`.

The dashboard keeps the key in memory only, never on disk: reloading or closing the page signs you
out.

### Ingest regulatory documents

```bash
# Scrape all sources (CNBV + SEC)
python scripts/ingest_source.py --source all

# Scrape a single source
python scripts/ingest_source.py --source cnbv
python scripts/ingest_source.py --source sec
```

Or trigger via the API (requires `analyst` role or higher):

```bash
curl -X POST http://localhost:8000/api/v1/ingest/cnbv \
  -H "X-API-Key: your-key-here"
```

> **Note — DOF RSS (CNBV):** As of April 2026 the DOF restructured its website and the RSS feed at `/rss.php` returns 404. If the live feed is unavailable, seed realistic CNBV documents for development:
>
> ```bash
> python scripts/seed_cnbv.py
> ```
>
> This inserts three synthetic circulars (leverage limits, AML/PLD fintech, Basel III capital) directly into the database, covering the same regulatory domains as the SEC documents so the cross-mapper can find links between them. When the DOF restores its feed, update `DOF_RSS_URL` in `src/ingestion/cnbv.py`.

### Run the NLP analysis pipeline

```bash
# Analyze all documents not yet processed
python scripts/run_analysis.py

# Analyze a specific document
python scripts/run_analysis.py --document-id <uuid>
```

### Seed demo contracts (required for alerts to appear)

The impact mapper can only generate alerts if there are contracts in the database to match against. Seed six representative contracts (loan, investment, onboarding/AML, derivative, data processing, fintech service) in one step:

```bash
# Via the Pipeline page in the dashboard (Step 00 · Setup)
# or directly via the API:
curl -X POST http://localhost:8000/api/v1/contracts/seed \
  -H "X-API-Key: your-key-here"
```

This is **idempotent** — safe to run multiple times; existing contracts are skipped. Once seeded, you can add real contracts via upload:

```bash
curl -X POST http://localhost:8000/api/v1/contracts/upload \
  -H "X-API-Key: your-key-here" \
  -F "file=@contract.pdf" \
  -F "name=Master Loan Agreement" \
  -F "contract_type=loan" \
  -F "area=Risk"
```

### Map regulatory changes to contracts

Then run impact mapping:

```bash
# Map all analyzed documents with no alerts yet
python scripts/map_impacts.py

# Map a specific document
python scripts/map_impacts.py --document-id <uuid>

# Map a specific change
python scripts/map_impacts.py --change-id <uuid>
```

### Cross-jurisdictional scan

After ingesting changes from both CNBV and SEC, trigger the cross-mapping engine:

```bash
# Scan a single change for SEC ↔ CNBV overlap
curl -X POST http://localhost:8000/api/v1/cross-mapping/scan/<change-id> \
  -H "X-API-Key: your-key-here"

# Scan all changes in bulk (runs in background)
curl -X POST http://localhost:8000/api/v1/cross-mapping/scan-all \
  -H "X-API-Key: your-key-here"

# View cross-links
curl "http://localhost:8000/api/v1/cross-mapping/?source_jurisdiction=SEC&target_jurisdiction=CNBV" \
  -H "X-API-Key: your-key-here"
```

### Push impact items to Jira / Asana

```bash
curl -X POST http://localhost:8000/api/v1/tasks/push/<alert-id> \
  -H "X-API-Key: your-key-here"
```

Each high/medium/low impact item becomes a separate ticket with severity-mapped priority.

### Review and export

Open the dashboard at `http://localhost:5173`:

| Page | Purpose |
|------|---------|
| **Dashboard** | Stats overview: documents, changes, unread alerts, pending reviews; navy-gradient severity chart |
| **Alerts** | Paginated feed of all impact alerts, click to open detail drawer with suggestions |
| **Reviews** | All pending items in one place — Approve / Modify / Reject with notes, signed with your name |
| **Documents** | Browse ingested documents, view detected changes, trigger re-analysis |
| **Audit Trail** | Immutable log of every system action and reviewer decision |
| **Pipeline** | Run the full data pipeline from the browser — Step 00 (seed contracts) → Step 01 (fetch) → Step 02 (analyze) → Step 03 (map impacts) — with a live activity log panel |
| **Users** | Admins only: add people, set roles, issue new keys, deactivate |

The Pipeline page is the fastest way to go from zero data to populated alerts in a new environment.

Export from any alert drawer (Excel or PDF), or download all alerts as a workbook:

```bash
curl -H "X-API-Key: your-key-here" http://localhost:8000/api/v1/export/alerts.xlsx -o report.xlsx
curl -H "X-API-Key: your-key-here" "http://localhost:8000/api/v1/export/alerts/<alert-id>.pdf" -o alert.pdf
```

### Scheduled ingestion (Celery)

```bash
# Start the Celery worker
celery -A src.worker.celery_app worker --loglevel=info

# Start the beat scheduler (runs ingestion daily)
celery -A src.worker.celery_app beat --loglevel=info
```
