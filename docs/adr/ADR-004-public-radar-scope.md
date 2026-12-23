# ADR-004: Public regulatory radar — scope, sources and relation to the app

- **Status:** Accepted — 2026-12-22, implemented in `src/radar/` (runbook: [docs/radar/README.md](../radar/README.md)). The open questions below stay with the product owner.
- **Deciders:** product owner
- **Depends on:** —
- **Followed by:** ADR-005 to ADR-010, which decide one part of the radar each

## Context

The app is a working prototype that runs on a developer machine. Nothing in it operates unattended
for real readers. The goal of the radar is a **small public service at zero cost**: every day it
reads official Mexican and US financial-regulation sources, decides what matters, and publishes a
short, cited entry.

Running the whole app publicly is the wrong size for that. It needs an API, a Celery worker, Redis,
contracts and named users, and none of those serve an anonymous reader.

**The sources had to be checked first.** Checked on 2026-12-21 from the developer machine:

| Source | Result |
|---|---|
| DOF RSS (`DOF_RSS_URL` in `src/ingestion/cnbv.py`) | **Dead.** 404 since April 2026 ([USAGE.md](../USAGE.md)). `CNBVScraper.fetch_latest` catches the error and returns `[]`, so a dead source looks like a quiet day |
| SEC press RSS (`SEC_PRESS_RSS` in `src/ingestion/sec.py`) | 403 with a generic User-Agent. The configured User-Agent, which carries a contact e-mail, was not tested |
| DOF open data, SIDOF: `sidof.segob.gob.mx/dof/sidof/notas/DD-MM-YYYY` | **Works.** JSON with every note of the day. `/notas/nota/<codNota>` returns the full text |
| Cámara de Diputados index (ED-11) | Works |
| Federal Register API, SEC rules and proposed rules | Works. 52 documents in 2026 so far |
| eCFR versioner API, title 17 | Works. 37 substantive section versions in parts 200–399 dated 2026, on 17 different days |

**Two facts about volume shape the design:**
- **Consolidated laws change rarely.** Of the 21 laws in the ED-11 registry, only the CFF has a
  reform dated 2026. A radar built only on law diffs would be silent for months.
- **DOF keywords are mostly noise.** Over 65 weekdays (22 Sep – 21 Dec 2026), a keyword filter on
  6,407 DOF titles matched 87. Reading the titles, about 25 are financial rules. Most of the rest
  are supplier-ban notices that also begin with "Circular". Telling them apart is the judgement the
  agent is for (ADR-008).

## Options

| | Option | Pros | Cons |
|---|---|---|---|
| A | Deploy the whole app publicly | Shows everything | Needs always-on API, worker and Redis; contracts and users have no public meaning; free hosts sleep |
| B | **A batch entry point in this repo** that reuses ingestion, NLP, agent loop and grounding | Reuses tested code; no server; one repo | The radar must not break the app, and the reverse |
| C | A new repository | Clean start | Copies or packages the shared code; two places to fix each bug |

## Decision (proposed)

**Option B.** A new package `src/radar/` with one command, `python -m src.radar.run`.

**Two tracks, because the sources give two kinds of evidence:**

| Track | Sources | What an entry may claim |
|---|---|---|
| **A. Version diff** | 21 federal laws (ED-11); SEC sections in the eCFR | "This article said X and now says Y". Both texts exist |
| **B. New publication** | DOF notes (CNBV, CONDUSEF, Banxico, CNSF, CONSAR, SHCP); SEC rules in the Federal Register | "This was published and it says…". **Never "what changed"**, because no earlier text is stored |

Track B must not go through `nlp_service.analyze_document`: with no previous version it would mark
every section as a new requirement.

**What is reused, adapted and left out:**

| Part | Decision |
|---|---|
| `services/mx_law_watcher.py`, `nlp/pipeline.py`, `agents/loop.py`, `services/grounding.py`, `audit_repo` | Reused as they are |
| `evals/sources/ecfr.py`, `evals/sources/federal_register.py` | Moved to `src/ingestion/`. The eval imports them from there. The on-disk cache stays in the eval only |
| DOF source | New `src/ingestion/dof_sidof.py`. `CNBVScraper` is retired once it works |
| Contracts, impact mapping, addenda, users, Jira/Asana, API, Celery, Redis, React UI | Not part of the radar |

**A source failure is never "no news".** Every source returns an explicit outcome (`ok`, `empty`,
`blocked`, `failed`), as `mx_law_watcher` already does.

**Relation to ADR-001.** The radar judges relevance to the *sector*. Applicability to one
*institution* stays in ADR-001 and in the app.

## Implementation order

Each step ends in something that can be checked. The first one can stop the project cheaply.

1. **Source spike.** A manual workflow requests each source once from a GitHub runner and prints the
   status. *Exit:* SIDOF, Diputados, eCFR and Federal Register answer 200 from there. All checks above
   were made from Mexico, not from a runner.
2. **Sources.** `dof_sidof.py` and the two promoted clients, with fixtures and unit tests.
3. **Database** (ADR-006) and the first unattended run with the LLM off (ADR-005).
4. **Static site** with deterministic entries only (ADR-009). *This is already a useful service.*
5. **Provider adapter** (ADR-007) and the radar eval set (ADR-008).
6. **Agent and publication gate** (ADR-008), switched on only after the eval passes.
7. **Status page, alerts and the 28-day window** (ADR-010).

## Consequences

- The Mexican side of the product gets a working source again. The app benefits too.
- Track B entries are less precise than diffs. The site must show the track on each entry.
- The CNBV rulebook (CUB) still has no stored baseline, so its amendments are Track B for now.
- `src/radar/` depends on the app's modules. CI must run its tests on every pull request.

## Open questions

1. Whether insurance (CNSF) and pensions (CONSAR) belong in version 1. They were frequent in the
   sample: eight of the matches are amendments to the insurance rulebook.
2. The reuse terms of SIDOF open data. Its robots.txt lists specific notes as disallowed; the client
   must skip them.
3. The name and language of the public site (suggestion: Spanish first, with an English summary).

## Validation

- Replay the 65-weekday window. Every financial rule in the owner-labelled list must be ingested.
- Unplug one source in a test: the run must report `failed` for it, not an empty day.
