# Public regulatory radar: runbook

The radar is a free, unattended daily job. It reads official Mexican and US financial-regulation
sources, judges what matters with a bounded agent behind a code gate, and publishes a static site.
The decisions are in [ADR-004 to ADR-010](../adr/README.md). This page is for the person who sets it
up and keeps it running.

## How it works

```
GitHub Actions (daily 14:37 UTC = 08:37 Mexico City)
  python -m src.radar.run
    ├─ sources (last 7 days, idempotent)
    │    dof      SIDOF day listings → pre-filter (financial issuer + rule title) → note text   track B
    │    fr       Federal Register, SEC rules and proposed rules                                 track B
    │    ecfr     eCFR versions of 17 CFR parts 200–399 → paragraph diff by official label       track A
    │    mx_laws  21 federal financial laws → article diff (nlp.pipeline)                        track A
    ├─ agent per new item (≤ 6 turns, read-only tools) → gate (5 checks) → entry
    │    or fallback entry (no model text) when: no key, budget spent, 429, bad key, gate failed twice
    ├─ radar_runs row: status ok | degraded | failed, per-source outcome, counts, tokens
    ├─ site/ (Jinja2, autoescaped) → GitHub Pages
    └─ heartbeat ping; GitHub issue on failure or a source failing twice in a row
```

| Module | Role |
|---|---|
| `src/radar/sources.py` | The four sources; each returns `ok`, `empty`, `blocked` or `failed` |
| `src/radar/agent.py` | Prompt, tools (`get_item`, `get_law_article`, `search_entries`), one regeneration |
| `src/radar/gate.py`, `numbers.py` | The publication gate and the number/date normaliser |
| `src/radar/run.py` | Orchestration, run record, exit code, alerts |
| `src/radar/site.py`, `templates/`, `static/` | The static site, feed and open data |
| `src/radar/retract.py` | Mark an entry retracted (it stays visible) |
| `src/radar/spike.py` | One request per source, to check a runner can reach them |
| `src/services/gemini_client.py` | Gemini adapter behind the Anthropic-shaped client surface |
| `src/ingestion/dof_sidof.py`, `ecfr.py`, `federal_register.py` | Source clients |

## One-time setup (owner)

Do these in order. Nothing runs until step 5.

1. **Check the runners can reach the sources.** Actions → *Radar spike* → *Run workflow*. Every line
   must say `OK`. If a government site blocks GitHub's IP ranges, stop here: the scheduling decision
   (ADR-005) needs revisiting.
2. **Database (Neon free plan).** Create a project and a database `radar`. Then, as the owner role:
   ```sql
   CREATE ROLE radar_app LOGIN PASSWORD '…';
   GRANT CONNECT ON DATABASE radar TO radar_app;
   ```
   Create the tables once from your machine with the **owner** connection string:
   ```bash
   DATABASE_URL='postgresql+asyncpg://<owner>:<pw>@<host>/radar?ssl=require' python -m src.radar.run --init-db
   DATABASE_URL_SYNC='postgresql://<owner>:<pw>@<host>/radar?sslmode=require' alembic upgrade head
   ```
   Then grant the app role only what the job needs:
   ```sql
   GRANT USAGE ON SCHEMA public TO radar_app;
   GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA public TO radar_app;
   ```
   `radar_app` cannot create or drop tables; migrations stay a manual owner step.
3. **Model (Gemini free tier).** Create an API key in Google AI Studio. Pick the Flash-Lite model id
   and pin it in the repository variable `RADAR_LLM_MODEL` (ADR-007). Free-tier content may be used by
   Google to improve its models; the radar only sends public official texts.
4. **Dead-man's switch.** Create a check with a 36-hour period on a service that accepts a ping URL
   (for example healthchecks.io). Failed runs ping `<url>/fail`.
