// The app's own copy, standing between the interface and the server.
//
// Every request the interface makes goes through `fetch` here.  What the
// server answers is kept as it passes.  With no network the same questions
// are answered from what was kept, and what is said (`changes.ts`) is done to
// the kept answers, put in a queue and sent in order when the server can be
// reached again.  No screen knows the difference, and none has code for it.
//
// Three rules keep it honest.  While anything is waiting to be sent the server
// is not asked how things are: its answer would lack what was said here.  A
// page that is drawn the same for good is fetched once.  And a screen that
// opens on the copy before the server has answered (`atHand`, asked for by
// name: `lib/first.ts`) is given only what can be trusted: a thing said here
// that the copy was not taught (an edit saved, a reading asked for) makes the
// answers it may have changed doubtful, on the device too, until the server
// has answered them again.
import { bodyOf, changeOf, doHere, type Answers, type Change } from "./changes";
import { Unreachable } from "./unreachable";
import { canPack, pack, unpack, type Shelf } from "./shelf";

type Fetcher = (input: string, init?: RequestInit) => Promise<Response>;
type Kept = { type: string; pages: string | null; packed: boolean; body: ArrayBuffer };
/** `doubt`: something was said here since that may have changed it. */
export type Listed = { size: number; at: number; doubt?: true };
export type Refusal = { what: string; why: string };

export const AWAY = "This device is offline, and this needs the server.";

/** How long a screen waits for the server when there is a copy to show. */
export const PATIENCE = 4000;
/** How long a check behind a screen waits for the server before it gives up. */
const CHECKED = 20_000;
/** A check whose answer something said here overtook is asked again this often at most. */
const AGAIN = 4;
/** A server that cannot do it is asked this many times, and then it is said. */
const TRIES = 5;

// Never kept, never queued: signing in and out, a job's progress, what is
// made on the spot, and what has a queue of its own (the markings and the
// viewer's settings, the app's own sounds: `soundfiles.ts`).  Of a version's editing only what is asked of it
// (POST): what the editor on this device is given to start (`GET
// edit/desk`) is kept, so that a piece is drawn here with no network.
const AROUND = /^\/api\/(sessions|devices|worker|jobs|feedback|sounds\/builtin|versions\/[^/]+\/(edit|edits|export|files|diff)|pieces\/import|pieces\/[^/]+\/(annotations|history|print|split|versions\/import))\b/;
const SELF = /^\/api\/(viewer-settings\b|pieces\/[^/]+\/(annotations|history)\b)/;
/** What a version's editor is given to start: kept. */
const DESK = /^\/api\/versions\/[^/]+\/edit\/desk$/;
/** The editor this device runs, from the server: kept, so it starts with no network. */
const CODE = "/desk/sheeets.zip";
/** The same for good under its address. */
const LASTING = /^\/api\/pieces\/[^/]+\/scan\/\d+\.png/;
/** A piece laid out for a screen's own shape (`prefs.profileOf`). */
const SHAPED = /^(\/api\/versions\/[^/]+\/view\/s\d+)x(\d+)((?:\/\d+\.svg)?(?:\?.*)?)$/;

/** Asked with a POST, and changes nothing the copy holds. */
const QUESTION = /^\/api\/(versions\/[^/]+\/edit\/(preview|sound|copy)$|sounds\/|measurements\b|devices\b|sessions\b|worker\b|viewer-settings\b|pieces\/[^/]+\/(annotations|print)\b)/;
/** Makes a new current version of the piece a version is of, and says which. */
const MAKES = /^\/api\/versions\/([^/]+)\/(edits|doubts\/\d+\/take)$/;
const PIECE = /^\/api\/pieces\/([^/?]+)$/;

const down = (status: number) => status === 502 || status === 503 || status === 504;

