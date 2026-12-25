import { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { AlertTriangle, CheckCircle, Download, FileUp, Link2, ShieldAlert, XCircle } from "lucide-react";
import {
  api,
  type Control,
  type Coverage,
  type ExtractionRun,
  type Obligation,
  type ObligationStatus,
  type RegulatoryDocument,
} from "../api/client";
import { Eyebrow } from "../components/Eyebrow";
import { useMe } from "../components/AuthGate";
import { inQuote } from "./quote";

const RANK: Record<string, number> = { viewer: 0, analyst: 1, compliance_officer: 2, admin: 3 };
type Tab = "proposed" | "register" | "gaps" | "controls" | "extract";

export function Obligations() {
  const { me } = useMe();
  const canEdit = (RANK[me.role] ?? 0) >= RANK.analyst;
  const isOfficer = (RANK[me.role] ?? 0) >= RANK.compliance_officer;

  // Deep link: /obligations?tab=register&q=48 bis 1 (from search, an inbox row or a shared URL)
  const [params] = useSearchParams();
  const TABS: Tab[] = ["proposed", "register", "gaps", "controls", "extract"];
  const [tab, setTab] = useState<Tab>(() => (TABS as string[]).includes(params.get("tab") ?? "") ? params.get("tab") as Tab : "proposed");
  const [rows, setRows] = useState<Obligation[]>([]);
  const [controls, setControls] = useState<Control[]>([]);
  const [coverage, setCoverage] = useState<Coverage | null>(null);
  const [q, setQ] = useState(() => params.get("q") ?? "");
  useEffect(() => {
    const t = params.get("tab");
    if (t && (TABS as string[]).includes(t)) setTab(t as Tab);
    setQ(params.get("q") ?? "");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params]);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [cov, ctrls] = await Promise.all([api.obligations.coverage(), api.obligations.controls()]);
      setCoverage(cov);
      setControls(ctrls);
      if (tab === "proposed" || tab === "register" || tab === "gaps") {
        const status: ObligationStatus = tab === "proposed" ? "proposed" : "active";
        setRows((await api.obligations.list(status, { q: q || undefined, withoutControl: tab === "gaps" })).items);
      }
    } catch (e) {
      setError(String(e));
    } finally {
      setLoading(false);
    }
  }, [tab, q]);

  useEffect(() => { load(); }, [load]);

  const replace = (o: Obligation) =>
    setRows((prev) => (o.status === (tab === "proposed" ? "proposed" : "active")
      ? prev.map((x) => (x.id === o.id ? o : x))
      : prev.filter((x) => x.id !== o.id)));

  return (
    <div className="flex flex-col">
      <div className="hero-bg px-6 py-4">
        <Eyebrow light>Obligations register</Eyebrow>
        <h1 className="font-display text-white" style={{ fontSize: "26px", fontWeight: 300 }}>
          What we must do, and <em className="italic" style={{ color: "var(--gold-light)" }}>what covers it</em>
        </h1>
        <p className="mt-1.5 font-body text-white/50" style={{ fontSize: "12px" }}>
          Code finds the deontic sentences, the model structures them, code checks the quoted span, and a person
          confirms. Only confirmed obligations enter the register.
        </p>
      </div>
      <div className="section-divider" />

      <div className="px-6 py-5 flex flex-col gap-4">
        {coverage && (
          <div className="flex flex-wrap gap-4 font-body" style={{ fontSize: "12px", color: "var(--mid)" }}>
            <span>Active obligations: <b style={{ color: "var(--dark)" }}>{coverage.active}</b></span>
            <span>With a control: <b style={{ color: "var(--dark)" }}>{coverage.with_control}</b>
              {coverage.coverage !== null && ` (${Math.round(coverage.coverage * 100)}%)`}</span>
            <span>Without a control: <b style={{ color: "#8a1c12" }}>{coverage.without_control}</b></span>
            <span>Awaiting review: <b style={{ color: "var(--dark)" }}>{coverage.proposed}</b></span>
            <span>Controls to review after a reform: <b style={{ color: "#8a1c12" }}>{coverage.controls_to_review}</b></span>
          </div>
        )}

        <div className="flex flex-wrap items-center gap-2">
          {([["proposed", "To review"], ["register", "Register"], ["gaps", "Without control"], ["controls", "Controls"],
             ["extract", "Extract"]] as [Tab, string][]).map(([t, label]) => (
            <button key={t} className={tab === t ? "btn btn-primary" : "btn"} onClick={() => setTab(t)}>{label}</button>
          ))}
          {(tab === "register" || tab === "proposed" || tab === "gaps") && (
            <input className="rounded-lg px-3 py-1 font-body" style={{ border: "1px solid var(--primary-30)", fontSize: "13px", minWidth: "260px" }}
                   placeholder="Search subject, action, article…" aria-label="Search obligations" value={q} onChange={(e) => setQ(e.target.value)} />
          )}
          <span className="flex-1" />
          {isOfficer && (
            <button className="btn" onClick={() => api.obligations.exportRegister().catch((e) => setError(String(e)))}>
              <Download size={12} /> Examiner export
            </button>
          )}
        </div>

        {error && <p role="alert" className="rounded-lg px-3 py-2 font-body" style={{ fontSize: "13px", background: "#fdecea", color: "#8a1c12" }}>{error}</p>}
        {info && <p role="status" className="rounded-lg px-3 py-2 font-body" style={{ fontSize: "13px", background: "#e6f6ee", color: "#1c6b47" }}>{info}</p>}

        {tab === "controls" ? (
          <ControlsView controls={controls} canEdit={canEdit} onChanged={load} onError={setError} onInfo={setInfo} />
        ) : tab === "extract" ? (
          <ExtractView canEdit={canEdit} onError={setError} onInfo={setInfo} />
        ) : loading ? (
          <p className="text-center py-12 font-body" style={{ color: "var(--mid)", fontSize: "14px" }}>Loading…</p>
        ) : rows.length === 0 ? (
          <div className="rounded-xl py-16 text-center font-body" style={{ border: "1px dashed var(--primary-30)" }}>
            <CheckCircle size={28} className="mx-auto mb-3" style={{ color: "#27B97C" }} />
            <p style={{ color: "var(--mid)", fontSize: "14px" }}>Nothing here.</p>
          </div>
        ) : (
          <div className="space-y-3">
            {rows.map((o) => (
              <ObligationCard key={o.id} o={o} controls={controls} canEdit={canEdit} onChange={replace} onError={setError} />
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

function ObligationCard({ o, controls, canEdit, onChange, onError }: {
  o: Obligation; controls: Control[]; canEdit: boolean; onChange: (o: Obligation) => void; onError: (e: string | null) => void;
}) {
  const [edit, setEdit] = useState({ subject: o.subject, action: o.action, condition: o.condition ?? "", deadline: o.deadline ?? "" });
  const [note, setNote] = useState("");
  const [controlId, setControlId] = useState("");
  const [policy, setPolicy] = useState("");
  const [busy, setBusy] = useState(false);

  async function run(fn: () => Promise<Obligation>) {
    setBusy(true);
    onError(null);
    try { onChange(await fn()); } catch (e) { onError(String(e)); } finally { setBusy(false); }
  }

  const edits = () => {
    const out: Record<string, string> = {};
    if (edit.subject !== o.subject) out.subject = edit.subject;
    if (edit.action !== o.action) out.action = edit.action;
    if (edit.condition !== (o.condition ?? "")) out.condition = edit.condition;
    if (edit.deadline !== (o.deadline ?? "")) out.deadline = edit.deadline;
    return out;
  };

  const editable = canEdit && o.status === "proposed";
  // "warn": the field should be read in the quote (action). "note": Spanish often leaves the subject implicit,
  // so an inferred subject is normal; say so without alarm.
  const field = (k: keyof typeof edit, label: string, check: "warn" | "note" | null = null) => {
    const offQuote = o.status === "proposed" && check !== null && !inQuote(edit[k], o.span);
    return (
      <label className="flex flex-col gap-0.5">
        <span style={{ color: "var(--mid)", fontSize: "11px" }}>{label}</span>
        {editable ? (
          <input className="rounded-lg px-2 py-1"
                 style={{ border: `1px solid ${offQuote && check === "warn" ? "#d97706" : "var(--primary-30)"}` }}
                 value={edit[k]} onChange={(e) => setEdit({ ...edit, [k]: e.target.value })} />
        ) : (
          <span className="px-0.5 py-0.5" style={{ color: "var(--dark)" }}>{edit[k] || "—"}</span>
        )}
        {offQuote && check === "warn" && (
          <span style={{ color: "#92400e", fontSize: "11px" }}>
            <AlertTriangle size={11} className="inline mr-1" />Not in the quote: check it against the source before confirming.
          </span>
        )}
        {offQuote && check === "note" && (
          <span style={{ color: "var(--mid)", fontSize: "11px" }}>Inferred: not written in the quote.</span>
        )}
      </label>
    );
  };

  return (
    <div className="rounded-xl bg-white shadow-sm overflow-hidden font-body" style={{ border: "1px solid var(--primary-10)", fontSize: "13px" }}>
      <div className="accent-bar" />
      <div className="px-5 py-4 flex flex-col gap-2">
        <div className="flex flex-wrap items-center gap-2" style={{ fontSize: "12px", color: "var(--mid)" }}>
          <span className="opb-badge" style={{ background: o.kind === "prohibition" ? "#fdecea" : "var(--primary-10)",
                                               color: o.kind === "prohibition" ? "#8a1c12" : "var(--dark)" }}>{o.kind}</span>
          <span>{o.regulation_key ?? o.document_title} · {o.article_key}</span>
          {o.previous_id && <span className="opb-badge" style={{ background: "#fff4e0", color: "#7a4d00" }}>replaces an earlier version</span>}
          {o.reviewed_by && <span>confirmed by {o.reviewed_by}{o.edited ? " (edited)" : ""}</span>}
        </div>
        <blockquote className="pl-3" style={{ borderLeft: "3px solid var(--gold)" }}>
          “{o.span}”
          {o.document_url && <> — <a className="underline" href={o.document_url} target="_blank" rel="noreferrer">source</a></>}
        </blockquote>
        <div className="grid gap-2 md:grid-cols-2">
          {field("subject", "Subject", "note")}
          {field("action", "Action", "warn")}
          {field("condition", "Condition")}
          {field("deadline", "Deadline")}
        </div>

        {canEdit && o.status === "proposed" && (
          <div className="flex flex-wrap gap-2 items-center">
            <input className="flex-1 rounded-lg px-3 py-1.5" style={{ border: "1px solid var(--primary-30)", minWidth: "220px" }}
                   placeholder="Note (required to reject)" value={note} onChange={(e) => setNote(e.target.value)} />
            <button className="btn btn-success" disabled={busy} onClick={() => run(() => api.obligations.confirm(o.id, edits(), note))}>
              <CheckCircle size={12} /> Confirm
            </button>
            <button className="btn btn-danger" disabled={busy} onClick={() => run(() => api.obligations.reject(o.id, note))}>
              <XCircle size={12} /> Not an obligation
            </button>
          </div>
        )}

        {o.status === "active" && (
          <div className="flex flex-col gap-1">
            <p className="eyebrow">Covered by</p>
            {o.links.length === 0 && <p style={{ color: "#8a1c12" }}>No control, policy or clause yet.</p>}
            <ul className="list-disc pl-5">
              {o.links.map((lk) => (
                <li key={lk.id}>
                  {lk.kind}: {lk.control_name ?? lk.reference ?? lk.clause_id}{lk.carried ? " (carried from the previous version)" : ""}
                  {canEdit && <button className="ml-2 underline" style={{ color: "var(--mid)" }} disabled={busy}
                                      onClick={() => run(() => api.obligations.unlink(o.id, lk.id))}>remove</button>}
                </li>
              ))}
            </ul>
            {canEdit && (
              <div className="flex flex-wrap gap-2 items-center">
                <select aria-label="Control" className="rounded-lg px-2 py-1" style={{ border: "1px solid var(--primary-30)" }}
                        value={controlId} onChange={(e) => setControlId(e.target.value)}>
                  <option value="">Choose a control…</option>
                  {controls.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                </select>
                <button className="btn" disabled={!controlId || busy}
                        onClick={() => run(() => api.obligations.link(o.id, { kind: "control", control_id: controlId }))}>
                  <Link2 size={12} /> Link control
                </button>
                <input className="rounded-lg px-2 py-1" style={{ border: "1px solid var(--primary-30)" }} placeholder="Policy name or URL"
                       value={policy} onChange={(e) => setPolicy(e.target.value)} />
                <button className="btn" disabled={!policy.trim() || busy}
                        onClick={() => run(async () => { const r = await api.obligations.link(o.id, { kind: "policy", reference: policy }); setPolicy(""); return r; })}>
                  Link policy
                </button>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

function ControlsView({ controls, canEdit, onChanged, onError, onInfo }: {
  controls: Control[]; canEdit: boolean; onChanged: () => void; onError: (e: string | null) => void; onInfo: (s: string | null) => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [notes, setNotes] = useState<Record<string, string>>({});
  return (
    <div className="flex flex-col gap-3 font-body" style={{ fontSize: "13px" }}>
      {canEdit && (
        <div className="flex flex-wrap items-center gap-2">
          <input type="file" accept=".csv,.xlsx" aria-label="Control catalogue" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          <button className="btn" disabled={!file} onClick={async () => {
            if (!file) return;
            onError(null);
            try { const r = await api.obligations.importControls(file); onInfo(`Imported ${r.rows} rows: ${r.created} new, ${r.updated} updated.`); onChanged(); }
            catch (e) { onError(String(e)); }
          }}><FileUp size={12} /> Import CSV/XLSX</button>
          <span style={{ color: "var(--mid)", fontSize: "12px" }}>Columns: name (required), external_id, description, owner, department, frequency</span>
        </div>
      )}
      <table className="w-full">
        <thead><tr style={{ color: "var(--mid)", textAlign: "left" }}>
          <th>Control</th><th>Owner</th><th>Department</th><th>Frequency</th><th>Obligations</th><th>Review</th></tr></thead>
        <tbody>
          {controls.map((c) => (
            <tr key={c.id} style={{ borderTop: "1px solid var(--primary-10)" }}>
              <td className="py-1">{c.name}{c.external_id ? ` (${c.external_id})` : ""}</td>
              <td>{c.owner ?? "—"}</td><td>{c.department ?? "—"}</td><td>{c.frequency ?? "—"}</td><td>{c.obligations}</td>
              <td>
                {c.review_required ? (
                  <div className="flex flex-col gap-1">
                    <span style={{ color: "#8a1c12" }}><ShieldAlert size={12} className="inline" /> {c.review_reason}</span>
                    {canEdit && (
                      <span className="flex gap-1">
                        <input className="rounded px-2 py-0.5" style={{ border: "1px solid var(--primary-30)" }} placeholder="What was reviewed"
                               value={notes[c.id] ?? ""} onChange={(e) => setNotes({ ...notes, [c.id]: e.target.value })} />
                        <button className="btn" onClick={async () => {
                          onError(null);
                          try { await api.obligations.controlReviewed(c.id, notes[c.id] ?? ""); onChanged(); } catch (e) { onError(String(e)); }
                        }}>Done</button>
                      </span>
                    )}
                  </div>
                ) : "—"}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ExtractView({ canEdit, onError, onInfo }: { canEdit: boolean; onError: (e: string | null) => void; onInfo: (s: string | null) => void }) {
  const [docs, setDocs] = useState<RegulatoryDocument[]>([]);
  const [runs, setRuns] = useState<ExtractionRun[]>([]);
  const [docId, setDocId] = useState("");
  const [articles, setArticles] = useState("");

  const refresh = useCallback(() => {
    api.obligations.runs().then(setRuns).catch((e) => onError(String(e)));
  }, [onError]);
  useEffect(() => { api.documents.list().then(setDocs).catch(() => setDocs([])); refresh(); }, [refresh]);

  return (
    <div className="flex flex-col gap-3 font-body" style={{ fontSize: "13px" }}>
      <p style={{ color: "var(--mid)" }}>
        Extraction runs only on documents decided as applying (Triage), and spends model tokens. Limit it to the
        articles you need: keys like “artículo 48 bis 1”, separated by ;
      </p>
      {canEdit && (
        <div className="flex flex-wrap items-center gap-2">
          <select aria-label="Document" className="rounded-lg px-2 py-1" style={{ border: "1px solid var(--primary-30)", maxWidth: "420px" }}
                  value={docId} onChange={(e) => setDocId(e.target.value)}>
            <option value="">Choose a document…</option>
            {docs.map((d) => <option key={d.id} value={d.id}>{d.source} · {d.title}</option>)}
          </select>
          <input className="flex-1 rounded-lg px-3 py-1" style={{ border: "1px solid var(--primary-30)", minWidth: "200px" }}
                 placeholder="Articles (optional)" value={articles} onChange={(e) => setArticles(e.target.value)} />
          <button className="btn btn-primary" disabled={!docId} onClick={async () => {
            onError(null);
            try {
              const r = await api.obligations.extract(docId, articles.split(";").map((a) => a.trim().toLowerCase()).filter(Boolean));
              onInfo(`Queued ${r.candidates} sentences from ${r.articles} articles. Proposals appear under “To review”.`);
              refresh();
            } catch (e) { onError(String(e)); }
          }}>Extract</button>
        </div>
      )}
      <table className="w-full">
        <thead><tr style={{ color: "var(--mid)", textAlign: "left" }}>
          <th>Started</th><th>Status</th><th>Candidates</th><th>Proposed</th><th>Not obligations</th><th>Discarded</th><th>Model</th><th>By</th></tr></thead>
        <tbody>
          {runs.map((r) => (
            <tr key={r.id} style={{ borderTop: "1px solid var(--primary-10)" }}>
              <td className="py-1">{new Date(r.started_at).toLocaleString()}</td><td>{r.status}{r.error ? `: ${r.error}` : ""}</td>
              <td>{r.candidates}</td><td>{r.structured}</td><td>{r.not_obligation}</td><td>{r.discarded}</td>
              <td>{r.model}</td><td>{r.requested_by}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
