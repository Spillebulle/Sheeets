// The viewer's settings as the server keeps them, and a copy for when the
// server cannot be reached: the last answer, and the levels changed since
// that have not been sent yet.  A level is sent whole and the last one sent
// stands.
import type { Api } from "./api";
import { clean, levelOf, NOTHING, withLevel, type AllPrefs, type Overrides, type Scope } from "./prefs";

const CACHE = "sheeets.viewerprefs";
const UNSENT = "sheeets.viewerprefs.unsent";

export type Keeper = { get(key: string): string | null; set(key: string, value: string): void };
export const browserKeeper: Keeper = {
  get: (key) => { try { return localStorage.getItem(key); } catch { return null; } },
  set: (key, value) => { try { localStorage.setItem(key, value); } catch { /* this visit only */ } },
};

function tidy(found: unknown): AllPrefs {
  const from = (found && typeof found === "object" ? found : {}) as Partial<AllPrefs>;
  const group = (g: unknown) => Object.fromEntries(Object.entries((g && typeof g === "object" ? g : {}) as Record<string, unknown>)
    .map(([id, set]) => [id, clean(set)] as const).filter(([, set]) => Object.keys(set).length));
  return { common: clean(from.common), setlists: group(from.setlists), pieces: group(from.pieces) };
}

function read<T>(keeper: Keeper, key: string, otherwise: T): T {
  try { return (JSON.parse(keeper.get(key) ?? "null") as T) ?? otherwise; } catch { return otherwise; }
}

const pathOf = (scope: Scope) => `/api/viewer-settings/${scope.level === "common" ? "common" : `${scope.level}/${scope.id}`}`;
const nameOf = (scope: Scope) => (scope.level === "common" ? "common" : `${scope.level}/${scope.id}`);
function scopeOf(name: string): Scope {
  const [level, id] = name.split("/");
  return level === "common" ? { level: "common" } : { level: level as "setlist" | "piece", id };
}

/** The levels not known to be there.  Read and written in one step: another may be chosen while one is sent. */
const unsentOf = (keeper: Keeper) => read<Record<string, Overrides>>(keeper, UNSENT, {});
function wait(keeper: Keeper, name: string, set: Overrides): void { keeper.set(UNSENT, JSON.stringify({ ...unsentOf(keeper), [name]: set })); }
/** `set` has its answer: it waits no more, unless another was chosen for its level since. */
function settle(keeper: Keeper, name: string, set: Overrides): void {
  const { [name]: now, ...rest } = unsentOf(keeper);
  if (now && JSON.stringify(now) === JSON.stringify(set)) keeper.set(UNSENT, JSON.stringify(rest));
}

const offline = (error: unknown) => (error as { status?: number }).status === 0;

/** Send what could not be sent before.  A level the server refuses (its set
 *  list or piece is gone) is given up; one it cannot be asked about waits. */
async function flush(api: Pick<Api, "put">, keeper: Keeper): Promise<Record<string, Overrides>> {
  for (const [name, set] of Object.entries(unsentOf(keeper))) {
    try { await api.put(pathOf(scopeOf(name)), set); }
    catch (error) { if (offline(error)) break; }
    settle(keeper, name, set);
  }
  return unsentOf(keeper);
}

/** Every level, from the server; or, with no network, as last seen here with
 *  what was changed here since laid over it. */
export async function loadPrefs(api: Pick<Api, "get" | "put">, keeper: Keeper = browserKeeper): Promise<AllPrefs> {
  let all: AllPrefs, unsent: Record<string, Overrides>;
  try {
    for (;;) {
      await turn;                // what was chosen a moment ago is on its way there
      const before = chosen;
      unsent = await flush(api, keeper).catch(() => unsentOf(keeper));
      all = tidy(await api.get("/api/viewer-settings"));
      // (chosen while this was on its way: the answer lacks it)
      if (before === chosen) break;
    }
    keeper.set(CACHE, JSON.stringify(all));
  } catch (error) {
    if (!offline(error)) throw error;
    all = tidy(read(keeper, CACHE, NOTHING));
    unsent = unsentOf(keeper);
  }
  for (const [name, set] of Object.entries(unsent)) all = withLevel(all, scopeOf(name), clean(set));
  return all;
}

/** The settings as this device last had them, with what was changed here since
 *  laid over them: what a piece opens in before the server has been asked.
 *  Null where they were never here. */
export function keptPrefs(keeper: Keeper = browserKeeper): AllPrefs | null {
  if (keeper.get(CACHE) === null) return null;
  let all = tidy(read(keeper, CACHE, NOTHING));
  for (const [name, set] of Object.entries(unsentOf(keeper))) all = withLevel(all, scopeOf(name), clean(set));
  return all;
}

/** The same as it is written down: another text, other settings. */
export const prefsText = (keeper: Keeper = browserKeeper): string => `${keeper.get(CACHE)}${keeper.get(UNSENT)}`;

/** Somebody signed out: the next person's pieces do not open in these. */
export function forgetPrefs(): void {
  try { localStorage.removeItem(CACHE); } catch { /* storage blocked */ }
}

/** How many times a level has been set here. */
let chosen = 0;
/** One at a time, in the order they were chosen: a level is sent whole and the
 *  last one the server gets stands. */
let turn: Promise<unknown> = Promise.resolve();

/** Set one level.  The change stands here at once, and waits on the device
 *  until the server has it (`sent`): with no network, or the app killed on the
 *  way, it is sent at the next load. */
export async function savePrefs(api: Pick<Api, "put">, all: AllPrefs, scope: Scope, set: Overrides,
  keeper: Keeper = browserKeeper): Promise<{ all: AllPrefs; sent: boolean }> {
  const next = withLevel(all, scope, set);
  chosen++;
  keeper.set(CACHE, JSON.stringify(next));
  const name = nameOf(scope);
  wait(keeper, name, set);
  try {
    const sent = turn.then(() => api.put(pathOf(scope), set));
    turn = sent.catch(() => {});
    await sent;
    settle(keeper, name, set);
    return { all: next, sent: true };
  } catch (error) {
    if (!offline(error)) { settle(keeper, name, set); keeper.set(CACHE, JSON.stringify(all)); throw error; }
    return { all: next, sent: false };
  }
}

export { levelOf };
