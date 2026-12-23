// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { createHash } from "node:crypto";
import { fakeIndexedDB } from "./soundfiles.test";
import { forgetOpened, setWays } from "./soundfiles";
import { setListed } from "./samples";
import { download, look, packs as state, remove, startPacks } from "./soundpacks.svelte";
import made from "./sounds.json";
import { packsOf, stateOf, updateOf, wantedOf, type Chosen } from "./soundpacks.svelte";
import { partsOf, type Recordings } from "./samples";
import { FAMILIES } from "./catalogue";

const all = made as unknown as Recordings;
const none: Chosen = { packs: [], all: false, auto: true, running: false };

describe("sound packs", () => {
  const packs = packsOf(all);
  it("are the families of the Instruments tab, every part of every sound in exactly one", () => {
    expect(packs.map((p) => p.id).every((id) => FAMILIES.includes(id))).toBe(true);
    const shas = packs.flatMap((p) => p.parts.map((x) => x.sha));
    expect(new Set(shas).size).toBe(shas.length);
    expect(new Set(shas)).toEqual(new Set(Object.values(all.sounds).flatMap((is) => partsOf(is).map(([sha]) => sha))));
    expect(packs.find((p) => p.id === "Mallets")!.keys).toContain("marimba");
  });
  it("say how much of them is on this device", () => {
    const mallets = packs.find((p) => p.id === "Mallets")!;
    expect(stateOf(mallets, new Set())).toEqual({ have: 0, state: "none" });
    expect(stateOf(mallets, new Set([mallets.parts[0].sha])).state).toBe("partly");
    expect(stateOf(mallets, new Set(mallets.parts.map((p) => p.sha)))).toEqual({ have: mallets.bytes, state: "all" });
  });
  it("offer as an update only what is new or made again in the packs chosen", () => {
    const mallets = packs.find((p) => p.id === "Mallets")!, kept = new Set(mallets.parts.map((p) => p.sha));
    const chosen = { ...none, packs: ["Mallets"] };
    expect(updateOf(packs, chosen, kept)).toEqual({ sounds: 0, bytes: 0 });
    // the marimba made again: its parts have other sums, so they are not here
    const remade = mallets.parts.filter((p) => p.key === "marimba");
    for (const p of remade) kept.delete(p.sha);
    expect(updateOf(packs, chosen, kept)).toEqual({ sounds: 1, bytes: remade.reduce((a, p) => a + p.bytes, 0) });
    expect(wantedOf(packs, none, kept)).toEqual([]);
    expect(wantedOf(packs, { ...none, all: true }, kept).length).toBe(packs.flatMap((p) => p.parts).length - kept.size);
  });
});

describe("downloading packs ahead", () => {
  afterEach(() => { vi.unstubAllGlobals(); forgetOpened(); setListed(null); localStorage.clear(); });
  const file = (n: number) => new Uint8Array([n, n, n]), sum = (b: Uint8Array) => createHash("sha256").update(b).digest("hex");
  const tiny = (n: number) => [sum(file(n)), 3, [[0, 0]]] as [string, number, [number, number][]];
  function made(marimba: number) {
    return { like: {}, sounds: { marimba: { sum: "m", release: 0.1, clips: [[0, 1, 64, 0, 60, 1]], parts: [tiny(marimba)] }, snare: { sum: "s", release: 0.1, clips: [[0, 1, 64, 0, null, 1]], parts: [tiny(2)] } } } as unknown as Recordings;
  }
  function serve(store: Map<string, Blob>) {
    vi.stubGlobal("indexedDB", fakeIndexedDB(store));
    forgetOpened();
    const files = new Map([1, 2, 3].map((n) => [sum(file(n)), file(n)]));
    setWays({ fetch: async (path) => { const f = files.get(path.split("/").pop()!); return f ? new Response(f.slice()) : new Response("{}", { status: 404 }); } });
  }
  it("downloads a pack, remembers it, takes it off again, and fetches what was made again at the next start", async () => {
    const store = new Map<string, Blob>();
    serve(store);
    setListed(made(1));
    await look();
    const mallets = state.list.find((p) => p.keys.includes("marimba"))!;
    await download(mallets.id);
    expect([...store.keys()]).toEqual([sum(file(1))]);
    expect(JSON.parse(localStorage.getItem("sheeets.soundpacks")!)).toMatchObject({ packs: [mallets.id], running: false });
    // the marimba made again: the old part let go at the start, the new one fetched (kept up to date by itself)
    setListed(made(3));
    await startPacks();
    expect([...store.keys()]).toEqual([sum(file(3))]);
    await remove(mallets.id);
    expect(store.size).toBe(0);
    expect(state.chosen.packs).toEqual([]);
  });
});
