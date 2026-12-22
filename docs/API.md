# API reference

> Technical reference for [Regulatory Change Analyzer](../README.md).

## API reference

### Core

| Method | Endpoint | Role required | Description |
|--------|----------|---------------|-------------|
| `GET` | `/health` | — | Health check (includes DB ping) |
| `GET` | `/api/v1/dashboard/stats` | viewer | Aggregate counts for the dashboard |

### Documents

| Method | Endpoint | Role required | Description |
|--------|----------|---------------|-------------|
| `GET` | `/api/v1/documents/` | viewer | List regulatory documents (`?page=1&page_size=20`) |
| `GET` | `/api/v1/documents/{id}/changes` | viewer | Changes detected in a document |
| `POST` | `/api/v1/documents/{id}/analyze` | analyst | Trigger NLP analysis (async) |

### Alerts

| Method | Endpoint | Role required | Description |
|--------|----------|---------------|-------------|
| `GET` | `/api/v1/alerts/` | viewer | List impact alerts (`?unread_only=true&page=1&page_size=20`) |
| `GET` | `/api/v1/alerts/{id}` | viewer | Get alert detail (marks as read) |
| `POST` | `/api/v1/alerts/{id}/items/{item_id}/review` | compliance_officer | Submit Approve / Modify / Reject |

### Contracts

| Method | Endpoint | Role required | Description |
|--------|----------|---------------|-------------|
| `GET` | `/api/v1/contracts/` | viewer | List uploaded contracts |
| `POST` | `/api/v1/contracts/upload` | analyst | Upload a PDF or DOCX contract |
| `POST` | `/api/v1/contracts/seed` | — | Seed six demo contracts (idempotent). Required once for alerts to generate. |

### Ingestion & Pipeline

| Method | Endpoint | Role required | Description |
|--------|----------|---------------|-------------|
| `POST` | `/api/v1/ingest/` | analyst | Trigger scraping for all sources (async, 202) |
| `POST` | `/api/v1/ingest/{source}` | analyst | Trigger scraping for `cnbv` or `sec` (async, 202). Rate-limited: 10 req/min. |
| `POST` | `/api/v1/ingest/analyze` | analyst | Run NLP on all documents pending analysis (async, 202) |
| `POST` | `/api/v1/ingest/map` | analyst | Map all unprocessed changes to contracts, generate alerts (async, 202) |

> **Route ordering note:** `/analyze` and `/map` are registered before the `/{source}` wildcard so FastAPI matches them correctly. If you add new static pipeline routes, keep them above `/{source}` in `ingestion.py`.

### Export

| Method | Endpoint | Role required | Description |
|--------|----------|---------------|-------------|
| `GET` | `/api/v1/export/alerts/{id}.xlsx` | viewer | Download single alert as Excel |
| `GET` | `/api/v1/export/alerts/{id}.pdf` | viewer | Download single alert as PDF |
| `GET` | `/api/v1/export/alerts.xlsx` | viewer | Download all alerts as Excel |

### Cross-mapping

| Method | Endpoint | Role required | Description |
|--------|----------|---------------|-------------|
| `GET` | `/api/v1/cross-mapping/` | viewer | List cross-jurisdiction links (`?source_jurisdiction=SEC&target_jurisdiction=CNBV&page=1`) |
| `GET` | `/api/v1/cross-mapping/change/{change_id}` | viewer | Links for a specific change (as source or target) |
| `POST` | `/api/v1/cross-mapping/scan/{change_id}` | analyst | Scan one change (async, 202) |
| `POST` | `/api/v1/cross-mapping/scan-all` | compliance_officer | Bulk scan all unscanned changes (async, 202) |

### Task integration

| Method | Endpoint | Role required | Description |
|--------|----------|---------------|-------------|
| `POST` | `/api/v1/tasks/push/{alert_id}` | compliance_officer | Push impact items to Jira or Asana |
| `GET` | `/api/v1/tasks/config` | viewer | Show active task manager and project config |

### Audit

| Method | Endpoint | Role required | Description |
|--------|----------|---------------|-------------|
| `GET` | `/api/v1/audit/` | viewer | List audit log entries |

### Agents

| Method | Endpoint | Role required | Description |
|--------|----------|---------------|-------------|
| `POST` | `/api/v1/agents/chat` | analyst | Research agent (SSE: `step`, `token`, `citations`, `done`/`error`) |
| `POST` | `/api/v1/agents/addendum/{alert_id}` | analyst | Drafting team (SSE: `plan`, `agent`, `review`, `draft`, `done`/`error`) |

### Users

| Method | Endpoint | Role required | Description |
|--------|----------|---------------|-------------|
| `GET` | `/api/v1/users/me` | viewer | The caller: name, email, role, `kind` (`user` / `service` / `dev`), `auth_enabled` |
| `GET` | `/api/v1/users/` | admin | List users (key prefix only, never the key) |
| `POST` | `/api/v1/users/` | admin | Create a user `{name, email, role}`; returns `api_key` **once**. The first user must be an admin |
| `PATCH` | `/api/v1/users/{id}` | admin | Rename, change role, deactivate or reactivate. You cannot deactivate yourself or drop your own admin role |
| `POST` | `/api/v1/users/{id}/rotate-key` | admin | New key, returned once; the old key stops working |

Full interactive docs: `http://localhost:8000/docs`

## Authentication

Send a key in the `X-API-Key` header. There are two kinds:

- **Personal keys** belong to a named user (created on the Users page, with `POST /api/v1/users/`
  or with `scripts/create_user.py`). Only a SHA-256 digest is stored. Review decisions made with a
  personal key record the person's name (`reviewed_by`) and the audit log records their email.
- **Service keys** come from `API_KEYS` in `.env`, as a JSON map of key to role. They are meant
  for automation. They carry a role but no person, so they **cannot approve, modify or reject**
  impact items (403).

**Roles** (hierarchy): `viewer` < `analyst` < `compliance_officer` < `admin`.

**Development mode:** with `API_KEYS={}` and no user ever created, auth is off and every request
runs as admin. Creating the first user turns auth on. Deactivating users never turns it off again.
To recover from a lost admin key: `python scripts/create_user.py --email <admin email> --rotate-key`.
