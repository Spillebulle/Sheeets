// @vitest-environment jsdom
// The set lists as this device has them, shown before the server answers.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { flushSync, mount, unmount } from "svelte";
import { way } from "../lib/way";
import type { Setlist } from "../lib/setlists";
import Setlists from "./Setlists.svelte";

const plain = { ...way };
let made: ReturnType<typeof mount> | null = null;
let answers: Record<string, unknown>, held: Record<string, Promise<void>>, puts: { path: string; body: { name: string; items: { id: string }[] } }[], kept: Record<string, unknown>;
const list = (name: string, ...ids: string[]): Setlist => ({ id: "s1", name, created: 0, updated: 0, revision: 1,
  items: ids.map((id) => ({ id, piece_id: `p-${id}`, title: `Piece ${id}`, note: "" })) });
const wait = async (ms = 10) => { await new Promise((r) => setTimeout(r, ms)); flushSync(); };

beforeEach(() => {
  localStorage.clear();
  answers = {}; held = {}; puts = []; kept = {};
  way.kept = async (path) => (path in kept ? new Response(JSON.stringify(kept[path])) : null);
  way.fetch = async (input, init = {}) => {
    const path = input.replace(/^https?:\/\/[^/]+/, "");
    if (init.method === "PUT") { puts.push({ path, body: JSON.parse(String(init.body)) }); return new Response("{}"); }
    if (path in held) await held[path];
    if (!(path in answers)) return new Promise<never>(() => {});
    return answers[path] === null ? new Response(JSON.stringify({ detail: "There is no such set list." }), { status: 404 }) : new Response(JSON.stringify(answers[path]));
  };
});
afterEach(() => { if (made) unmount(made); made = null; Object.assign(way, plain); document.body.innerHTML = ""; vi.useRealTimers(); });
const show = (setlistId = "") => { made = mount(Setlists, { target: document.body, props: { setlistId } as never }); flushSync(); };
const text = () => document.body.textContent ?? "";
const fields = () => [...document.querySelectorAll<HTMLInputElement>("input")].map((i) => i.value).join("|");

describe("the set lists", () => {
  it("are shown as this device has them with a server that never answers, and brought up to date when it does", async () => {
    kept["/api/setlists"] = [list("Friday", "a")];
    show(); await wait();
    expect(text()).toContain("Friday");
    unmount(made!); made = null;
    answers["/api/setlists"] = [list("Saturday", "a")];
    show(); await wait();
    expect(text()).toContain("Saturday");
  });
  it("a list changed here before the server's answer is sent with what another device put in it", async () => {
    kept["/api/setlists/s1"] = list("Friday", "a", "b"); kept["/api/pieces"] = [];
    let go = () => {};
    held["/api/setlists/s1"] = new Promise((r) => { go = r; });
    answers["/api/setlists/s1"] = list("Friday", "a", "b", "x");
    show("s1"); await wait();
    expect(text()).toContain("Piece b");
    const name = document.querySelector<HTMLInputElement>("input")!;
    name.value = "Sunday"; name.dispatchEvent(new Event("input", { bubbles: true })); name.dispatchEvent(new Event("change", { bubbles: true }));
    await wait(700);
    expect(puts).toEqual([]);                                 // it waits for what the server has
    go(); await wait(30);
    expect(puts.map((p) => [p.body.name, p.body.items.map((i) => i.id).join("")])).toEqual([["Sunday", "abx"]]);
    expect([fields().includes("Sunday"), text().includes("Piece x")]).toEqual([true, true]);
  });
  // (qa, 2027-01-01: a piece put in and the app killed within 0.6 s, gone 18 of 18 times)
  describe("what is done to one is on the device at once, and sent a moment after", () => {
    const unsent = () => Object.keys(localStorage).filter((k) => k.startsWith("sheeets.unsentlist."));
    const button = (label: string) => document.querySelector<HTMLButtonElement>(`button[aria-label="${label}"]`)!;
    /** The app gone with no time to do anything: what localStorage holds is all there is. */
    const killed = async () => {
      const left = { ...localStorage } as Record<string, string>, gone = way.fetch;
      way.fetch = async () => { throw new TypeError("gone"); };
      unmount(made!); made = null; await wait();
      way.fetch = gone; puts = [];
      localStorage.clear();
      for (const [k, v] of Object.entries(left)) localStorage.setItem(k, v);
    };
    const open = async () => {
      answers["/api/setlists/s1"] = list("Friday", "a", "b"); answers["/api/pieces"] = [{ id: "p-new", title: "Piece new", versions: [], uploads: [], created: 0, current_version_id: "v" }];
      show("s1"); await wait(30);
    };
    it.each([
      ["a piece put in", () => { [...document.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent!.includes("Add pieces"))!.click(); flushSync(); document.querySelector<HTMLButtonElement>(".pick")!.click(); }, "Friday", ["p-a", "p-b", "p-new"]],
      ["a piece taken out", () => button("Take Piece a out of the list").click(), "Friday", ["p-b"]],
      ["the order", () => button("Move Piece b earlier").click(), "Friday", ["p-b", "p-a"]],
      ["the name", () => { const i = document.querySelector<HTMLInputElement>("input.name")!; i.value = "Sunday"; i.dispatchEvent(new Event("input", { bubbles: true })); }, "Sunday", ["p-a", "p-b"]],
    ] as [string, () => void, string, string[]][])("%s", async (_, does, name, ids) => {
      await open();
      does(); flushSync();
      expect(unsent()).toHaveLength(1);
      expect(puts).toEqual([]);                               // gathered, not sent at every press
      await killed();
      show("s1"); await wait(700);
      expect(puts.map((p) => p.body)).toEqual([expect.objectContaining({ name, items: ids.map((piece_id) => expect.objectContaining({ piece_id })) })]);
      expect(unsent()).toEqual([]);
    });
    it("and seen in the list of them before the server has it", async () => {
      await open();
      button("Take Piece a out of the list").click(); flushSync();
      await killed();
      kept["/api/setlists"] = [list("Friday", "a", "b")];
      show(); await wait(30);
      expect(text()).toContain("1 piece ");
    });
    it("several within the wait are one sending, and nothing stays behind", async () => {
      await open();
      button("Move Piece b earlier").click(); flushSync();
      button("Take Piece a out of the list").click(); flushSync();
      await wait(700);
      expect(puts.map((p) => p.body.items.map((i) => i.id))).toEqual([["b"]]);
      expect(unsent()).toEqual([]);
      expect(text()).toContain("Saved");
    });
  });
  it("one deleted on another device is said to be, and nothing is sent", async () => {
    kept["/api/setlists/s1"] = list("Friday", "a"); kept["/api/pieces"] = [];
    answers["/api/setlists/s1"] = null;
    show("s1"); await wait(30);
    expect(text()).toContain("deleted on another device");
    expect(puts).toEqual([]);
  });
});
