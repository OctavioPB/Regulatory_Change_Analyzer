/**
 * The signed-in user's personal API key, kept for this browser tab only (sessionStorage):
 * closing the tab signs out, and the key is never written to disk by the app.
 *
 * Every call to the API goes through `authFetch`, which adds the `X-API-Key` header and
 * announces when the key is missing or no longer valid so the app can show the sign-in screen.
 */
const STORAGE_KEY = "rca.apiKey";
export const UNAUTHORIZED_EVENT = "rca:unauthorized";

export const session = {
  key: (): string | null => sessionStorage.getItem(STORAGE_KEY),
  signIn: (key: string) => sessionStorage.setItem(STORAGE_KEY, key.trim()),
  signOut: () => sessionStorage.removeItem(STORAGE_KEY),
};

export function authHeaders(init?: HeadersInit): Headers {
  const headers = new Headers(init);
  const key = session.key();
  if (key) headers.set("X-API-Key", key);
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
