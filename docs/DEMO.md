# Demo

A ten-minute walkthrough of the Regulatory Change Analyzer, with a database built in one command and the
measured results to quote. Every figure below says how many cases it comes from, which model produced it, and
on what data.

## The pitch

A regulator publishes a reform. A compliance team has to answer, in order: **does it apply to us**, **what
changed**, **which contracts and controls does it touch**, **who fixes it and by when**, and **can we prove to an
examiner that it was done**. This app runs that chain on real Mexican (DOF, CNBV) and US (SEC) texts.

What makes it more than a chatbot:
- **Code decides what can be checked; the model only does what code cannot.** Diffs, applicability, deadlines
  and the obligation candidates are deterministic. The model structures and drafts, and code verifies every
  quote and citation it returns, regenerating once and then refusing in fixed words.
- **A person signs every decision.** Named users with roles; a second person verifies remediation (four-eyes);
  every step goes to an append-only audit trail.
- **Measured, not claimed.** Each feature has an eval on real regulatory texts, graded by code, with its
  failures written down.

## Build it (once, about five minutes)

Needs PostgreSQL with pgvector (`docker compose up -d` starts one on 5432), Python 3.11 and Node 20.
Obligation extraction needs [Ollama](https://ollama.com) with a small local model; without it that step is
skipped and everything else still works. Nothing calls a billed API.

```bash
pip install -e ".[dev]"
ollama pull qwen3:4b-instruct-2507-q4_K_M          # optional, about 2.5 GB

export DATABASE_URL=postgresql+asyncpg://rca_user:rca_pass@localhost:5432/regulatory_demo
export DATABASE_URL_SYNC=postgresql://rca_user:rca_pass@localhost:5432/regulatory_demo
export LLM_PROVIDER=ollama LLM_MODEL=qwen3:4b-instruct-2507-q4_K_M EMBEDDING_PROVIDER=none

python -X utf8 scripts/demo.py --reset             # creates regulatory_demo if missing; about 1 minute
python -m uvicorn src.api.main:app --port 8000     # terminal 1, same exports
cd frontend && npm install && npm run dev          # terminal 2 → http://localhost:5173
```

The script refuses any database whose name does not end in `_demo`. It prints the keys of five fictional
people and writes them to `data/cache/demo_keys_regulatory_demo.txt` (ignored by git):

| Person | Role | Use them for |
|---|---|---|
| Marta Ruiz | compliance officer | most of the walkthrough |
| Luis Gómez, Jorge Silva | analysts | showing what an analyst cannot do |
| Ana Pérez | admin | Users page |
| Sofía Reyes | viewer | read-only |

The key lives in memory only: reloading the page signs you out, so switch person by reloading.

### What the database holds

| Data | Source |
|---|---|
| Ley de Instituciones de Crédito, before and after the reform of 24 January 2024 | Real text: Cámara de Diputados consolidated PDFs, from the eval fixtures |
| SEC T+1 settlement (2023) and Marketing Rule (2021), before and after | Real text: eCFR point-in-time API |
| Three CNBV circulars and six contracts | Synthetic, written for the demo |
| Five people, four controls, two evidence PDFs | Fictional |

The state after the script, the same on every run with qwen3 4B:
- **Triage:** 5 documents decided, 1 waiting.
- **Alerts:** 5, with 15 impact items; 5 approved, 10 waiting for review.
- **Actions:** 5 remediation actions. One is verified with evidence, one is implemented and waiting for a second
  person, one is overdue.
- **Obligations:** 6 proposed by the model, 0 discarded. 3 are confirmed, 2 of them linked to a control
  (coverage 67%), and 3 wait for review.

## The walkthrough (about ten minutes)

Sign in as **Marta** unless the step says otherwise.

| # | Page | Show | Say |
|---|---|---|---|
| 1 | **Dashboard** | 9 documents, 23 detected changes, 1 document awaiting triage, 1 overdue action | "This is the morning view of a compliance officer: what changed, what is waiting for me, what is late." |
| 2 | **Documents** → the Ley de Instituciones de Crédito | The reform compared with the previous text | "The diff is by article. On five real DOF reforms it flags exactly the articles the decree lists, no more." |
| 3 | **Triage** | The SEC T+1 rule, suggested *not applicable* with its reason. Decide it | "Code suggests from the institution's profile. A person decides, and the decision is signed. Going against the suggestion needs a written reason; changing a decision already made needs a compliance officer." |
| 4 | **Alerts** → an alert of Circular 15/2025 | The changed article and the contracts it touches | "Each alert is one changed article mapped to contract clauses, with a severity." |
| 5 | **Reviews** | Approve one item | "Approving creates a remediation action. Nothing reaches the plan without a person." |
| 6 | **Actions** | The verified action: evidence with its SHA-256, verified by Marta, implemented by Jorge. The overdue one in red | "The person who did the work cannot verify it: the API returns 422. Due dates are proposed from the decree's transitorios and stay marked as proposals until a person confirms them." |
| 7 | **Actions**, as **Luis** | Try to verify the implemented action (the contract addendum), which he implemented himself | The four-eyes rule, live: refused. |
| 8 | **Obligations** → To review | The card with the amber warning under *Action* | "The model wrote an action that is not in the quote: it took it from the previous sentence. The screen catches it, so the reviewer corrects it before confirming. This came from a real error of the model in testing." |
| 9 | **Obligations** → Register and Without control | 3 active obligations, 1 without a control | "This is the examiner's question: what must we do, and what covers it. Examiner export downloads it as Excel." |
| 10 | **Chat** (needs Ollama) | Ask "¿Qué cambió en el límite de contraparte para SOFOM?" (about 5 seconds with qwen; it answers 20% → 15% citing article 5) | "Answers cite only the passages they were shown; otherwise code refuses, in fixed words." |
| 11 | **More → Audit Trail** | Every step above, with who did it | "Append-only. That is what an auditor asks for." |

If there is time, two pieces outside the app:
- **The regulatory radar** (`docs/radar/README.md`): a daily batch job that publishes a static site. A bounded
  agent sits behind a code gate, so an invented citation or an altered quote never gets published.
- **Metric impact** (`dbt/bank_metrics/`, ADR-011): the definitions of IMOR and ICOR (non-performing loan and
  coverage ratios) are versioned in dbt. dbt reproduces the CNBV's published figures.

## Measured results

All graded by code, no LLM judge. Local models through Ollama: `qwen3:4b-instruct-2507-q4_K_M` (qwen) and
`gemma4:26b-a4b-it-qat` (gemma). The cases are developer-labelled and **not reviewed by a lawyer**.

| What | Result | Data | Where |
|---|---|---|---|
| Change detection on real amendments | **16 of 16** cases pass, up from 9 of 16 on the first run. 13 of 13 changed facts found; Mexican article precision and recall 1.0 | 9 SEC rule sections (eCFR) and 7 Mexican federal laws (DOF), 2 of each a no-change control; deterministic, no model | [evals/README.md](../evals/README.md) |
| Applicability suggestion | Recall **6 of 6** on what applies (target 0.95); exact decision 19 of 24 | 12 real rules × 2 institution profiles; deterministic | `python -m evals.applicability` |
| Deadline extraction | **19 of 19** dates right, 0 wrong, 0 invented; 11 of 12 undated sentences kept undated | Transitorios of the DOF decrees and SEC `DATES:` sections | `python -m evals.deadlines` |
| Grounded Q&A (RAG) | qwen **7 of 7**, gemma **7 of 7**; 0 invalid citations | 7 questions over a synthetic corpus, hybrid retrieval with bge-m3 | `evals/runs/20261125T183027Z-*` |
| Research agent | gemma **9 of 9**, qwen 5 of 9 (4 false refusals); 0 invalid citations | 9 questions, two of them multi-step | same run |
| Addendum drafting | **7 of 9** each; 0 drafts with a percentage absent from the sources | 9 drafts over 3 alerts | same run |
| Obligation structuring | gemma **28 of 30** structured, 0 discarded; qwen 24 of 30, 3 discarded (2 by the span check, 1 by the schema) | 30 deontic sentences from 5 real DOF reforms; measures grounding, not correctness (no gold set) | [ADR-003](adr/ADR-003-obligations-register.md#validation) |
| CNBV metrics in dbt | **24 of 24** months reproduce the published system IMOR and ICOR; largest difference 5.3e-9 points | Real CNBV bulletins 2022–2023, cited with the date of collection | [PLAN.md](metric-impact/PLAN.md) |
| Software | 501 unit, 40 integration (real PostgreSQL), 17 frontend tests; lint, CodeQL and all tests in CI | | `python -m pytest` |

How to read them:
- The Q&A sets are small: one case moves a rate by more than 10 points, so small differences between models
  are noise.
- "Structured" means the result passed the code checks, not that a lawyer agreed with it.
- Metric impact phase 2 (does the system find the metrics a rule changes?) has 29 real cases waiting for a
  person to confirm the labels. No figure exists yet, by design.

## Questions to expect

- **Why local models?** The data is regulatory and contractual. Small local models are good enough once code
  does the checking, and the evals show where a larger one helps: the agent with gemma reaches 9 of 9, with
  qwen 5 of 9. Claude is supported (`LLM_PROVIDER=anthropic`) and the eval harness compares both.
- **What happens when the model is wrong?** Code checks every quote and citation. One regeneration with
  feedback written by code, then a fixed refusal. Where code cannot check (the action of an obligation), the
  screen warns and a person decides.
- **What is not done?** A lawyer's gold set for obligations, the confirmation of the metric-impact labels, and
  live scraping of the DOF (its RSS has been down since April 2026; the weekly federal-law watcher uses the
  Cámara de Diputados instead).

## Reset

`python -X utf8 scripts/demo.py --reset` rebuilds the database from zero with new keys.