export class Local {
  online = true;
  waiting = 0;
  size = 0;
  refused: Refusal[] = [];
  /** Whether what the server answers is kept. */
  keeping = true;
  private listed = new Map<string, Listed>();
  private next = 1;
  /** Goes up whenever something is said here, as it goes and as it is
   *  answered: an answer the server gave across one is already old. */
  private said = 0;
  /** What is said and not answered yet. */
  private saying = 0;
  /** Which piece a version is of, for versions made while the app runs. */
  private made = new Map<string, string>();
  private sending: Promise<void> | null = null;
  private checking: Promise<boolean> | null = null;
  private turn: Promise<unknown> = Promise.resolve();
  /** Changes still on their way into the copy. */
  private turning = 0;

  constructor(private shelf: Shelf, private network: Fetcher, private base: () => string,
    private token: () => string | null,
    /** `written(queued)`: the server holds something new said here; `queued`
     *  where it is what waited in the queue (said with no network), which a
     *  screen has to fetch again to see as the server has it. */
    private tell: { changed(): void; back(): void; written(queued: boolean): void } = { changed() {}, back() {}, written() {} }) {}

  /** `first`: the answers the first screen opens on, read and unpacked beside
   *  the rest.  Everything is asked for at once: one after another each waited
   *  its turn with the thread idle, 200 ms of a start on the owner's tablet
   *  (2026-12-22). */
  async open(first: string[] = []): Promise<void> {
    for (const path of first) {
      const read = this.unpacked(path);
      read.catch(() => {});
      this.ahead.set(path, read);
    }
    const [listed, queue, refused] = await Promise.all([this.shelf.all<Listed>("listed"), this.shelf.keys("queue"), this.shelf.get<Refusal[]>("facts", "refused")]);
    for (const [path, row] of listed) { this.listed.set(String(path), row); this.size += row.size; }
    this.waiting = queue.length;
    this.next = Number(queue[queue.length - 1] ?? 0) + 1;
    this.refused = refused ?? [];
  }
  /** What waits is done to the copy once more, in its order: the copy was
   *  lost and is back as it was some minutes before (`guard.ts`), and a set
   *  list made since was waiting to be sent and nowhere to be seen
   *  (2026-12-24).  Each of them done twice is done once (`changes.ts`). */
  async doneAgain(): Promise<void> {
    for (const [, change] of await this.shelf.all<Change>("queue")) await this.here(change).catch(() => {});
  }
  /** Read as the app started, each used once, and never after it was written again. */
  private ahead = new Map<string, Promise<Kept | null>>();
  private async unpacked(path: string): Promise<Kept | null> {
    const kept = await this.shelf.get<Kept>("answers", path);
    return kept ? { ...kept, packed: false, body: kept.packed ? await unpack(kept.body) : kept.body } : null;
  }

  // ---------------------------------------------------------------- the copy

  has(path: string): boolean { return this.listed.has(path); }
  /** Here, and nothing said here since can have changed it. */
  trusts(path: string): boolean { const row = this.listed.get(path); return !!row && !row.doubt; }
  /** What is kept of it, as it stands this moment: another object each time it
   *  is written; null where it cannot be trusted, and while something said here
   *  is still on its way into the copy. */
  stands(path: string): object | null { return !this.turning && this.trusts(path) ? this.listed.get(path)! : null; }
  when(path: string): number { return this.listed.get(path)?.at ?? 0; }
  paths(): string[] { return [...this.listed.keys()]; }
  fact<T>(name: string): Promise<T | undefined> { return this.shelf.get<T>("facts", name); }
  setFact(name: string, value: unknown): Promise<void> { return this.shelf.put("facts", name, value); }

  private async keep(path: string, type: string, pages: string | null, body: ArrayBuffer): Promise<void> {
    const packs = canPack && !/^image\/(png|jpeg)/.test(type);
    const stored = packs ? await pack(body) : body;
    const row = { size: stored.byteLength, at: Date.now() };
    this.ahead.delete(path);
    await this.shelf.put("answers", path, { type, pages, packed: packs, body: stored } satisfies Kept);
    await this.shelf.put("listed", path, row);
    this.size += row.size - (this.listed.get(path)?.size ?? 0);
    this.listed.set(path, row);
  }

