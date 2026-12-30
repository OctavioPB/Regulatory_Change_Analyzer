import { lazy, Suspense, useState } from "react";
import { Routes, Route } from "react-router-dom";
import { Navbar } from "./components/Navbar";
import { Footer } from "./components/Footer";
import { AuthGate } from "./components/AuthGate";
import { Dashboard } from "./pages/Dashboard";
import { SidebarNav } from "./nav/SidebarNav";
import { HubNav } from "./nav/HubNav";
import { MenuNav } from "./nav/MenuNav";
import { useVariant, VariantSwitcher } from "./nav/variant";
import { StudyPanel, studyEnabled } from "./nav/StudyPanel";

// Route-level code splitting: each page ships in its own chunk, loaded on first visit
const page = <K extends string>(loader: () => Promise<Record<K, React.ComponentType>>, name: K) =>
  lazy(() => loader().then((m) => ({ default: m[name] })));

const Alerts = page(() => import("./pages/Alerts"), "Alerts");
const Documents = page(() => import("./pages/Documents"), "Documents");
const Triage = page(() => import("./pages/Triage"), "Triage");
const Actions = page(() => import("./pages/Actions"), "Actions");
const Obligations = page(() => import("./pages/Obligations"), "Obligations");
const Reviews = page(() => import("./pages/Reviews"), "Reviews");
const AuditLog = page(() => import("./pages/AuditLog"), "AuditLog");
const Pipeline = page(() => import("./pages/Pipeline"), "Pipeline");
const Trends = page(() => import("./pages/Trends"), "Trends");
const Heatmap = page(() => import("./pages/Heatmap"), "Heatmap");
const Chat = page(() => import("./pages/Chat"), "Chat");
const Addendum = page(() => import("./pages/Addendum"), "Addendum");
const Info = page(() => import("./pages/Info"), "Info");
const Users = page(() => import("./pages/Users"), "Users");
const Inbox = page(() => import("./pages/Inbox"), "Inbox");

export default function App() {
  const [variant, setVariant] = useVariant();
  const [study] = useState(studyEnabled);
  const top = variant === "current" ? <Navbar /> : variant === "b" ? <HubNav /> : variant === "c" ? <MenuNav /> : null;
  return (
    <AuthGate>
    <div className={`h-screen flex ${variant === "a" || variant === "d" ? "flex-row" : "flex-col"}`}>
      {variant === "a" ? <SidebarNav /> : variant === "d" ? <SidebarNav combined /> : top}
      <main className="flex-1 overflow-y-auto bg-opb-light flex flex-col">
        <div className="flex-1">
          <Suspense fallback={<div className="p-6 font-body text-sm" style={{ color: "var(--mid)" }}>Loading…</div>}>
            <Routes>
              <Route path="/" element={<Dashboard />} />
              <Route path="/alerts" element={<Alerts />} />
              <Route path="/triage" element={<Triage />} />
              <Route path="/actions" element={<Actions />} />
              <Route path="/obligations" element={<Obligations />} />
              <Route path="/reviews" element={<Reviews />} />
              <Route path="/documents" element={<Documents />} />
              <Route path="/audit" element={<AuditLog />} />
              <Route path="/pipeline" element={<Pipeline />} />
              <Route path="/trends" element={<Trends />} />
              <Route path="/heatmap" element={<Heatmap />} />
              <Route path="/chat" element={<Chat />} />
              <Route path="/addendum" element={<Addendum />} />
              <Route path="/info" element={<Info />} />
              <Route path="/users" element={<Users />} />
              <Route path="/inbox" element={<Inbox />} />
            </Routes>
          </Suspense>
        </div>
        <Footer />
      </main>
      {study ? <StudyPanel setVariant={setVariant} /> : <VariantSwitcher value={variant} onChange={setVariant} />}
    </div>
    </AuthGate>
  );
}
