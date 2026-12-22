# Features, agents and roadmap

> Technical reference for [Regulatory Change Analyzer](../README.md).

## What it does

```
[CNBV / SEC feeds] → Scrape → Parse → Store
                                         ↓
                              NLP: section diff + entity extraction
                                         ↓
                    Map to contracts (semantic similarity + keyword rules)
                                         ↓
                     ImpactAlert + suggestions per affected clause
                                         ↓
                 Compliance officer reviews → Approve / Modify / Reject
                                         ↓
                              Export to PDF or Excel
                                         ↓
                 Cross-mapping: detect SEC ↔ CNBV overlap automatically
```

1. **Ingestion** — fetches CNBV circulars (via DOF RSS, when available) and SEC press releases (via SEC RSS), extracts text from PDFs and HTML pages, and stores them in PostgreSQL.
2. **NLP pipeline** — splits regulatory text into sections, computes section-level diffs against the previous version of the same regulation (matched by circular number; documents without one are analysed on their own), extracts dates/articles/percentages/penalties, classifies change types (new requirement, limit modification, repeal, deadline, etc.), and detects specific numeric changes (e.g. 20% → 15%).
3. **Impact mapping** — finds similar contract clauses using pgvector cosine similarity (bge-m3 embeddings via Ollama) and applies a keyword rules engine to flag contract types/areas by regulatory domain (SOFOM/credit, derivatives, AML/PLD, data privacy, fintech, capital requirements, investment funds).
4. **Recommendations** — generates templated, human-readable suggestions per impacted clause, scored by severity (High / Medium / Low).
5. **Human-in-the-loop** — compliance officers Approve, Modify, or Reject each suggestion through the dashboard. All decisions are immutably logged.
6. **Export** — one-click PDF and Excel reports per alert, with severity color-coding and reviewer notes, ready for audit.
7. **Task integration** — push impact items directly to Jira or Asana as tickets with severity-mapped priority.
8. **Multi-jurisdictional cross-mapping** — automatically detects when an SEC rule change has secondary compliance implications for CNBV (and vice versa), using two-stage validation: pgvector cosine similarity + shared regulatory domain filtering. Zero LLM API cost.
9. **Policy chat (RAG)** — cited answers over regulations and contracts, with hybrid (semantic + keyword) retrieval and a citation validator; when an answer cannot be grounded, the system says so instead of guessing.
10. **Agents (Claude or local models)** — see [Agents](#agents) below: a research agent for multi-step questions and a multi-agent drafting team (drafter per contract + reviewer).

## Agents

Two features use an LLM (Claude or a local model) with tools instead of a single prompt. Both run their
tool loop inside the API process ([src/agents/loop.py](../src/agents/loop.py)), with **read-only** database tools
([src/agents/tools.py](../src/agents/tools.py)): agents can look things up but never approve, edit or export.

| Feature | Endpoint | How it works |
|---------|----------|--------------|
| **Research agent** (Chat → *Agent mode*) | `POST /api/v1/agents/chat` | Claude decides what to look up and chains lookups — search regulations, open the full text, list alerts, open a contract, check the other jurisdiction — then answers citing `[REG-n]` / `[CON-n]`. Citations are validated (one correction turn, then a system-written refusal). The UI shows every step. Max 10 steps. |
| **Drafting team** (Addendum → *Multi-agent*) | `POST /api/v1/agents/addendum/{alert_id}` | An orchestrator fans out one **drafting subagent per contract** (3 in parallel, max 10 per alert). Each gets the full regulation text and every contract clause in its brief, loaded by code (small models skip optional lookups and invent clause numbers). A **reviewer agent** checks coverage, references, invented requirements and form, returning structured issues; blocker/major issues send the draft back to the same drafter, up to 2 revisions. Drafts that still have open issues are flagged, never hidden. |

Tools: `search_regulations`, `get_regulatory_change`, `find_cross_jurisdiction`, `search_contract_clauses`,
`get_contract`, `list_impact_alerts`, `get_impact_alert`.

| Research agent | Drafting team |
|---|---|
| ![Research agent](img/chat-agent.png) | ![Drafting team](img/addendum-team-progress.png) |

How the agents are built and what the evaluations found: [Applied AI §5–6](APPLIED_AI.md#5-agents).

### Local models (Ollama)

Every LLM feature (RAG chat, addendum drafting, both agents) can run on a local model instead of Claude.
[src/services/ollama_client.py](../src/services/ollama_client.py) exposes Ollama behind the same
`messages.stream` / `messages.create` surface the app already uses, translating tool calls and JSON-schema
output. Nothing leaves the machine and no API key is needed:

```bash
ollama pull qwen3:4b-instruct-2507-q4_K_M      # or gemma4:26b-a4b-it-qat
# .env
LLM_PROVIDER=ollama
LLM_MODEL=qwen3:4b-instruct-2507-q4_K_M
OLLAMA_URL=http://localhost:11434
```

Model comparisons live in [evals/](../evals/README.md) (`python -m evals.run --model ollama:<tag> ...`);
results are summarised in [Applied AI §6](APPLIED_AI.md#6-evaluation).

Both endpoints need the **analyst** role and spend several model calls per request (the drafting team
reports its token usage when it finishes). With no LLM configured (no `ANTHROPIC_API_KEY` and
`LLM_PROVIDER=anthropic`) the research agent falls back to the classic RAG chat and the team returns template drafts, so demos and tests still work.

## Roadmap

- [x] Sprint 1 — Foundation & Ingestion Engine
- [x] Sprint 2 — NLP & Change Detection
- [x] Sprint 3 — Knowledge Base & Semantic Mapping
- [x] Sprint 4 — Recommendation Engine & UI Core
- [x] Sprint 5 — Human-in-the-Loop & Export
- [x] Sprint 6 — Task integration (Jira/Asana), RBAC, pagination, performance indexes, rate limiting
- [x] Multi-jurisdictional cross-mapping (SEC ↔ CNBV), zero LLM cost
- [x] OPB brand system applied to dashboard (Fraunces / Plus Jakarta Sans, navy/gold, Pipeline page with live activity log)
- [x] Automated addendum drafting (single call, or multi-agent draft + review)
- [x] Predictive trend signals from proposed rules and no-action letters
- [x] Risk heatmap by department
- [x] "Chat with Policy" — RAG with validated citations, plus a research agent
- [x] Local models via Ollama (qwen, gemma) and multilingual embeddings (bge-m3)
- [x] Code-graded model evaluation ([evals/](../evals/README.md))
- [ ] Lawyer-reviewed evaluation cases on real circulars and contracts
- [ ] Evaluate Claude against the local models; choose the model per feature on evidence
- [ ] Re-measure the cross-jurisdiction threshold with a CNBV + SEC corpus; top-5 vs top-8 retrieval
- [ ] CLM integration (DocuSign CLM, Icertis, Sirion)
- [ ] More sources (CONDUSEF, Banxico) and languages (Portuguese, French for ESMA)

Open findings with their evidence: [Knowledge Learned §7](KNOWLEDGE_LEARNED.md#7-open-findings).
