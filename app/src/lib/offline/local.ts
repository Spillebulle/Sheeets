// The app's own copy, standing between the interface and the server.
//
// Every request the interface makes goes through `fetch` here.  What the
// server answers is kept as it passes.  With no network the same questions
// are answered from what was kept, and what is said (`changes.ts`) is done to
// the kept answers, put in a queue and sent in order when the server can be
// reached again.  No screen knows the difference, and none has code for it.
//
// Two rules keep it honest.  While anything is waiting to be sent the server
// is not asked how things are: its answer would lack what was said here.  And
// a page that is drawn the same for good is fetched once.
import { bodyOf, changeOf, doHere, type Answers, type Change } from "./changes";
import { Unreachable } from "./unreachable";
import { canPack, pack, unpack, type Shelf } from "./shelf";

type Fetcher = (input: string, init?: RequestInit) => Promise<Response>;
type Kept = { type: string; pages: string | null; packed: boolean; body: ArrayBuffer };
export type Listed = { size: number; at: number };
export type Refusal = { what: string; why: string };

export const AWAY = "This device is offline, and this needs the server.";

/** How long a screen waits for the server when there is a copy to show. */
const PATIENCE = 4000;
/** A server that cannot do it is asked this many times, and then it is said. */
const TRIES = 5;

// Never kept, never queued: signing in and out, a job's progress, what is
// made on the spot, and what has a queue of its own (the markings and the
// viewer's settings, the app's own sounds: `soundfiles.ts`).  Of a version's editing only what is asked of it
// (POST): what the editor on this device is given to start (`GET
// edit/desk`) is kept, so that a piece is drawn here with no network.
const AROUND = /^\/api\/(sessions|devices|worker|jobs|feedback|sounds\/builtin|versions\/[^/]+\/(edit|edits|export|files|diff)|pieces\/import|pieces\/[^/]+\/(annotations|history|print|versions\/import))\b/;
const SELF = /^\/api\/(viewer-settings\b|pieces\/[^/]+\/(annotations|history)\b)/;
/** What a version's editor is given to start: kept. */
const DESK = /^\/api\/versions\/[^/]+\/edit\/desk$/;
/** The editor this device runs, from the server: kept, so it starts with no network. */
const CODE = "/desk/sheeets.zip";
/** The same for good under its address. */
const LASTING = /^\/api\/pieces\/[^/]+\/scan\/\d+\.png/;
/** A piece laid out for a screen's own shape (`prefs.profileOf`). */
const SHAPED = /^(\/api\/versions\/[^/]+\/view\/s\d+)x(\d+)((?:\/\d+\.svg)?(?:\?.*)?)$/;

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
  private epoch = 0;
  private sending: Promise<void> | null = null;
  private checking: Promise<boolean> | null = null;
  private turn: Promise<unknown> = Promise.resolve();

  constructor(private shelf: Shelf, private network: Fetcher, private base: () => string,
    private token: () => string | null,
    /** `written(queued)`: the server holds something new said here; `queued`
     *  where it is what waited in the queue (said with no network), which a
     *  screen has to fetch again to see as the server has it. */
    private tell: { changed(): void; back(): void; written(queued: boolean): void } = { changed() {}, back() {}, written() {} }) {}

  async open(): Promise<void> {
    for (const [path, row] of await this.shelf.all<Listed>("listed")) { this.listed.set(String(path), row); this.size += row.size; }
    const queue = await this.shelf.keys("queue");
    this.waiting = queue.length;
    this.next = Number(queue[queue.length - 1] ?? 0) + 1;
    this.refused = (await this.shelf.get<Refusal[]>("facts", "refused")) ?? [];
  }

  // ---------------------------------------------------------------- the copy

  has(path: string): boolean { return this.listed.has(path); }
  when(path: string): number { return this.listed.get(path)?.at ?? 0; }
  paths(): string[] { return [...this.listed.keys()]; }
  fact<T>(name: string): Promise<T | undefined> { return this.shelf.get<T>("facts", name); }
  setFact(name: string, value: unknown): Promise<void> { return this.shelf.put("facts", name, value); }

  private async keep(path: string, type: string, pages: string | null, body: ArrayBuffer): Promise<void> {
    const packs = canPack && !/^image\/(png|jpeg)/.test(type);
    const stored = packs ? await pack(body) : body;
    const row = { size: stored.byteLength, at: Date.now() };
    await this.shelf.put("answers", path, { type, pages, packed: packs, body: stored } satisfies Kept);
    await this.shelf.put("listed", path, row);
    this.size += row.size - (this.listed.get(path)?.size ?? 0);
    this.listed.set(path, row);
  }

  private async kept(path: string): Promise<Response | null> {
    if (!this.listed.has(path)) return null;
    const kept = await this.shelf.get<Kept>("answers", path);
    if (!kept) return null;
    const headers = new Headers({ "Content-Type": kept.type, "X-Kept": "1" });
    if (kept.pages) headers.set("X-Pages", kept.pages);
    return new Response(kept.packed ? await unpack(kept.body) : kept.body, { status: 200, headers });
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
    await this.shelf.del("answers", path);
    await this.shelf.del("listed", path);
  }

  /** Let go of everything a whole look at the library did not ask for. */
  async prune(wanted: Set<string>, before: number): Promise<void> {
    for (const [path, row] of [...this.listed]) if (!wanted.has(path) && row.at < before) await this.drop(path);
  }

  /** Forget the copy.  `all`: and what has not been sent, as when signing out. */
  async clear(all: boolean): Promise<void> {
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
    this.epoch++;
    const done = this.turn.then(() => (this.keeping ? doHere(this.answers, change) : undefined));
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
      return this.network(input, init);
    }
    return method === "GET" ? this.read(path, init) : this.write(method, path, init);
  };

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
    const epoch = this.epoch;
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
    if (epoch === this.epoch) await this.keep(path, type, pages, body).catch(() => {});
    return new Response(body, { status: answer.status, headers: answer.headers });
  }

  // -------------------------------------------------------- what is said here

  private async write(method: string, path: string, init: RequestInit): Promise<Response> {
    const change = await changeOf(method, path, init.body);
    if (!change) {
      if (!this.online && !(await this.check())) throw new Unreachable(AWAY);
      // It is of things as they are here, and they have to be so there.
      if (this.waiting) await this.flush();
      const answer = await this.network(this.base() + path, init);
      if (answer.ok) this.tell.written(false);
      return answer;
    }
    if (this.online && !this.waiting) {
      try {
        const answer = await this.ask(path, { ...init, body: bodyOf(change) }, change.form ? 0 : 8000);
        if (!down(answer.status)) {
          if (answer.ok) { await this.here(change).catch(() => {}); this.tell.written(false); }
          return answer;
        }
      } catch { /* not there: it waits */ }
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