  private async kept(path: string): Promise<Response | null> {
    if (!this.listed.has(path)) return null;
    const read = this.ahead.get(path) ?? this.unpacked(path);
    this.ahead.delete(path);
    const kept = await read;
    if (!kept) return null;
    const headers = new Headers({ "Content-Type": kept.type, "X-Kept": "1" });
    if (kept.pages) headers.set("X-Pages", kept.pages);
    return new Response(kept.body, { status: 200, headers });
  }

  /** The answer kept, for a screen that shows it before the server has been
   *  asked; null where there is none that can be trusted. */
  async atHand(path: string): Promise<Response | null> {
    await this.turn;                 // what was said a moment ago is in it
    return this.trusts(path) ? this.kept(path).catch(() => null) : null;
  }

  /** These may no longer be so.  Said on the device as well: the app can be
   *  closed before the server has been asked again. */
  private doubt(which: (path: string) => boolean): void {
    for (const [path, row] of this.listed) {
      if (row.doubt || !which(path)) continue;
      const now: Listed = { ...row, doubt: true };
      this.listed.set(path, now);
      this.shelf.put("listed", path, now).catch(() => {});
    }
  }

  /** The piece a version is of, as far as this device knows. */
  private async pieceOf(version: string): Promise<string | null> {
    const known = this.made.get(version);
    if (known) return known;
    const row = await this.answers.read<{ piece_id?: string }>(`/api/versions/${version}`).catch(() => undefined);
    return row?.piece_id ?? null;
  }

  /** What was said changes these answers in ways the copy is not taught. */
  private doubtAfter(path: string, piece: string | null): void {
    const about = [path.split("?")[0], ...(piece ? [`/api/pieces/${piece}`] : [])];
    const named = /^\/api\/(pieces|versions|setlists)\/([^/?]+)/.exec(path);
    if (named && !["new", "import"].includes(named[2])) about.push(named[0]);
    // (a version nobody here can place: any piece may be its piece)
    const any = !!MAKES.exec(path) && !piece;
    this.doubt((p) => p === "/api/pieces" || (any && PIECE.test(p))
      || (!LASTING.test(p) && about.some((a) => p === a || p.startsWith(`${a}/`) || p.startsWith(`${a}?`))));
  }

  /** The piece's kept row told what the server said of it, so that the piece
   *  opened again at once is as it was left.  A small answer: this runs after
   *  every batch of edits, and the library's list (every piece) is left
   *  doubtful instead of being written again. */
  private teach(piece: string, says: Record<string, unknown>): Promise<unknown> {
    const path = `/api/pieces/${piece}`;
    this.turning++;
    const done = this.turn.then(async () => {
      const row = this.keeping ? await this.answers.read<Record<string, unknown>>(path) : undefined;
      if (row) await this.answers.write(path, { ...row, ...says });
    }).finally(() => { this.turning--; });
    this.turn = done.catch(() => {});
    return this.turn;
  }

  /** Something said straight to the server, that the copy cannot do itself. */
  private async tellServer(method: string, path: string, send: () => Promise<Response>, body?: BodyInit | null): Promise<Response> {
    if (method === "GET" || QUESTION.test(path)) return send();
    this.said++; this.saying++;
    try {
      const makes = MAKES.exec(path), piece = makes ? await this.pieceOf(makes[1]) : PIECE.exec(path)?.[1] ?? null;
      // Before it goes: its answer may never come, and the server have done it.
      this.doubtAfter(path, piece);
      const answer = await send();
      if (answer.ok && piece) {
        const got = makes ? await answer.clone().json().catch(() => null) as { version?: string } | null : null;
        const chosen = makes || typeof body !== "string" ? null : (JSON.parse(body) as { current_version_id?: string }).current_version_id;
        const version = got?.version ?? chosen;
        if (version) { this.made.set(version, piece); await this.teach(piece, { current_version_id: version }); }
      }
      return answer;
    } finally { this.said++; this.saying--; }
  }

