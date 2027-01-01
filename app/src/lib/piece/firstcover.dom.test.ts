// @vitest-environment jsdom
import { flushSync } from "svelte";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const made = vi.hoisted(() => ({ plan: null as unknown, pictures: 0, held: [] as string[], now: true, calm: [] as (() => void)[] }));
vi.mock("./firstlook", async (real) => ({ ...(await real<object>()), plan: async () => made.plan, itemsOf: () => [[]] }));
vi.mock("./flatpic", () => ({ glancesOf: async () => [], loadPictures: async () => {}, renewPictures: () => false, wholePicture: async (id: string, width: number, height: number) => { made.pictures++; return { bitmap: { width, height, close() {} }, span: "" }; } }));
vi.mock("./pictures", () => ({ KEPT_BYTES: 50_000_000, dropPicture() {}, emptyCanvas() {}, watchChip: () => () => {}, putPicture: async () => {}, keepBitmap: (name: string) => { made.held.push(name); } }));
vi.mock("../quiet", () => ({ AFTER_PRESS: 0, whenQuiet: (work: () => void) => { made.calm.push(work); return () => { made.calm = made.calm.filter((w) => w !== work); }; } }));
vi.mock("../markstore", () => ({ heldMarkings: () => ({}) }));
vi.mock("./entries.svelte", () => ({ keptEdits: () => null }));
import { forgetFirstLooks, startFirstLooks } from "./firstcover.svelte";

let frames: (() => void)[] = [];
const turn = async () => { for (let k = 0; k < 8; k++) await Promise.resolve(); await new Promise((go) => setTimeout(go, 0)); };
/** Frames go by, with all that comes between them. */
const frame = async (n = 1) => { for (let k = 0; k < n; k++) { const all = frames; frames = []; for (const f of all) f(); flushSync(); await turn(); } };
const quiet = async () => { while (made.calm.length) { const all = made.calm; made.calm = []; for (const w of all) w(); await turn(); } };
const cover = () => document.querySelector<HTMLElement>("[data-first-cover]")?.dataset.firstCover ?? null;
const finger = (type: string, on: Element = document.body) => on.dispatchEvent(new PointerEvent(type, { pointerId: 1, bubbles: true, cancelable: true, clientX: 5, clientY: 5 }));
const click = (on: Element) => { const e = new MouseEvent("click", { bubbles: true, cancelable: true }); on.dispatchEvent(e); return e; };
const key = (k: string) => document.body.dispatchEvent(new KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true }));
let row: HTMLAnchorElement;
/** The piece's own screen, its page drawn or not yet. */
const stand = (bare: boolean) => { document.querySelector(".viewer")?.remove(); document.body.insertAdjacentHTML("beforeend", `<div class="viewer" data-leaf="0"><div class="spot seen" data-screen="0"><div class="page" data-drawn="1"${bare ? " data-bare" : ""}></div></div></div>`); return document.querySelector<HTMLElement>(".viewer")!; };
const heard: string[] = [];

vi.stubGlobal("requestAnimationFrame", (f: () => void) => frames.push(f));
if (typeof PointerEvent === "undefined") vi.stubGlobal("PointerEvent", class extends MouseEvent { pointerId: number; constructor(t: string, o: PointerEventInit = {}) { super(t, o); this.pointerId = o.pointerId ?? 0; } });
startFirstLooks();
document.body.addEventListener("keydown", (e) => { heard.push(e.key); });

beforeEach(async () => {
  forgetFirstLooks();
  location.hash = "#/"; frames = []; heard.length = 0; made.held = []; made.pictures = 0;
  document.body.innerHTML = '<div class="piece"><a href="#/piece/p/play">A piece</a></div>';
  row = document.querySelector("a")!;
  row.getBoundingClientRect = () => ({ height: 40, top: 10, bottom: 50 }) as DOMRect;
  made.now = true;
  made.plan = { piece: "p", surface: "score", version: "v", paper: "white", surround: null, view: null, hidden: [], stamp: "", room: { width: 800, height: 1280 }, still: () => made.now,
    pages: [{ page: 1, id: "id1", left: 0, top: 0, width: 800, height: 1131, aspect: 1.41, picture: { width: 1200, height: 1697 } }] };
  document.elementsFromPoint = () => [document.querySelector(".viewer") ?? document.body];
  await turn();
  dispatchEvent(new Event("resize"));
});
afterEach(async () => { document.querySelector(".viewer")?.remove(); location.hash = "#/elsewhere"; await turn(); await frame(3); });

