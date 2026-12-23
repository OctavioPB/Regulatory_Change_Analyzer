# Radar incidents

Every failure a reader could notice (ADR-010): what happened, how it was found, the cause and the
change made. Entries are never removed. Retractions are listed here too.

| Date (UTC) | What readers saw | How it was found | Cause | Change made |
|---|---|---|---|---|
| | | | | |

## Retractions

| Date | Entry | Reason |
|---|---|---|
| | | |

## Drills

Results of the failure drills in [README.md](README.md#failure-drills-adr-010-before-the-28-day-window).

| Date | Drill | Expected | Observed | Pass |
|---|---|---|---|---|
| | A source answers 403 | `degraded`, issue on the 2nd run | | |
| | Invalid model key | `degraded`, fallbacks, no retry storm | | |
| | Database unreachable | exit 2, heartbeat `/fail`, issue | | |
| | Workflow disabled 37 h | silence e-mail, stale banner | | |
