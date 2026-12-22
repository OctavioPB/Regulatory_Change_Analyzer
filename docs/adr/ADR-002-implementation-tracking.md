# ADR-002: Implementation tracking — owners, due dates, evidence and a compliance calendar

- **Status:** Proposed — 2026-12-10, awaiting the product owner's decision
- **Deciders:** product owner
- **Research:** [RESEARCH.md §3.3, §4](../RESEARCH.md)
- **Depends on:** ADR-001 (soft: tracking applies to impacts of applicable changes)

## Context

An impact item's life ends at review. `ImpactItem` (`src/models/impact.py`) stores
`approval_status`, with values `pending`, `approved`, `modified` or `rejected`, plus
`reviewer_notes` and `reviewed_at`. After "approved", the app knows nothing more:
- who must make the change;
- by when;
- whether it was done;
- what proves it.

Two partial pieces exist today, and neither closes the loop:
- **Task push.** `task_service.push_alert_tasks` sends tasks to Jira or Asana in one direction only.
  Their status never comes back.
- **Lost deadlines.** The decree's transitory articles, which carry the entry-into-force dates, are
  removed from the analysed text by `mx_law_text.clean`. This is an open finding in
  [KNOWLEDGE_LEARNED.md §7](../KNOWLEDGE_LEARNED.md#7-open-findings), so deadlines are never
  extracted.

Supervisors and practitioners expect the loop to close:
- **Timely corrective action.** The FDIC's compliance-management guidance includes ensuring that
  corrective actions are implemented in a timely fashion, with recurrent reports to the board
  ([FDIC](https://www.fdic.gov/consumer-compliance-examination-manual/ii-3-compliance-management-system)).
- **Ownership and deadlines.** Regulatory change tools give each obligation an owner, a due date
  and traceability from the regulation to the response
  ([SmartSuite](https://www.smartsuite.com/products/regulatory-change-management);
  [Riskonnect](https://riskonnect.com/en-gb/regulatory-compliance-software/)).

## Options

| | Option | Pros | Cons |
|---|---|---|---|
| A | **In-app remediation actions** with owner, due date, status and evidence; a calendar and reminders; Jira/Asana as an optional mirror | One place for the regulator-facing record; works without a task tool | More UI and schema to build |
| B | Delegate tracking to Jira/Asana, with two-way status sync | Teams keep their tool | Evidence and the audit trail live outside the compliance record; depends on a third party; works only for clients with those tools |
| C | Add a status field to `ImpactItem` only | Smallest change | No owner, no due date, no evidence: does not close the loop |

## Decision (proposed)

**Option A, with B as an integration.**

**Model.** A new `remediation_actions` table holds:
- `impact_item_id`;
- `owner` and `department`, which align with the heatmap departments;
- `due_date` and `due_date_source`: `entry_into_force`, `transitory`, `regulator_deadline` or
  `manual`;
- `status`: `open`, `in_progress`, `implemented`, `verified` or `cancelled`;
- the evidence files, `verified_by` and timestamps.

An approved or modified impact item creates one action by default. The analyst can split it.

**Due dates from the source.**
- Extract the entry-into-force and deadline sentences from the new decree's transitory articles
  ("entrará en vigor…", "dentro de los noventa días naturales…"), and from SEC compliance dates.
  Transitorios are kept as their own field, not as analysed text.
- The extracted date is a *proposal* shown with the verbatim sentence. The analyst confirms it.

**Four-eyes closure.** `implemented` requires evidence. `verified` must be set by a user other than
the owner.

**Calendar and reminders.**
- A calendar view lists upcoming and overdue actions by department.
- A daily Celery beat job flags actions due within 15 days and overdue ones, on the dashboard and in
  the audit log. Email or Slack notifications come in a later phase.

**Reporting.** A board-ready export lists open, overdue and closed-with-evidence actions per period,
reusing `export_service` (PDF/XLSX).

**Integration.** Pushing to Jira/Asana creates or links an issue per action. The issue's status is
pulled back by a scheduled sync, and the app's record stays authoritative.

## Consequences

- The app becomes the regulator-facing record of *what was done*, not only of what was detected.
- New storage for evidence files, with the same local or object storage as contracts, and a
  retention policy to decide.
- **Prerequisite: named users.** Owners, `verified_by` and the four-eyes rule need user identities.
  Today an API key maps only to a role (see ADR-001, Context). Until then, nothing can tell the
  owner from the verifier. The demo mode will need two named users. *Update 2026-12-21:* named
  users exist (`users` table); owners and verifiers can reference `users.id`.
- Date extraction is new NLP with its own eval. Until it is measured, every extracted date is only
  proposed.
- The status sync requires Jira/Asana webhooks or polling, and credentials per deployment.

## Open questions

1. The default due date when the source gives none: suggest 30 days before entry into force.
2. Whether `rejected` impact items need a recorded reason to close. Suggest yes, as with ADR-001's
   "no".
3. Who can extend a due date, and whether an extension needs a rationale. Suggest
   compliance_officer, with the rationale audited.

## Validation

- **Deadline extraction eval.** Use the transitorios of the real DOF decrees already in
  `evals/data/mx`, plus the SEC compliance dates from the Federal Register. Measure exact-date
  accuracy and run a sample of the verbatim sentences past a lawyer.
- **Product metrics.** Track overdue actions per department, the median days from approval to
  `verified`, and the share of actions closed with evidence. The target for that last share is 100%.
