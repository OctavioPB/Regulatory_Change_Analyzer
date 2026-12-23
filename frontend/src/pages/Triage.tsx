import { useCallback, useEffect, useMemo, useState } from "react";
import { CheckCircle, MinusCircle, XCircle, RotateCcw, Settings } from "lucide-react";
import {
  api,
  type Applicability,
  type Assessment,
  type InstitutionProfile,
  type ProfileOptions,
  type TriageDecision,
  type TriageStats,
} from "../api/client";
import { Eyebrow } from "../components/Eyebrow";
import { useMe } from "../components/AuthGate";

const LABEL: Record<TriageDecision, string> = {
  pending: "Pending",
  applies: "Applies",
  partially_applies: "Partially applies",
  not_applicable: "Not applicable",
};

const TONE: Record<TriageDecision, { bg: string; fg: string }> = {
  pending: { bg: "var(--primary-10)", fg: "var(--dark)" },
  applies: { bg: "#e6f6ee", fg: "#1c6b47" },
  partially_applies: { bg: "#fff4e0", fg: "#7a4d00" },
  not_applicable: { bg: "#f1f1f1", fg: "#555" },
};

const RANK: Record<string, number> = { viewer: 0, analyst: 1, compliance_officer: 2, admin: 3 };

function Pill({ value }: { value: TriageDecision }) {
  return (
    <span className="opb-badge" style={{ background: TONE[value].bg, color: TONE[value].fg }}>
      {LABEL[value]}
    </span>
  );
}

