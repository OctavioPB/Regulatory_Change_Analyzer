import { createContext, useCallback, useContext, useEffect, useState, type FormEvent, type ReactNode } from "react";
import { KeyRound } from "lucide-react";
import { api, type Me } from "../api/client";
import { session, UNAUTHORIZED_EVENT } from "../api/auth";

interface MeState {
  me: Me;
  signOut: () => void;
  /** Ask the server again who we are (after signing in with a new key). */
  refresh: () => void;
}

const MeContext = createContext<MeState | null>(null);

/** The signed-in caller. Only valid inside <AuthGate>. */
export function useMe(): MeState {
  const value = useContext(MeContext);
  if (!value) throw new Error("useMe must be used inside <AuthGate>");
  return value;
}

type Status = { kind: "loading" } | { kind: "signedIn"; me: Me } | { kind: "signedOut"; error?: string };

/**
 * Asks the server who we are. With auth disabled the server answers without a key; otherwise the
 * sign-in screen asks for the user's personal key. A 401 anywhere in the app returns here.
 */
export function AuthGate({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<Status>({ kind: "loading" });

  const resolve = useCallback(async (error?: string) => {
    try {
      setStatus({ kind: "signedIn", me: await api.users.me() });
    } catch {
      session.signOut();
      setStatus({ kind: "signedOut", error });
    }
  }, []);

  useEffect(() => {
    resolve();
    const onUnauthorized = () => setStatus({ kind: "signedOut", error: "Your session ended. Sign in again." });
    window.addEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
  }, [resolve]);

  const signOut = useCallback(() => {
    session.signOut();
    setStatus({ kind: "signedOut" });
  }, []);

  if (status.kind === "loading") {
    return <div className="p-6 font-body text-sm" style={{ color: "var(--mid)" }}>Loading…</div>;
  }
  if (status.kind === "signedOut") {
    return (
      <SignIn
        error={status.error}
        onSubmit={(key) => {
          session.signIn(key);
          resolve("That key was not accepted. Check it, or ask an administrator for a new one.");
        }}
      />
    );
  }
  return (
    <MeContext.Provider value={{ me: status.me, signOut, refresh: () => resolve() }}>{children}</MeContext.Provider>
  );
}

function SignIn({ error, onSubmit }: { error?: string; onSubmit: (key: string) => void }) {
  const [key, setKey] = useState("");

  function submit(e: FormEvent) {
    e.preventDefault();
    if (key.trim()) onSubmit(key);
  }

  return (
    <div className="h-screen flex items-center justify-center hero-bg px-4">
      <form onSubmit={submit} className="w-full max-w-sm rounded-xl bg-white p-6 shadow-2xl">
        <p className="eyebrow mb-1">Regulatory Change Analyzer</p>
        <h1 className="font-display mb-1" style={{ fontSize: "22px", fontWeight: 400, color: "var(--dark)" }}>
          Sign in
        </h1>
        <p className="font-body mb-4" style={{ fontSize: "13px", color: "var(--mid)" }}>
          Enter your personal API key. Your review decisions are recorded under your name.
        </p>
        <label htmlFor="api-key" className="opb-label text-opb-mid">API key</label>
        <input
          id="api-key"
          type="password"
          autoComplete="off"
          autoFocus
          value={key}
          onChange={(e) => setKey(e.target.value)}
          placeholder="rca_…"
          className="mt-1 w-full rounded-lg px-3 py-2 font-body focus:outline-none"
          style={{ border: "1px solid var(--primary-30)", fontSize: "14px", color: "var(--dark)" }}
        />
        {error && (
          <p role="alert" className="mt-2 font-body" style={{ fontSize: "12px", color: "#8a1c12" }}>
            {error}
          </p>
        )}
        <button type="submit" className="btn btn-primary mt-4 w-full justify-center" disabled={!key.trim()}>
          <KeyRound size={14} /> Sign in
        </button>
        <p className="font-body mt-3" style={{ fontSize: "11px", color: "var(--mid)" }}>
          The key is kept in memory only: reloading or closing the page signs you out.
        </p>
      </form>
    </div>
  );
}
