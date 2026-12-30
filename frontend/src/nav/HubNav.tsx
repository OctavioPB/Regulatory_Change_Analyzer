// Proposal B: "My work" first, then four hubs. The second row shows the pages of the hub you are in
// (local navigation), so the top level stays at five choices however many pages are added.
import { useEffect, useRef, useState } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { Settings } from "lucide-react";
import { useMe } from "../components/AuthGate";
import { NAV, activeItem, visibleItems, type NavItem } from "./model";
import { useNavCounts } from "./useNavCounts";
import { Badge, Brand, UserBlock } from "./parts";

interface Hub { id: string; label: string; routes: string[] }

export const HUBS: Hub[] = [
  { id: "work", label: "My work", routes: ["/inbox"] },
  { id: "regs", label: "Regulations", routes: ["/documents", "/triage", "/alerts", "/trends"] },
  { id: "remediate", label: "Remediation", routes: ["/reviews", "/actions", "/addendum"] },
  { id: "register", label: "Register", routes: ["/obligations", "/audit"] },
  { id: "insights", label: "Insights", routes: ["/", "/heatmap", "/chat"] },
];
const SETTINGS = ["/pipeline", "/users", "/info"];

export function hubOf(pathname: string): Hub | undefined {
  const item = activeItem(pathname);
  return item && HUBS.find((h) => h.routes.includes(item.to));
}

function SettingsMenu({ items }: { items: NavItem[] }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const { pathname } = useLocation();
  useEffect(() => setOpen(false), [pathname]);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc); };
  }, [open]);
  if (!items.length) return null;
  return (
    <div className="relative" ref={ref}>
      <button aria-haspopup="menu" aria-expanded={open} aria-label="Settings and tools" onClick={() => setOpen(!open)}
              className="p-2 rounded-md text-white/80 hover:text-white hover:bg-white/10">
        <Settings size={17} />
      </button>
      {open && (
        <div role="menu" className="absolute right-0 mt-1 min-w-[220px] rounded-lg py-1 shadow-xl bg-white z-50">
          {items.map(({ to, label, icon: Icon, hint }) => (
            <NavLink key={to} to={to} role="menuitem" className="flex items-start gap-2 px-3 py-2 hover:bg-[var(--light)] font-body">
              <Icon size={16} className="mt-0.5" style={{ color: "var(--primary)" }} />
              <span><span className="block" style={{ fontSize: "13px", fontWeight: 600, color: "var(--dark)" }}>{label}</span>
                <span className="block" style={{ fontSize: "12px", color: "var(--mid)" }}>{hint}</span></span>
            </NavLink>
          ))}
        </div>
      )}
    </div>
  );
}

export function HubNav() {
  const { me } = useMe();
  const counts = useNavCounts(me.role);
  const { pathname } = useLocation();
  const visible = visibleItems(me.role);
  const byRoute = (r: string) => visible.find((i) => i.to === r);
  const current = hubOf(pathname);
  const tabs = current && current.routes.length > 1 ? current.routes.map(byRoute).filter(Boolean) as NavItem[] : [];
  const hubCount = (h: Hub) => h.routes.reduce((n, r) => {
    const k = NAV.find((i) => i.to === r)?.count;
    return n + (k && k !== "inbox" && h.id !== "work" ? counts[k] ?? 0 : 0);
  }, 0);

  return (
    <header className="shrink-0 sticky top-0 z-40" style={{ background: "var(--primary)" }}>
      <nav aria-label="Main" className="h-[52px] flex items-center gap-1 px-5" style={{ borderBottom: "1px solid rgba(255,255,255,.08)" }}>
        <NavLink to="/inbox" className="mr-4 flex items-center gap-2" aria-label="My work"><Brand /></NavLink>
        {HUBS.map((h) => {
          const first = h.routes.map(byRoute).find(Boolean);
          if (!first) return null;
          const active = current?.id === h.id;
          const n = h.id === "work" ? counts.inbox ?? 0 : hubCount(h);
          return (
            <NavLink key={h.id} to={first.to} end={first.to === "/"} aria-current={active ? "page" : undefined}
                     className={`flex items-center gap-2 px-3 h-[52px] font-body border-b-[3px] transition-colors ${
                       active ? "text-white" : "text-white/75 border-transparent hover:text-white"}`}
                     style={{ fontSize: "14px", fontWeight: active ? 700 : 500, borderColor: active ? "var(--gold)" : "transparent" }}>
              {h.label}
              {n > 0 && <Badge k={h.id === "work" ? "inbox" : undefined} counts={counts} />}
              {n > 0 && h.id !== "work" && (
                <span className="rounded-full px-1.5 tabular-nums" style={{ fontSize: "11px", fontWeight: 700, background: "rgba(255,255,255,.15)" }}>{n}</span>
              )}
            </NavLink>
          );
        })}
        <div className="ml-auto flex items-center gap-3">
          <SettingsMenu items={SETTINGS.map(byRoute).filter(Boolean) as NavItem[]} />
          <div className="pl-3" style={{ borderLeft: "1px solid rgba(255,255,255,.15)" }}><UserBlock /></div>
        </div>
      </nav>
      {tabs.length > 0 && (
        <nav aria-label={`${current?.label} pages`} className="h-[42px] flex items-center gap-1 px-5 bg-white" style={{ borderBottom: "1px solid #E5E7EB" }}>
          {tabs.map(({ to, label, icon: Icon, count, hint }) => (
            <NavLink key={to} to={to} end={to === "/"} title={hint}
                     className={({ isActive }) => `flex items-center gap-2 px-3 py-1.5 rounded-md font-body ${isActive ? "" : "hover:bg-[var(--light)]"}`}
                     style={({ isActive }) => ({ fontSize: "13px", fontWeight: isActive ? 700 : 500,
                                                color: isActive ? "var(--primary)" : "var(--mid)", background: isActive ? "var(--primary-10)" : undefined })}>
              <Icon size={15} /> {label} <Badge k={count} counts={counts} compact />
            </NavLink>
          ))}
        </nav>
      )}
    </header>
  );
}
