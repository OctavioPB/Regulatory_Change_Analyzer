// Proposal C: four menus named after the stage of the work, each item with one line saying what you do there,
// and a visible search box that opens the Ctrl+K palette.
import { useCallback, useEffect, useRef, useState } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { ChevronDown, LayoutDashboard, Search } from "lucide-react";
import { useMe } from "../components/AuthGate";
import { activeItem, visibleItems, type NavItem } from "./model";
import { useNavCounts, type Counts } from "./useNavCounts";
import { Badge, Brand, UserBlock } from "./parts";
import { CommandPalette, usePaletteShortcut } from "./CommandPalette";

export const MENUS: { label: string; routes: string[] }[] = [
  { label: "Assess", routes: ["/documents", "/triage", "/alerts", "/reviews"] },
  { label: "Act", routes: ["/actions", "/addendum"] },
  { label: "Prove", routes: ["/obligations", "/audit", "/heatmap"] },
  { label: "Explore", routes: ["/trends", "/chat", "/pipeline", "/info", "/users"] },
];

function Menu({ label, items, counts }: { label: string; items: NavItem[]; counts: Counts }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const { pathname } = useLocation();
  const current = activeItem(pathname);
  const active = items.some((i) => i.to === current?.to);
  const waiting = items.reduce((n, i) => n + (i.count && i.count !== "inbox" ? counts[i.count] ?? 0 : 0), 0);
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
      <button aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen(!open)}
              className={`flex items-center gap-1.5 px-3 h-[52px] font-body border-b-[3px] ${active ? "text-white" : "text-white/80 hover:text-white"}`}
              style={{ fontSize: "14px", fontWeight: active ? 700 : 500, borderColor: active ? "var(--gold)" : "transparent" }}>
        {label}
        {waiting > 0 && <span className="rounded-full px-1.5 tabular-nums" style={{ fontSize: "11px", fontWeight: 700, background: "var(--gold)", color: "var(--dark)" }}>{waiting}</span>}
        <ChevronDown size={14} />
      </button>
      {open && (
        <div role="menu" className="absolute left-0 mt-0 w-[320px] rounded-b-xl py-2 shadow-2xl bg-white z-50">
          {items.map(({ to, label: l, icon: Icon, hint, count }) => (
            <NavLink key={to} to={to} role="menuitem"
                     className={({ isActive }) => `flex items-start gap-3 px-4 py-2 font-body ${isActive ? "bg-[var(--primary-10)]" : "hover:bg-[var(--light)]"}`}>
              <Icon size={18} className="mt-0.5 shrink-0" style={{ color: "var(--primary)" }} />
              <span className="min-w-0 flex-1">
                <span className="flex items-center gap-2" style={{ fontSize: "14px", fontWeight: 600, color: "var(--dark)" }}>{l} <Badge k={count} counts={counts} compact /></span>
                <span className="block" style={{ fontSize: "12px", color: "var(--mid)" }}>{hint}</span>
              </span>
            </NavLink>
          ))}
        </div>
      )}
    </div>
  );
}

export function MenuNav() {
  const { me } = useMe();
  const counts = useNavCounts(me.role);
  const [palette, setPalette] = useState(false);
  const openPalette = useCallback(() => setPalette(true), []);
  usePaletteShortcut(openPalette);
  const visible = visibleItems(me.role);
  const pick = (routes: string[]) => routes.map((r) => visible.find((i) => i.to === r)).filter(Boolean) as NavItem[];
  const { pathname } = useLocation();

  return (
    <header className="shrink-0 sticky top-0 z-40" style={{ background: "var(--primary)", borderBottom: "1px solid rgba(255,255,255,.08)" }}>
      <nav aria-label="Main" className="h-[52px] flex items-center gap-1 px-5">
        <NavLink to="/" className="mr-3" aria-label="Dashboard"><Brand /></NavLink>
        <NavLink to="/" end className={`flex items-center gap-1.5 px-3 h-[52px] font-body border-b-[3px] ${pathname === "/" ? "text-white" : "text-white/80 hover:text-white"}`}
                 style={{ fontSize: "14px", fontWeight: pathname === "/" ? 700 : 500, borderColor: pathname === "/" ? "var(--gold)" : "transparent" }}>
          <LayoutDashboard size={16} /> Dashboard
        </NavLink>
        {MENUS.map((m) => <Menu key={m.label} label={m.label} items={pick(m.routes)} counts={counts} />)}
        <button onClick={openPalette} aria-label="Search or jump to (Ctrl+K)"
                className="ml-auto flex items-center gap-2 rounded-md px-3 py-1.5 font-body text-white/80 hover:text-white"
                style={{ background: "rgba(255,255,255,.1)", border: "1px solid rgba(255,255,255,.15)", fontSize: "13px", minWidth: 260 }}>
          <Search size={15} /> Search or jump to…
          <kbd className="ml-auto rounded px-1.5" style={{ fontSize: "11px", background: "rgba(255,255,255,.15)" }}>Ctrl K</kbd>
        </button>
        <div className="ml-3 pl-3" style={{ borderLeft: "1px solid rgba(255,255,255,.15)" }}><UserBlock /></div>
      </nav>
      {palette && <CommandPalette role={me.role} onClose={() => setPalette(false)} />}
    </header>
  );
}
