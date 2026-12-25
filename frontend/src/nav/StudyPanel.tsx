// Moderator panel for the navigation test. On with `?study=1`, off with `?study=0`. Results stay in this browser
// (localStorage) until exported as CSV: nothing is sent anywhere.
import { useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { Download, Play, Trash2 } from "lucide-react";
import { VARIANTS, type Variant } from "./variant";
import { firstCorrect, nextStep, summarize, toCsv, variantOrder, type Outcome, type StudyRecord, type StudyTask } from "./study";

const ON = "rca.study";
const DATA = "rca.study.records";

export function studyEnabled(): boolean {
  const q = new URLSearchParams(window.location.search).get("study");
  if (q === "1") localStorage.setItem(ON, "1");
  if (q === "0") localStorage.removeItem(ON);
  return localStorage.getItem(ON) === "1";
}

function load(): StudyRecord[] {
  try { return JSON.parse(localStorage.getItem(DATA) ?? "[]"); } catch { return []; }
}

const label = (v: Variant) => VARIANTS.find((x) => x.id === v)?.label ?? v;

interface Running { variant: Variant; task: StudyTask; position: number; start: number; firstRoute: string | null; changes: number }

export function StudyPanel({ setVariant }: { setVariant: (v: Variant) => void }) {
  const navigate = useNavigate();
  const location = useLocation();
  const [participant, setParticipant] = useState(1);
  const [records, setRecords] = useState<StudyRecord[]>(load);
  const [running, setRunning] = useState<Running | null>(null);
  const [showSummary, setShowSummary] = useState(false);
  const lastPath = useRef(location.pathname + location.search);

  useEffect(() => { localStorage.setItem(DATA, JSON.stringify(records)); }, [records]);

  // Every route change while a task runs; the first one is the "first click".
  useEffect(() => {
    const here = location.pathname + location.search;
    if (here === lastPath.current) return;
    lastPath.current = here;
    setRunning((r) => (r ? { ...r, firstRoute: r.firstRoute ?? here, changes: r.changes + 1 } : r));
  }, [location]);

  const step = nextStep(records, participant);

  const start = () => {
    if (!step) return;
    setVariant(step.variant);
    navigate("/");
    lastPath.current = "/";
    requestAnimationFrame(() => setRunning({ ...step, start: performance.now(), firstRoute: null, changes: 0 }));
  };

  const finish = (outcome: Outcome) => {
    if (!running) return;
    const rec: StudyRecord = {
      participant, position: running.position, variant: running.variant, task: running.task.id,
      seconds: Math.round((performance.now() - running.start) / 100) / 10,
      firstRoute: running.firstRoute, firstCorrect: firstCorrect(running.task, running.firstRoute),
      routeChanges: running.changes, outcome, at: new Date().toISOString(),
    };
    setRecords((rs) => [...rs, rec]);
    setRunning(null);
  };

  const exportCsv = () => {
    const url = URL.createObjectURL(new Blob([toCsv(records)], { type: "text/csv" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = `navigation-test-${new Date().toISOString().slice(0, 10)}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const done = records.filter((r) => r.participant === participant).length;

  return (
    <aside aria-label="Navigation test (moderator)" className="fixed bottom-3 right-3 z-[70] w-[360px] rounded-xl shadow-2xl font-body"
           style={{ background: "var(--dark)", color: "#fff", border: "2px solid var(--gold)" }}>
      <div className="flex items-center justify-between px-4 pt-3">
        <span style={{ fontSize: "11px", letterSpacing: "1.5px", textTransform: "uppercase", color: "var(--gold-light)" }}>Navigation test</span>
        <label className="flex items-center gap-2" style={{ fontSize: "12px" }}>
          Participant
          <input type="number" min={1} max={99} value={participant} disabled={!!running}
                 onChange={(e) => setParticipant(Math.max(1, Number(e.target.value) || 1))}
                 className="w-14 rounded px-2 py-0.5 text-[var(--dark)]" />
        </label>
      </div>
      <div className="px-4 pb-1" style={{ fontSize: "11px", color: "rgba(255,255,255,.6)" }}>
        Order: {variantOrder(participant).map(label).join(" → ")} · {done} of 20 done
      </div>

      <div className="px-4 py-3">
        {running ? (
          <>
            <div style={{ fontSize: "11px", color: "rgba(255,255,255,.6)" }}>{label(running.variant)} · task {running.task.id} of 4 · running</div>
            <p className="mt-1" style={{ fontSize: "15px", lineHeight: 1.4 }}>{running.task.text}</p>
            <div className="mt-3 flex gap-2">
              <button onClick={() => finish("done")} className="flex-1 rounded-md py-2" style={{ background: "var(--status-green)", fontWeight: 700, fontSize: "13px" }}>Done</button>
              <button onClick={() => finish("gave_up")} className="flex-1 rounded-md py-2" style={{ background: "var(--status-red)", fontWeight: 700, fontSize: "13px" }}>Gave up</button>
            </div>
          </>
        ) : step ? (
          <>
            <div style={{ fontSize: "11px", color: "rgba(255,255,255,.6)" }}>Next: {label(step.variant)} · task {step.task.id} of 4</div>
            <p className="mt-1" style={{ fontSize: "14px", lineHeight: 1.4, color: "rgba(255,255,255,.85)" }}>{step.task.text}</p>
            <button onClick={start} className="mt-3 w-full flex items-center justify-center gap-2 rounded-md py-2"
                    style={{ background: "var(--gold)", color: "var(--dark)", fontWeight: 700, fontSize: "13px" }}>
              <Play size={14} /> Start: switch to {label(step.variant)}, open the Dashboard, start the clock
            </button>
          </>
        ) : (
          <p style={{ fontSize: "14px" }}>Participant {participant} has finished. Change the number for the next one.</p>
        )}
      </div>

      <div className="flex items-center gap-3 px-4 py-2" style={{ borderTop: "1px solid rgba(255,255,255,.12)", fontSize: "12px" }}>
        <button onClick={() => setShowSummary(!showSummary)} className="underline">{showSummary ? "Hide" : "Results"} ({records.length})</button>
        <button onClick={exportCsv} disabled={!records.length} className="flex items-center gap-1 disabled:opacity-40"><Download size={13} /> CSV</button>
        <button onClick={() => { if (confirm("Delete every recorded result in this browser?")) setRecords([]); }}
                disabled={!records.length || !!running} className="ml-auto flex items-center gap-1 disabled:opacity-40"><Trash2 size={13} /> Clear</button>
      </div>

      {showSummary && (
        <table className="w-full mb-3" style={{ fontSize: "12px" }}>
          <thead><tr style={{ color: "rgba(255,255,255,.6)" }}>
            <th className="text-left pl-4 font-normal">Variant</th><th className="font-normal">Done</th><th className="font-normal">1st right</th><th className="pr-4 font-normal">Median s</th>
          </tr></thead>
          <tbody>
            {summarize(records).map((s) => (
              <tr key={s.variant}>
                <td className="pl-4">{label(s.variant)}</td>
                <td className="text-center tabular-nums">{s.done} of {s.tasks}</td>
                <td className="text-center tabular-nums">{s.firstRight} of {s.tasks}</td>
                <td className="text-center pr-4 tabular-nums">{s.medianSeconds ?? "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </aside>
  );
}
