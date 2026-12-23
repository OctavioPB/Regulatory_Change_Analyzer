# ADR-010: Radar operations — measures, alerts and what counts as production

- **Status:** Accepted — 2026-12-22, implemented in `src/radar/` (runbook: [docs/radar/README.md](../radar/README.md)). The open questions below stay with the product owner.
- **Deciders:** product owner
- **Depends on:** ADR-004 to ADR-009

## Context

Being deployed is not the same as being in production. The radar should be called a production
system only when there is evidence that it runs unattended, recovers from failures and is used. That
evidence must be public and must not depend on the author's word.

Today the app has an audit log and token counts per agent run (`loop.Usage`), but no run history, no
alerts and no traces.

## Options

| | Option | Pros | Cons |
|---|---|---|---|
| A | Actions logs only | Nothing to build | Logs expire; no trends; a disabled schedule sends nothing |
| B | **Run records in the database + status page + external dead-man's switch** | Public evidence; detects silence | Small amount of code |
| C | OpenTelemetry with a hosted backend | Standard, detailed traces | One more account; too much for one job a day |

## Decision (proposed)

**Option B.** Option C is reconsidered if the radar grows beyond one job.

**Recorded per run** (`radar_runs`): outcome and duration per source, items seen, new and published,
gate failures by check, fallbacks, model requests, tokens, model id, prompt version and commit.

**Recorded per item:** the agent's steps (tool, input, status, duration), so any entry can be
explained later.

**Run status:**

| Status | Meaning |
|---|---|
| `ok` | Every source read, every item processed |
| `degraded` | It published, but a source failed or entries used the fallback |
| `failed` | Nothing was published |

**Alerts to the owner:**
- `failed`, or the same source failing 2 runs in a row: open or update one GitHub issue.
- **Silence:** each run pings an external dead-man's switch. If no ping arrives in 36 hours, that
  service sends an e-mail. This is the only alert that works when the schedule is disabled or GitHub
  is down.

**Targets for the first 28-day window:**

| Measure | Target |
|---|---|
| Days with an `ok` or `degraded` run | ≥ 26 of 28 |
| Delay from official publication to entry, for relevant items | ≤ 36 h in 90% |
| Entries published with model text that skipped the gate | 0 |
| Cost | $0, with quota use recorded |
| Substantive errors in the 20-entry sample (ADR-008) | ≤ 1, each one corrected in public |

**Incidents.** `docs/radar/INCIDENTS.md` records each failure that readers could notice: what
happened, how it was found, the cause and the change made. Failures are not removed from the status
page.

**What may be claimed, and when:**

| Evidence | Honest wording |
|---|---|
| Steps 1–6 of ADR-004 done | "Deployed a public prototype" |
| 28-day window closed with the targets met | "Operates an unattended AI agent in production, with public run history" |
| At least 5 people outside the project who say they use it | "…used by compliance professionals" |

If a target is missed, the window restarts after the fix. The missed window stays published.

## Consequences

- The status page becomes the strongest evidence of the project, including its failures.
- It proves operation, not scale: one job a day says nothing about high traffic.
- Readers are counted by asking them. The number will be small and must be reported as such.

## Open questions

1. Which dead-man's switch to use. It needs a free plan and an account, so the owner chooses.
2. Whether 28 days is enough. One quarter would be stronger evidence.

## Validation

Failure drills before the window starts. Each must produce the expected status and alert:
1. a source answers 403;
2. the model key is invalid;
3. the database is unreachable;
4. the workflow is disabled for 37 hours.
