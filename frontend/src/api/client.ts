import { authFetch } from "./auth";

const BASE = "/api/v1";

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers);
  // FormData sets its own multipart boundary: never override it with JSON
  if (options.body && !(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const res = await authFetch(`${BASE}${path}`, { ...options, headers });
  if (!res.ok) {
    const body = await res.text();
    throw new Error(`${res.status} ${res.statusText}: ${body}`);
  }
  return res.json() as Promise<T>;
}

/** Fetch a file with the caller's key and hand it to the browser as a download. */
async function download(path: string, filename: string): Promise<void> {
  const res = await authFetch(`${BASE}${path}`);
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}: ${await res.text()}`);
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  pages: number;
}

// ── Types ─────────────────────────────────────────────────────────────────────

export type Severity = "high" | "medium" | "low";
export type DocType =
  | "proposed_rule"
  | "no_action_letter"
  | "interim_rule"
  | "final_rule"
  | "guidance"
  | "other";

export interface TrendSignal {
  id: string;
  document_id: string;
  doc_type: DocType;
  domain: string;
  signal_strength: number;
  horizon_months: number;
  predicted_effective_date: string | null;
  key_themes: string[];
  confidence_score: number;
  extracted_at: string;
}

export interface DomainForecast {
  domain: string;
  signal_count: number;
  avg_strength: number;
  avg_confidence: number;
  avg_horizon_months: number;
}

export interface TrendStats {
  total_signals: number;
  by_doc_type: Record<string, number>;
  top_domain: string | null;
}

export interface DepartmentSummary {
  department: string;
  total: number;
  high: number;
  medium: number;
  low: number;
  recent_30d: number;
  churn_score: number;
}

export interface MatrixCell {
  department: string;
  change_type: string;
  count: number;
  severity_score: number;
}

export interface MonthlyPoint {
  department: string;
  month: string;
  count: number;
}

export interface AddendumMeta {
  contract_name: string;
  doc_title: string;
}

export interface ChatCitation {
  type: "regulation" | "contract";
  ref_id: number;
  title: string;
  source: string;
  article_ref: string;
  excerpt: string;
  publication_date: string | null;
}
export type ApprovalStatus = "pending" | "approved" | "modified" | "rejected";
export type ChangeType =
  | "new_requirement"
  | "limit_modification"
  | "repeal"
  | "clarification"
  | "deadline"
  | "other";

export interface ImpactItem {
  id: string;
  impact_type: string;
  affected_name: string;
  affected_ref: string | null;
  severity: Severity;
  suggestion: string;
  approval_status: ApprovalStatus;
  reviewer_notes: string | null;
  reviewed_at: string | null;
  reviewed_by: string | null;
}

export interface ImpactAlert {
  id: string;
  document_id: string;
  title: string;
  is_read: boolean;
  created_at: string;
  items: ImpactItem[];
}

export interface RegulatoryDocument {
  id: string;
  source: string;
  external_id: string;
  title: string;
  url: string | null;
  publication_date: string;
  fetched_at: string;
  /** Reference version that a later one is compared with: not a publication to act on. */
  is_baseline?: boolean;
}

export interface RegulatoryChange {
  id: string;
  document_id: string;
  article_ref: string | null;
  change_type: ChangeType;
  summary: string;
  old_text: string | null;
  new_text: string | null;
  created_at: string;
}

export interface AuditEntry {
  id: string;
  actor: string;
  action: string;
  entity_type: string | null;
  entity_id: string | null;
  detail: string | null;
  created_at: string;
}

export type Role = "viewer" | "analyst" | "compliance_officer" | "admin";

/** Who is signed in. kind "dev" = auth disabled on the server; "service" = a key without a person. */
export interface Me {
  name: string;
  email: string | null;
  role: Role;
  kind: "user" | "service" | "dev";
  auth_enabled: boolean;
}

export interface User {
  id: string;
  name: string;
  email: string;
  role: Role;
  is_active: boolean;
  key_prefix: string;
  created_at: string;
}

/** Returned only by create and rotate-key: the key is shown once and never stored in clear. */
export interface UserWithKey extends User {
  api_key: string;
}

export interface DashboardStats {
  triage?: { pending: number };
  actions?: { open: number; due_soon: number; overdue: number; awaiting_verification: number };
  documents: { total: number; by_source: Record<string, number> };
  changes: { total: number; by_type: Record<string, number> };
  alerts: { total: number; unread: number };
  impact_items: {
    total: number;
    by_severity: Record<string, number>;
    pending_review: number;
  };
}

// ── Applicability triage (ADR-001) ──────────────────────────────────────────

export type Applicability = "applies" | "partially_applies" | "not_applicable";
export type TriageDecision = "pending" | Applicability;

export interface InstitutionProfile {
  id?: string;
  name: string;
  entity_types: string[];
  jurisdictions: string[];
  licences: string[];
  products: string[];
  rule_ids: string[];
  version?: number;
  updated_by?: string | null;
  updated_at?: string;
}

export interface ProfileOptions {
  entity_types: string[];
  jurisdictions: string[];
  rules: { id: string; description: string }[];
}

export interface Assessment {
  id: string;
  document_id: string;
  document_title: string;
  document_source: string;
  document_url: string | null;
  publication_date: string | null;
  suggestion: Applicability;
  reasons: { kind: string; detail: string }[];
  profile_version: number | null;
  decision: TriageDecision;
  rationale: string | null;
  scope_note: string | null;
  decided_by: string | null;
  decided_at: string | null;
  created_at: string;
}

export interface TriageStats {
  pending: number;
  by_decision: Record<TriageDecision, number>;
  decided_by_people: number;
  median_hours_to_decision: number | null;
  override_share: number | null;
}

// ── Remediation actions (ADR-002) ───────────────────────────────────────────

export type ActionStatus = "open" | "in_progress" | "implemented" | "verified" | "cancelled";

export interface Evidence {
  id: string;
  filename: string;
  content_type: string | null;
  size: number;
  sha256: string;
  note: string | null;
  uploaded_by: string | null;
  uploaded_at: string;
}

export interface RemediationAction {
  id: string;
  impact_item_id: string | null;
  control_id: string | null;
  obligation_id: string | null;
  alert_id: string | null;
  alert_title: string | null;
  severity: Severity | null;
  title: string;
  description: string | null;
  owner_id: string | null;
  owner: string | null;
  department: string | null;
  due_date: string | null;
  due_date_source: "entry_into_force" | "transitory" | "regulator_deadline" | "manual";
  due_date_quote: string | null;
  due_date_confirmed: boolean;
  due_date_confirmed_by: string | null;
  status: ActionStatus;
  status_note: string | null;
  flag: "due_soon" | "overdue" | null;
  implemented_by: string | null;
  implemented_at: string | null;
  verified_by: string | null;
  verified_at: string | null;
  split_from_id: string | null;
  external_ref: string | null;
  external_url: string | null;
  external_status: string | null;
  created_by: string | null;
  created_at: string;
  evidence: Evidence[];
}

export interface ActionStats {
  by_status: Record<ActionStatus, number>;
  overdue_by_department: Record<string, number>;
  due_soon: number;
  median_days_approval_to_verified: number | null;
  verified_with_evidence_share: number | null;
  unconfirmed_due_dates: number;
}

export interface ActionPatch {
  title?: string;
  description?: string;
  owner_id?: string;
  clear_owner?: boolean;
  department?: string;
  due_date?: string;
  confirm_due_date?: boolean;
  rationale?: string;
}

// ── Obligations register (ADR-003) ──────────────────────────────────────────

export type ObligationStatus = "proposed" | "active" | "rejected" | "superseded";

export interface ObligationLink {
  id: string;
  kind: "control" | "policy" | "clause";
  control_id: string | null;
  control_name: string | null;
  clause_id: string | null;
  reference: string | null;
  carried: boolean;
  created_by: string | null;
}

export interface Obligation {
  id: string;
  document_id: string;
  document_title: string | null;
  document_url: string | null;
  regulation_key: string | null;
  article_key: string;
  sentence: string;
  span: string;
  kind: "obligation" | "prohibition";
  subject: string;
  action: string;
  condition: string | null;
  deadline: string | null;
  status: ObligationStatus;
  previous_id: string | null;
  model: string | null;
  edited: boolean;
  reviewed_by: string | null;
  reviewed_at: string | null;
  review_note: string | null;
  superseded_at: string | null;
  created_at: string;
  links: ObligationLink[];
}

export interface Control {
  id: string;
  external_id: string | null;
  name: string;
  description: string | null;
  owner: string | null;
  department: string | null;
  frequency: string | null;
  review_required: boolean;
  review_reason: string | null;
  obligations: number;
}

export interface Coverage {
  active: number;
  with_control: number;
  without_control: number;
  coverage: number | null;
  proposed: number;
  controls_to_review: number;
  by_regulation: { regulation: string; active: number; with_control: number }[];
}

export interface ExtractionRun {
  id: string;
  document_id: string;
  status: "running" | "done" | "failed";
  articles: number;
  candidates: number;
  structured: number;
  not_obligation: number;
  discarded: number;
  regenerations: number;
  tokens: number;
  model: string | null;
  requested_by: string | null;
  error: string | null;
  started_at: string;
  finished_at: string | null;
}

// ── API calls ─────────────────────────────────────────────────────────────────

export const api = {
  stats: () => request<DashboardStats>("/dashboard/stats"),

  alerts: {
    list: (unreadOnly = false) =>
      request<Page<ImpactAlert>>(`/alerts/?unread_only=${unreadOnly}`).then((p) => p.items),
    get: (id: string) => request<ImpactAlert>(`/alerts/${id}`),
    review: (alertId: string, itemId: string, status: ApprovalStatus, notes?: string) =>
      request<{ detail: string; status: string }>(
        `/alerts/${alertId}/items/${itemId}/review`,
        {
          method: "POST",
          body: JSON.stringify({ status, reviewer_notes: notes ?? null }),
        }
      ),
  },

  applicability: {
    options: () => request<ProfileOptions>("/applicability/options"),
    profile: () => request<InstitutionProfile | null>("/applicability/profile"),
    saveProfile: (p: InstitutionProfile) =>
      request<InstitutionProfile>("/applicability/profile", { method: "PUT", body: JSON.stringify(p) }),
    list: (decision: TriageDecision = "pending", page = 1) =>
      request<Page<Assessment>>(`/applicability/?decision=${decision}&page=${page}&page_size=50`),
    stats: () => request<TriageStats>("/applicability/stats"),
    decide: (id: string, decision: Applicability, rationale?: string, scopeNote?: string) =>
      request<Assessment>(`/applicability/${id}/decide`, {
        method: "POST",
        body: JSON.stringify({ decision, rationale: rationale || null, scope_note: scopeNote || null }),
      }),
    batch: (ids: string[], decision: Applicability, rationale?: string, scopeNote?: string) =>
      request<{ decided: number; to_map: number }>("/applicability/batch", {
        method: "POST",
        body: JSON.stringify({ ids, decision, rationale: rationale || null, scope_note: scopeNote || null }),
      }),
    reopen: (id: string, rationale: string) =>
      request<Assessment>(`/applicability/${id}/reopen`, { method: "POST", body: JSON.stringify({ rationale }) }),
  },

  actions: {
    list: (status: ActionStatus | "active" = "active") =>
      request<Page<RemediationAction>>(`/actions/?status=${status}&page_size=200`).then((p) => p.items),
    calendar: (start?: string, end?: string) => {
      const qs = new URLSearchParams();
      if (start) qs.set("start", start);
      if (end) qs.set("end", end);
      return request<RemediationAction[]>(`/actions/calendar?${qs}`);
    },
    stats: () => request<ActionStats>("/actions/stats"),
    owners: () => request<{ id: string; name: string }[]>("/actions/owners"),
    update: (id: string, body: ActionPatch) =>
      request<RemediationAction>(`/actions/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
    split: (id: string, titles: string[]) =>
      request<RemediationAction[]>(`/actions/${id}/split`, { method: "POST", body: JSON.stringify({ titles }) }),
    setStatus: (id: string, status: ActionStatus, note?: string) =>
      request<RemediationAction>(`/actions/${id}/status`, {
        method: "POST",
        body: JSON.stringify({ status, note: note || null }),
      }),
    uploadEvidence: (id: string, file: File, note?: string) => {
      const form = new FormData();
      form.append("file", file);
      if (note) form.append("note", note);
      return request<RemediationAction>(`/actions/${id}/evidence`, { method: "POST", body: form });
    },
    downloadEvidence: (id: string, ev: Evidence) => download(`/actions/${id}/evidence/${ev.id}`, ev.filename),
    push: (id: string) => request<RemediationAction>(`/actions/${id}/push`, { method: "POST" }),
    backfill: () => request<{ created: number }>("/actions/backfill", { method: "POST" }),
    exportBoard: (format: "xlsx" | "pdf") => download(`/actions/export?format=${format}`, `remediation-board.${format}`),
  },

  obligations: {
    list: (status: ObligationStatus = "active", opts: { q?: string; withoutControl?: boolean } = {}) => {
      const qs = new URLSearchParams({ status, page_size: "200" });
      if (opts.q) qs.set("q", opts.q);
      if (opts.withoutControl) qs.set("without_control", "true");
      return request<Page<Obligation>>(`/obligations/?${qs}`);
    },
    coverage: () => request<Coverage>("/obligations/coverage"),
    exposure: () => request<Record<string, string | boolean | null>[]>("/obligations/exposure"),
    runs: () => request<ExtractionRun[]>("/obligations/runs"),
    extract: (documentId: string, articles?: string[]) =>
      request<ExtractionRun>(`/obligations/extract/${documentId}`, {
        method: "POST",
        body: JSON.stringify(articles && articles.length ? { articles } : {}),
      }),
    confirm: (id: string, edits: Partial<Pick<Obligation, "subject" | "action" | "condition" | "deadline">>, note?: string) =>
      request<Obligation>(`/obligations/${id}/confirm`, { method: "POST", body: JSON.stringify({ ...edits, note: note || null }) }),
    reject: (id: string, reason: string) =>
      request<Obligation>(`/obligations/${id}/reject`, { method: "POST", body: JSON.stringify({ reason }) }),
    link: (id: string, body: { kind: "control" | "policy"; control_id?: string; reference?: string }) =>
      request<Obligation>(`/obligations/${id}/links`, { method: "POST", body: JSON.stringify(body) }),
    unlink: (id: string, linkId: string) => request<Obligation>(`/obligations/${id}/links/${linkId}`, { method: "DELETE" }),
    controls: (reviewOnly = false) => request<Control[]>(`/obligations/controls?review_only=${reviewOnly}`),
    importControls: (file: File) => {
      const form = new FormData();
      form.append("file", file);
      return request<{ rows: number; created: number; updated: number }>("/obligations/controls/import", { method: "POST", body: form });
    },
    controlReviewed: (id: string, note: string) =>
      request<Control>(`/obligations/controls/${id}/reviewed`, { method: "POST", body: JSON.stringify({ note }) }),
    exportRegister: () => download("/obligations/export", "obligations-register.xlsx"),
  },

  documents: {
    list: (source?: string) =>
      request<Page<RegulatoryDocument>>(
        source ? `/documents/?source=${encodeURIComponent(source)}` : "/documents/"
      ).then((p) => p.items),
    get: (id: string) => request<RegulatoryDocument>(`/documents/${id}`),
    changes: (id: string) => request<RegulatoryChange[]>(`/documents/${id}/changes`),
    analyze: (id: string) =>
      request<{ detail: string }>(`/documents/${id}/analyze`, { method: "POST" }),
  },

  ingestion: {
    sources: () => request<{ sources: string[] }>("/ingest/sources"),
    trigger: (source: string) =>
      request<{ detail: string }>(`/ingest/${source}`, { method: "POST" }),
    triggerAll: () =>
      request<{ detail: string }>("/ingest/", { method: "POST" }),
  },

  pipeline: {
    seedContracts: () =>
      request<{ detail: string; skipped: number }>("/contracts/seed", { method: "POST" }),
    ingest: (source?: string) =>
      source
        ? request<{ detail: string }>(`/ingest/${source}`, { method: "POST" })
        : request<{ detail: string }>("/ingest/", { method: "POST" }),
    analyze: () =>
      request<{ detail: string }>("/ingest/analyze", { method: "POST" }),
    mapImpacts: () =>
      request<{ detail: string }>("/ingest/map", { method: "POST" }),
  },

  chat: {
    stream: (query: string): Promise<Response> =>
      authFetch(`${BASE}/chat/stream`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query }),
      }),
  },

  agents: {
    /** Research agent: Claude chains DB lookups before answering (analyst+). */
    chat: (query: string): Promise<Response> =>
      authFetch(`${BASE}/agents/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query }),
      }),
    /** Drafting team: one drafting subagent per contract + reviewer loop (analyst+). */
    addendum: (alertId: string): Promise<Response> =>
      authFetch(`${BASE}/agents/addendum/${encodeURIComponent(alertId)}`, { method: "POST" }),
  },

  heatmap: {
    departments: () => request<DepartmentSummary[]>("/heatmap/departments"),
    matrix: () => request<MatrixCell[]>("/heatmap/matrix"),
    trend: (months = 6) => request<MonthlyPoint[]>(`/heatmap/trend?months=${months}`),
  },

  trends: {
    list: (params?: { doc_type?: string; domain?: string; min_confidence?: number }) => {
      const qs = new URLSearchParams();
      if (params?.doc_type) qs.set("doc_type", params.doc_type);
      if (params?.domain) qs.set("domain", params.domain);
      if (params?.min_confidence !== undefined) qs.set("min_confidence", String(params.min_confidence));
      qs.set("page_size", "50");
      return request<{ items: TrendSignal[]; total: number }>(`/trends/?${qs}`).then((p) => p.items);
    },
    forecast: () => request<DomainForecast[]>("/trends/forecast"),
    stats: () => request<TrendStats>("/trends/stats"),
    extractAll: () => request<{ detail: string }>("/trends/extract-all", { method: "POST" }),
  },

  addendum: {
    stream: (alertId: string): Promise<Response> =>
      authFetch(`${BASE}/addendum/draft/${alertId}`, { method: "POST" }),
    exportDoc: (draft_text: string, title: string, format: "pdf" | "docx"): Promise<Response> =>
      authFetch(`${BASE}/addendum/export`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ draft_text, title, format }),
      }),
  },

  // Downloads go through fetch (a plain <a href> cannot send the X-API-Key header)
  export: {
    alertXlsx: (alertId: string) => download(`/export/alerts/${alertId}.xlsx`, `alert-${alertId}.xlsx`),
    alertPdf: (alertId: string) => download(`/export/alerts/${alertId}.pdf`, `alert-${alertId}.pdf`),
    allAlertsXlsx: () => download("/export/alerts.xlsx", "alerts.xlsx"),
  },

  users: {
    me: () => request<Me>("/users/me"),
    list: () => request<User[]>("/users/"),
    create: (body: { name: string; email: string; role: Role }) =>
      request<UserWithKey>("/users/", { method: "POST", body: JSON.stringify(body) }),
    update: (id: string, body: Partial<Pick<User, "name" | "role" | "is_active">>) =>
      request<User>(`/users/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
    rotateKey: (id: string) => request<UserWithKey>(`/users/${id}/rotate-key`, { method: "POST" }),
  },

  audit: {
    list: (entityType?: string, limit = 100) =>
      request<AuditEntry[]>(
        `/audit/?limit=${limit}` + (entityType ? `&entity_type=${encodeURIComponent(entityType)}` : "")
      ),
  },
};
