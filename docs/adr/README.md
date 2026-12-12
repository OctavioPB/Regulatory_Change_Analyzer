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
| [ADR-001](ADR-001-applicability-triage.md) | Applicability triage against an institution profile | Proposed | — |
| [ADR-002](ADR-002-implementation-tracking.md) | Implementation tracking: owners, due dates, evidence, compliance calendar | Proposed | ADR-001 (soft) |
| [ADR-003](ADR-003-obligations-register.md) | Obligations register linked to controls, policies and contracts | Proposed | ADR-001, ADR-002 |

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
