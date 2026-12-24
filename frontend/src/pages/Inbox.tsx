// Proposal B: one queue of what waits for the signed-in person, across every page, oldest first.
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { AlertTriangle, ArrowRight, CheckCircle2, Lock } from "lucide-react";
import { api } from "../api/client";
import { useMe } from "../components/AuthGate";
import { Eyebrow } from "../components/Eyebrow";
import { canUse } from "../nav/model";
import { ACTS_ON } from "../nav/useNavCounts";
import { buildInbox, type InboxData, type InboxSection } from "../nav/inbox";

function age(iso: string): string {
  const days = Math.floor((Date.now() - new Date(iso).getTime()) / 86_400_000);
  if (days < 0) return `in ${-days} d`;
  return days === 0 ? "today" : days === 1 ? "1 day" : `${days} days`;
}

export function Inbox() {
  const { me } = useMe();
  const [sections, setSections] = useState<InboxSection[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        const can = (k: keyof typeof ACTS_ON) => canUse(me.role, ACTS_ON[k]);
        const [triage, alerts, actions, obligations] = await Promise.all([
          can("triage") ? api.applicability.list("pending").then((p) => p.items) : undefined,
          can("reviews") ? api.alerts.list() : undefined,
          can("actions") ? api.actions.list("active") : undefined,
          can("obligations") ? api.obligations.list("proposed").then((p) => p.items) : undefined,
        ]);
        const data: InboxData = { triage, alerts, actions, obligations };   // "active" includes implemented
        if (alive) setSections(buildInbox(me.role, me.name, data));
      } catch (e) {
        if (alive) setError(e instanceof Error ? e.message : "Could not load your work.");
      }
    })();
    return () => { alive = false; };
  }, [me.role, me.name]);

  const total = sections?.reduce((n, s) => n + s.rows.length, 0) ?? 0;

  return (
    <div className="flex flex-col h-full">
      <div className="hero-bg px-6 py-4">
        <Eyebrow light>My work</Eyebrow>
        <h1 className="font-display text-white" style={{ fontSize: "26px", fontWeight: 300 }}>
          What waits <em className="italic" style={{ color: "var(--gold-light)" }}>for you</em>
        </h1>
        <p className="mt-1.5 font-body text-white/70" style={{ fontSize: "13px" }}>
          Everything across triage, reviews, actions and obligations that your role can act on. Overdue first, then oldest first.
        </p>
      </div>

      <div className="px-6 py-5 max-w-[1100px] w-full flex flex-col gap-5">
        {error && <div className="rounded-lg p-3 font-body text-sm" style={{ background: "#FDEAEA", color: "#7A1020" }}>{error}</div>}
        {!sections && !error && <div className="font-body text-sm" style={{ color: "var(--mid)" }}>Loading…</div>}
        {sections && total === 0 && (
          <div className="rounded-xl p-8 bg-white text-center font-body" style={{ boxShadow: "var(--shadow-card)" }}>
            <CheckCircle2 size={28} className="mx-auto mb-2" style={{ color: "var(--status-green)" }} />
            <div style={{ fontSize: "15px", fontWeight: 600, color: "var(--dark)" }}>Nothing waits for you.</div>
            <div style={{ fontSize: "13px", color: "var(--mid)" }}>
              {me.role === "viewer" ? "Viewers read; decisions need an analyst or a compliance officer." : "New work appears here as it arrives."}
            </div>
          </div>
        )}
        {sections?.map((s) => (
          <section key={s.kind} aria-labelledby={`inbox-${s.kind}`} className="rounded-xl bg-white overflow-hidden" style={{ boxShadow: "var(--shadow-card)" }}>
            <h2 id={`inbox-${s.kind}`} className="flex items-center gap-2 px-4 py-3 font-body"
                style={{ fontSize: "14px", fontWeight: 700, color: s.kind === "overdue" ? "var(--status-red)" : "var(--dark)", borderBottom: "1px solid var(--light)" }}>
              {s.kind === "overdue" && <AlertTriangle size={16} />}
              {s.title}
              <span className="rounded-full px-2 tabular-nums" style={{ fontSize: "12px", background: "var(--light)", color: "var(--mid)" }}>{s.rows.length}</span>
            </h2>
            <ul>
              {s.rows.map((r) => (
                <li key={r.id} className="flex items-center gap-3 px-4 py-2.5 font-body" style={{ borderTop: "1px solid var(--light)" }}>
                  <div className="min-w-0 flex-1">
                    <div className="truncate" style={{ fontSize: "14px", color: "var(--dark)", fontWeight: 500 }}>
                      {r.title}
                      {r.mine && <span className="ml-2 rounded px-1.5" style={{ fontSize: "11px", background: "var(--primary-10)", color: "var(--primary)" }}>yours</span>}
                    </div>
                    <div className="truncate" style={{ fontSize: "12px", color: "var(--mid)" }}>{r.detail}</div>
                    {r.blockedReason && (
                      <div className="flex items-center gap-1 mt-0.5" style={{ fontSize: "12px", color: "#7A3800" }}>
                        <Lock size={12} /> {r.blockedReason}
                      </div>
                    )}
                  </div>
                  <span className="shrink-0 tabular-nums" style={{ fontSize: "12px", color: "var(--mid)" }} title={r.since}>{age(r.since)}</span>
                  <Link to={r.to} className="shrink-0 inline-flex items-center gap-1 rounded-md px-3 py-1.5"
                        style={{ fontSize: "13px", fontWeight: 600, background: r.blockedReason ? "var(--light)" : "var(--primary)", color: r.blockedReason ? "var(--mid)" : "#fff" }}>
                    {r.blockedReason ? "Open" : s.verb} <ArrowRight size={14} />
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>
    </div>
  );
}
