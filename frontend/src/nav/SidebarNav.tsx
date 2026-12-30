// Proposal A: a vertical sidebar grouped by the stage of the compliance chain, with live counts.
// Vertical navigation holds many items and stays scannable; groups tell the user where a page sits in the flow.
// The combined proposal (D) is the same sidebar with "My work" first and the Ctrl+K search on top.
import { useCallback, useState } from "react";
import { NavLink } from "react-router-dom";
import { PanelLeftClose, PanelLeftOpen, Search } from "lucide-react";
import { CommandPalette, usePaletteShortcut } from "./CommandPalette";
import { useMe } from "../components/AuthGate";
import { GROUP_LABEL, grouped, visibleItems } from "./model";
import { useNavCounts } from "./useNavCounts";
import { Badge, Brand, UserBlock } from "./parts";

const KEY = "rca.sidebar.collapsed";

export function SidebarNav({ combined = false }: { combined?: boolean }) {
  const { me } = useMe();
  const [palette, setPalette] = useState(false);
  const openPalette = useCallback(() => { if (combined) setPalette(true); }, [combined]);
  usePaletteShortcut(openPalette);
  const counts = useNavCounts(me.role);
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem(KEY) === "1");
  const toggle = () => { localStorage.setItem(KEY, collapsed ? "0" : "1"); setCollapsed(!collapsed); };
  const groups = grouped(visibleItems(me.role).filter((i) => combined || i.to !== "/inbox"));

  return (
    <nav aria-label="Main" className="h-screen shrink-0 flex flex-col transition-[width] duration-150"
         style={{ width: collapsed ? 64 : 236, background: "var(--primary)", borderRight: "1px solid rgba(255,255,255,.08)" }}>
      <div className="flex items-center gap-2 px-4 h-[52px] shrink-0" style={{ borderBottom: "1px solid rgba(255,255,255,.08)" }}>
        <Brand />
        {!collapsed && (
          <span className="text-white/70 font-body leading-tight" style={{ fontSize: "11px", letterSpacing: "1.5px", textTransform: "uppercase" }}>
            Regulatory<br />Change Analyzer
          </span>
        )}
      </div>

      {combined && (
        <div className="px-3 pt-3 shrink-0">
          <button onClick={openPalette} aria-label="Search or jump to (Ctrl+K)" title="Search or jump to (Ctrl+K)"
                  className="w-full flex items-center gap-2 rounded-md px-3 py-2 font-body text-white/80 hover:text-white"
                  style={{ background: "rgba(255,255,255,.1)", border: "1px solid rgba(255,255,255,.15)", fontSize: "13px" }}>
            <Search size={15} className="shrink-0" />
            {!collapsed && <><span className="whitespace-nowrap">Search…</span> <kbd className="ml-auto rounded px-1.5 whitespace-nowrap" style={{ fontSize: "11px", background: "rgba(255,255,255,.15)" }}>Ctrl K</kbd></>}
          </button>
        </div>
      )}
      <div className="flex-1 overflow-y-auto py-2">
        {groups.map(([g, items]) => (
          <div key={g} className="mb-2">
            {!collapsed ? (
              <div className="px-4 pt-2 pb-1 font-body" style={{ fontSize: "11px", letterSpacing: "1.5px", textTransform: "uppercase", color: "var(--gold-light)" }}>
                {GROUP_LABEL[g]}
              </div>
            ) : <div className="mx-4 my-2 h-px bg-white/10" />}
            {items.map(({ to, label, icon: Icon, count, hint }) => (
              <NavLink key={to} to={to} end={to === "/"} title={collapsed ? `${label}: ${hint}` : hint}
                       className={({ isActive }) =>
                         `relative flex items-center gap-3 mx-2 px-3 py-2 rounded-md font-body transition-colors ${
                           isActive ? "bg-white/10 text-white" : "text-white/80 hover:bg-white/5 hover:text-white"}`}
                       style={{ fontSize: "14px" }}>
                {({ isActive }) => (
                  <>
                    {isActive && <span aria-hidden className="absolute left-0 top-1.5 bottom-1.5 w-[3px] rounded" style={{ background: "var(--gold)" }} />}
                    <Icon size={17} strokeWidth={1.8} className="shrink-0" style={isActive ? { color: "var(--gold-light)" } : undefined} />
                    {!collapsed && <span className="truncate">{label}</span>}
                    {!collapsed ? <span className="ml-auto"><Badge k={count} counts={counts} /></span>
                      : <span className="absolute top-0.5 right-1"><Badge k={count} counts={counts} compact /></span>}
                  </>
                )}
              </NavLink>
            ))}
          </div>
        ))}
      </div>

      <div className="shrink-0 px-3 py-3 flex flex-col gap-2" style={{ borderTop: "1px solid rgba(255,255,255,.08)" }}>
        <UserBlock collapsed={collapsed} />
        <button onClick={toggle} aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
                className="flex items-center gap-2 px-1 py-1 rounded text-white/60 hover:text-white font-body" style={{ fontSize: "12px" }}>
          {collapsed ? <PanelLeftOpen size={16} /> : <><PanelLeftClose size={16} /> Collapse</>}
        </button>
      </div>
      {palette && <CommandPalette role={me.role} includeInbox onClose={() => setPalette(false)} />}
    </nav>
  );
}
