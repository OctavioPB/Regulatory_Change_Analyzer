# ADR-001: Applicability triage against an institution profile

- **Status:** Accepted — 2026-12-23 (option A). Implemented; see [Implementation](#implementation)
- **Deciders:** product owner
- **Research:** [RESEARCH.md §3.2, §4](../RESEARCH.md)
- **Depends on:** —

## Context

The app ingests CNBV circulars, SEC releases and, since ED-11, the weekly changes of 21 Mexican
federal financial laws. Every analysed document goes straight to impact mapping:
`impact_service.map_document_impacts` and `map_all_pending`. The rules engine
(`src/mapping/rules_engine.py`, R001–R008) flags contract types and areas by regulatory domain, but
**nothing records whether a change applies to the institution at all.**

What this causes:
- **Noise.** A SOFOM receives alerts for Securities Market Law and SEC broker-dealer rules. The
  analyst can only reject the impact items one by one.
- **No evidence of a "no".** A rejected impact item says that one contract is unaffected. It does
  not say that the change was assessed and found not applicable to the institution, nor why.
- **Out of line with guidance.** Practice guidance treats *applicability* as a step distinct from
  *awareness*, and recommends documenting a "no" and its reason as carefully as a "yes". It also
  recommends defining the institution's regulatory footprint so scanning covers what it must track
  ([SmartSuite](https://www.smartsuite.com/grc-foundation/regulatory-change-management-framework);
  [KPMG](https://kpmg.com/us/en/capabilities-services/advisory-services/risk-and-compliance/financial-services-regulatory-compliance-risk/regulatory-change-management/horizon-scanning.html)).
  US examiners rate change management as part of board and management oversight
  ([Consumer Compliance Outlook](https://consumercomplianceoutlook.org/2019/second-issue/promoting-effective-change-management)).

**Prerequisite: named users.** Today authentication maps an API key to a role
(`src/auth/dependencies.py`). There is no user identity, so `ImpactItem` reviews are not attributed
to a person. This contradicts the claim in `planning/Business.md` that every decision is attributed
to the reviewer by name. Any `decided_by` field below needs an identity per caller first, either one
key per person or SSO. That prerequisite is shared with ADR-002 and ADR-003.
*Update 2026-12-21:* done with personal keys. `Principal.user_id` and `Principal.name` (from
`src/auth/dependencies.py`) are what `decided_by` should store, and `require_person` refuses
service keys.

## Options

| | Option | Pros | Cons |
|---|---|---|---|
| A | **Institution profile + suggested applicability + analyst decision per document**, before mapping | Removes noise; every "no" has a reason; the analyst stays in control | Adds a triage step |
| B | Filter automatically by profile, with no human decision | No extra step | A wrong profile or rule **silently drops** a relevant change. Unacceptable in compliance |
| C | Keep today's flow and reject impact items one by one | Nothing to build | Noise stays; no record of document-level non-applicability |

## Decision

**Option A.**

**Profile.** One `institution_profile` per deployment holds:
- entity types: banco múltiple, SOFOM ER/ENR, ITF, casa de bolsa, aseguradora…;
- licences, products, jurisdictions (MX, US);
- the regulatory domains of interest, mapped to R001–R008.

It is edited by `compliance_officer` and versioned in the audit log.

**Suggestion.** After NLP analysis, code proposes `applies`, `partially_applies` or `not_applicable`
with its reasons: matched rules, matched profile fields, issuing authority and jurisdiction. It is
deterministic, with no LLM. It is a proposal, never a decision.

**Decision record.** `applicability_assessments` holds one row per document:
- the suggestion and its reasons;
- the decision: `pending`, `applies`, `partially_applies` or `not_applicable`;
- a mandatory rationale whenever the decision differs from the suggestion or is `not_applicable`;
- `decided_by` and `decided_at`.

Every decision writes to the audit log.

**Flow.**
- Mapping runs only for `applies` and `partially_applies`. `pending` documents wait in a **triage
  inbox**: a new page, or a tab in Alerts.
- A `not_applicable` decision can be reopened, and the reopening is audited.
- Documents ingested before this change are marked `applies`, so existing alerts are not hidden.

**Roles.** An analyst decides. A `compliance_officer` can override, with a rationale.

## Consequences

- **More work up front.** The analyst triages documents before seeing impacts. This is mitigated by
  batch triage, where the suggestion is accepted for many documents at once.
- **Fewer false alerts and a defensible "no".** The decision record is examination evidence: what
  was assessed, by whom, when and why.
- **Profile risk.** A wrong profile biases the suggestions. Because they are only proposals, it
  cannot silently drop a change.
- **Schema.** Two new tables, a migration and RBAC on the new routes. The test
  `test_all_routes_require_role` covers the new routes.
- **Later.** Groups with several legal entities, such as financial groups under the LRAF, will need
  one profile per entity. This ADR keeps one profile per deployment.

## Open questions

Resolved on acceptance by applying this ADR's own suggestions:

1. **Profile owner:** the compliance_officer, reviewed quarterly. Only that role can save it, and each
   save bumps the version and writes the full profile to the audit log.
2. **Scope note:** required for `partially_applies` (which products, which entities).
3. **SEC for a Mexico-only institution:** kept and triaged. A source outside the profile's
   jurisdictions is suggested `not_applicable` with that reason, so it costs one batch click, and a
   person can still decide otherwise.

## Validation

- **Applicability eval.** Use the real DOF and SEC fixtures (`evals/data/`) plus a profile, for
  example a SOFOM ENR. Measure the suggestion's precision and recall against a lawyer-labelled
  applicability for each document. The target is recall ≥ 0.95: no applicable change suggested as
  `not_applicable`.
- **Product metrics.** Track the triage backlog, the median time to decision, and the share of
  suggestions overridden. A high override rate means the profile or the rules need work.

## Implementation

- Models: `src/models/applicability.py` (`InstitutionProfile`, `ApplicabilityAssessment`); migration
  `alembic/versions/008_applicability.py` (idempotent; documents that already had alerts are recorded as
  `applies`, signed `system`).
- Suggestion and rules: `src/services/applicability_service.py`. `suggest()` is pure: jurisdiction from
  the source (CNBV/DOF → MX, SEC → US), entity types named in the text, rules R001–R008. It suggests
  `not_applicable` only on a positive reason: the jurisdiction is outside the profile, or every entity the
  text addresses is outside it and no domain of the profile is touched. Weak or mixed signals → `applies`
  or `partially_applies`. Texts addressed to financial entities in general always apply.
- **No profile means triage is off:** every document is recorded `applies`, signed `system`, so a
  deployment without a profile behaves as before.
- Gate: `impact_service.map_all_pending` maps only `applies` / `partially_applies`; a document seen for
  the first time gets its suggestion there. A decision that makes a document mappable starts mapping in
  the background.
- Decision rules (`check_decision`): a rationale of at least 10 characters for `not_applicable` or a
  decision different from the suggestion; a scope note for `partially_applies`; an analyst decides a
  pending document once; changing a decision is an override and needs a compliance_officer with a
  rationale; reopening needs a compliance_officer with a rationale. Alerts already created stay when a
  decision is reopened or overridden.
- API, `src/api/routers/applicability.py`, all under `/api/v1/applicability`: `GET /options`,
  `GET|PUT /profile`, `GET /stats` (backlog, median hours to decision, override share), `POST /batch`
  (all or nothing), `GET /` (inbox, pending by default, oldest first), `GET /{id}`, `POST /{id}/decide`,
  `POST /{id}/reopen`. Every decision is signed by a person (`require_person`) and audited
  (`applicability_suggested|decided|overridden|reopened`, `institution_profile_saved`).
- UI: `frontend/src/pages/Triage.tsx` (inbox tabs, reasons, batch decision, profile editor).
- Tests: `tests/test_applicability.py` (suggestion, rules, eval regression),
  `tests/integration/test_applicability.py` (full flow on Postgres).

### Eval (2026-12-23)

`python -m evals.applicability`: 12 real amendments from `evals/data` (control cases left out) × two
profiles (SOFOM ENR in Mexico, as asked above, and a US broker-dealer so the SEC cases have positives).

| Positives | Negatives | Recall (target 0.95) | Out-of-scope already suggested `not_applicable` | Exact match |
|---|---|---|---|---|
| 6 | 18 | 1.00 | 0.78 | 0.79 |

Limits: **the labels are the developer's, not a lawyer's**, and six positives cannot support a 0.95
claim; the result only shows the suggestion drops nothing on this corpus. The errors all go the safe way
(LIC procedure suggested `applies` to a SOFOM ENR; the warehouses reform `partially_applies` because it
mentions credit). A lawyer-labelled set is still needed before the target can be called met.
