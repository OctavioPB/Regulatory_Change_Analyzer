import { describe, expect, it } from "vitest";
import type { Assessment, ImpactAlert, Obligation, RegulatoryDocument, RemediationAction } from "../api/client";
import { NAV, activeItem, grouped, matches, visibleItems } from "./model";
import { countsFor } from "./useNavCounts";
import { buildInbox } from "./inbox";
import { paletteResults } from "./palette";
import { HUBS, hubOf } from "./HubNav";
import { MENUS } from "./MenuNav";

const routes = (role: Parameters<typeof visibleItems>[0]) => visibleItems(role).map((i) => i.to);

describe("navigation model", () => {
  it("hides pages a role cannot use", () => {
    expect(routes("viewer")).not.toContain("/triage");
    expect(routes("viewer")).not.toContain("/pipeline");
    expect(routes("analyst")).toContain("/triage");
    expect(routes("compliance_officer")).not.toContain("/users");
    expect(routes("admin")).toContain("/users");
  });

  it("keeps flow order inside groups and drops empty groups", () => {
    const g = grouped(visibleItems("viewer"));
    expect(g.map(([k]) => k)).toEqual(["overview", "monitor", "assess", "act", "prove", "tools", "admin"]);
    expect(g.find(([k]) => k === "act")?.[1].map((i) => i.to)).toEqual(["/actions"]);   // a viewer cannot draft
    expect(g.find(([k]) => k === "assess")?.[1].map((i) => i.to)).toEqual(["/alerts", "/reviews"]);
  });

  it("matches / exactly and other routes by prefix", () => {
    expect(activeItem("/")?.to).toBe("/");
    expect(activeItem("/actions")?.to).toBe("/actions");
    expect(activeItem("/nowhere")).toBeUndefined();
  });

  it("matches queries ignoring case and accents, all words required", () => {
    expect(matches("ley credito", "Ley de Instituciones de Crédito")).toBe(true);
    expect(matches("ley banxico", "Ley de Instituciones de Crédito")).toBe(false);
  });

  it("every route appears in exactly one hub (B) and at most one menu (C)", () => {
    const pages = NAV.map((i) => i.to).filter((r) => !["/pipeline", "/users", "/info"].includes(r));
    for (const r of pages) expect(HUBS.filter((h) => h.routes.includes(r))).toHaveLength(1);
    for (const r of NAV.map((i) => i.to)) expect(MENUS.filter((m) => m.routes.includes(r)).length).toBeLessThanOrEqual(1);
    expect(hubOf("/actions")?.id).toBe("remediate");
  });
});

describe("counts", () => {
  const raw = { triage: 1, reviews: 10, actions: 2, overdue: 1, obligations: 3 };
  it("shows a viewer nothing to act on", () => {
    expect(countsFor("viewer", raw)).toEqual({ inbox: 0 });
  });
  it("gives reviews only to compliance officers", () => {
    expect(countsFor("analyst", raw)).toEqual({ triage: 1, actions: 2, obligations: 3, inbox: 6, overdue: 1 });
    expect(countsFor("compliance_officer", raw).inbox).toBe(16);
  });
});

const action = (p: Partial<RemediationAction>): RemediationAction => ({
  id: "x", impact_item_id: null, control_id: null, obligation_id: null, alert_id: null, alert_title: null, severity: null,
  title: "t", description: null, owner_id: null, owner: null, department: null, due_date: null, due_date_source: "manual",
  due_date_quote: null, due_date_confirmed: false, due_date_confirmed_by: null, status: "open", status_note: null, flag: null,
  implemented_by: null, implemented_at: null, verified_by: null, verified_at: null, split_from_id: null, external_ref: null,
  external_url: null, external_status: null, created_by: null, created_at: "2026-12-01T00:00:00Z", evidence: [], ...p,
});

