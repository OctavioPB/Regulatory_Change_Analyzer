// What the command palette shows for a query. Pure, so it is tested.
import type { Obligation, RegulatoryDocument, RemediationAction } from "../api/client";
import { matches, type NavItem } from "./model";

export interface PaletteResult {
  id: string;
  section: "Pages" | "Documents" | "Obligations" | "Actions";
  label: string;
  detail: string;
  to: string;
}

export interface PaletteRecords {
  documents?: RegulatoryDocument[];
  obligations?: Obligation[];
  actions?: RemediationAction[];
}

const PER_SECTION = 5;

export function paletteResults(query: string, pages: NavItem[], records: PaletteRecords): PaletteResult[] {
  const q = query.trim();
  const pageHits = pages
    .filter((p) => !q || matches(q, p.label, p.hint, p.keywords))
    .map((p): PaletteResult => ({ id: `page:${p.to}`, section: "Pages", label: p.label, detail: p.hint, to: p.to }));
  if (q.length < 2) return pageHits;   // records only once the query says something

  const docs = (records.documents ?? []).filter((d) => !d.is_baseline && matches(q, d.title, d.source, d.external_id))
    .slice(0, PER_SECTION)
    .map((d): PaletteResult => ({ id: `doc:${d.id}`, section: "Documents", label: d.title, detail: `${d.source} · ${d.publication_date.slice(0, 10)}`,
                                  to: `/documents?doc=${d.id}` }));
  const obls = (records.obligations ?? []).filter((o) => matches(q, o.span, o.subject, o.action, o.article_key, o.document_title))
    .slice(0, PER_SECTION)
    .map((o): PaletteResult => ({ id: `obl:${o.id}`, section: "Obligations", label: o.action || o.span, detail: `${o.article_key} · ${o.status}`,
                                  to: `/obligations?tab=${o.status === "proposed" ? "proposed" : "register"}&q=${encodeURIComponent(o.article_key)}` }));
  const acts = (records.actions ?? []).filter((a) => matches(q, a.title, a.owner, a.department, a.alert_title))
    .slice(0, PER_SECTION)
    .map((a): PaletteResult => ({ id: `act:${a.id}`, section: "Actions", label: a.title,
                                  detail: `${a.status.replace("_", " ")}${a.owner ? " · " + a.owner : ""}${a.due_date ? " · due " + a.due_date : ""}`, to: "/actions" }));
  return [...pageHits.slice(0, PER_SECTION), ...docs, ...obls, ...acts];
}
