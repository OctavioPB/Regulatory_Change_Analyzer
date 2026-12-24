// Ctrl+K (⌘K) palette: jump to any page, or find a document, obligation or action by what it says.
// WAI-ARIA combobox + listbox: arrows move, Enter opens, Escape closes.
import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Search } from "lucide-react";
import { api, type Role } from "../api/client";
import { canUse, visibleItems } from "./model";
import { paletteResults, type PaletteRecords } from "./palette";

export function usePaletteShortcut(open: () => void) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const typing = e.target instanceof HTMLElement && (e.target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(e.target.tagName));
      if ((e.key.toLowerCase() === "k" && (e.ctrlKey || e.metaKey)) || (e.key === "/" && !typing)) {
        e.preventDefault();
        open();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open]);
}

export function CommandPalette({ role, onClose, includeInbox = false }: { role: Role; onClose: () => void; includeInbox?: boolean }) {
  const navigate = useNavigate();
  const [q, setQ] = useState("");
  const [records, setRecords] = useState<PaletteRecords>({});
  const [active, setActive] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const pages = useMemo(() => visibleItems(role).filter((i) => includeInbox || i.to !== "/inbox"), [role, includeInbox]);

  useEffect(() => {
    input.current?.focus();
    let alive = true;
    (async () => {
      const [documents, active_, proposed, actions] = await Promise.all([
        api.documents.list().catch(() => []),
        api.obligations.list("active").then((p) => p.items).catch(() => []),
        api.obligations.list("proposed").then((p) => p.items).catch(() => []),
        canUse(role, "analyst") ? api.actions.list("active").catch(() => []) : Promise.resolve([]),
      ]);
      if (alive) setRecords({ documents, obligations: [...proposed, ...active_], actions });
    })();
    return () => { alive = false; };
  }, [role]);

  const results = useMemo(() => paletteResults(q, pages, records), [q, pages, records]);
  useEffect(() => setActive(0), [q]);

  const go = (i: number) => {
    const r = results[i];
    if (!r) return;
    onClose();
    navigate(r.to);
  };
  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === "ArrowDown") { e.preventDefault(); setActive((a) => Math.min(a + 1, results.length - 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => Math.max(a - 1, 0)); }
    else if (e.key === "Enter") { e.preventDefault(); go(active); }
    else if (e.key === "Escape") { e.preventDefault(); onClose(); }
  };
  useEffect(() => { document.getElementById(`pal-${active}`)?.scrollIntoView({ block: "nearest" }); }, [active]);

  return (
    <div className="fixed inset-0 z-[60] flex items-start justify-center pt-[12vh]" style={{ background: "rgba(28,28,46,.45)" }}
         onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div role="dialog" aria-modal="true" aria-label="Search or jump to" className="w-[640px] max-w-[92vw] rounded-xl bg-white shadow-2xl overflow-hidden font-body">
        <div className="flex items-center gap-3 px-4" style={{ borderBottom: "1px solid #E5E7EB" }}>
          <Search size={18} style={{ color: "var(--mid)" }} />
          <input ref={input} value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={onKey}
                 role="combobox" aria-expanded="true" aria-controls="palette-list" aria-autocomplete="list"
                 aria-activedescendant={results[active] ? `pal-${active}` : undefined}
                 placeholder="Search pages, documents, obligations, actions…"
                 className="flex-1 h-[52px] outline-none bg-transparent" style={{ fontSize: "15px", color: "var(--dark)" }} />
          <kbd className="rounded px-1.5 py-0.5" style={{ fontSize: "11px", background: "var(--light)", color: "var(--mid)" }}>Esc</kbd>
        </div>
        <ul id="palette-list" role="listbox" aria-label="Results" className="max-h-[56vh] overflow-y-auto py-1">
          {results.length === 0 && <li className="px-4 py-6 text-center" style={{ fontSize: "13px", color: "var(--mid)" }}>Nothing matches “{q}”.</li>}
          {results.map((r, i) => (
            <li key={r.id}>
              {(i === 0 || results[i - 1].section !== r.section) && (
                <div className="px-4 pt-2 pb-1" style={{ fontSize: "11px", letterSpacing: "1.2px", textTransform: "uppercase", color: "var(--mid)" }}>{r.section}</div>
              )}
              <div id={`pal-${i}`} role="option" aria-selected={i === active} onMouseEnter={() => setActive(i)} onClick={() => go(i)}
                   className="mx-2 px-3 py-2 rounded-md cursor-pointer" style={{ background: i === active ? "var(--primary-10)" : undefined }}>
                <div className="truncate" style={{ fontSize: "14px", fontWeight: 600, color: "var(--dark)" }}>{r.label}</div>
                <div className="truncate" style={{ fontSize: "12px", color: "var(--mid)" }}>{r.detail}</div>
              </div>
            </li>
          ))}
        </ul>
        <div className="flex gap-4 px-4 py-2" style={{ borderTop: "1px solid #E5E7EB", fontSize: "11px", color: "var(--mid)" }}>
          <span>↑↓ move</span><span>Enter open</span><span>Ctrl K or / anywhere</span>
        </div>
      </div>
    </div>
  );
}