5. **Repository settings.**
   - *Settings → Pages → Source: GitHub Actions.*
   - *Settings → Secrets and variables → Actions:*

     | Kind | Name | Value |
     |---|---|---|
     | Secret | `RADAR_DATABASE_URL` | `postgresql+asyncpg://radar_app:…@<host>/radar?ssl=require` |
     | Secret | `RADAR_BACKUP_URL` | `postgresql://<owner or read role>:…@<host>/radar?sslmode=require` |
     | Secret | `GEMINI_API_KEY` | the key from step 3 |
     | Secret | `GOVINFO_API_KEY` | api.data.gov key (Federal Register full text); optional |
     | Secret | `RADAR_HEARTBEAT_URL` | the ping URL from step 4 |
     | Variable | `RADAR_LLM_MODEL` | the exact Gemini model id |
     | Variable | `RADAR_SITE_URL` | `https://<user>.github.io/<repo>` |

   - Create the label `radar` for alert issues.
6. **First run.** Actions → *Radar* → *Run workflow* with `no_llm` ticked: sources, database and site
   without the model. Then run it again without `no_llm`.

## Daily operation

- **Green run**: nothing to do.
- **Red run, site updated**: a source was blocked or failed, or the run was `failed`. Read the
  `Radar` job log and the status page. The run opened or updated a `Radar: …` issue if the failure
  repeats.
- **Silence e-mail** from the dead-man's switch: no run reached the end in 36 hours. Check that the
  workflow is enabled (GitHub disables schedules after 60 days without repository activity) and that
  Actions is up.
- **Model quota or key**: the run keeps publishing fallback entries and says so (`model quota` or
  `model unavailable` in the run errors). Fallback entries are retried by later runs while they are
  inside the 7-day window, up to 3 attempts.

## Manual actions

| Task | How |
|---|---|
| Retract an entry | Actions → *Radar* → mode `retract`, `external_id` (e.g. `DOF-5808107`), `reason`. The entry stays visible, marked retracted with the reason and date. Add a line to [INCIDENTS.md](INCIDENTS.md). |
| Re-render the site | mode `render` (after a template change, without reading sources) |
| Backup now | mode `backup` (also runs every Sunday; artifact kept 35 days) |
| Run locally | `RADAR_MODE=true python -m src.radar.run --no-llm --sources dof --no-site` against a local database |
| Restore a backup | `pg_restore --no-owner -d <url> radar.dump` |

Logs are public. Nothing in the job prints secrets, connection strings or prompts; httpx request
logging is turned off because URLs can carry API keys, and error texts have their query strings
removed.

## Failure drills (ADR-010, before the 28-day window)

Run each once and record the result in [INCIDENTS.md](INCIDENTS.md) under *Drills*.

| Drill | How | Expected |
|---|---|---|
| A source answers 403 | Temporarily point one source at a URL that answers 403 (or block the host on a fork) | run `degraded`, source `blocked`, workflow red, site updated; a second run opens an issue |
| Invalid model key | Set `GEMINI_API_KEY` to a wrong value | run `degraded`, `model unavailable` once, every new entry a fallback; no retry storm |
| Database unreachable | Set `RADAR_DATABASE_URL` to a wrong host | exit 2 after the wake-up retries, heartbeat `/fail`, issue `Radar: run failed`, site not redeployed and the stale banner appears after 36 h |
| Database secret unset | Delete `RADAR_DATABASE_URL` (it then arrives empty) | exit 2 at once with "DATABASE_URL is empty", heartbeat `/fail`, issue `Radar: run failed`. Before 2026-12-28 this crashed at import with exit 1 and no alert, which is how the unlaunched radar failed daily from 2026-12-24 |
| Workflow disabled 37 h | Disable *Radar* for 37 hours | silence e-mail from the dead-man's switch; the site shows the stale banner |

## Evaluation (ADR-008)

```bash
python -m evals.radar gate                     # offline: every bad output blocked (also a unit test)
python -m evals.radar triage-build --start 2026-11-01 --end 2026-11-30   # CSV to label by hand
python -m evals.radar triage --save            # needs the labels and a model; recall target ≥ 0.95
python -m evals.radar injection --save         # needs a model
```

Label `evals/data/radar/triage.csv` with `high`, `medium`, `low` or `not_relevant` using
[RELEVANCE.md](RELEVANCE.md), **before** any model runs on it. Report figures with their counts.

## The 28-day window

The targets are in ADR-010: ≥ 26 of 28 days with an `ok` or `degraded` run, ≤ 36 h delay for 90% of
relevant entries (shown on the status page), no model text that skipped the gate, $0 cost, and ≤ 1
substantive error in a 20-entry sample. A missed target restarts the window; the missed window stays
on the status page.
