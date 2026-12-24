// One description of every destination, shared by all navigation variants: where it goes, which stage of the
// compliance chain it belongs to, who may use it, and which count tells the user that something waits there.
import type { LucideIcon } from "lucide-react";
import {
  LayoutDashboard, Inbox, Filter, Bell, ClipboardCheck, ListChecks, FileSignature, Scale, ShieldCheck,
  FileText, TrendingUp, Flame, MessageSquare, Play, Info, UserCog,
} from "lucide-react";
import type { Role } from "../api/client";

export type Group = "overview" | "monitor" | "assess" | "act" | "prove" | "tools" | "admin";
export type CountKey = "triage" | "reviews" | "actions" | "obligations" | "inbox";

export interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
  group: Group;
  /** One line that says what the user does there: the "scent" that tells them they are on the right path. */
  hint: string;
  minRole?: Role;
  count?: CountKey;
  /** Words a user might type in the command palette for this page. */
  keywords?: string;
}

export const GROUP_LABEL: Record<Group, string> = {
  overview: "Overview",
  monitor: "Monitor",
  assess: "Assess",
  act: "Act",
  prove: "Prove",
  tools: "Tools",
  admin: "Admin",
};

/** Ordered as the work flows: a publication arrives, is triaged, mapped, remediated and evidenced. */
export const NAV: NavItem[] = [
  { to: "/inbox", label: "My work", icon: Inbox, group: "overview", hint: "Everything waiting for you, oldest first", count: "inbox", keywords: "inbox tasks todo pending" },
  { to: "/", label: "Dashboard", icon: LayoutDashboard, group: "overview", hint: "Totals and what is late" },
  { to: "/documents", label: "Documents", icon: FileText, group: "monitor", hint: "Publications and the articles that changed", keywords: "regulations laws circulars diff changes" },
  { to: "/trends", label: "Trends", icon: TrendingUp, group: "monitor", hint: "Proposed rules and signals before they become law" },
  { to: "/triage", label: "Triage", icon: Filter, group: "assess", hint: "Decide whether a publication applies to us", count: "triage", minRole: "analyst", keywords: "applicability applies" },
  { to: "/alerts", label: "Impact alerts", icon: Bell, group: "assess", hint: "Changed articles mapped to contract clauses", keywords: "alerts impact contracts" },
  { to: "/reviews", label: "Review queue", icon: ClipboardCheck, group: "assess", hint: "Approve, modify or reject suggested actions", count: "reviews", keywords: "reviews approve reject" },
  { to: "/actions", label: "Actions", icon: ListChecks, group: "act", hint: "Owners, due dates, evidence, verification", count: "actions", keywords: "remediation tasks due evidence verify" },
  { to: "/addendum", label: "Draft addendum", icon: FileSignature, group: "act", hint: "Draft a contract addendum for an alert", minRole: "analyst", keywords: "contract draft" },
  { to: "/obligations", label: "Obligations", icon: Scale, group: "prove", hint: "What we must do, and the control that covers it", count: "obligations", keywords: "register controls coverage" },
  { to: "/audit", label: "Audit trail", icon: ShieldCheck, group: "prove", hint: "Every decision, who made it and when", keywords: "log history examiner" },
  { to: "/heatmap", label: "Risk heatmap", icon: Flame, group: "prove", hint: "Impact by department and change type" },
  { to: "/chat", label: "Ask the regulations", icon: MessageSquare, group: "tools", hint: "Answers that cite the article they come from", keywords: "chat question rag agent" },
  { to: "/pipeline", label: "Pipeline", icon: Play, group: "tools", hint: "Run ingestion, analysis and mapping by hand", minRole: "analyst", keywords: "ingest analyze map run" },
  { to: "/info", label: "About", icon: Info, group: "admin", hint: "How the system works", keywords: "info help" },
  { to: "/users", label: "Users", icon: UserCog, group: "admin", hint: "People, roles and keys", minRole: "admin", keywords: "people keys roles" },
];

const RANK: Record<Role, number> = { viewer: 0, analyst: 1, compliance_officer: 2, admin: 3 };

export function canUse(role: Role, minRole?: Role): boolean {
  return !minRole || RANK[role] >= RANK[minRole];
}

/** Destinations this role may use, in flow order. */
export function visibleItems(role: Role, items: NavItem[] = NAV): NavItem[] {
  return items.filter((i) => canUse(role, i.minRole));
}

/** Items grouped by stage, keeping flow order and dropping empty groups. */
export function grouped(items: NavItem[]): [Group, NavItem[]][] {
  const order = Object.keys(GROUP_LABEL) as Group[];
  return order.map((g) => [g, items.filter((i) => i.group === g)] as [Group, NavItem[]]).filter(([, xs]) => xs.length > 0);
}

/** The item whose route matches the path: "/" only matches exactly, others also match sub-paths. */
export function activeItem(pathname: string, items: NavItem[] = NAV): NavItem | undefined {
  return items.find((i) => (i.to === "/" ? pathname === "/" : pathname === i.to || pathname.startsWith(i.to + "/")));
}

/** Case- and accent-blind match of a query against a label and its keywords, all words required. */
export function matches(query: string, ...fields: (string | null | undefined)[]): boolean {
  const fold = (s: string) => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  const hay = fold(fields.filter(Boolean).join(" "));
  return fold(query).split(/\s+/).filter(Boolean).every((w) => hay.includes(w));
}