describe("inbox", () => {
  const data = {
    triage: [{ id: "t1", document_title: "SEC T+1", document_source: "SEC", suggestion: "not_applicable", created_at: "2026-12-20T00:00:00Z" } as Assessment],
    alerts: [{ id: "a1", title: "Circular 15/2025", created_at: "2026-12-10T00:00:00Z", document_id: "d", is_read: true,
               items: [{ id: "i1", affected_name: "Contrato", severity: "high", approval_status: "pending" },
                       { id: "i2", affected_name: "Otro", severity: "high", approval_status: "approved" }] } as ImpactAlert],
    actions: [
      action({ id: "late", flag: "overdue", due_date: "2026-12-21", owner: "Luis Gómez" }),
      action({ id: "done-by-me", status: "implemented", implemented_by: "Luis Gómez", implemented_at: "2026-12-22T00:00:00Z" }),
      action({ id: "fine", status: "in_progress" }),
    ],
    obligations: [{ id: "o1", span: "deberá anexarse fotocopia", article_key: "artículo 48 bis 1", document_title: "LIC", created_at: "2026-12-23T00:00:00Z" } as Obligation],
  };

  it("puts overdue first and leaves out work that is not waiting", () => {
    const s = buildInbox("compliance_officer", "Marta Ruiz", data);
    expect(s.map((x) => x.kind)).toEqual(["overdue", "verify", "triage", "review", "obligation"]);
    expect(s.flatMap((x) => x.rows.map((r) => r.id))).not.toContain("fine");
    expect(s.find((x) => x.kind === "review")?.rows.map((r) => r.id)).toEqual(["i1"]);
  });

  it("shows an implementer their own action as blocked by four-eyes", () => {
    const verify = buildInbox("analyst", "Luis Gómez", data).find((x) => x.kind === "verify");
    expect(verify?.rows[0].blockedReason).toMatch(/another person/);
    expect(buildInbox("compliance_officer", "Marta Ruiz", data).find((x) => x.kind === "verify")?.rows[0].blockedReason).toBeUndefined();
  });

  it("gives an analyst no review section and a viewer nothing", () => {
    expect(buildInbox("analyst", "Luis Gómez", data).map((x) => x.kind)).not.toContain("review");
    expect(buildInbox("viewer", "Sofía Reyes", data)).toEqual([]);
  });

  it("links an obligation to its tab and article", () => {
    const o = buildInbox("analyst", "Luis Gómez", data).find((x) => x.kind === "obligation");
    expect(o?.rows[0].to).toBe("/obligations?tab=proposed&q=art%C3%ADculo%2048%20bis%201");
  });
});

describe("command palette", () => {
  const pages = visibleItems("analyst");
  const documents = [
    { id: "d1", title: "Ley de Instituciones de Crédito — texto vigente", source: "DOF", external_id: "x", publication_date: "2024-01-24T00:00:00Z" },
    { id: "d0", title: "Ley de Instituciones de Crédito — antes de la reforma", source: "DOF", external_id: "y", publication_date: "2023-01-01T00:00:00Z", is_baseline: true },
  ] as RegulatoryDocument[];

  it("lists every page with no query, and no records", () => {
    const r = paletteResults("", pages, { documents });
    expect(r.every((x) => x.section === "Pages")).toBe(true);
    expect(r).toHaveLength(pages.length);
  });

  it("finds pages by keyword and documents by title, skipping previous versions", () => {
    expect(paletteResults("remediation", pages, {})[0].to).toBe("/actions");
    const r = paletteResults("credito", pages, { documents });
    expect(r.filter((x) => x.section === "Documents").map((x) => x.to)).toEqual(["/documents?doc=d1"]);
  });
});

import { TASKS, STUDY_VARIANTS, firstCorrect, nextStep, summarize, toCsv, variantOrder, type StudyRecord } from "./study";

describe("combined variant", () => {
  it("puts My work first in the flow", () => {
    expect(visibleItems("analyst")[0].to).toBe("/inbox");
  });
});

describe("navigation study", () => {
  const rec = (p: Partial<StudyRecord>): StudyRecord => ({ participant: 1, position: 1, variant: "current", task: 1, seconds: 10,
    firstRoute: "/actions", firstCorrect: true, routeChanges: 1, outcome: "done", at: "2026-12-24T00:00:00Z", ...p });

  it("rotates the variant order so each variant comes first for someone", () => {
    const firsts = [1, 2, 3, 4, 5].map((p) => variantOrder(p)[0]);
    expect(new Set(firsts).size).toBe(STUDY_VARIANTS.length);
    expect(variantOrder(6)).toEqual(variantOrder(1));
    for (const p of [1, 2, 3, 4, 5]) expect([...variantOrder(p)].sort()).toEqual([...STUDY_VARIANTS].sort());
  });

  it("walks every task of a variant before the next variant, then stops", () => {
    expect(nextStep([], 2)).toMatchObject({ variant: "a", position: 1, task: { id: 1 } });
    const all = variantOrder(1).flatMap((v, i) => TASKS.map((t) => rec({ variant: v, task: t.id, position: i + 1 })));
    expect(nextStep(all.slice(0, 4), 1)).toMatchObject({ variant: "a", task: { id: 1 } });
    expect(nextStep(all, 1)).toBeNull();
  });

  it("judges the first destination by its path only", () => {
    expect(firstCorrect(TASKS[2], "/obligations?tab=register&q=48")).toBe(true);
    expect(firstCorrect(TASKS[2], "/")).toBe(false);
    expect(firstCorrect(TASKS[0], null)).toBe(false);
  });

  it("summarises with counts and the median of completed tasks only", () => {
    const s = summarize([rec({ seconds: 10 }), rec({ seconds: 30 }), rec({ seconds: 99, outcome: "gave_up", firstCorrect: false })])
      .find((x) => x.variant === "current");
    expect(s).toMatchObject({ tasks: 3, done: 2, firstRight: 2, medianSeconds: 20, participants: 1 });
  });

  it("writes CSV with quoted cells where needed", () => {
    const csv = toCsv([rec({ firstRoute: "/obligations?tab=a,b" })]);
    expect(csv.split("\n")[0]).toBe("participant,position,variant,task,seconds,firstRoute,firstCorrect,routeChanges,outcome,at");
    expect(csv).toContain('"/obligations?tab=a,b"');
  });
});
