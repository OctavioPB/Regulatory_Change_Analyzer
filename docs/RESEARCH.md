# Research: what a compliance analyst needs from this tool

- **Date:** 2026-12-10
- **Question:** Which three features would a compliance analyst need that the Regulatory Change
  Analyzer does not yet have?
- **Outcome:** three proposed decisions: [ADR-001](adr/ADR-001-applicability-triage.md),
  [ADR-002](adr/ADR-002-implementation-tracking.md) and [ADR-003](adr/ADR-003-obligations-register.md).
  It also found one prerequisite: named user identities (§4.2, done on 2026-12-21).

---

## 1. Method

1. **Desk research** on two kinds of source:
   - practitioner material: capability lists of regulatory change management (RCM) platforms and
     consultancy guidance on horizon scanning and applicability;
   - supervisory material: the FFIEC/OCC/FDIC guidance on compliance management systems and change
     management.

   I ran four web searches, covering RCM capabilities, US supervisory expectations, the CNBV
   *contralor normativo* role, and applicability or entity scoping. The sources are listed in §8.
2. **Code inspection** of what the app does today: the impact model, the review flow, the rules
   engine, the task integrations, auth, and the federal-law watcher. File references are in §4.
3. **Gap analysis.** I compared the expected capabilities with the current ones and kept the gaps
   that matter most to the analyst's daily work and to an examination.

No compliance analysts were interviewed. This is a desk study (see §7).

## 2. The analyst's job, as the sources describe it

The regulatory change lifecycle in the sources has six stages:

```
scan → triage (applicability) → impact assessment → decide → implement & evidence → report
```

1. **Scan.** Monitor official sources for new and changed rules.
2. **Triage.** Decide whether each change applies to the institution, and record why.
3. **Impact assessment.** Find the policies, controls, processes, contracts and business units it
   touches.
4. **Decide.** Approve the response.
5. **Implement and evidence.** Assign owners and due dates, track progress, and keep proof.
6. **Report.** Inform management and the board, and produce evidence for examiners.

## 3. Findings

### 3.1 RCM platforms converge on an obligations register linked to controls

