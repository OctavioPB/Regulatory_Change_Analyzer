import { LogOut, UserRound } from "lucide-react";
import { useMe } from "../components/AuthGate";
import type { CountKey } from "./model";
import type { Counts } from "./useNavCounts";

export const ROLE_LABEL: Record<string, string> = {
  viewer: "Viewer",
  analyst: "Analyst",
  compliance_officer: "Compliance officer",
  admin: "Admin",
};

/** A count of waiting work. Red when something on that page is overdue. */
export function Badge({ k, counts, compact = false }: { k?: CountKey; counts: Counts; compact?: boolean }) {
  if (!k) return null;
  const n = counts[k];
  if (!n) return null;
  const urgent = k === "actions" && (counts.overdue ?? 0) > 0;
  return (
    <span aria-label={`${n} waiting${urgent ? ", some overdue" : ""}`}
          className={`inline-flex items-center justify-center rounded-full font-body tabular-nums ${compact ? "min-w-[16px] h-[16px] px-1" : "min-w-[20px] h-[18px] px-1.5"}`}
          style={{ fontSize: compact ? "10px" : "11px", fontWeight: 700,
                   background: urgent ? "var(--status-red)" : "var(--gold)", color: urgent ? "#fff" : "var(--dark)" }}>
      {n}
    </span>
  );
}

/** Who is signed in: every decision is recorded under this name. */
export function UserBlock({ dark = true, collapsed = false }: { dark?: boolean; collapsed?: boolean }) {
  const { me, signOut } = useMe();
  const fg = dark ? "rgba(255,255,255,.9)" : "var(--dark)";
  const sub = dark ? "rgba(255,255,255,.6)" : "var(--mid)";
  return (
    <div className="flex items-center gap-2 min-w-0" title={me.email ? `${me.email} · ${ROLE_LABEL[me.role]}` : ROLE_LABEL[me.role]}>
      <UserRound size={16} style={{ color: sub }} className="shrink-0" />
      {!collapsed && (
        <div className="min-w-0 leading-tight">
          <div className="truncate font-body" style={{ fontSize: "13px", fontWeight: 600, color: fg }}>{me.name}</div>
          <div className="truncate font-body" style={{ fontSize: "11px", color: sub }}>{ROLE_LABEL[me.role]}</div>
        </div>
      )}
      {me.auth_enabled && !collapsed && (
        <button onClick={signOut} className="ml-auto p-1 rounded hover:bg-white/10" title="Sign out" aria-label="Sign out"
                style={{ color: sub }}>
          <LogOut size={15} />
        </button>
      )}
    </div>
  );
}

export function Brand({ small = false }: { small?: boolean }) {
  return (
    <span className="leading-none select-none" style={{ fontFamily: "'Fraunces', Georgia, serif", fontSize: small ? "17px" : "20px", fontWeight: 300 }}>
      <span style={{ color: "#ffffff" }}>O</span>
      <em style={{ color: "var(--gold-light)", fontStyle: "italic" }}>PB</em>
    </span>
  );
}
