import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Copy, KeyRound, UserPlus } from "lucide-react";
import { api, type Role, type User, type UserWithKey } from "../api/client";
import { session } from "../api/auth";
import { Eyebrow } from "../components/Eyebrow";
import { useMe } from "../components/AuthGate";

const ROLES: { value: Role; label: string }[] = [
  { value: "viewer", label: "Viewer" },
  { value: "analyst", label: "Analyst" },
  { value: "compliance_officer", label: "Compliance officer" },
  { value: "admin", label: "Admin" },
];

const input = {
  border: "1px solid var(--primary-30)",
  fontSize: "13px",
  color: "var(--dark)",
  background: "var(--white)",
};

/** Admin: people who can sign in, their roles, and their personal keys. */
export function Users() {
  const { me, refresh } = useMe();
  const [users, setUsers] = useState<User[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [issued, setIssued] = useState<UserWithKey | null>(null);
  const [form, setForm] = useState({ name: "", email: "", role: "compliance_officer" as Role });

  const load = useCallback(async () => {
    try {
      setUsers(await api.users.list());
    } catch (e) {
      setError(String(e));
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  async function run(action: () => Promise<unknown>) {
    setError(null);
    try {
      await action();
      await load();
    } catch (e) {
      setError(String(e));
    }
  }

  function create(e: FormEvent) {
    e.preventDefault();
    run(async () => {
      const created = await api.users.create(form);
      // The first user turns auth on: sign in with its key at once, or the next call is a 401
      if (me.kind === "dev") session.signIn(created.api_key);
      setIssued(created);
      setForm({ name: "", email: "", role: "compliance_officer" });
    });
  }

  function dismissKey() {
    setIssued(null);
    if (me.kind === "dev") refresh(); // pick up the new admin identity (a reload would sign out)
  }

  if (me.role !== "admin") {
    return <p className="p-6 font-body" style={{ color: "var(--mid)" }}>Only administrators can manage users.</p>;
  }

  return (
    <div className="flex flex-col">
      <div className="hero-bg px-6 py-4">
        <Eyebrow light>Access</Eyebrow>
        <h1 className="font-display text-white" style={{ fontSize: "26px", fontWeight: 300 }}>
          Named <em className="italic" style={{ color: "var(--gold-light)" }}>Users</em>
        </h1>
        <p className="mt-1.5 font-body text-white/50" style={{ fontSize: "12px" }}>
          Each person signs in with a personal key, so every review decision carries their name.
        </p>
      </div>

      <div className="section-divider" />

      <div className="px-6 py-5 flex flex-col gap-5">
        {me.kind === "dev" && (
          <p className="rounded-lg px-3 py-2 font-body" style={{ fontSize: "13px", background: "var(--primary-10)", color: "var(--dark)" }}>
            Authentication is off because no user exists yet. The first user must be an admin;
            creating it turns sign-in on, so keep its key before you leave this page.
          </p>
        )}

        {error && (
          <p role="alert" className="rounded-lg px-3 py-2 font-body" style={{ fontSize: "13px", background: "#fdecea", color: "#8a1c12" }}>
            {error}
          </p>
        )}

        {issued && (
          <div className="rounded-xl px-4 py-3 font-body" style={{ border: "1px solid var(--gold)", background: "#fffaf0" }}>
            <p style={{ fontSize: "13px", color: "var(--dark)" }}>
              Personal key for <span className="font-semibold">{issued.name}</span>. It is shown only now:
              give it to them through a private channel.
            </p>
            <div className="mt-2 flex items-center gap-2">
              <code className="rounded px-2 py-1" style={{ background: "var(--white)", fontSize: "12px", wordBreak: "break-all" }}>
                {issued.api_key}
              </code>
              <button className="btn btn-ghost" onClick={() => navigator.clipboard.writeText(issued.api_key)} title="Copy key">
                <Copy size={13} /> Copy
              </button>
              <button className="btn btn-ghost" onClick={dismissKey}>Done</button>
            </div>
          </div>
        )}

        <form onSubmit={create} className="flex flex-wrap items-end gap-2">
          <div>
            <label htmlFor="u-name" className="opb-label text-opb-mid">Name</label>
            <input id="u-name" required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })}
              className="mt-1 block rounded-lg px-3 py-1.5 font-body focus:outline-none" style={input} />
          </div>
          <div>
            <label htmlFor="u-email" className="opb-label text-opb-mid">Email</label>
            <input id="u-email" type="email" required value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })}
              className="mt-1 block rounded-lg px-3 py-1.5 font-body focus:outline-none" style={input} />
          </div>
          <div>
            <label htmlFor="u-role" className="opb-label text-opb-mid">Role</label>
            <select id="u-role" value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value as Role })}
              className="mt-1 block rounded-lg px-3 py-1.5 font-body focus:outline-none" style={input}>
              {ROLES.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}
            </select>
          </div>
          <button type="submit" className="btn btn-primary"><UserPlus size={14} /> Add user</button>
        </form>

        <div className="overflow-hidden rounded-xl bg-white shadow-sm" style={{ border: "1px solid var(--primary-10)" }}>
          <table className="w-full" style={{ borderCollapse: "collapse" }}>
            <thead>
              <tr style={{ background: "var(--primary)" }}>
                {["Name", "Email", "Role", "Key", "Status", ""].map((h) => (
                  <th key={h} className="px-4 py-3 text-left text-white"
                    style={{ fontSize: "10px", letterSpacing: "2px", textTransform: "uppercase", fontFamily: "var(--fb)", fontWeight: 500 }}>
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {users.length === 0 && (
                <tr><td colSpan={6} className="px-4 py-8 text-center font-body" style={{ fontSize: "13px", color: "var(--mid)" }}>No users yet.</td></tr>
              )}
              {users.map((u, idx) => {
                const self = u.email === me.email;
                return (
                  <tr key={u.id} style={{ background: idx % 2 === 0 ? "var(--white)" : "var(--primary-10)", opacity: u.is_active ? 1 : 0.55 }}>
                    <td className="px-4 py-2.5 font-body font-medium" style={{ fontSize: "13px", color: "var(--dark)" }}>{u.name}</td>
                    <td className="px-4 py-2.5 font-body" style={{ fontSize: "13px", color: "var(--mid)" }}>{u.email}</td>
                    <td className="px-4 py-2.5">
                      <select value={u.role} disabled={self} aria-label={`Role of ${u.name}`}
                        onChange={(e) => run(() => api.users.update(u.id, { role: e.target.value as Role }))}
                        className="rounded-lg px-2 py-1 font-body focus:outline-none" style={input}>
                        {ROLES.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}
                      </select>
                    </td>
                    <td className="px-4 py-2.5 font-mono" style={{ fontSize: "12px", color: "var(--mid)" }}>{u.key_prefix}…</td>
                    <td className="px-4 py-2.5 font-body" style={{ fontSize: "12px", color: "var(--mid)" }}>{u.is_active ? "Active" : "Deactivated"}</td>
                    <td className="px-4 py-2.5 whitespace-nowrap text-right">
                      <button className="btn btn-ghost" title="Issue a new key; the old one stops working"
                        onClick={() => run(async () => setIssued(await api.users.rotateKey(u.id)))}>
                        <KeyRound size={13} /> New key
                      </button>
                      {!self && (
                        <button className="btn btn-ghost" onClick={() => run(() => api.users.update(u.id, { is_active: !u.is_active }))}>
                          {u.is_active ? "Deactivate" : "Reactivate"}
                        </button>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
