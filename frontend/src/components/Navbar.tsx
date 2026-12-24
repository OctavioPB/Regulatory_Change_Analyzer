import { useEffect, useRef, useState } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { LayoutDashboard, Bell, ClipboardCheck, Filter, ListChecks, Scale, FileText, ShieldCheck, Play, TrendingUp, Flame, MessageSquare, FileSignature, Info, UserCog, UserRound, LogOut, ChevronDown } from "lucide-react";
import { useMe } from "./AuthGate";

// The daily workflow, in order. Everything else sits under "More" so the bar fits on one line.
const nav = [
  { to: "/",         label: "Dashboard",   icon: LayoutDashboard },
  { to: "/triage",   label: "Triage",      icon: Filter },
  { to: "/alerts",   label: "Alerts",      icon: Bell },
  { to: "/reviews",  label: "Reviews",     icon: ClipboardCheck },
  { to: "/actions",  label: "Actions",     icon: ListChecks },
  { to: "/obligations", label: "Obligations", icon: Scale },
  { to: "/documents",label: "Documents",   icon: FileText },
  { to: "/chat",     label: "Chat",        icon: MessageSquare },
];

const more = [
  { to: "/audit",    label: "Audit Trail", icon: ShieldCheck },
  { to: "/addendum", label: "Addendum",    icon: FileSignature },
  { to: "/heatmap",  label: "Heatmap",     icon: Flame },
  { to: "/trends",   label: "Trends",      icon: TrendingUp },
  { to: "/pipeline", label: "Pipeline",    icon: Play },
  { to: "/info",     label: "Info",        icon: Info },
];

const linkClass = (isActive: boolean) =>
  `flex items-center gap-1 px-2.5 py-1 text-[10px] font-medium tracking-wide whitespace-nowrap transition-colors border-b-2 ${
    isActive ? "border-gold" : "text-white/50 border-transparent hover:text-white/80"
  }`;

function MoreMenu({ items }: { items: typeof more }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const { pathname } = useLocation();
  const active = items.some((i) => pathname === i.to);
  useEffect(() => setOpen(false), [pathname]);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc); };
  }, [open]);
  return (
    <div className="relative" ref={ref}>
      <button className={linkClass(active)} style={active ? { color: "var(--gold)" } : undefined}
              aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen(!open)}>
        More <ChevronDown size={11} strokeWidth={2} />
      </button>
      {open && (
        <div role="menu" className="absolute right-0 mt-1 min-w-[160px] rounded-lg py-1 shadow-xl"
             style={{ background: "rgba(0,51,102,.98)", border: "1px solid rgba(255,255,255,.12)" }}>
          {items.map(({ to, label, icon: Icon }) => (
            <NavLink key={to} to={to} role="menuitem"
                     style={({ isActive }) => (isActive ? { color: "var(--gold)" } : undefined)}
                     className={({ isActive }) =>
                       `flex items-center gap-2 px-3 py-1.5 text-[11px] whitespace-nowrap ${isActive ? "" : "text-white/70 hover:text-white"}`}>
              <Icon size={12} strokeWidth={2} /> {label}
            </NavLink>
          ))}
        </div>
      )}
    </div>
  );
}

const ROLE_LABEL: Record<string, string> = {
  viewer: "Viewer",
  analyst: "Analyst",
  compliance_officer: "Compliance officer",
  admin: "Admin",
};

export function Navbar() {
  const { me, signOut } = useMe();
  const extra = me.role === "admin" ? [...more, { to: "/users", label: "Users", icon: UserCog }] : more;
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
        {nav.map(({ to, label, icon: Icon }) => (
          <NavLink
            key={to}
            to={to}
            end={to === "/"}
            style={({ isActive }) =>
              isActive ? { color: "var(--gold)" } : undefined
            }
            className={({ isActive }) => linkClass(isActive)}
          >
            <Icon size={11} strokeWidth={2} />
            {label}
          </NavLink>
        ))}
        <MoreMenu items={extra} />

        {/* Who is signed in: decisions are recorded under this name */}
        <div
          className="flex items-center gap-1.5 ml-3 pl-3"
          style={{ borderLeft: "1px solid rgba(255,255,255,.15)" }}
          title={me.email ? `${me.email} · ${ROLE_LABEL[me.role]}` : ROLE_LABEL[me.role]}
        >
          <UserRound size={11} className="text-white/60" />
          <span className="text-white/80 text-[10px] font-medium whitespace-nowrap">{me.name}</span>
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
