# Regulatory Change Analyzer

> **Know which of your contracts a new regulation affects, and what to change, without reading every publication.**

[![CI](https://github.com/OctavioPB/Regulatory_Change_Analyzer/actions/workflows/ci.yml/badge.svg?branch=master)](https://github.com/OctavioPB/Regulatory_Change_Analyzer/actions/workflows/ci.yml)
![Status: Working prototype](https://img.shields.io/badge/status-Working%20prototype-C8982A?style=flat-square)
![Python 3.11+](https://img.shields.io/badge/Python%203.11%2B-003366?style=flat-square)
![FastAPI](https://img.shields.io/badge/FastAPI-003366?style=flat-square)
![React 18](https://img.shields.io/badge/React%2018-003366?style=flat-square)
![PostgreSQL + pgvector](https://img.shields.io/badge/PostgreSQL%20%2B%20pgvector-003366?style=flat-square)
![Claude or Ollama](https://img.shields.io/badge/Claude%20or%20Ollama-003366?style=flat-square)
![License: MIT](https://img.shields.io/badge/license-MIT-555555?style=flat-square)

This tool follows publications from Mexico's CNBV and the U.S. SEC, detects what changed, links each change to your contracts and internal processes, and suggests what to do. A compliance officer approves, edits or rejects every suggestion.

![Dashboard](docs/img/dashboard.png)

## The problem

Financial companies working on both sides of the border must follow two regulators, in two languages. Someone has to notice each publication, compare it with the previous version, remember which contracts it touches and leave a record. When that depends on memory, something is missed.

## What it does

| Feature | What it gives you |
|---|---|
| **Applicability triage** | Each new publication is checked against your institution's profile. You decide whether it applies before anything is mapped, and the reason is recorded |
| **Change detection** | What was added, removed or modified, including figures such as 20 % → 15 % |
| **Impact on your contracts** | The clauses affected, ranked by severity |
| **Suggestions with review** | Approve, modify or reject, with every decision recorded |
| **Implementation tracking** | Each approved change becomes an action. It has an owner and a due date taken from the decree's transitory articles. A second person verifies the evidence before it closes |
| **Obligations register** | Obligations in force, each quoted from the law. You see the controls that cover them, the ones without a control, and the controls a reform exposed |
| **Contract addenda** | Drafts prepared by AI agents and checked by a reviewer agent |
| **Policy chat** | Answers that cite the regulation or contract, or say that there is no basis |
| **Mexico ↔ U.S. links** | Changes in one country that matter in the other |
| **Audit export** | PDF and Excel reports, plus tickets in Jira or Asana |

## See it in action

| | |
|---|---|
| ![Impact alerts](docs/img/alerts.png)<br>**Impact alerts** | ![Review queue](docs/img/reviews.png)<br>**Review queue** |
| ![Policy chat](docs/img/chat-rag.png)<br>**Policy chat** with sources | ![Risk heatmap](docs/img/heatmap.png)<br>**Risk** by department |
| ![Triage](docs/img/triage.png)<br>**Triage**: does it apply to us? | ![Obligations register](docs/img/obligations.png)<br>**Obligations** and their controls |

More screens are in the [gallery](docs/README.md#screenshots).

## How it works

```mermaid
flowchart LR
    A[CNBV and SEC<br/>publications] --> B[Compare with the<br/>previous version]
    B --> T[Does it apply<br/>to us?]
    T --> C[Match with your<br/>contracts]
    C --> D[Suggested<br/>changes]
    D --> E[Compliance officer<br/>decides]
    E --> F[Action, owner, due date,<br/>verified evidence]
    F --> G[Report and<br/>audit trail]
```

## Quick start

You need Python 3.11+, Docker and Node.js 18+. AI features are optional and can run on local models.

```bash
git clone https://github.com/OctavioPB/Regulatory_Change_Analyzer.git
cd Regulatory_Change_Analyzer
pip install -e ".[dev]"
cp .env.example .env
docker compose up -d
```

Continue with the database, API and dashboard steps in [Setup](docs/SETUP.md).

## Built with

Python · FastAPI · React · TypeScript · PostgreSQL with pgvector · Celery · Redis · Ollama · Claude (optional)

## Status and limits

- Working prototype. The AI evaluation cases have not been reviewed by a lawyer.
- Citation checks prove where an answer comes from, not that its interpretation is right.
- Sources today are the CNBV (through Mexico's official gazette) and the SEC.
- It supports a compliance team and is not legal advice.

## Documentation

| Document | What you will find |
|---|---|
| [Demo](docs/DEMO.md) | One command builds a demo database; a ten-minute walkthrough and the measured results |
| [Business value](docs/BUSINESS_VALUE.md) | Before and after, value and safeguards |
| [Features](docs/FEATURES.md) | Full capabilities, agents and roadmap |
| [Setup](docs/SETUP.md) | Installation and troubleshooting |
| [User guide](docs/USAGE.md) | Ingest, analyze, review and export |
| [API](docs/API.md) | Endpoint reference |
| [Architecture](docs/ARCHITECTURE.md) | Components and data model · [Technical reference](docs/TECHNICAL_REFERENCE.md) |
| [Applied AI](docs/APPLIED_AI.md) | Where AI is used, and its evaluation · [Evals](evals/README.md) |
| [Engineering](docs/ENGINEERING.md) | Conventions and CI · [Lessons learned](docs/KNOWLEDGE_LEARNED.md) |
| [Research](docs/RESEARCH.md) | Features a compliance analyst needs · [Decision records](docs/adr/README.md) |

## License

MIT. See [LICENSE](LICENSE).

---

<div align="center">

**OPB** · *From Pipeline to Decision*

[Octavio Pérez Bravo](https://github.com/OctavioPB) · Data & AI Strategy Architect

</div>
