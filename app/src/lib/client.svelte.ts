// The app-wide session: one Api, the token, and why the user was signed out.
import { Api } from "./api";
import { clearToken, loadToken, saveToken } from "./session";

export const session = $state({
  token: loadToken() as string | null,
  notice: "" as string,
});

export const api = new Api("", () => session.token, (why) => signOut(why));

export function signIn(token: string): void {
  saveToken(token);
  session.token = token;
  session.notice = "";
}

export function signOut(why = ""): void {
  clearToken();
  session.token = null;
  session.notice = why;
}

/** The current location, from the hash: `#/review/<id>` → ["review", "<id>"]. */
export const route = $state({ parts: parse() });

function parse(): string[] {
  const parts = location.hash.replace(/^#\/?/, "").split("/").filter(Boolean);
  return parts.length ? parts : ["library"];
}

addEventListener("hashchange", () => { route.parts = parse(); });

export function go(path: string): void { location.hash = `#/${path}`; }
