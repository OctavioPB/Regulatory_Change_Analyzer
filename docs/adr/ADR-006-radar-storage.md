# ADR-006: Radar storage on Neon's free plan

- **Status:** Accepted — 2026-12-22, implemented in `src/radar/` (runbook: [docs/radar/README.md](../radar/README.md)). The open questions below stay with the product owner.
- **Deciders:** product owner
- **Depends on:** ADR-004, ADR-005

## Context

A runner's disk is deleted after each run, so state must live elsewhere: law baselines, documents
already seen, published entries and the run history. The reused code expects PostgreSQL with
pgvector: `init_db()` creates the `vector` extension and the models have `Vector` columns.

Neon's free plan, per [its FAQ](https://neon.com/faqs/free-plan-limits-and-quotas) updated
2026-12-07: 1 GB of storage and 100 CU-hours per project per month, and 5 GB of transfer. Compute
sleeps after 5 idle minutes. The restore window is 6 hours.

**Expected size.** The consolidated texts in `evals/data/mx` are 0.26 to 0.88 million characters per
law. Even if all 21 laws were as large as the CFF, one full set would be under 20 MB.

## Options

| | Option | Pros | Cons |
|---|---|---|---|
| A | **Neon free** | Real Postgres with pgvector; code runs unchanged; no expiry | Short restore window; provider can change the plan |
| B | JSON or SQLite committed to the repo | No provider; history in git | Models and queries need rewriting; a bot commit every day |
| C | Render free Postgres | Same engine | Expires after 30 days |
| D | Postgres as a service container | Free, already used in CI | Empty on every run |

## Decision (proposed)

**Option A**, in a Neon project used only by the radar. It never shares a database with the app: the
app holds contracts, the radar holds public data only.

- **Embeddings off.** `EMBEDDING_PROVIDER=none`. The radar needs no semantic search in version 1,
  and the runner has no embedder. The `vector` columns stay empty.
- **Files.** `save_raw_file` writes to a disk that disappears. The radar stores the source URL, the
  SHA-256 of the download and the extracted text, and leaves `file_path` empty.
- **Two new tables** (migration 007):
  - `radar_runs`: start, end, commit, outcome per source, counts, tokens, errors;
  - `radar_entries`: document or change id, track, relevance and its reason, summary, quotes, status
    (`published`, `retracted`), model, prompt version, timestamps.
- **Roles.** `radar_app` can read and write rows but not change the schema. Migrations run by hand
  with the owner role, which is not stored in GitHub.
- **Backup.** The published JSON (ADR-009) is a second copy of every entry. Documents can be fetched
  again from the sources. A weekly `pg_dump` is kept as a workflow artifact.

## Consequences

- Integration tests and the radar use the same engine.
- The first query of a run waits for Neon to wake up. The connection needs a retry.
- Using up the monthly allowance stops the database. ADR-010 watches usage.
- Artifacts of a public repository can be downloaded by others. That is acceptable **only** while the
  database holds public data. No subscriber data may ever be stored in it.

## Open questions

1. Whether asyncpg works through Neon's pooled endpoint, or the direct one is simpler for one job.
2. How long to keep superseded law versions (suggestion: always; they are small).

## Validation

- `alembic upgrade head` succeeds on an empty Neon project.
- Restore drill: rebuild the database from the last dump and regenerate an identical site.
- After 28 days, record storage and CU-hours used against the limits above.