- The platforms share a common core: monitoring and intake, triage and impact analysis, an
  **obligations register** with owners, due dates and accountability, and **control mapping** that
  links obligations to policies, risks and controls "so gaps show up before they become violations"
  ([SmartSuite](https://www.smartsuite.com/products/regulatory-change-management);
  [MetricStream](https://www.metricstream.com/apps/regulatory-change-management.htm);
  [Diligent](https://www.diligent.com/resources/blog/regulatory-change-management-software);
  [Riskonnect](https://riskonnect.com/en-gb/regulatory-compliance-software/)).
- Buyers weigh coverage, mapping depth, lifecycle automation, auditability and reporting, and
  integrations ([SmartSuite](https://www.smartsuite.com/blog/regulatory-change-management-software)).
- A single change ripples into obligations, policies, controls, systems, vendors, training and board
  materials
  ([SmartSuite](https://www.smartsuite.com/grc-foundation/regulatory-change-management-turning-change-into-action)).

### 3.2 Applicability is a separate, documented step

- Guidance separates *awareness* from *applicability*: not every change applies.
- A "no" should be recorded with its reason as carefully as a "yes" with its plan. The firm may later
  have to show why a change was judged applicable, partially applicable or not applicable
  ([SmartSuite](https://www.smartsuite.com/grc-foundation/regulatory-change-management-framework)).
- Practitioners recommend defining the regulatory footprint (entities, products, jurisdictions) so
  that scanning separates what must be **monitored** from what must be **actioned**. Scanning should
  rely on named official sources rather than newsletters
  ([KPMG](https://kpmg.com/us/en/capabilities-services/advisory-services/risk-and-compliance/financial-services-regulatory-compliance-risk/regulatory-change-management/horizon-scanning.html);
  [KPMG 2020](https://kpmg.com/cn/en/home/insights/2020/12/regulatory-change-management-enhancement-and-transformation.html);
  [Euronext](https://www.corporatesolutions.euronext.com/blog/regulatory-horizon-scanning/)).

### 3.3 Supervisors expect change to be managed through to implementation

- **Change management is a rating factor.** The FFIEC Uniform Interagency Consumer Compliance Rating
  System (2016) includes change management in board and management oversight. Examiners look for a
  structured, repeatable process
  ([Consumer Compliance Outlook 2019](https://consumercomplianceoutlook.org/2019/second-issue/promoting-effective-change-management);
  [2022](https://www.consumercomplianceoutlook.org/2022/third-issue/elements-of-a-strong-compliance-management-system-under-the-ffiec-compliance-rating-system)).
- **Corrective action and board reporting.** The FDIC lists, as part of a compliance management
  system, reporting compliance activities and findings to the board and ensuring that corrective
  actions are implemented in a timely fashion
  ([FDIC](https://www.fdic.gov/consumer-compliance-examination-manual/ii-3-compliance-management-system)).
- **The OCC booklet still applies.** The OCC's Compliance Management Systems booklet (Bulletin
  2018-18) remains in effect and lists change management among the oversight components
  ([OCC booklet](https://occ.gov/publications-and-resources/publications/comptrollers-handbook/files/compliance-mgmt-systems/pub-ch-compliance-management-systems.pdf);
  [Bulletin 2018-18](https://occ.gov/news-issuances/bulletins/2018/bulletin-2018-18.html)).

### 3.4 Mexico (not verified)

The search did not return the CNBV provisions on the *contralor normativo* or on an annual compliance
program. The obligations behind these features in Mexico should be confirmed in the current CUB
before any claim is made to a client (§7).

## 4. What the app does today

### 4.1 Capability map

| Lifecycle stage | Today | Where | Gap |
|---|---|---|---|
| Scan | CNBV and SEC feeds; weekly watcher of 21 federal financial laws (ED-11) | `src/ingestion/`, `services/mx_law_watcher.py` | No state laws; no CNBV rulebook (CUB) watcher |
| Triage (applicability) | **None.** Every analysed document is mapped | `impact_service.map_all_pending` | **ADR-001** |
| Impact assessment | Article-level diff (16/16 on real SEC and DOF amendments); rules R001–R008 plus clause similarity; mapping to contracts | `src/nlp/`, `src/mapping/` | Maps to contracts only, not to controls or policies (**ADR-003**) |
| Decide | Approve / modify / reject per impact item, audited | `ImpactItem.approval_status` | Not attributed to a person (§4.2) |
| Implement & evidence | One-way push to Jira/Asana | `task_service.push_alert_tasks` | No owner, due date, status or evidence; deadlines in transitorios are dropped (**ADR-002**) |
| Report | Heatmap, dashboard, PDF/XLSX exports, audit log | `heatmap_service`, `export_service` | No board-level implementation report (**ADR-002**); no obligation coverage report (**ADR-003**) |
| Ask / draft | RAG chat with validated citations; research agent; addendum drafting with reviewer | `services/rag_service.py`, `src/agents/` | — |

### 4.2 Prerequisite found: named users

- **No identity.** Authentication maps an `X-API-Key` header to a **role**
  (`src/auth/dependencies.py`). There is no user identity, so `ImpactItem` reviews record notes and a
  time but **no reviewer**.
- **Wrong claim in the business case.** `planning/Business.md` says that "every decision is
  attributed to the reviewer by name and timestamped". That is not true today.
- **All three features need it.** They rely on `decided_by`, owners and four-eyes verification.
  Identity must come first, either one key per person or SSO. Otherwise the audit trail cannot
  answer "who decided".

> **Status (2026-12-21): done.** Personal keys for named users (`users` table, digest only). Each
> review records `reviewed_by` and the audit log records the reviewer's email. Service keys from
> `API_KEYS` can no longer sign decisions. SSO is not implemented. The claim in `planning/Business.md`
> is now true.

## 5. The three features

| # | Feature | Gap it closes | Evidence | Effort |
|---|---|---|---|---|
| 1 | [Applicability triage against an institution profile](adr/ADR-001-applicability-triage.md) | Noise (all 21 laws and SEC rules reach a SOFOM); no record of a "no" | §3.2 | Low: reuses rules R001–R008 and the review flow |
| 2 | [Implementation tracking: owners, due dates, evidence, calendar](adr/ADR-002-implementation-tracking.md) | The loop ends at "approved"; deadlines are lost | §3.3, §3.1 | Medium: tables, deadline extraction from transitorios, calendar, reminders |
| 3 | [Obligations register linked to controls, policies and contracts](adr/ADR-003-obligations-register.md) | No inventory of standing obligations; no control coverage | §3.1 | High: extraction with grounding check, control catalogue, lineage |

## 6. Prioritisation

**Order: identity prerequisite → 1 → 2 → 3.**

- **Applicability first.** It reduces the volume every later step handles, and it is cheap.
- **Implementation tracking second.** It closes the loop examiners rate, and it fixes a known gap:
  dropped entry-into-force dates.
- **Obligations register last.** It has the most long-term value but depends on the institution's
  control catalogue. Applicability (which laws to extract from) and tracking (control gaps become
  actions) make it cheaper and more useful.

## 7. Limits and open questions

- **Source bias.** Most RCM sources are vendor or consultancy material. They are useful as a
  capability checklist, not as an independent evaluation.
- **Jurisdiction.** The supervisory sources are US examination guidance. The Mexican equivalents
  (CNBV CUB: contralor normativo, compliance function and annual program) were **not verified**.
- **No user research.** No analysts were interviewed. Before building, validate the three ADRs with
  2–3 practising compliance analysts or contralores normativos: triage volume, how they track
  implementation today, and whether they keep an obligations inventory.
- **No measurements yet.** Each ADR names its eval and product metrics; none has been run.

## 8. Earlier research in this project

These were documented where they were used:

| Topic | Result | Where |
|---|---|---|
| Real datasets and cases for evaluation | CUAD, LEDGAR, LegalBench-RAG, ObliQA/RIRAG, MexRegQA, MultiEURLEX; eCFR and Federal Register; DOF via Diputados; LIBOR→SOFR and TIIE cases | [evals/README.md](../evals/README.md) |
| Change detection on real amendments | 7 SEC and 5 DOF cases; 4 + 4 app fixes; 16/16 | [evals/README.md](../evals/README.md), [KNOWLEDGE_LEARNED.md §1.6, §4.5–4.8](KNOWLEDGE_LEARNED.md) |
| Lessons from Legal_AI_Assistant | Grounding, code-loaded briefs, bge-m3, calibration | [KNOWLEDGE_LEARNED.md §6](KNOWLEDGE_LEARNED.md) |
| Mexican law sources | Diputados index and update feed usable (no robots.txt restriction); Orden Jurídico Nacional unreachable; SCJN legislation site answers 403 | [ENGINEERING.md ED-11](ENGINEERING.md), [KNOWLEDGE_LEARNED.md §7](KNOWLEDGE_LEARNED.md) |

## 9. Sources

**Regulatory change management practice**
- [SmartSuite – Regulatory change management](https://www.smartsuite.com/products/regulatory-change-management)
- [SmartSuite – RCM software](https://www.smartsuite.com/blog/regulatory-change-management-software)
- [SmartSuite – RCM framework](https://www.smartsuite.com/grc-foundation/regulatory-change-management-framework)
- [SmartSuite – Turning change into action](https://www.smartsuite.com/grc-foundation/regulatory-change-management-turning-change-into-action)
- [MetricStream – Regulatory change management](https://www.metricstream.com/apps/regulatory-change-management.htm)
- [Diligent – RCM software](https://www.diligent.com/resources/blog/regulatory-change-management-software)
- [Riskonnect – Regulatory compliance software](https://riskonnect.com/en-gb/regulatory-compliance-software/)
- [Resolver](https://www.resolver.com/legal-intake-software)
- [Guideflow – RCM software](https://www.guideflow.com/blog/regulatory-change-management-software)
- [KPMG – Horizon scanning](https://kpmg.com/us/en/capabilities-services/advisory-services/risk-and-compliance/financial-services-regulatory-compliance-risk/regulatory-change-management/horizon-scanning.html)
- [KPMG – RCM enhancement and transformation (2020)](https://kpmg.com/cn/en/home/insights/2020/12/regulatory-change-management-enhancement-and-transformation.html)
- [Euronext – Regulatory horizon scanning](https://www.corporatesolutions.euronext.com/blog/regulatory-horizon-scanning/)

**Supervisory guidance (US)**
- [OCC – Compliance Management Systems booklet](https://occ.gov/publications-and-resources/publications/comptrollers-handbook/files/compliance-mgmt-systems/pub-ch-compliance-management-systems.pdf)
- [OCC Bulletin 2018-18](https://occ.gov/news-issuances/bulletins/2018/bulletin-2018-18.html)
- [FDIC – Compliance Management System](https://www.fdic.gov/consumer-compliance-examination-manual/ii-3-compliance-management-system)
- [Consumer Compliance Outlook – Promoting effective change management (2019)](https://consumercomplianceoutlook.org/2019/second-issue/promoting-effective-change-management)
- [Consumer Compliance Outlook – Elements of a strong CMS (2022)](https://www.consumercomplianceoutlook.org/2022/third-issue/elements-of-a-strong-compliance-management-system-under-the-ffiec-compliance-rating-system)

**Datasets referenced by ADR-003**
- [RIRAG / ObliQA](https://arxiv.org/abs/2409.05677v2)
