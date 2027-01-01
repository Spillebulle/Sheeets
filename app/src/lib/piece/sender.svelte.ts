// Edits kept on the device for a piece no screen shows are sent from here, so
// that they leave the device when the server can be reached and not only when
// that piece is opened again (final review, I2).
//
// It runs on start, when the connection comes back and in the offline copy's
// look, never on a page turn or a mode switch.  Each piece is sent by an
// `Autosave` with no screen (`leave`), which sends and retries as a screen's
// does; whatever would need the owner (another device's version, a refusal)
// is left on the device for the piece's screen to ask about.  A screen that
// opens the piece takes that autosave over (`take`), and one that closes with
// something unsent hands its autosave here (`release`), so that one piece is
// never sent by two.
import type { Api } from "../api";
import { api as appApi, session, shell } from "../client.svelte";
import type { Keeper } from "../editor";
import { sendLists } from "../listkeep";
import type { Version } from "../types";
import { Autosave, changesKept, readUnsent, UNSENT } from "./autosave.svelte";

type Store = Keeper & Pick<Storage, "length" | "key">;
type Deps = { api: Pick<Api, "get" | "post" | "put">; storage: Store;
  /** Somebody is signed in: nothing is sent otherwise. */
  ready?: () => boolean;
  /** Edits of a piece the server no longer has are let go of (`Autosave`'s `dropsGone`): the app. */
  dropsGone?: boolean };

/** The pieces with edits kept on the device. */
function piecesKept(storage: Store): string[] {
  const ids: string[] = [];
  try {
    for (let i = 0; i < storage.length; i++) {
      const key = storage.key(i);
      if (key?.startsWith(UNSENT)) ids.push(key.slice(UNSENT.length));
    }
  } catch { /* storage blocked: nothing kept */ }
  return ids;
}

/** Changes and choices kept on the device that no version holds, every piece's. */
export function unsentEdits(storage: Store = localStorage): number {
  let n = 0;
  for (const id of piecesKept(storage)) {
    const kept = readUnsent(storage, id);
    if (kept) n += changesKept(kept);
  }
  return n;
}

export class Sender {
  /** The autosave each screen-held piece has. */
  private held = new Map<string, Autosave>();
  /** Pieces no screen shows, being sent from here. */
  private left = new Map<string, Autosave>();
  /** What each open screen shows (a set list's pieces, Edit or not). */
  private screens = new Set<(pieceId: string) => boolean>();
  private going: Promise<void> | null = null;

  constructor(private deps: Deps) {}

  /** Every piece with edits kept and no screen: sent now. */
  send(): Promise<void> {
    if (this.deps.ready && !this.deps.ready()) return Promise.resolve();
    this.going ??= this.sendAll().finally(() => { this.going = null; });
    return this.going;
  }

  /** A screen opens the piece: the autosave sending it from here, if any, is
   *  the screen's now (null: the screen makes its own). */
  take(pieceId: string): Autosave | null {
    const a = this.left.get(pieceId) ?? null;
    this.left.delete(pieceId);
    if (a && !a.unsent) { a.close(); return null; }
    return a;
  }

  /** A screen shows the pieces `on` says: none of them is sent from here
   *  while it does (its autosave sends what it kept).  Undone by the answer. */
  shows(on: (pieceId: string) => boolean): () => void {
    this.screens.add(on);
    return () => { this.screens.delete(on); };
  }

  /** The screen's autosave for the piece: nothing is sent from here for it. */
  hold(pieceId: string, a: Autosave): void { this.held.set(pieceId, a); }

  /** The screen holding `a` has gone: what it left unsent is sent from here. */
  release(pieceId: string, a: Autosave): void {
    if (this.held.get(pieceId) !== a) { a.close(); return; }      // another screen has the piece now
    this.held.delete(pieceId);
    a.leave();
    a.onversion = () => {};
    a.ondropped = () => {};
    this.left.set(pieceId, a);
    void a.flush().then(() => this.done(pieceId, a));
  }

  /** Nothing is sent from here any more (signed out, or a test's end). */
  close(): void {
    for (const a of this.left.values()) a.close();
    this.left.clear();
  }

  private async sendAll(): Promise<void> {
    const { api, storage } = this.deps;
    for (const id of piecesKept(storage)) {
      if (this.held.has(id) || [...this.screens].some((on) => on(id))) continue;
      let a = this.left.get(id);
      if (!a) {
        if (!readUnsent(storage, id)) continue;
        a = new Autosave({ api, storage, pieceId: id, base: { id: "" } as Version, headless: true, ask: () => Promise.resolve("later"),
          dropsGone: this.deps.dropsGone });
        this.left.set(id, a);
      }
      await a.flush();
      this.done(id, a);
    }
    for (const [id, a] of [...this.left]) this.done(id, a);       // sent by their own tries since
  }

  /** Closed where nothing is left to send. */
  private done(pieceId: string, a: Autosave): void {
    if (this.left.get(pieceId) === a && !a.unsent) { a.close(); this.left.delete(pieceId); }
  }
}

let shared: Sender | null = null;

/** The app's one sender. */
export function appSender(): Sender {
  shared ??= new Sender({ api: appApi, storage: localStorage, ready: () => !!session.token, dropsGone: shell });
  return shared;
}

/** On start: what is kept is sent now, whenever the connection comes back,
 *  and when somebody signs in (a browser keeps what was unsent at sign-out). */
export function startSender(): void {
  addEventListener("online", () => { void sendUnsent(); });
  $effect.root(() => {
    $effect(() => { if (session.token) void sendUnsent(); });
  });
}

/** What is asked before signing out with `n` changes unsent.  The app forgets
 *  them (`forgetUnsent`); a browser keeps them and sends them at the next
 *  sign-in, since it forgets nothing at sign-out. */
export function signOutWarning(n: number, app: boolean): string {
  const one = n === 1, count = one ? "One change" : `${n} changes`;
  return app
    ? `${count} made on this device ${one ? "has" : "have"} not been sent to the server. Signing out throws ${one ? "it" : "them"} away.`
    : `${count} made in this browser ${one ? "has" : "have"} not been sent to the server yet. ${one ? "It is" : "They are"} kept in this browser and sent when you sign in here again.`;
}

/** Everything kept on the device and not sent, the set lists' and the pieces',
 *  neither waiting for the other (the offline copy's look too,
 *  `offline/link.svelte.ts`). */
export async function sendUnsent(): Promise<void> {
  await Promise.all([session.token ? sendLists(appApi).catch(() => {}) : null, appSender().send()]);
}

/** Somebody signed out: the edits they left unsent go with them. */
export function forgetUnsent(storage: Store = localStorage): void {
  appSender().close();
  for (const id of piecesKept(storage)) {
    try { storage.removeItem(`${UNSENT}${id}`); } catch { /* storage blocked */ }
  }
}
