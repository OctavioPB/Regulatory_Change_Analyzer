# ADR-002: Implementation tracking — owners, due dates, evidence and a compliance calendar

- **Status:** Accepted — 2026-12-23 (option A, with B as an integration). Implemented; see [Implementation](#implementation)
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

## Decision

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

Resolved on acceptance by applying this ADR's own suggestions:

1. **Default due date:** 30 days before entry into force when the source states no duty date. With no
   dated sentence at all the action has no due date (`manual`) and the UI asks for one.
2. **Rejected impacts need a reason:** `POST /alerts/{id}/items/{id}/review` refuses `rejected` without
   notes of at least 10 characters.
3. **Extensions:** changing a *confirmed* due date is compliance_officer only, with a rationale written to
   the audit log (`action_due_date_extended`). A proposed date can be set by the analyst; setting or
   confirming it records who confirmed it.

Not decided here and left to the owner: the **retention policy** for evidence files (they are kept
indefinitely, stored by SHA-256 under `EVIDENCE_DIR`), and email/Slack notifications (later phase).

## Validation

- **Deadline extraction eval.** Use the transitorios of the real DOF decrees already in
  `evals/data/mx`, plus the SEC compliance dates from the Federal Register. Measure exact-date
  accuracy and run a sample of the verbatim sentences past a lawyer.
- **Product metrics.** Track overdue actions per department, the median days from approval to
  `verified`, and the share of actions closed with evidence. The target for that last share is 100%.

## Implementation

- Models: `src/models/remediation.py` (`RemediationAction`, `RemediationEvidence`);
  `regulatory_documents.transitory_text`; migration `alembic/versions/009_remediation.py` (idempotent).
- Deadlines: `src/nlp/deadlines.py`, deterministic. `decree_block`/`transitorios` cut the new decree's
  transitory articles out of the consolidated law; `extract_mx` reads entry into force ("al día siguiente
  de su publicación", "el 1o. de enero de 2025", "a los noventa días naturales…") and period-bound duties
  ("a más tardar a los 18 meses siguientes a la entrada en vigor"); `extract_fr_dates` reads the Federal
  Register `DATES:` section. A period in business days, or counted from an event the code cannot date (a
  later notice, a body taking office), is returned **without a date** and with its sentence: never guessed.
  `mx_law_watcher` stores the transitorios; circulars with their own "TRANSITORIOS" heading and SEC texts
  with a `DATES:` section are read on the fly (`remediation_service.source_deadlines`).
- Service: `src/services/remediation_service.py`. An approved or modified item creates one action
  (idempotent; `POST /actions/backfill` covers earlier approvals) with the proposed due date, its source
  and the verbatim sentence; department from the contract's area or the change type (as the heatmap).
  Transitions: open ⇄ in progress → implemented (needs evidence) → verified (a person who is neither the
  owner nor the implementer) or back to in progress with a note; cancelled by a compliance officer with a
  rationale. Verified and cancelled are final.
- Evidence: stored once per SHA-256 under `EVIDENCE_DIR`; the client's file name is only a label; a closed
  list of extensions; `MAX_UPLOAD_BYTES` applies.
- Reminders: Celery beat `flag-due-actions` daily at 13:00 UTC flags `due_soon` (≤ 15 days) and `overdue`,
  audits each newly flagged action, and the dashboard shows the counts.
- Board report: `GET /actions/export?format=xlsx|pdf` (compliance officer): overdue, open, awaiting
  verification, and verified in the period.
- Jira/Asana: `POST /actions/{id}/push` creates the issue once; `sync-external-actions` (daily 13:30 UTC)
  pulls its status (`get_status` on both clients). The external status is **displayed only**: it never
  closes an action, because an external tool cannot prove evidence or a second verifier.
- API, all under `/api/v1/actions`: `GET /stats`, `GET /calendar`, `GET /export`, `GET /owners`,
  `POST /backfill`, `POST /flag-due`, `POST /sync`, `GET /`, `GET|PATCH /{id}`, `POST /{id}/split`,
  `POST /{id}/status`, `POST /{id}/evidence`, `GET /{id}/evidence/{evidence_id}`, `POST /{id}/push`.
- UI: `frontend/src/pages/Actions.tsx` (list and calendar, proposed date with its quote, evidence upload,
  four-eyes buttons, board export); dashboard cards for triage backlog and overdue actions.
- Tests: `tests/test_deadlines.py`, `tests/integration/test_remediation.py` (full flow),
  `tests/integration/test_mx_law_watcher.py` (transitorios stored).

### Deadline extraction eval (2026-12-23)

`python -m evals.deadlines`: the transitorios of the five real DOF decrees in `evals/data/mx` and the
`DATES:` sections of seven SEC final rules, frozen in `evals/data/deadlines.json` with their URLs.

| Dated deadlines right | Wrong | Missed | Stated-but-undatable sentences kept |
|---|---|---|---|
| 19 | 0 | 0 | 11 of 12 |

Limits: these texts were also the development set, so this is an upper bound, not a held-out score; the
expected dates are the developer's reading, not yet a lawyer's (the ADR asks for a sample past one). The
missed sentence is "entrará en vigo r", a word the PDF text layer split. Three SEC rules put their compliance
dates in the body of the release ("See Section III"); those are returned undated, so T+1's real compliance
date (2024-05-28) is not proposed.
