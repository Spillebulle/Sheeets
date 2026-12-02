// What can be said with no network, and what it does to the answers kept here.
//
// Each of these can be sent twice and be one thing: it either says how
// something is to be (a name, an answer, a list's entries) or makes something
// under an id this device gave it.  So a request whose answer was lost is
// simply sent again.
//
// Taking a bar a doubt offers, an edit and a reading are not here: the server
// makes a new version of the music from them, and no device can.
import { withMark, withoutRemark, withRemark, type PieceFeedback, type Remark } from "../feedback";
import { newId } from "../marks";
import type { Setlist } from "../setlists";
import type { Piece, Version } from "../types";

type Json = Record<string, unknown>;
export type Part = [string, string | { name: string; type: string; data: ArrayBuffer }];
export type Change = { method: string; path: string; json?: Json; form?: Part[]; what: string; tries: number };

/** The answers kept here, as far as a change needs them. */
export interface Answers {
  read<T>(path: string): Promise<T | undefined>;
  write(path: string, value: unknown): Promise<void>;
  drop(path: string): Promise<void>;
  paths(): Promise<string[]>;
}

type Rule = {
  method: string; path: RegExp; what: string;
  /** It makes something, and gives it a name. */
  names?: boolean;
  /** Do it to the answers kept here and say what the server would. */
  here(answers: Answers, at: string[], json: Json, form: Part[]): Promise<unknown>;
};

async function edit<T>(answers: Answers, path: string, how: (was: T) => T): Promise<T | undefined> {
  const was = await answers.read<T>(path);
  if (was === undefined) return undefined;
  const now = how(was);
  await answers.write(path, now);
  return now;
}

async function feedbacks(answers: Answers, how: (was: PieceFeedback) => PieceFeedback): Promise<void> {
  for (const path of await answers.paths()) if (/\/feedback$/.test(path)) await edit(answers, path, how);
}

async function described(answers: Answers, items: unknown): Promise<Setlist["items"]> {
  const pieces = (await answers.read<Piece[]>("/api/pieces")) ?? [];
  return ((items ?? []) as Setlist["items"]).map((item) => {
    const piece = pieces.find((p) => p.id === item.piece_id);
    return { ...item, title: piece?.title ?? null, current_version_id: piece?.current_version_id ?? null, missing: !piece };
  });
}

async function made(answers: Answers, list: Setlist): Promise<Setlist> {
  await edit<Setlist[]>(answers, "/api/setlists", (all) => [list, ...all.filter((l) => l.id !== list.id)]);
  await answers.write(`/api/setlists/${list.id}`, list);
  return list;
}

const now = () => Date.now() / 1000;

