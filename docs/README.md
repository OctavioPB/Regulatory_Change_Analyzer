# Documentation

| Document | For | What it covers |
|---|---|---|
| [DEMO.md](DEMO.md) | Anyone presenting the project | `scripts/demo.py` builds a demo database in one command; ten-minute walkthrough; measured results with their N and model |
| [ux/NAVIGATION.md](ux/NAVIGATION.md) | Product owner, designers | Navigation audit, research and three prototypes you can switch between in the app (`?nav=a`, `b` or `c`), with a recommendation |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Engineers, architects | Components, pipeline, data model, retrieval, grounding boundary, agents, providers, security, deployment |
| [ENGINEERING.md](ENGINEERING.md) | Contributors | Stack, layout, running and testing, conventions, CI, engineering decision log (ED-01 – ED-12) |
| [APPLIED_AI.md](APPLIED_AI.md) | AI/ML engineers, reviewers | Where AI is used and where it is not, calibrated hybrid retrieval, citation validation, agents, eval results |
| [BUSINESS_VALUE.md](BUSINESS_VALUE.md) | Compliance, risk, legal, sponsors | Problem, before/after, value drivers, safeguards, cost profile, limits |
| [KNOWLEDGE_LEARNED.md](KNOWLEDGE_LEARNED.md) | Everyone maintaining the system | Lessons from building and evaluating it, lessons imported from Legal_AI_Assistant, open findings |
| [RESEARCH.md](RESEARCH.md) | Product owner, compliance leads | What a compliance analyst needs: practice and supervisory sources, capability gaps, three proposed features |
| [adr/](adr/README.md) | Product owner, engineers | Product decisions: ADR-001 applicability triage, ADR-002 implementation tracking and ADR-003 obligations register (accepted and built), ADR-004 to ADR-010 public regulatory radar, ADR-011 metric impact |
| [radar/](radar/README.md) | Owner and operators of the public radar | Runbook (setup, secrets, daily operation, drills), incident log, relevance definitions |
| [metric-impact/](metric-impact/CONTEXT.md) | Contributors | Module in progress (ADR-011, phase 1 built): impact of regulatory changes on dbt metrics. Verified context and [plan](metric-impact/PLAN.md) |
| [thesis/](thesis/README.md) | Reviewers, sponsors, academic readers | The academic review of the project (PDF and HTML, English and Spanish) |

Also: [evals/README.md](../evals/README.md) (model evaluation), [planning/Business.md](../planning/Business.md)
(full business case), [planning/Decisions.md](../planning/Decisions.md) (original design record).

## Screenshots

Taken on 2026-11-25 from a demo database: the 3 synthetic CNBV circulars, 3 synthetic SEC publications
and 6 demo contracts. LLM features ran on local models through Ollama (gemma4 26B, and qwen3 4B for the
refusal example), with bge-m3 embeddings.

| | |
|---|---|
| **Dashboard** — documents, changes, alerts, pending reviews, severity mix ![](img/dashboard.png) | **Impact alerts** — one alert per changed article, with severity and item count ![](img/alerts.png) |
| **Review queue** — approve, modify or reject each suggested action ![](img/reviews.png) | **Documents** — ingested CNBV and SEC publications ![](img/documents.png) |
| **Risk heatmap** — impacts by department and change type ![](img/heatmap.png) | **Trend analysis** — signals from proposed rules and no-action letters ![](img/trends.png) |
| **Policy chat** — answer with validated `[REG-n]`/`[CON-n]` citations ![](img/chat-rag.png) | **Research agent** — visible tool steps, multi-hop answer ![](img/chat-agent.png) |
| **System refusal** — written by code when the answer cannot be grounded ![](img/chat-system-refusal.png) | **Drafting team** — per-contract drafter + reviewer verdicts ![](img/addendum-team-progress.png) |
| **Drafted addendum** — cites the circular and the real clause ![](img/addendum-team.png) | **Pipeline** — run each stage from the browser ![](img/pipeline.png) |
| **Audit trail** — append-only record of every step ![](img/audit-log.png) | |

Triage, actions and obligations were taken on 2026-12-24 from a separate demo database: the 3 synthetic CNBV
circulars, two real SEC rules from the eval set, the real text of the Ley de Instituciones de Crédito after the
24 January 2024 reform, and fictional users and controls. Obligations were extracted by qwen3 4B through Ollama.

| | |
|---|---|
| **Triage** — suggestion with reasons, the decision and who made it; overriding needs an officer ![](img/triage.png) | **Remediation action** — confirmed due date, evidence with SHA-256, verification by a second person ![](img/actions.png) |
| **Obligations to review** — the verbatim quote, the model's structure, and a note when a field is inferred ![](img/obligations-review.png) | **Obligations register** — confirmed obligations and the controls that cover them ![](img/obligations.png) |
