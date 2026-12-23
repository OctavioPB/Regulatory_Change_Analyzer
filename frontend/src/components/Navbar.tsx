import { NavLink } from "react-router-dom";
import { LayoutDashboard, Bell, ClipboardCheck, Filter, ListChecks, Scale, FileText, ShieldCheck, Play, TrendingUp, Flame, MessageSquare, FileSignature, Info, UserCog, UserRound, LogOut } from "lucide-react";
import { useMe } from "./AuthGate";

const nav = [
  { to: "/",         label: "Dashboard",   icon: LayoutDashboard },
  { to: "/alerts",   label: "Alerts",      icon: Bell },
  { to: "/triage",   label: "Triage",      icon: Filter },
  { to: "/reviews",  label: "Reviews",     icon: ClipboardCheck },
  { to: "/actions",  label: "Actions",     icon: ListChecks },
  { to: "/obligations", label: "Obligations", icon: Scale },
  { to: "/documents",label: "Documents",   icon: FileText },
  { to: "/audit",    label: "Audit Trail", icon: ShieldCheck },
  { to: "/heatmap",  label: "Heatmap",     icon: Flame },
  { to: "/trends",   label: "Trends",      icon: TrendingUp },
  { to: "/chat",     label: "Chat",        icon: MessageSquare },
  { to: "/addendum", label: "Addendum",   icon: FileSignature },
  { to: "/pipeline", label: "Pipeline",    icon: Play },
  { to: "/info",     label: "Info",        icon: Info },
];

const ROLE_LABEL: Record<string, string> = {
  viewer: "Viewer",
  analyst: "Analyst",
  compliance_officer: "Compliance officer",
  admin: "Admin",
};

export function Navbar() {
  const { me, signOut } = useMe();
  const links = me.role === "admin" ? [...nav, { to: "/users", label: "Users", icon: UserCog }] : nav;
  return (
    <nav
      className="h-[44px] sticky top-0 z-40 flex items-center justify-between px-5 shrink-0"
      style={{
        background: "rgba(0,51,102,.97)",
        backdropFilter: "blur(12px)",
        borderBottom: "1px solid rgba(255,255,255,.08)",
      }}
    >
      {/* Left: monogram + app name */}
      <div className="flex items-center gap-2">
        <span
          className="leading-none select-none"
          style={{ fontFamily: "'Fraunces', Georgia, serif", fontSize: "17px", fontWeight: 300 }}
        >
          <span style={{ color: "#ffffff" }}>O</span>
          <em style={{ color: "var(--gold-light)", fontStyle: "italic" }}>PB</em>
        </span>
        <span
          className="text-white/40 hidden sm:block"
          style={{ fontSize: "9px", letterSpacing: "3px", textTransform: "uppercase" }}
        >
          Regulatory Change Analyzer
        </span>
      </div>

      {/* Right: nav links */}
      <div className="flex items-center">
        {links.map(({ to, label, icon: Icon }) => (
          <NavLink
            key={to}
            to={to}
            end={to === "/"}
            style={({ isActive }) =>
              isActive ? { color: "var(--gold)" } : undefined
            }
            className={({ isActive }) =>
              `flex items-center gap-1 px-2.5 py-1 text-[10px] font-medium tracking-wide transition-colors border-b-2 ${
                isActive
                  ? "border-gold"
                  : "text-white/50 border-transparent hover:text-white/80"
              }`
            }
          >
            <Icon size={11} strokeWidth={2} />
            {label}
          </NavLink>
        ))}

        {/* Who is signed in: decisions are recorded under this name */}
        <div
          className="flex items-center gap-1.5 ml-3 pl-3"
          style={{ borderLeft: "1px solid rgba(255,255,255,.15)" }}
          title={me.email ? `${me.email} · ${ROLE_LABEL[me.role]}` : ROLE_LABEL[me.role]}
        >
          <UserRound size={11} className="text-white/60" />
          <span className="text-white/80 text-[10px] font-medium">{me.name}</span>
          {me.auth_enabled && (
            <button
              onClick={signOut}
              className="flex items-center text-white/50 hover:text-white/80 ml-1"
              title="Sign out"
              aria-label="Sign out"
            >
              <LogOut size={11} />
            </button>
          )}
        </div>
      </div>
    </nav>
  );
}
