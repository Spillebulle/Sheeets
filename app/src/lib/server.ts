// Which server this copy of the interface talks to.
//
// In a browser the interface was served by its server, so the answer is "the
// one this page came from" and the base is empty.  Inside the desktop and
// Android apps the interface is carried in the app, so the address is asked
// for once, kept, and put in front of every path (`Api.url`).

const KEY = "sheeets.server";

type Place = { protocol: string; hostname: string };

/** True inside the desktop or Android app.  WebView2 on Windows and the
 *  Android WebView serve the interface from `tauri.localhost`; WebKit on
 *  Linux and macOS from the `tauri:` scheme. */
export function inShell(place: Place = location, win: object = window): boolean {
  return place.protocol === "tauri:" || place.hostname === "tauri.localhost" || "__TAURI_INTERNALS__" in win;
}

export type Tidied = { url: string } | { error: string };

// No `[::1]`: the app's content policy names the hosts it may reach, and a
// policy cannot name an IPv6 address with any port (Chromium ignores it).
const LOCAL = new Set(["localhost", "127.0.0.1"]);

/** An address as typed, as the base every path is added to: a scheme, a
 *  host, no trailing slash.  Plain HTTP is for this machine only (the design
 *  says so: a library of scores does not cross a network unencrypted). */
export function tidy(typed: string): Tidied {
  let text = typed.trim();
  if (!text) return { error: "Enter the address of your Sheeets server." };
  if (!/^[a-z][a-z0-9+.-]*:\/\//i.test(text)) {
    const host = text.split(/[/:]/)[0].toLowerCase();
    text = `${LOCAL.has(host) ? "http" : "https"}://${text}`;
  }
  let parsed: URL;
  try { parsed = new URL(text); } catch { return { error: "That is not an address. It looks like https://sheeets.example.com." }; }
  if (parsed.protocol !== "https:" && parsed.protocol !== "http:") {
    return { error: "The address has to begin with https://." };
  }
  if (!parsed.hostname) return { error: "That is not an address. It looks like https://sheeets.example.com." };
  if (parsed.username || parsed.password) return { error: "Leave the name and password out of the address. You sign in on the next screen." };
  if (parsed.protocol === "http:" && !LOCAL.has(parsed.hostname)) {
    return { error: "A server on another machine has to be reached over https://. Plain http:// is for a server on this device only." };
  }
  // `/api` on the end is what a path already begins with; a hash or a query
  // is the address of a page, not of the server.
  const path = parsed.pathname.replace(/\/+$/, "").replace(/\/api$/, "");
  return { url: `${parsed.protocol}//${parsed.host}${path}` };
}

export function loadServer(): string {
  try {
    const kept = localStorage.getItem(KEY);
    const tidied = kept ? tidy(kept) : null;
    return tidied && "url" in tidied ? tidied.url : "";
  } catch { return ""; }
}

/** False when the address could not be kept (storage blocked): the app would
 *  ask again at every start, and the caller says so. */
export function saveServer(url: string): boolean {
  try { localStorage.setItem(KEY, url); return true; } catch { return false; }
}

export function clearServer(): void {
  try { localStorage.removeItem(KEY); } catch { /* nothing to clear */ }
}

type Fetcher = (input: string, init?: RequestInit) => Promise<Response>;

export type Probe = { ok: true; version: string } | { ok: false; why: string };

export const NOT_REACHED = "No server answered at that address. Check the address and that this device is online.";
export const NOT_SHEEETS = "Something answers at that address, but it is not a Sheeets server.";
export const TOO_OLD = "Something answers at that address, but it does not let this app in. If it is your Sheeets server, the server has to be updated before the app can use it; a browser at that address still works. If it is not, check the address.";

/** Ask an address whether it is a Sheeets server the apps can use.
 *
 *  Three failures look alike to a page and are told apart here: nothing
 *  answered; something answered that is not Sheeets; and a Sheeets server
 *  that does not yet name the apps' origin, which a browser reports exactly
 *  as it reports no answer at all.  For the last, the address is asked again
 *  in a way that needs no permission (`no-cors`): the answer cannot be read,
 *  but that there was one can. */
export async function probe(base: string, fetcher: Fetcher = (input, init) => fetch(input, init), waitMs = 10000): Promise<Probe> {
  const within = () => (typeof AbortSignal !== "undefined" && "timeout" in AbortSignal ? AbortSignal.timeout(waitMs) : undefined);
  let response: Response;
  try {
    response = await fetcher(`${base}/api/health`, { signal: within() });
  } catch {
    try {
      await fetcher(`${base}/api/health`, { mode: "no-cors", signal: within() });
      return { ok: false, why: TOO_OLD };
    } catch {
      return { ok: false, why: NOT_REACHED };
    }
  }
  try {
    const health = await response.json();
    if (response.ok && health?.ok === true && typeof health.version === "string") return { ok: true, version: health.version };
  } catch { /* not JSON: not Sheeets */ }
  return { ok: false, why: NOT_SHEEETS };
}