  /** The kept answer, or for a piece laid out for a screen of another shape
   *  the nearest one there is.  Its pages and their index ask alike, so they
   *  are always of one layout. */
  private async nearest(path: string): Promise<Response | null> {
    const exact = await this.kept(path);
    const asked = exact ? null : SHAPED.exec(path);
    if (!asked) return exact;
    const [, start, height, rest] = asked;
    let best: string | null = null, off = Infinity;
    for (const other of this.listed.keys()) {
      const at = SHAPED.exec(other);
      if (!at || at[1] !== start || at[3] !== rest) continue;
      const by = Math.abs(Number(at[2]) - Number(height));
      if (by < off) { best = other; off = by; }
    }
    return best ? this.kept(best) : null;
  }

  async drop(path: string): Promise<void> {
    this.size -= this.listed.get(path)?.size ?? 0;
    this.listed.delete(path);
    this.ahead.delete(path);
    await this.shelf.del("answers", path);
    await this.shelf.del("listed", path);
  }

  /** Let go of everything a whole look at the library did not ask for. */
  async prune(wanted: Set<string>, before: number): Promise<void> {
    for (const [path, row] of [...this.listed]) if (!wanted.has(path) && row.at < before) await this.drop(path);
  }

  /** Forget the copy.  `all`: and what has not been sent, as when signing out. */
  async clear(all: boolean): Promise<void> {
    this.ahead.clear();
    for (const store of (all ? ["answers", "listed", "marks", "queue", "pending", "facts"] as const : ["answers", "listed", "marks"] as const)) await this.shelf.clear(store);
    this.listed.clear();
    this.size = 0;
    if (all) { this.waiting = 0; this.refused = []; }
    this.tell.changed();
  }

  private answers: Answers = {
    read: async <T>(path: string) => (await this.kept(path))?.json() as Promise<T> | undefined,
    write: (path, value) => this.keep(path, "application/json", null, new TextEncoder().encode(JSON.stringify(value)).buffer as ArrayBuffer),
    drop: (path) => this.drop(path),
    paths: async () => this.paths(),
  };

  /** One at a time: each change reads an answer and writes it back. */
  private here(change: Change): Promise<unknown> {
    this.said++;
    this.turning++;
    const done = this.turn.then(() => (this.keeping ? doHere(this.answers, change) : undefined)).finally(() => { this.turning--; });
    this.turn = done.catch(() => {});
    return done;
  }

  // ------------------------------------------------------------- the network

  private async ask(path: string, init: RequestInit, limit = 0): Promise<Response> {
    const stop = new AbortController();
    const clock = limit ? setTimeout(() => stop.abort(), limit) : undefined;
    try { return await this.network(this.base() + path, { ...init, signal: init.signal ?? stop.signal }); }
    finally { clearTimeout(clock); }
  }

  private set(online: boolean): void {
    if (online === this.online) return;
    this.online = online;
    this.tell.changed();
    if (online) this.flush().then(() => { if (this.online) this.tell.back(); });
  }

  /** Ask whether the server is there.  One at a time. */
  check(): Promise<boolean> {
    this.checking ??= this.ask("/api/health", { cache: "no-store" }, 5000)
      .then((r) => { this.set(r.ok); return r.ok; }, () => { this.set(false); return false; })
      .finally(() => { this.checking = null; });
    return this.checking;
  }

