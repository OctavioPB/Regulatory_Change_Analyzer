// A small moderated navigation test: each participant does the same four tasks in every variant.
// Records time to completion and the first page they went to ("first click"), in the browser only.
import type { Variant } from "./variant";

export interface StudyTask {
  id: number;
  text: string;
  /** Pages from which the task can be done: a first destination among them counts as a right first click. */
  targets: string[];
}

// Phrased so nobody changes data: the participant points at the control instead of using it,
// so the demo database needs no reset between participants.
export const TASKS: StudyTask[] = [
  { id: 1, text: "Find the action that is overdue, and say who owns it.", targets: ["/actions", "/inbox"] },
  { id: 2, text: "Find an action that is waiting to be verified, and point to where you would verify it. Do not click it.", targets: ["/actions", "/inbox"] },
  { id: 3, text: "Find the obligation that comes from article 48 Bis 1 of the Ley de Instituciones de Crédito.", targets: ["/obligations"] },
  { id: 4, text: "An SEC rule on settlement (T+1) is waiting. Go to where you would decide whether it applies to us, and point to the control. Do not decide.", targets: ["/triage", "/inbox"] },
];

export const STUDY_VARIANTS: Variant[] = ["current", "a", "b", "c", "d"];

export type Outcome = "done" | "gave_up";

export interface StudyRecord {
  participant: number;
  position: number;          // 1st, 2nd… variant this participant saw: learning shows up here
  variant: Variant;
  task: number;
  seconds: number;
  firstRoute: string | null;
  firstCorrect: boolean;
  routeChanges: number;
  outcome: Outcome;
  at: string;
}

/** Variant order for a participant: a rotation (Latin square), so each variant is seen first by someone. */
export function variantOrder(participant: number, variants: Variant[] = STUDY_VARIANTS): Variant[] {
  const k = ((participant - 1) % variants.length + variants.length) % variants.length;
  return [...variants.slice(k), ...variants.slice(0, k)];
}

/** The next (variant, task) this participant has not done, or null when finished. */
export function nextStep(records: StudyRecord[], participant: number): { variant: Variant; task: StudyTask; position: number } | null {
  const order = variantOrder(participant);
  for (const [i, variant] of order.entries()) {
    for (const task of TASKS) {
      if (!records.some((r) => r.participant === participant && r.variant === variant && r.task === task.id)) {
        return { variant, task, position: i + 1 };
      }
    }
  }
  return null;
}

/** Path only: "/obligations?tab=x" counts as "/obligations". */
export function firstCorrect(task: StudyTask, route: string | null): boolean {
  if (!route) return false;
  const path = route.split("?")[0];
  return task.targets.includes(path);
}

function median(xs: number[]): number | null {
  if (!xs.length) return null;
  const s = [...xs].sort((a, b) => a - b);
  const m = Math.floor(s.length / 2);
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
}

export interface VariantSummary {
  variant: Variant;
  tasks: number;
  done: number;
  firstRight: number;
  medianSeconds: number | null;
  participants: number;
}

/** Counts, not only rates: "7 of 20", with the median time of completed tasks. */
export function summarize(records: StudyRecord[], variants: Variant[] = STUDY_VARIANTS): VariantSummary[] {
  return variants.map((variant) => {
    const rs = records.filter((r) => r.variant === variant);
    return {
      variant,
      tasks: rs.length,
      done: rs.filter((r) => r.outcome === "done").length,
      firstRight: rs.filter((r) => r.firstCorrect).length,
      medianSeconds: median(rs.filter((r) => r.outcome === "done").map((r) => r.seconds)),
      participants: new Set(rs.map((r) => r.participant)).size,
    };
  });
}

const COLUMNS: (keyof StudyRecord)[] = ["participant", "position", "variant", "task", "seconds", "firstRoute", "firstCorrect", "routeChanges", "outcome", "at"];

export function toCsv(records: StudyRecord[]): string {
  const cell = (v: unknown) => {
    const s = v === null || v === undefined ? "" : String(v);
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  return [COLUMNS.join(","), ...records.map((r) => COLUMNS.map((c) => cell(r[c])).join(","))].join("\n") + "\n";
}