export function Triage() {
  const { me } = useMe();
  const canDecide = (RANK[me.role] ?? 0) >= RANK.analyst;
  const isOfficer = (RANK[me.role] ?? 0) >= RANK.compliance_officer;

  const [tab, setTab] = useState<TriageDecision>("pending");
  const [rows, setRows] = useState<Assessment[]>([]);
  const [stats, setStats] = useState<TriageStats | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [rationale, setRationale] = useState<Record<string, string>>({});
  const [scope, setScope] = useState<Record<string, string>>({});
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [showProfile, setShowProfile] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [page, s] = await Promise.all([api.applicability.list(tab), api.applicability.stats()]);
      setRows(page.items);
      setStats(s);
      setSelected(new Set());
    } catch (e) {
      setError(String(e));
    } finally {
      setLoading(false);
    }
  }, [tab]);

  useEffect(() => { load(); }, [load]);

  async function decide(a: Assessment, d: Applicability) {
    setBusy(true);
    setError(null);
    try {
      await api.applicability.decide(a.id, d, rationale[a.id], scope[a.id]);
      await load();
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  }

  async function reopen(a: Assessment) {
    setBusy(true);
    setError(null);
    try {
      await api.applicability.reopen(a.id, rationale[a.id] ?? "");
      await load();
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  }

  const [batchRationale, setBatchRationale] = useState("");
  async function batch(d: Applicability) {
    setBusy(true);
    setError(null);
    try {
      await api.applicability.batch([...selected], d, batchRationale);
      setBatchRationale("");
      await load();
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col">
      <div className="hero-bg px-6 py-4">
        <Eyebrow light>Applicability triage</Eyebrow>
        <div className="flex items-baseline gap-3">
          <h1 className="font-display text-white" style={{ fontSize: "26px", fontWeight: 300 }}>
            Does it <em className="italic" style={{ color: "var(--gold-light)" }}>apply</em> to us?
          </h1>
          {stats && (
            <span className="opb-badge" style={{ background: "var(--gold)", color: "#fff", fontWeight: 600 }}>
              {stats.pending}
            </span>
          )}
        </div>
        <p className="mt-1.5 font-body text-white/50" style={{ fontSize: "12px" }}>
          Only documents decided as applying are mapped to contracts. Suggestions come from the institution profile;
          the decision is yours.
        </p>
      </div>
      <div className="section-divider" />

      <div className="px-6 py-5 flex flex-col gap-4">
        <div className="flex items-center gap-2 flex-wrap">
          {(Object.keys(LABEL) as TriageDecision[]).map((d) => (
            <button
              key={d}
              onClick={() => setTab(d)}
              className={tab === d ? "btn btn-primary" : "btn"}
              aria-pressed={tab === d}
            >
              {LABEL[d]} {stats ? `(${stats.by_decision[d] ?? 0})` : ""}
            </button>
          ))}
          <span className="flex-1" />
          {stats && (
            <span className="font-body" style={{ fontSize: "12px", color: "var(--mid)" }}>
              Median time to decision: {stats.median_hours_to_decision ?? "—"} h · Suggestions overridden:{" "}
              {stats.override_share === null ? "—" : `${Math.round(stats.override_share * 100)}%`}
            </span>
          )}
          <button className="btn" onClick={() => setShowProfile((v) => !v)}>
            <Settings size={12} /> Institution profile
          </button>
        </div>

        {showProfile && <ProfileEditor canEdit={isOfficer} onSaved={load} />}

        {error && (
          <p role="alert" className="rounded-lg px-3 py-2 font-body" style={{ fontSize: "13px", background: "#fdecea", color: "#8a1c12" }}>
            {error}
          </p>
        )}

        {tab === "pending" && canDecide && selected.size > 0 && (
          <div className="rounded-xl bg-white px-4 py-3 flex flex-wrap items-center gap-2" style={{ border: "1px solid var(--primary-30)" }}>
            <span className="font-body" style={{ fontSize: "13px" }}>{selected.size} selected</span>
            <input
              className="flex-1 rounded-lg px-3 py-1.5 font-body"
              style={{ border: "1px solid var(--primary-30)", fontSize: "13px", minWidth: "240px" }}
              placeholder="Rationale for all selected (required for not applicable)"
              value={batchRationale}
              onChange={(e) => setBatchRationale(e.target.value)}
            />
            <button disabled={busy} className="btn btn-success" onClick={() => batch("applies")}>Applies</button>
            <button disabled={busy} className="btn btn-danger" onClick={() => batch("not_applicable")}>Not applicable</button>
          </div>
        )}

        {loading ? (
          <p className="text-center py-12 font-body" style={{ color: "var(--mid)", fontSize: "14px" }}>Loading…</p>
        ) : rows.length === 0 ? (
          <div className="rounded-xl py-16 text-center font-body" style={{ border: "1px dashed var(--primary-30)" }}>
            <CheckCircle size={28} className="mx-auto mb-3" style={{ color: "#27B97C" }} />
            <p style={{ color: "var(--mid)", fontSize: "14px" }}>Nothing here.</p>
          </div>
        ) : (
          <div className="space-y-3">
            {rows.map((a) => (
              <div key={a.id} className="rounded-xl bg-white shadow-sm overflow-hidden" style={{ border: "1px solid var(--primary-10)" }}>
                <div className="accent-bar" />
                <div className="px-5 py-4">
                  <div className="flex items-center gap-2 mb-2 flex-wrap">
                    {tab === "pending" && canDecide && (
                      <input
                        type="checkbox"
                        aria-label={`Select ${a.document_title}`}
                        checked={selected.has(a.id)}
                        onChange={(e) => {
                          const next = new Set(selected);
                          if (e.target.checked) next.add(a.id); else next.delete(a.id);
                          setSelected(next);
                        }}
                      />
                    )}
                    <span className="opb-badge" style={{ background: "var(--primary-10)" }}>{a.document_source}</span>
                    <span className="font-body font-medium" style={{ fontSize: "14px", color: "var(--dark)" }}>
                      {a.document_url ? <a href={a.document_url} target="_blank" rel="noreferrer">{a.document_title}</a> : a.document_title}
                    </span>
                  </div>
                  <div className="flex items-center gap-2 mb-2 flex-wrap font-body" style={{ fontSize: "12px", color: "var(--mid)" }}>
                    Suggested: <Pill value={a.suggestion} />
                    {a.decision !== "pending" && (<>Decided: <Pill value={a.decision} /> by {a.decided_by}</>)}
                  </div>
                  <ul className="font-body mb-3 list-disc pl-5" style={{ fontSize: "13px", color: "var(--dark)" }}>
                    {a.reasons.map((r, i) => <li key={i}><span style={{ color: "var(--mid)" }}>{r.kind}:</span> {r.detail}</li>)}
                  </ul>
                  {a.rationale && <p className="font-body mb-2" style={{ fontSize: "13px" }}><b>Rationale:</b> {a.rationale}</p>}
                  {a.scope_note && <p className="font-body mb-2" style={{ fontSize: "13px" }}><b>Scope:</b> {a.scope_note}</p>}

                  {canDecide && (a.decision === "pending" || isOfficer) && (
                    <>
                      <textarea
                        className="w-full rounded-lg px-3 py-2 font-body mb-2 focus:outline-none"
                        style={{ border: "1px solid var(--primary-30)", fontSize: "13px", background: "var(--primary-10)" }}
                        rows={2}
                        placeholder={a.decision === "pending"
                          ? "Rationale (required for not applicable, or when you disagree with the suggestion)"
                          : "Rationale for the override or for reopening (required)"}
                        value={rationale[a.id] ?? ""}
                        onChange={(e) => setRationale((p) => ({ ...p, [a.id]: e.target.value }))}
                      />
                      <input
                        className="w-full rounded-lg px-3 py-1.5 font-body mb-3"
                        style={{ border: "1px solid var(--primary-30)", fontSize: "13px" }}
                        placeholder="Scope, for partially applies: which products or entities"
                        value={scope[a.id] ?? ""}
                        onChange={(e) => setScope((p) => ({ ...p, [a.id]: e.target.value }))}
                      />
                      <div className="flex gap-2 flex-wrap">
                        <button disabled={busy} onClick={() => decide(a, "applies")} className="btn btn-success">
                          <CheckCircle size={12} /> Applies
                        </button>
                        <button disabled={busy} onClick={() => decide(a, "partially_applies")} className="btn btn-primary">
                          <MinusCircle size={12} /> Partially
                        </button>
                        <button disabled={busy} onClick={() => decide(a, "not_applicable")} className="btn btn-danger">
                          <XCircle size={12} /> Not applicable
                        </button>
                        {a.decision !== "pending" && isOfficer && (
                          <button disabled={busy} onClick={() => reopen(a)} className="btn">
                            <RotateCcw size={12} /> Reopen
                          </button>
                        )}
                      </div>
                    </>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
        <p className="font-body" style={{ fontSize: "12px", color: "var(--mid)" }}>
          Decisions are recorded as <span className="font-semibold" style={{ color: "var(--dark)" }}>{me.name}</span>.
        </p>
      </div>
    </div>
  );
}

function ProfileEditor({ canEdit, onSaved }: { canEdit: boolean; onSaved: () => void }) {
  const [opts, setOpts] = useState<ProfileOptions | null>(null);
  const [p, setP] = useState<InstitutionProfile>({
    name: "", entity_types: [], jurisdictions: ["MX"], licences: [], products: [], rule_ids: [],
  });
  const [msg, setMsg] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([api.applicability.options(), api.applicability.profile()])
      .then(([o, current]) => { setOpts(o); if (current) setP(current); })
      .catch((e) => setMsg(String(e)));
  }, []);

  const toggle = (key: "entity_types" | "jurisdictions" | "rule_ids", v: string) =>
    setP((prev) => ({
      ...prev,
      [key]: prev[key].includes(v) ? prev[key].filter((x) => x !== v) : [...prev[key], v],
    }));

  const products = useMemo(() => p.products.join(", "), [p.products]);

  async function save() {
    setMsg(null);
    try {
      const saved = await api.applicability.saveProfile({
        name: p.name, entity_types: p.entity_types, jurisdictions: p.jurisdictions,
        licences: p.licences, products: p.products, rule_ids: p.rule_ids,
      });
      setP(saved);
      setMsg(`Saved as version ${saved.version}. Pending suggestions were recomputed.`);
      onSaved();
    } catch (e) {
      setMsg(String(e));
    }
  }

  if (!opts) return <p className="font-body" style={{ fontSize: "13px" }}>{msg ?? "Loading profile…"}</p>;
  return (
    <div className="rounded-xl bg-white px-5 py-4 font-body" style={{ border: "1px solid var(--primary-30)", fontSize: "13px" }}>
      <p className="eyebrow mb-2">Institution profile {p.version ? `· v${p.version} by ${p.updated_by}` : "· not set (triage off: everything applies)"}</p>
      <fieldset disabled={!canEdit} className="flex flex-col gap-3">
        <label className="flex flex-col gap-1">Name
          <input className="rounded-lg px-3 py-1.5" style={{ border: "1px solid var(--primary-30)" }}
                 value={p.name} onChange={(e) => setP({ ...p, name: e.target.value })} />
        </label>
        <div>Jurisdictions:{" "}
          {opts.jurisdictions.map((j) => (
            <label key={j} className="mr-3"><input type="checkbox" checked={p.jurisdictions.includes(j)} onChange={() => toggle("jurisdictions", j)} /> {j}</label>
          ))}
        </div>
        <div>Entity types:{" "}
          {opts.entity_types.map((t) => (
            <label key={t} className="mr-3 inline-block"><input type="checkbox" checked={p.entity_types.includes(t)} onChange={() => toggle("entity_types", t)} /> {t}</label>
          ))}
        </div>
        <div>Domains of interest (empty: all):
          {opts.rules.map((r) => (
            <label key={r.id} className="block"><input type="checkbox" checked={p.rule_ids.includes(r.id)} onChange={() => toggle("rule_ids", r.id)} /> {r.id} — {r.description}</label>
          ))}
        </div>
        <label className="flex flex-col gap-1">Products (comma separated)
          <input className="rounded-lg px-3 py-1.5" style={{ border: "1px solid var(--primary-30)" }} defaultValue={products}
                 onBlur={(e) => setP({ ...p, products: e.target.value.split(",").map((s) => s.trim()).filter(Boolean) })} />
        </label>
        {canEdit && <button className="btn btn-primary self-start" onClick={save}>Save profile</button>}
      </fieldset>
      {!canEdit && <p className="mt-2" style={{ color: "var(--mid)" }}>Only a compliance officer can change the profile.</p>}
      {msg && <p className="mt-2" role="status">{msg}</p>}
    </div>
  );
}
