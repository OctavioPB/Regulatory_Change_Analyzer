/**
 * The signed-in user's personal API key, held in memory only: it is never written to
 * localStorage, sessionStorage or cookies, so nothing on disk or in web storage can leak it.
 * Reloading or closing the tab signs out.
 *
 * Every call to the API goes through `authFetch`, which adds the `X-API-Key` header and
 * announces when the key is missing or no longer valid so the app can show the sign-in screen.
 */
export const UNAUTHORIZED_EVENT = "rca:unauthorized";

let currentKey: string | null = null;

export const session = {
  key: (): string | null => currentKey,
  signIn: (key: string) => {
    currentKey = key.trim() || null;
  },
  signOut: () => {
    currentKey = null;
  },
};

export function authHeaders(init?: HeadersInit): Headers {
  const headers = new Headers(init);
  if (currentKey) headers.set("X-API-Key", currentKey);
  return headers;
}

/** fetch() with the caller's key. 401, or 403 "Invalid API key" (rotated or deactivated), signs out. */
export async function authFetch(input: string, init: RequestInit = {}): Promise<Response> {
  const res = await fetch(input, { ...init, headers: authHeaders(init.headers) });
  if (res.status === 401 || (res.status === 403 && (await res.clone().text()).includes("Invalid API key"))) {
    session.signOut();
    window.dispatchEvent(new Event(UNAUTHORIZED_EVENT));
  }
  return res;
}
