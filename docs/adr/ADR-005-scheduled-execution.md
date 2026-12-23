# ADR-005: Scheduled execution on GitHub Actions

- **Status:** Accepted — 2026-12-22, implemented in `src/radar/` (runbook: [docs/radar/README.md](../radar/README.md)). The open questions below stay with the product owner.
- **Deciders:** product owner
- **Depends on:** ADR-004

## Context

The app schedules work with Celery beat (`src/worker.py`), which needs a process and Redis running
all day. The radar works for a few minutes a day and has no budget.

Facts checked on 2026-12-21:
- GitHub-hosted standard runners are free for public repositories
  ([billing](https://docs.github.com/en/actions/concepts/overview/usage-limits-billing-and-administration)).
  `ubuntu-latest` has 4 CPUs and 16 GB of RAM there
  ([runners](https://docs.github.com/en/actions/reference/runners/github-hosted-runners)).
- Scheduled runs use the default branch only. They can be delayed or **dropped** under load, mainly
  at the start of the hour. A time zone can be set. In a public repository the schedule is
  **disabled after 60 days without repository activity**
  ([schedule event](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule)).

## Options

| | Option | Pros | Cons |
|---|---|---|---|
| A | **GitHub Actions `schedule`** | Free, public run history, secrets included, no server | Late or dropped runs; 60-day rule |
| B | Celery + Redis on a free host | Same code as the app | Always-on process; free hosts sleep or expire |
| C | Task Scheduler on the developer machine | Local models available | Stops when the PC is off. Not a service |
| D | A small paid VM | Full control | Monthly cost and server upkeep |

## Decision (proposed)

**Option A**, in `.github/workflows/radar.yml`.

- **When.** Daily at 08:37 `America/Mexico_City`: after the morning edition and away from minute 0.
  `workflow_dispatch` allows a manual run.
- **Catch-up by design.** Each run re-reads the **last 7 days** of every source and stores only what
  is new. A dropped run, a late evening edition or a source that was down is recovered next day with
  no special code.
- **Idempotent.** `external_id` is stable per source (`DOF-<codNota>`, `FR-<document number>`,
  `CFR-<section>-<date>`, `MX-LEY-…`). Running twice publishes nothing twice.
- **One at a time.** `concurrency: radar` with `cancel-in-progress: false`, and
  `timeout-minutes: 30`.
- **Partial failure.** One failed source does not stop the others. The job still publishes, then
  exits non-zero so the run shows red.
- **Network manners.** ED-11 rules apply to every source: sequential requests with a pause, a 403 or
  429 recorded and never evaded.

**Security.**
- The workflow triggers only on `schedule` and `workflow_dispatch`, never on `pull_request`, so a
  fork cannot read its secrets.
- `permissions:` is `contents: read`, plus `pages: write` and `id-token: write` on the deploy job
  only.
- Third-party actions are pinned to a commit SHA.

## Consequences

- No server to run, patch or pay for. Every run has a public log.
- Logs are public: they must never print secrets, connection strings or full prompts.
- The start time is approximate. The radar promises "daily", not an hour.
- **The 60-day rule is a real way to die in silence.** No artificial commits are made to avoid it.
  ADR-010 detects it from outside.

## Open questions

1. Whether SIDOF or Diputados block the runners' IP ranges. ADR-004 step 1 answers it. If they do,
   the block is respected and option D is reconsidered.
2. Whether a daily data job fits the Actions terms of use. It operates this repository's own
   software, but the owner should read the terms before launch.

## Validation

- Run the job twice in a row: the second run creates 0 documents and 0 entries.
- Skip two days on purpose: the next run recovers both.
- Over the 28-day window, measure runs started, delay and failures (ADR-010).
