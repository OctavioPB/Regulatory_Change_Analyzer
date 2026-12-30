// Prototype switch between navigation proposals, so they can be compared on the same data.
// `?nav=a|b|c|d|current` picks one and remembers it in localStorage (a display preference, not a secret).
import { useEffect, useState } from "react";

export type Variant = "current" | "a" | "b" | "c" | "d";

export const VARIANTS: { id: Variant; label: string; title: string }[] = [
  { id: "current", label: "Current", title: "Today's top bar with a More menu" },
  { id: "a", label: "A · Sidebar", title: "Grouped sidebar by workflow stage, with live counts" },
  { id: "b", label: "B · My work", title: "One inbox of what waits for you, with hubs and sub-tabs" },
  { id: "c", label: "C · Search", title: "Grouped menus with descriptions and a Ctrl+K command palette" },
  { id: "d", label: "D · Combined", title: "A's sidebar, C's search on top, B's My work first" },
];

const KEY = "rca.nav";

function initial(): Variant {
  const fromUrl = new URLSearchParams(window.location.search).get("nav");
  const ok = (v: string | null): v is Variant => VARIANTS.some((x) => x.id === v);
  if (ok(fromUrl)) {
    localStorage.setItem(KEY, fromUrl);
    return fromUrl;
  }
  const saved = localStorage.getItem(KEY);
  return ok(saved) ? saved : "current";
}

export function useVariant(): [Variant, (v: Variant) => void] {
  const [v, setV] = useState<Variant>(initial);
  useEffect(() => { localStorage.setItem(KEY, v); }, [v]);
  return [v, setV];
}

/** Floating switcher, bottom left: only for comparing the prototypes. */
export function VariantSwitcher({ value, onChange }: { value: Variant; onChange: (v: Variant) => void }) {
  return (
    <div role="radiogroup" aria-label="Navigation prototype"
         className="fixed bottom-3 left-1/2 -translate-x-1/2 z-50 flex items-center gap-1 rounded-full px-2 py-1 shadow-xl font-body"
         style={{ background: "var(--dark)", border: "1px solid rgba(255,255,255,.15)" }}>
      <span className="text-white/60 px-2" style={{ fontSize: "11px" }}>Navigation prototype</span>
      {VARIANTS.map((x) => (
        <button key={x.id} role="radio" aria-checked={value === x.id} title={x.title} onClick={() => onChange(x.id)}
                className="rounded-full px-3 py-1 transition-colors"
                style={{ fontSize: "12px", fontWeight: 600,
                         background: value === x.id ? "var(--gold)" : "transparent",
                         color: value === x.id ? "var(--dark)" : "rgba(255,255,255,.8)" }}>
          {x.label}
        </button>
      ))}
    </div>
  );
}
