// What waits for the signed-in person, built from data the pages already load. Pure, so it is tested.
import type { Assessment, ImpactAlert, Obligation, RemediationAction, Role } from "../api/client";
import { canUse } from "./model";
import { ACTS_ON } from "./useNavCounts";

export type InboxKind = "triage" | "review" | "overdue" | "verify" | "obligation";

export interface InboxRow {
  id: string;
  kind: InboxKind;
  title: string;
  detail: string;
  /** Oldest first: work waits in the order it arrived. Overdue actions come before everything else. */
  since: string;
  to: string;
  /** Set when this person may not do it (four-eyes): shown, so they know someone else must. */
  blockedReason?: string;
  mine?: boolean;
}

export interface InboxSection {
  kind: InboxKind;
  title: string;
  verb: string;
  rows: InboxRow[];
}

export interface InboxData {
  triage?: Assessment[];
  alerts?: ImpactAlert[];
  actions?: RemediationAction[];
  obligations?: Obligation[];
}

const SECTIONS: { kind: InboxKind; title: string; verb: string; role: Role }[] = [
  { kind: "overdue", title: "Overdue actions", verb: "Update", role: ACTS_ON.actions },
  { kind: "verify", title: "Implemented, waiting for verification", verb: "Verify", role: ACTS_ON.actions },
  { kind: "triage", title: "Does it apply to us?", verb: "Decide", role: ACTS_ON.triage },
  { kind: "review", title: "Suggested actions to review", verb: "Review", role: ACTS_ON.reviews },
  { kind: "obligation", title: "Obligations to confirm", verb: "Confirm", role: ACTS_ON.obligations },
];

const SUGGESTION: Record<string, string> = {
  applies: "suggested: applies",
  partially_applies: "suggested: partially applies",
  not_applicable: "suggested: not applicable",
};

export function buildInbox(role: Role, myName: string, data: InboxData): InboxSection[] {
  const rows: InboxRow[] = [];
  for (const a of data.triage ?? []) {
    rows.push({ id: a.id, kind: "triage", title: a.document_title, detail: `${a.document_source} · ${SUGGESTION[a.suggestion] ?? a.suggestion}`,
                since: a.created_at, to: "/triage" });
  }
  for (const al of data.alerts ?? []) {
    for (const it of al.items.filter((i) => i.approval_status === "pending")) {
      rows.push({ id: it.id, kind: "review", title: it.affected_name, detail: `${al.title} · ${it.severity}`,
                  since: al.created_at, to: "/reviews" });
    }
  }
  for (const x of data.actions ?? []) {
    const mine = x.owner === myName;
    if (x.flag === "overdue" && (x.status === "open" || x.status === "in_progress")) {
      rows.push({ id: x.id, kind: "overdue", title: x.title, detail: `due ${x.due_date} · ${x.owner ?? "no owner"}${x.department ? " · " + x.department : ""}`,
                  since: x.due_date ?? x.created_at, to: "/actions", mine });
    } else if (x.status === "implemented") {
      const own = mine || x.implemented_by === myName;
      rows.push({ id: x.id, kind: "verify", title: x.title, detail: `implemented by ${x.implemented_by ?? "?"}${x.evidence.length ? ` · ${x.evidence.length} evidence file(s)` : " · no evidence"}`,
                  since: x.implemented_at ?? x.created_at, to: "/actions", mine,
                  blockedReason: own ? "You own or implemented it: another person must verify." : undefined });
    }
  }
  for (const o of data.obligations ?? []) {
    rows.push({ id: o.id, kind: "obligation", title: o.span.length > 140 ? o.span.slice(0, 137) + "…" : o.span,
                detail: `${o.document_title ?? o.regulation_key ?? ""} · ${o.article_key}`, since: o.created_at,
                to: `/obligations?tab=proposed&q=${encodeURIComponent(o.article_key)}` });
  }
  return SECTIONS.filter((s) => canUse(role, s.role)).map((s) => ({
    kind: s.kind, title: s.title, verb: s.verb,
    rows: rows.filter((r) => r.kind === s.kind).sort((a, b) => a.since.localeCompare(b.since)),
  })).filter((s) => s.rows.length > 0);
}