  fetch = async (input: string, init: RequestInit = {}): Promise<Response> => {
    const path = input.slice(this.base().length);
    const method = init.method ?? "GET";
    if (path === CODE && method === "GET") return this.read(path, init);
    if (!path.startsWith("/api/")) return this.network(input, init);
    if (SELF.test(path)) {
      if (!this.online) throw new Unreachable(AWAY);
      return this.ask(path, init, 20000);
    }
    if (method === "GET" && path === "/api/health") {
      const answer = await this.ask(path, init, 8000).catch(() => null);
      this.set(!!answer && !down(answer.status));
      if (!answer) throw new Unreachable(AWAY);
      return answer;
    }
    if (AROUND.test(path) && !(method === "GET" && DESK.test(path))) {
      if (!this.online && !path.startsWith("/api/sessions")) { if (!(await this.check())) throw new Unreachable(AWAY); }
      return this.tellServer(method, path, () => this.network(input, init), init.body);
    }
    // (asked as `Api.get(path, "now")` asks: `lib/first.ts`)
    if (method === "GET" && init.cache === "no-store") return this.asItIsNow(path, init);
    return method === "GET" ? this.read(path, init) : this.write(method, path, init);
  };

  /** The server's own answer, for a screen that is showing the copy: never
   *  the copy instead, however long it takes, and never an answer older than
   *  something said here.  Refused where the server cannot be asked. */
  private async asItIsNow(path: string, init: RequestInit): Promise<Response> {
    for (let tries = 0; tries < AGAIN; tries++) {
      if (this.online && this.waiting) await Promise.race([this.flush(), pause(PATIENCE)]);
      if (!this.online || this.waiting) break;
      const before = this.said;
      const silent = setTimeout(() => { if (this.online) this.check(); }, PATIENCE);
      let answer: Response;
      try { answer = await this.take(path, init, CHECKED); } finally { clearTimeout(silent); }
      if (before === this.said && !this.saying) return answer;
      while (this.saying) await pause(200);
    }
    throw new Unreachable(AWAY);
  }

  private async read(path: string, init: RequestInit): Promise<Response> {
    if (LASTING.test(path)) { const kept = await this.kept(path); if (kept) return kept; }
    if (this.online && this.waiting) await Promise.race([this.flush(), pause(PATIENCE)]);
    const mine = this.waiting > 0;
    if (!this.online || mine) {
      await this.turn;
      const kept = await this.nearest(path);
      if (kept) return kept;
    }
    // A network that is there and leads nowhere does not refuse: it says nothing.
    const asked = this.take(path, init, this.online ? 0 : PATIENCE);
    const copy = this.has(path);
    if (!copy) {
      return asked.catch(async (error) => {
        const kept = await this.nearest(path);
        if (kept) return kept;
        throw this.online ? error : new Unreachable(AWAY);
      });
    }
    // With a copy at hand nobody waits long.  The answer is kept when it comes.
    const late = pause(PATIENCE).then(() => null);
    const answer = await Promise.race([asked.catch(() => null), late]);
    if (answer) return answer;
    asked.catch(() => {});
    if (this.online) this.check();
    return (await this.kept(path)) ?? asked;
  }

  /** Ask the server, and keep what it says. */
  private async take(path: string, init: RequestInit, limit: number): Promise<Response> {
    const before = this.said;
    let answer: Response;
    try { answer = await this.ask(path, init, limit); }
    catch (error) { this.set(false); throw error; }
    if (down(answer.status)) { this.set(false); throw new Unreachable("The server could not be reached."); }
    this.set(true);
    if (answer.status === 404 && this.has(path)) await this.drop(path);
    if (!answer.ok || !this.keeping) return answer;
    const body = await answer.arrayBuffer();
    const type = answer.headers.get("Content-Type") ?? "application/octet-stream", pages = answer.headers.get("X-Pages");
    // Something was said here while it was on its way: it is already old.
    if (before === this.said && !this.saying) await this.keep(path, type, pages, body).catch(() => {});
    return new Response(body, { status: answer.status, headers: answer.headers });
  }

  // -------------------------------------------------------- what is said here