describe("the press that opens a piece", () => {
  it("shows its page at once, got ready in a quiet moment, and opens the piece under it after that frame", async () => {
    await quiet();                                     // (a row of the library is a `.piece` too: the round gave up on it, 2027-01-01)
    expect(made.pictures).toBe(1);
    finger("pointerdown", row);
    await frame(2);
    expect([cover(), made.pictures]).toEqual(["aside", 1]);
    finger("pointerup", row);
    expect(click(row).defaultPrevented).toBe(true);
    expect([made.held, location.hash]).toEqual([["#id1"], "#/"]);          // (the stand finds the same picture)
    await frame();
    expect([cover(), location.hash]).toEqual(["in", "#/piece/p/play"]);
    stand(true); await frame(3);
    expect(cover()).toBe("in");                        // (its page has not its markings yet)
    stand(false); await frame(3);
    expect(cover()).toBeNull();
  });

  it("opens the piece without it where something changed while the finger was down", async () => {
    await quiet();
    finger("pointerdown", row); await frame(2);
    made.now = false; made.plan = null;
    expect(click(row).defaultPrevented).toBe(false);
    await turn();
    expect(made.held).toEqual([]);
  });

  it("is nothing where the finger went on to scroll", async () => {
    await quiet();
    finger("pointerdown", row); await frame(2);
    finger("pointercancel");
    expect(cover()).toBeNull();
    await quiet();
    expect(made.pictures).toBe(1);                     // (its picture is held still)
  });

  it("keeps what is pressed meanwhile and gives it to the piece's screen, in order", async () => {
    await quiet();
    finger("pointerdown", row); await frame(2); click(row); await frame();
    key("PageDown"); key("ArrowRight");
    const v = stand(true), touched: string[] = [];
    for (const t of ["pointerdown", "pointermove", "pointerup"]) v.addEventListener(t, (e) => touched.push(e.type));
    for (const t of ["pointerdown", "pointermove", "pointerup"]) finger(t);
    await frame(2);
    expect([heard, touched]).toEqual([[], []]);
    document.querySelector(".viewer [data-bare]")!.removeAttribute("data-bare");
    await frame(8);
    expect([heard, touched, cover()]).toEqual([["PageDown", "ArrowRight"], ["pointerdown", "pointermove", "pointerup"], null]);
  });

  for (const [when, ready] of [["before its page has come in", true], ["of which no page was got ready", false]] as const)
    it(`does not let a press reach the library under a piece that is opening, ${when}: the piece has it`, async () => {
      if (ready) await quiet(); else made.plan = null;
      const bin = document.body.appendChild(document.createElement("button")), deleted = vi.fn(), touched: string[] = [];
      for (const t of ["pointerdown", "pointerup", "click"]) bin.addEventListener(t, deleted);
      finger("pointerdown", row); click(row);          // (lifted before the page could be laid: no frame between)
      finger("pointerdown", bin); finger("pointerup", bin); click(bin); key("PageDown");
      expect([deleted.mock.calls.length, heard]).toEqual([0, []]);
      if (!ready) location.hash = "#/piece/p/play";    // (the link's own way)
      await frame(1);
      const v = stand(false); for (const t of ["pointerdown", "pointerup"]) v.addEventListener(t, (e) => touched.push(e.type));
      await frame(14);
      expect([deleted.mock.calls.length, touched, heard, cover(), location.hash]).toEqual([0, ["pointerdown", "pointerup"], ["PageDown"], null, "#/piece/p/play"]);
      click(bin);
      expect(deleted).toHaveBeenCalledTimes(1);        // (and all is as it was)
    });

  it("lets go of every picture as the app is put away", async () => {
    await quiet();
    Object.defineProperty(document, "visibilityState", { value: "hidden", configurable: true });
    document.dispatchEvent(new Event("visibilitychange"));
    Object.defineProperty(document, "visibilityState", { value: "visible", configurable: true });
    document.dispatchEvent(new Event("visibilitychange"));
    await quiet();
    expect(made.pictures).toBe(2);
  });
});
