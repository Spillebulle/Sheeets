// The app-wide session: one Api, the token, and why the user was signed out.
import { Api } from "./api";
import { Desk } from "./desk";
import { clearServer, inShell, loadServer, saveServer } from "./server";
import { clearToken, loadToken, saveToken } from "./session";

/** True inside the desktop or Android app, where the server has an address
 *  of its own; in a browser the server is the one that served this page. */
export const shell = inShell();

export const server = $state({ base: shell ? loadServer() : "" });

export const session = $state({
  token: loadToken() as string | null,
  notice: "" as string,
});

/** How a request goes out.  In the app its own copy stands between
 *  (`offline/link.svelte.ts`), and is forgotten when somebody signs out. */
export const way = {
  fetch: (input: string, init?: RequestInit): Promise<Response> => fetch(input, init),
  forget: async (): Promise<void> => {},
  entered: (): void => {},
};

export const api = new Api(() => server.base, () => session.token, (why) => signOut(why), (input, init) => way.fetch(input, init));

/** Where the editor's work is done: on this device where it can be. */
export const desk = new Desk(api);

export function signIn(token: string): void {
  saveToken(token);
  session.token = token;
  session.notice = "";
  way.entered();
}

export function signOut(why = ""): void {
  clearToken();
  session.token = null;
  session.notice = why;
}

/** Use this server from now on (the app only).  A token belongs to the
 *  server that made it, so a different address starts signed out.  False
 *  when the address could not be kept and will be asked for again. */
export function useServer(url: string): boolean {
  if (url !== server.base) { signOut(); way.forget(); }
  const kept = saveServer(url);
  server.base = url;
  return kept;
}

/** Forget the server and start again at the address screen.  The page is
 *  loaded afresh: pictures and answers held in memory are that server's. */
export async function leaveServer(): Promise<void> {
  await way.forget().catch(() => {});
  clearToken();
  clearServer();
  location.hash = "";
  location.reload();
}

/** The current location, from the hash: `#/review/<id>` → ["review", "<id>"]. */
/** Where the screen before this one was, for a way back to it. */
let cameFrom = "";
export const before = (): string => cameFrom;
export const route = $state({ parts: parse() });

function parse(): string[] {
  const parts = location.hash.replace(/^#\/?/, "").split("/").filter(Boolean);
  return parts.length ? parts : ["library"];
}

addEventListener("hashchange", () => { cameFrom = route.parts.join("/"); route.parts = parse(); });

export function go(path: string): void { location.hash = `#/${path}`; }

/** Change the address without a history entry (a redirect, or a mode that was
 *  asked for and is not offered), and follow it. */
export function replaceRoute(path: string): void {
  history.replaceState(null, "", `#/${path}`);
  route.parts = parse();
}