const RULES: Rule[] = [
  {
    method: "POST", path: /^\/api\/setlists$/, what: "A new set list", names: true,
    here: async (answers, _, json) => made(answers, {
      id: String(json.id), name: String(json.name ?? ""), created: now(), updated: now(), revision: 0,
      items: await described(answers, json.items),
    }),
  },
  {
    method: "POST", path: /^\/api\/setlists\/([^/]+)\/duplicate$/, what: "A copy of a set list", names: true,
    here: async (answers, [id], json) => {
      const from = await answers.read<Setlist>(`/api/setlists/${id}`);
      return made(answers, {
        id: String(json.id), name: `${from?.name ?? "Set list"} (copy)`, created: now(), updated: now(), revision: 0,
        items: (from?.items ?? []).map((item) => ({ ...item, id: newId() })),
      });
    },
  },
  {
    method: "PUT", path: /^\/api\/setlists\/([^/]+)$/, what: "Changes to a set list",
    here: async (answers, [id], json) => {
      const items = json.items === undefined ? undefined : await described(answers, json.items);
      const next = (was: Setlist): Setlist => ({
        ...was, name: json.name === undefined ? was.name : String(json.name), items: items ?? was.items,
        updated: now(), revision: was.revision + 1,
      });
      await edit<Setlist[]>(answers, "/api/setlists", (all) => all.map((l) => (l.id === id ? next(l) : l)));
      return (await edit<Setlist>(answers, `/api/setlists/${id}`, next)) ?? { id, ...json, items: items ?? [] };
    },
  },
  {
    method: "DELETE", path: /^\/api\/setlists\/([^/]+)$/, what: "A set list deleted",
    here: async (answers, [id]) => {
      await edit<Setlist[]>(answers, "/api/setlists", (all) => all.filter((l) => l.id !== id));
      await answers.drop(`/api/setlists/${id}`);
    },
  },
  {
    method: "POST", path: /^\/api\/pieces$/, what: "An upload", names: true,
    here: async (answers, _, json, form) => {
      const files = form.flatMap(([name, value]) => (name === "files" && typeof value !== "string" ? [value] : []));
      const title = String(json.title ?? "").trim() || (files[0]?.name ?? "Upload").replace(/\.[^.]+$/, "");
      const piece: Piece = {
        id: String(json.id), title, created: now(), current_version_id: null, versions: [], job: null, scan_pages: 0, unsent: true,
        uploads: files.map((f, position) => ({ position, filename: f.name, media_type: f.type })),
      };
      await edit<Piece[]>(answers, "/api/pieces", (all) => [piece, ...all.filter((p) => p.id !== piece.id)]);
      await answers.write(`/api/pieces/${piece.id}`, piece);
      return { piece, job: null };
    },
  },
  {
    method: "PUT", path: /^\/api\/pieces\/([^/]+)$/, what: "A piece's details",
    here: async (answers, [id], json) => {
      await edit<Piece[]>(answers, "/api/pieces", (all) => all.map((p) => (p.id === id ? { ...p, ...json } : p)));
      await edit<Piece>(answers, `/api/pieces/${id}`, (p) => ({ ...p, ...json }));
      if (typeof json.title === "string") {
        const title = json.title;
        const named = (l: Setlist): Setlist => ({ ...l, items: l.items.map((i) => (i.piece_id === id ? { ...i, title } : i)) });
        const lists = await edit<Setlist[]>(answers, "/api/setlists", (all) => all.map(named));
        for (const l of lists ?? []) await edit<Setlist>(answers, `/api/setlists/${l.id}`, named);
      }
      return { id, ...json, version: null };
    },
  },
  {
    method: "DELETE", path: /^\/api\/pieces\/([^/]+)$/, what: "A piece deleted",
    here: async (answers, [id]) => {
      await edit<Piece[]>(answers, "/api/pieces", (all) => all.filter((p) => p.id !== id));
      const gone = (l: Setlist): Setlist => ({ ...l, items: l.items.map((i) => (i.piece_id === id ? { ...i, title: null, missing: true } : i)) });
      const lists = await edit<Setlist[]>(answers, "/api/setlists", (all) => all.map(gone));
      for (const l of lists ?? []) await edit<Setlist>(answers, `/api/setlists/${l.id}`, gone);
      for (const path of await answers.paths()) if (path === `/api/pieces/${id}` || path.startsWith(`/api/pieces/${id}/`)) await answers.drop(path);
    },
  },
  {
    method: "PUT", path: /^\/api\/versions\/([^/]+)\/doubts\/(\d+)$/, what: "An answer to a doubt",
    here: async (answers, [version, index], json) => {
      await edit<Version>(answers, `/api/versions/${version}`, (v) => ({
        ...v, doubts: v.doubts.map((d) => (d.index === Number(index) ? { ...d, state: json.state as typeof d.state } : d)),
      }));
      return { index: Number(index), state: json.state };
    },
  },
  {
    method: "POST", path: /^\/api\/versions\/([^/]+)\/remarks$/, what: "A remark", names: true,
    here: async (answers, [version], json) => {
      const remark = { ...json, version_id: version, at: now() } as unknown as Remark;
      await feedbacks(answers, (f) => (f.version_id === version && !f.remarks.some((r) => r.id === remark.id) ? withRemark(f, remark) : f));
      return remark;
    },
  },
  {
    method: "DELETE", path: /^\/api\/remarks\/([^/]+)$/, what: "A remark taken back",
    here: async (answers, [id]) => feedbacks(answers, (f) => (f.remarks.some((r) => r.id === id) ? withoutRemark(f, id) : f)),
  },
  {
    method: "POST", path: /^\/api\/versions\/([^/]+)\/proofread$/, what: "A proofread mark",
    here: async (answers, [version], json) => {
      const n = (v: unknown) => (typeof v === "number" ? v : null);
      await feedbacks(answers, (f) => (f.version_id === version
        ? withMark(f, typeof json.part === "string" ? json.part : null, n(json.first), n(json.last), json.state === "not" ? "not" : "proofread") : f));
      return { id: "", ...json };
    },
  },
];

const found = (method: string, path: string): [Rule, string[]] | null => {
  for (const rule of RULES) {
    const at = rule.method === method ? rule.path.exec(path) : null;
    if (at) return [rule, at.slice(1)];
  }
  return null;
};

/** The request as a change that can wait, or null where it cannot. */
export async function changeOf(method: string, path: string, body: BodyInit | null | undefined): Promise<Change | null> {
  const rule = found(method, path)?.[0];
  if (!rule) return null;
  if (body instanceof FormData) {
    const form: Part[] = [];
    for (const [name, value] of body.entries()) {
      // The bytes, not the file: one from Android's chooser may not be
      // readable the next time the app is opened.
      form.push([name, typeof value === "string" ? value : { name: value.name, type: value.type, data: await value.arrayBuffer() }]);
    }
    if (rule.names && !form.some(([name]) => name === "id")) form.push(["id", newId()]);
    return { method, path, form, what: rule.what, tries: 0 };
  }
  const json = (typeof body === "string" && body ? JSON.parse(body) : {}) as Json;
  // Which version is current is of versions this device may not have.
  if (json.current_version_id !== undefined) return null;
  if (rule.names) json.id ??= newId();
  return { method, path, json, what: rule.what, tries: 0 };
}

export function bodyOf(change: Change): BodyInit | undefined {
  if (change.form) {
    const form = new FormData();
    for (const [name, value] of change.form) {
      if (typeof value === "string") form.append(name, value);
      else form.append(name, new Blob([value.data], { type: value.type }), value.name);
    }
    return form;
  }
  return change.method === "DELETE" ? undefined : JSON.stringify(change.json ?? {});
}

/** Do a change to the answers kept here.  What the server would have said. */
export async function doHere(answers: Answers, change: Change): Promise<unknown> {
  const at = found(change.method, change.path);
  if (!at) return undefined;
  const form = change.form ?? [];
  const json = change.json ?? Object.fromEntries(form.filter((p): p is [string, string] => typeof p[1] === "string"));
  return at[0].here(answers, at[1], json, form);
}
