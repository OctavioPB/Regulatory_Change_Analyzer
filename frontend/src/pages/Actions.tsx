import { useCallback, useEffect, useMemo, useState } from "react";
import { AlertTriangle, CalendarDays, CheckCircle, Clock, Download, FileUp, List, Scissors, Send } from "lucide-react";
import {
  api,
  type ActionStats,
  type ActionStatus,
  type RemediationAction,
} from "../api/client";
import { Eyebrow } from "../components/Eyebrow";
import { SeverityBadge } from "../components/SeverityBadge";
import { useMe } from "../components/AuthGate";

const STATUS_LABEL: Record<ActionStatus, string> = {
  open: "Open",
  in_progress: "In progress",
  implemented: "Implemented",
  verified: "Verified",
  cancelled: "Cancelled",
};

const SOURCE_LABEL: Record<RemediationAction["due_date_source"], string> = {
  entry_into_force: "30 days before entry into force",
  transitory: "transitory article",
  regulator_deadline: "regulator's compliance date",
  manual: "set by a person",
};

const RANK: Record<string, number> = { viewer: 0, analyst: 1, compliance_officer: 2, admin: 3 };

function FlagBadge({ flag }: { flag: RemediationAction["flag"] }) {
  if (!flag) return null;
  const overdue = flag === "overdue";
  return (
    <span className="opb-badge inline-flex items-center gap-1"
          style={{ background: overdue ? "#fdecea" : "#fff4e0", color: overdue ? "#8a1c12" : "#7a4d00" }}>
      {overdue ? <AlertTriangle size={11} /> : <Clock size={11} />} {overdue ? "Overdue" : "Due soon"}
    </span>
  );
}

