# ADR-001: Applicability triage against an institution profile

- **Status:** Proposed — 2026-12-10, awaiting the product owner's decision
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

## Decision (proposed)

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

1. Who owns the profile and how often it is reviewed (suggestion: compliance_officer, quarterly).
2. Whether `partially_applies` needs a scope note: which products, which entities.
3. Whether SEC sources are disabled entirely for a Mexico-only institution, or kept and triaged.

## Validation

- **Applicability eval.** Use the real DOF and SEC fixtures (`evals/data/`) plus a profile, for
  example a SOFOM ENR. Measure the suggestion's precision and recall against a lawyer-labelled
  applicability for each document. The target is recall ≥ 0.95: no applicable change suggested as
  `not_applicable`.
- **Product metrics.** Track the triage backlog, the median time to decision, and the share of
  suggestions overridden. A high override rate means the profile or the rules need work.
