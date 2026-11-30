// The device's token.  Storage can be blocked (private windows, cleared site
// data); then the app simply renders signed out.
const KEY = "sheeets.token";

export function loadToken(): string | null {
  try { return localStorage.getItem(KEY); } catch { return null; }
}

export function saveToken(token: string): void {
  try { localStorage.setItem(KEY, token); } catch { /* signed in for this visit only */ }
}

export function clearToken(): void {
  try { localStorage.removeItem(KEY); } catch { /* nothing to clear */ }
}