export function Actions() {
  const { me } = useMe();
  const canEdit = (RANK[me.role] ?? 0) >= RANK.analyst;
  const isOfficer = (RANK[me.role] ?? 0) >= RANK.compliance_officer;

  const [view, setView] = useState<"list" | "calendar">("list");
  const [filter, setFilter] = useState<ActionStatus | "active">("active");
  const [rows, setRows] = useState<RemediationAction[]>([]);
  const [stats, setStats] = useState<ActionStats | null>(null);
  const [owners, setOwners] = useState<{ id: string; name: string }[]>([]);
  const [open, setOpen] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [list, s] = await Promise.all([
        view === "calendar" ? api.actions.calendar() : api.actions.list(filter),
        api.actions.stats(),
      ]);
      setRows(list);
      setStats(s);
    } catch (e) {
      setError(String(e));
    } finally {
      setLoading(false);
    }
  }, [view, filter]);

  useEffect(() => { load(); }, [load]);
  useEffect(() => { api.actions.owners().then(setOwners).catch(() => setOwners([])); }, []);

  const replace = (a: RemediationAction) => setRows((prev) => prev.map((x) => (x.id === a.id ? a : x)));

  const byMonth = useMemo(() => {
    const groups = new Map<string, RemediationAction[]>();
    for (const a of rows) {
      const key = a.flag === "overdue" ? "Overdue" : (a.due_date ?? "").slice(0, 7);
      groups.set(key, [...(groups.get(key) ?? []), a]);
    }
    return [...groups.entries()];
  }, [rows]);

  return (
    <div className="flex flex-col">
      <div className="hero-bg px-6 py-4">
        <Eyebrow light>Implementation tracking</Eyebrow>
        <h1 className="font-display text-white" style={{ fontSize: "26px", fontWeight: 300 }}>
          Remediation <em className="italic" style={{ color: "var(--gold-light)" }}>actions</em>
        </h1>
        <p className="mt-1.5 font-body text-white/50" style={{ fontSize: "12px" }}>
          Every approved impact becomes an action with an owner, a due date taken from the source, and evidence.
          A second person verifies it.
        </p>
      </div>
      <div className="section-divider" />

      <div className="px-6 py-5 flex flex-col gap-4">
        {stats && (
          <div className="flex flex-wrap gap-3 font-body" style={{ fontSize: "12px", color: "var(--mid)" }}>
            {(Object.keys(STATUS_LABEL) as ActionStatus[]).map((s) => (
              <span key={s}>{STATUS_LABEL[s]}: <b style={{ color: "var(--dark)" }}>{stats.by_status[s]}</b></span>
            ))}
            <span>Due soon: <b style={{ color: "var(--dark)" }}>{stats.due_soon}</b></span>
            <span>Overdue: <b style={{ color: "#8a1c12" }}>
              {Object.values(stats.overdue_by_department).reduce((a, b) => a + b, 0)}</b>
              {Object.keys(stats.overdue_by_department).length > 0 &&
                ` (${Object.entries(stats.overdue_by_department).map(([d, n]) => `${d} ${n}`).join(", ")})`}
            </span>
            <span>Unconfirmed due dates: <b style={{ color: "var(--dark)" }}>{stats.unconfirmed_due_dates}</b></span>
            <span>Median days approval → verified: <b style={{ color: "var(--dark)" }}>
              {stats.median_days_approval_to_verified ?? "—"}</b></span>
            <span>Verified with evidence: <b style={{ color: "var(--dark)" }}>
              {stats.verified_with_evidence_share === null ? "—" : `${Math.round(stats.verified_with_evidence_share * 100)}%`}</b></span>
          </div>
        )}

        <div className="flex flex-wrap items-center gap-2">
          <button className={view === "list" ? "btn btn-primary" : "btn"} onClick={() => setView("list")}>
            <List size={12} /> List
          </button>
          <button className={view === "calendar" ? "btn btn-primary" : "btn"} onClick={() => setView("calendar")}>
            <CalendarDays size={12} /> Calendar
          </button>
          {view === "list" && (
            <select
              aria-label="Status filter"
              className="rounded-lg px-2 py-1 font-body"
              style={{ border: "1px solid var(--primary-30)", fontSize: "13px" }}
              value={filter}
              onChange={(e) => setFilter(e.target.value as ActionStatus | "active")}
            >
              <option value="active">Active</option>
              {(Object.keys(STATUS_LABEL) as ActionStatus[]).map((s) => <option key={s} value={s}>{STATUS_LABEL[s]}</option>)}
            </select>
          )}
          <span className="flex-1" />
          {canEdit && (
            <button className="btn" onClick={async () => {
              try { const r = await api.actions.backfill(); setError(`Created ${r.created} action(s) for earlier approvals.`); load(); }
              catch (e) { setError(String(e)); }
            }}>Create for earlier approvals</button>
          )}
          {isOfficer && (
            <>
              <button className="btn" onClick={() => api.actions.exportBoard("xlsx").catch((e) => setError(String(e)))}>
                <Download size={12} /> Board report XLSX
              </button>
              <button className="btn" onClick={() => api.actions.exportBoard("pdf").catch((e) => setError(String(e)))}>
                <Download size={12} /> PDF
              </button>
            </>
          )}
        </div>

        {error && (
          <p role="alert" className="rounded-lg px-3 py-2 font-body" style={{ fontSize: "13px", background: "#fdecea", color: "#8a1c12" }}>
            {error}
          </p>
        )}

        {loading ? (
          <p className="text-center py-12 font-body" style={{ color: "var(--mid)", fontSize: "14px" }}>Loading…</p>
        ) : rows.length === 0 ? (
          <div className="rounded-xl py-16 text-center font-body" style={{ border: "1px dashed var(--primary-30)" }}>
            <CheckCircle size={28} className="mx-auto mb-3" style={{ color: "#27B97C" }} />
            <p style={{ color: "var(--mid)", fontSize: "14px" }}>No actions here.</p>
          </div>
        ) : view === "calendar" ? (
          <div className="flex flex-col gap-4">
            {byMonth.map(([month, list]) => (
              <div key={month}>
                <p className="eyebrow mb-2">{month}</p>
                <div className="space-y-2">
                  {list.map((a) => (
                    <ActionCard key={a.id} a={a} expanded={open === a.id} onToggle={() => setOpen(open === a.id ? null : a.id)}
                                owners={owners} canEdit={canEdit} isOfficer={isOfficer} meName={me.name}
                                onChange={(x) => { replace(x); }} onError={setError} onReload={load} />
                  ))}
                </div>
              </div>
            ))}
          </div>
        ) : (
          <div className="space-y-2">
            {rows.map((a) => (
              <ActionCard key={a.id} a={a} expanded={open === a.id} onToggle={() => setOpen(open === a.id ? null : a.id)}
                          owners={owners} canEdit={canEdit} isOfficer={isOfficer} meName={me.name}
                          onChange={replace} onError={setError} onReload={load} />
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

interface CardProps {
  a: RemediationAction;
  expanded: boolean;
  onToggle: () => void;
  owners: { id: string; name: string }[];
  canEdit: boolean;
  isOfficer: boolean;
  meName: string;
  onChange: (a: RemediationAction) => void;
  onError: (e: string | null) => void;
  onReload: () => void;
}

function ActionCard({ a, expanded, onToggle, owners, canEdit, isOfficer, meName, onChange, onError, onReload }: CardProps) {
  const [note, setNote] = useState("");
  const [due, setDue] = useState(a.due_date ?? "");
  const [file, setFile] = useState<File | null>(null);
  const [splitText, setSplitText] = useState("");
  const [busy, setBusy] = useState(false);
  const final = a.status === "verified" || a.status === "cancelled";

  async function run(fn: () => Promise<RemediationAction | void>, reload = false) {
    setBusy(true);
    onError(null);
    try {
      const out = await fn();
      if (out) onChange(out);
      if (reload) onReload();
    } catch (e) {
      onError(String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="rounded-xl bg-white shadow-sm overflow-hidden" style={{ border: "1px solid var(--primary-10)" }}>
      <button className="w-full text-left px-5 py-3 flex flex-wrap items-center gap-2" onClick={onToggle} aria-expanded={expanded}>
        {a.severity && <SeverityBadge severity={a.severity} />}
        <span className="opb-badge" style={{ background: "var(--primary-10)" }}>{STATUS_LABEL[a.status]}</span>
        <FlagBadge flag={a.flag} />
        <span className="font-body font-medium flex-1" style={{ fontSize: "14px", color: "var(--dark)" }}>{a.title}</span>
        <span className="font-body" style={{ fontSize: "12px", color: "var(--mid)" }}>
          {a.owner ?? "Unassigned"} · {a.department ?? "—"} · due {a.due_date ?? "not set"}{a.due_date && !a.due_date_confirmed ? " (proposed)" : ""}
        </span>
      </button>

      {expanded && (
        <div className="px-5 pb-4 font-body flex flex-col gap-3" style={{ fontSize: "13px", color: "var(--dark)" }}>
          {a.alert_title && <p style={{ color: "var(--mid)" }}>From: {a.alert_title}</p>}
          {a.description && <p style={{ whiteSpace: "pre-wrap" }}>{a.description}</p>}

          <div className="rounded-lg px-3 py-2" style={{ background: "var(--primary-10)" }}>
            <p><b>Due date:</b> {a.due_date ?? "not set"} — {SOURCE_LABEL[a.due_date_source]}
              {a.due_date_confirmed ? `, confirmed by ${a.due_date_confirmed_by}` : ", proposed: confirm or change it"}</p>
            {a.due_date_quote && <blockquote className="mt-1 pl-3" style={{ borderLeft: "3px solid var(--gold)" }}>“{a.due_date_quote}”</blockquote>}
          </div>

          {canEdit && !final && (
            <div className="flex flex-wrap items-center gap-2">
              <label className="flex items-center gap-1">Owner
                <select className="rounded-lg px-2 py-1" style={{ border: "1px solid var(--primary-30)" }}
                        value={a.owner_id ?? ""} disabled={busy}
                        onChange={(e) => run(() => api.actions.update(a.id, e.target.value ? { owner_id: e.target.value } : { clear_owner: true }))}>
                  <option value="">Unassigned</option>
                  {owners.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
                </select>
              </label>
              <label className="flex items-center gap-1">Due
                <input type="date" className="rounded-lg px-2 py-1" style={{ border: "1px solid var(--primary-30)" }}
                       value={due} onChange={(e) => setDue(e.target.value)} />
              </label>
              {due && due !== a.due_date && (
                <button className="btn" disabled={busy}
                        onClick={() => run(() => api.actions.update(a.id, { due_date: due, rationale: note || undefined }))}>
                  {a.due_date_confirmed ? "Extend (officer, rationale)" : "Set due date"}
                </button>
              )}
              {a.due_date && !a.due_date_confirmed && due === a.due_date && (
                <button className="btn btn-success" disabled={busy}
                        onClick={() => run(() => api.actions.update(a.id, { confirm_due_date: true }))}>
                  Confirm proposed date
                </button>
              )}
            </div>
          )}

          {a.evidence.length > 0 && (
            <div>
              <p className="eyebrow mb-1">Evidence</p>
              <ul className="list-disc pl-5">
                {a.evidence.map((ev) => (
                  <li key={ev.id}>
                    <button className="underline" onClick={() => api.actions.downloadEvidence(a.id, ev).catch((e) => onError(String(e)))}>
                      {ev.filename}
                    </button>{" "}
                    <span style={{ color: "var(--mid)" }}>{ev.size < 1024 ? `${ev.size} B` : ev.size < 1048576 ? `${Math.round(ev.size / 1024)} KB` : `${(ev.size / 1048576).toFixed(1)} MB`} · {ev.uploaded_by} · sha256 {ev.sha256.slice(0, 12)}…{ev.note ? ` · ${ev.note}` : ""}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {canEdit && !final && (
            <div className="flex flex-wrap items-center gap-2">
              <input type="file" aria-label="Evidence file" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
              <button className="btn" disabled={!file || busy}
                      onClick={() => file && run(() => api.actions.uploadEvidence(a.id, file, note || undefined))}>
                <FileUp size={12} /> Attach evidence
              </button>
            </div>
          )}

          {canEdit && !final && (
            <>
              <textarea className="w-full rounded-lg px-3 py-2" rows={2}
                        style={{ border: "1px solid var(--primary-30)", background: "var(--primary-10)" }}
                        placeholder="Note or rationale (required to cancel, to send back, or to extend a confirmed date)"
                        value={note} onChange={(e) => setNote(e.target.value)} />
              <div className="flex flex-wrap gap-2">
                {a.status === "open" && (
                  <button className="btn" disabled={busy} onClick={() => run(() => api.actions.setStatus(a.id, "in_progress", note))}>Start</button>
                )}
                {(a.status === "open" || a.status === "in_progress") && (
                  <button className="btn btn-primary" disabled={busy || a.evidence.length === 0}
                          title={a.evidence.length === 0 ? "Attach evidence first" : undefined}
                          onClick={() => run(() => api.actions.setStatus(a.id, "implemented", note))}>Mark implemented</button>
                )}
                {a.status === "implemented" && (
                  <>
                    <button className="btn btn-success" disabled={busy || a.owner === meName || a.implemented_by === meName}
                            title={a.owner === meName || a.implemented_by === meName ? "Four eyes: someone else must verify" : undefined}
                            onClick={() => run(() => api.actions.setStatus(a.id, "verified", note))}>
                      <CheckCircle size={12} /> Verify
                    </button>
                    <button className="btn" disabled={busy} onClick={() => run(() => api.actions.setStatus(a.id, "in_progress", note))}>Send back</button>
                  </>
                )}
                {isOfficer && (
                  <button className="btn btn-danger" disabled={busy} onClick={() => run(() => api.actions.setStatus(a.id, "cancelled", note))}>Cancel</button>
                )}
                {!a.external_ref && (
                  <button className="btn" disabled={busy} onClick={() => run(() => api.actions.push(a.id))}><Send size={12} /> Push to Jira/Asana</button>
                )}
              </div>
              <div className="flex flex-wrap gap-2 items-center">
                <input className="flex-1 rounded-lg px-3 py-1.5" style={{ border: "1px solid var(--primary-30)", minWidth: "240px" }}
                       placeholder="Split into several actions: titles separated by ;" value={splitText} onChange={(e) => setSplitText(e.target.value)} />
                <button className="btn" disabled={busy || splitText.split(";").filter((t) => t.trim()).length < 2}
                        onClick={() => run(async () => { await api.actions.split(a.id, splitText.split(";")); setSplitText(""); }, true)}>
                  <Scissors size={12} /> Split
                </button>
              </div>
            </>
          )}

          {a.external_ref && (
            <p style={{ color: "var(--mid)" }}>Mirrored as <a className="underline" href={a.external_url ?? "#"} target="_blank" rel="noreferrer">{a.external_ref}</a>
              {a.external_status ? ` · status there: ${a.external_status}` : ""} (display only: closing still needs evidence and a verifier here)</p>
          )}
          {a.implemented_by && <p style={{ color: "var(--mid)" }}>Implemented by {a.implemented_by}{a.verified_by ? ` · verified by ${a.verified_by}` : ""}</p>}
          {a.status_note && <p style={{ color: "var(--mid)" }}>Last note: {a.status_note}</p>}
        </div>
      )}
    </div>
  );
}
