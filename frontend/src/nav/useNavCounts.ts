import { useEffect, useState } from "react";
import { useLocation } from "react-router-dom";
import { api, type Role } from "../api/client";
import { canUse, type CountKey } from "./model";

export type Counts = Partial<Record<CountKey, number>> & { overdue?: number };

/** Who can act on each kind of waiting work (the API enforces the same roles). */
export const ACTS_ON: Record<Exclude<CountKey, "inbox">, Role> = {
  triage: "analyst",
  reviews: "compliance_officer",
  actions: "analyst",
  obligations: "analyst",
};

/** Counts of work waiting for this role. A count is shown only to a role that can act on it. */
export function countsFor(role: Role, raw: { triage?: number; reviews?: number; actions?: number; overdue?: number; obligations?: number }): Counts {
  const out: Counts = {};
  let inbox = 0;
  for (const key of Object.keys(ACTS_ON) as (keyof typeof ACTS_ON)[]) {
    const n = raw[key];
    if (n === undefined || !canUse(role, ACTS_ON[key])) continue;
    out[key] = n;
    inbox += n;
  }
  out.inbox = inbox;
  if (canUse(role, ACTS_ON.actions)) out.overdue = raw.overdue ?? 0;
  return out;
}

/** Live counts for the navigation, refreshed on every route change and every minute. */
export function useNavCounts(role: Role): Counts {
  const { pathname } = useLocation();
  const [counts, setCounts] = useState<Counts>({});
  useEffect(() => {
    let alive = true;
    const load = async () => {
      try {
        const [s, cov] = await Promise.all([api.stats(), api.obligations.coverage().catch(() => null)]);
        if (!alive) return;
        setCounts(countsFor(role, {
          triage: s.triage?.pending,
          reviews: s.impact_items.pending_review,
          actions: s.actions ? s.actions.overdue + s.actions.awaiting_verification : undefined,
          overdue: s.actions?.overdue,
          obligations: cov?.proposed,
        }));
      } catch { /* counts are a hint: navigation keeps working without them */ }
    };
    load();
    const t = setInterval(load, 60_000);
    return () => { alive = false; clearInterval(t); };
  }, [pathname, role]);
  return counts;
}
