# Architecture Decision Records (product features)

Decisions about **what the product does for a compliance analyst**. Each record states its context,
the options weighed, the decision and its consequences. The research behind them is in
[../RESEARCH.md](../RESEARCH.md).

Related records in this repository:
- [planning/Decisions.md](../../planning/Decisions.md): the original design record (stack, storage,
  mapping, thresholds).
- [ENGINEERING.md §7](../ENGINEERING.md#7-engineering-decisions): the engineering decisions
  ED-01 – ED-11, taken during hardening, evals and the federal-law watcher.

| ADR | Title | Status | Depends on |
|---|---|---|---|
| [ADR-001](ADR-001-applicability-triage.md) | Applicability triage against an institution profile | Accepted, implemented | — |
| [ADR-002](ADR-002-implementation-tracking.md) | Implementation tracking: owners, due dates, evidence, compliance calendar | Accepted, implemented | ADR-001 (soft) |
| [ADR-003](ADR-003-obligations-register.md) | Obligations register linked to controls, policies and contracts | Accepted, implemented (gold-set eval pending) | ADR-001, ADR-002 |

**Public regulatory radar.** A free, unattended service built on this code. These records also cover
its engineering decisions, so the set can be read and decided as a whole. Start with ADR-004, which
holds the scope and the implementation order. Implemented in `src/radar/`; the operations runbook is
[../radar/README.md](../radar/README.md).

| ADR | Title | Status | Depends on |
|---|---|---|---|
| [ADR-004](ADR-004-public-radar-scope.md) | Scope, sources and relation to the app | Accepted, implemented | — |
| [ADR-005](ADR-005-scheduled-execution.md) | Scheduled execution on GitHub Actions | Accepted, implemented | ADR-004 |
| [ADR-006](ADR-006-radar-storage.md) | Radar storage on Neon's free plan | Accepted, implemented | ADR-004, ADR-005 |
| [ADR-007](ADR-007-radar-llm-provider.md) | LLM provider for the radar | Accepted, implemented | ADR-004 |
| [ADR-008](ADR-008-radar-agent-and-publication-gate.md) | Radar agent: autonomy, publication gate and evaluation | Accepted, implemented | ADR-004, ADR-007 |
| [ADR-009](ADR-009-radar-public-site.md) | Public site and feed on GitHub Pages | Accepted, implemented | ADR-005, ADR-006, ADR-008 |
| [ADR-010](ADR-010-radar-operations.md) | Operations: measures, alerts and what counts as production | Accepted, implemented | ADR-004 to ADR-009 |

**Impact on data metrics.** Uses dbt and local models. Phase 1 (the dbt project) is built; the plan is
[../metric-impact/PLAN.md](../metric-impact/PLAN.md).

| ADR | Title | Status | Depends on |
|---|---|---|---|
| [ADR-011](ADR-011-metric-impact.md) | Regulatory impact on data metrics, with dbt and local models | Accepted, phase 1 built | — |

## Status values

| Status | Meaning |
|---|---|
| **Proposed** | Written for the product owner to decide. Nothing is built. |
| **Accepted** | The product owner chose an option. It may be built. |
| **Superseded** | Replaced by a later ADR, which is linked. The text is not edited. |
| **Rejected** | Decided against, with the reason. Kept so the question is not reopened blindly. |

## Writing a new ADR

1. Copy the section layout of an existing record: Context · Options · Decision · Consequences ·
   Open questions · Validation.
2. Ground the context in the code (file references) and in the research (sources).
3. A decision that changes an Accepted ADR goes in a new record that supersedes it.
4. Every ADR names how it will be validated: a metric, an eval or a user test. A feature that cannot
   be measured is not finished.
