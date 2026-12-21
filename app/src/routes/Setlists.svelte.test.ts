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
  it("one deleted on another device is said to be, and nothing is sent", async () => {
    kept["/api/setlists/s1"] = list("Friday", "a"); kept["/api/pieces"] = [];
    answers["/api/setlists/s1"] = null;
    show("s1"); await wait(30);
    expect(text()).toContain("deleted on another device");
    expect(puts).toEqual([]);
  });
});