  private async write(method: string, path: string, init: RequestInit): Promise<Response> {
    const change = await changeOf(method, path, init.body);
    if (!change) {
      if (!this.online && !(await this.check())) throw new Unreachable(AWAY);
      // It is of things as they are here, and they have to be so there.
      if (this.waiting) await this.flush();
      const answer = await this.tellServer(method, path, () => this.network(this.base() + path, init), init.body);
      if (answer.ok) this.tell.written(false);
      return answer;
    }
    if (this.online && !this.waiting) {
      this.said++; this.saying++;
      try {
        const answer = await this.ask(path, { ...init, body: bodyOf(change) }, change.form ? 0 : 8000);
        if (!down(answer.status)) {
          if (answer.ok) { await this.here(change).catch(() => {}); await this.learn(change, answer); this.tell.written(false); }
          return answer;
        }
      } catch { /* not there: it waits */ } finally { this.said++; this.saying--; }
      this.set(false);
    }
    // In the queue before anything else: what is in it is not lost.
    await this.shelf.put("queue", this.next++, change);
    this.waiting++;
    const said = await this.here(change).catch(() => undefined);
    this.tell.changed();
    if (this.online) this.flush();
    return method === "DELETE" ? new Response(null, { status: 204 })
      : new Response(JSON.stringify(said ?? change.json ?? {}), { status: 200, headers: { "Content-Type": "application/json", "X-Kept": "1" } });
  }

  /** A piece's new name or details are written into its file too, which makes
   *  a version: the copy did the change without knowing which. */
  private async learn(change: Change, answer: Response): Promise<void> {
    const piece = change.method === "PUT" ? PIECE.exec(change.path)?.[1] : undefined;
    if (!piece) return;
    const now = await answer.clone().json().catch(() => null) as { current_version_id?: string | null; version?: string | null } | null;
    if (!now?.version || !now.current_version_id) return;
    this.made.set(now.current_version_id, piece);
    await this.teach(piece, { current_version_id: now.current_version_id });
    this.doubt((p) => p === "/api/pieces" || p.startsWith(`/api/pieces/${piece}/versions`));
  }

  /** Send what is waiting, in the order it was said.  Stops where the server
   *  cannot be reached.  What it refuses is set aside and named, so that what
   *  is behind it can go. */
  flush(): Promise<void> {
    if (!this.waiting) return Promise.resolve();
    this.sending ??= this.send().catch(() => {}).finally(() => { this.sending = null; this.tell.changed(); });
    return this.sending;
  }

  private async send(): Promise<void> {
    let sent = false;
    while (this.waiting) {
      const first = await this.shelf.first<Change>("queue");
      if (!first) { this.waiting = 0; break; }
      const [key, change] = first;
      const token = this.token();
      if (!token) return;
      const headers: Record<string, string> = { Authorization: `Bearer ${token}` };
      if (!change.form) headers["Content-Type"] = "application/json";
      let answer: Response;
      try { answer = await this.ask(change.path, { method: change.method, headers, body: bodyOf(change) }, change.form ? 0 : 20000); }
      catch { this.set(false); return; }
      if (down(answer.status)) { this.set(false); return; }
      if (answer.status === 401) return;               // signed out: it waits for who signs in
      if (answer.ok) await this.learn(change, answer);
      const gone = change.method === "DELETE" && answer.status === 404;
      if (!answer.ok && !gone) {
        const why = await answer.json().then((r) => (typeof r.detail === "string" ? r.detail : ""), () => "") || `The server answered ${answer.status}.`;
        if ((answer.status >= 500 || answer.status === 429) && change.tries + 1 < TRIES) {
          await this.shelf.put("queue", key, { ...change, tries: change.tries + 1 });
          return;
        }
        this.refused = [...this.refused, { what: change.what, why }];
        await this.shelf.put("facts", "refused", this.refused);
      }
      await this.shelf.del("queue", key);
      this.waiting--;
      sent = true;
      this.tell.changed();
    }
    if (sent) this.tell.written(true);
  }

  async seen(): Promise<void> {
    this.refused = [];
    await this.shelf.put("facts", "refused", []);
    this.tell.changed();
  }
}

const pause = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));
