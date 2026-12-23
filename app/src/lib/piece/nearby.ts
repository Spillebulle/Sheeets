// The pages beyond the ones a turn can reach, got ready so that turning
// quickly never comes to a page that is not there (the owner, 2026-12-22:
// "turning pages quickly still gets me placeholder text (Page 5)").
//
// The stand keeps the screen shown and one either side; a page is 0.4 MB of
// drawing to read, unpack and parse, and its picture 85-440 ms of drawing on
// the tablet, so at four turns a second neither was ever ready.  Two things
// are done, in this order:
//
//   near: the next screens the way the pages are being turned, and one behind:
//         their drawings held, their pictures finished and uncompressed (9 MB
//         a page: as many as `KEPT_BYTES` leaves room for).  Not put off by a press:
//         it is what the next presses need.  The work is the worker's.
//   far:  every other page of the piece, the piece before and the piece after:
//         the picture compressed (about 0.1 MB), in the worker's memory and on
//         the device, and the page small.  Only while nothing is pressed, and
//         once each: nothing runs when all are ready.
//
// A page is got ready by its name on the device (version, edits, print, page)
// and its picture kept by the drawing's own text (`picshelf.ts`).
import { pictureSize } from "../pages";
import { aspectOf } from "./stack";
import type { Drawing } from "./drawing.svelte";

type Bitmap = ImageBitmap;
export type Near = { drawing: Pick<Drawing, "bring" | "now" | "keyOf" | "onDevice" | "isFresh" | "pictureId" | "spanIs">; page: number;
  /** Its width on the stand, from its shape. */
  width: (aspect: number) => number };
export type Plan = { near: { of: Near; picture: boolean }[]; far: Near[]; density: number;
  /** How many of the near ones are on the stand already, or a turn away: the first. */
  shown: number;
  /** Pages are being flicked by: a page with no picture is made small first, a third of the work. */
  quick?: boolean };
/** What a page's pictures are held under: what the device calls its drawing,
 *  or, of a page the device has not (an edit not saved yet), the drawing. */
export const nameOf = (id: string | null, svg: string): string => (id ? `#${id}` : svg);
export type Hands = {
  has(name: string, width: number, height: number): boolean;
  make(svg: string, width: number, height: number): Promise<Bitmap | null> | null;
  /** A finished picture kept on the device, found by its name alone. */
  whole(id: string, width: number, height: number): Promise<{ bitmap: Bitmap; span: string } | null>;
  hold(name: string, width: number, height: number, bitmap: Bitmap): void;
  drop(bitmap: Bitmap): void;
  ready(key: string, id: string, width: number, height: number, aspect: number): Promise<{ kept: boolean; small: Bitmap | null; aspect?: number; span?: string; refused?: boolean } | null> | null;
  isReady(id: string, width: number, height: number): boolean;
  /** One page made small and kept, from its drawing on the device: whether it is. */
  glance(key: string, id: string): Promise<boolean>;
  /** The pages of these names small, those the device has. */
  glances(ids: string[]): Promise<{ page: string; bitmap: Bitmap; aspect: number; span: string; sizes: string[] }[]>;
  hasSmall(id: string): boolean;
  holdSmall(id: string, sizes: string[], small: Bitmap): void;
  /** Nothing pressed for long and every page ready: only these pictures are held whole. */
  rest(names: ReadonlySet<string>): void;
  /** How long nothing has been pressed. */
  still(): number;
  now(): number;
  wait(ms: number): Promise<void>;
};
/** How long nothing has been pressed before a far page is got ready. */
export const STILL = 400;
/** And how long before the pictures past the pages a turn reaches are let go again (9 MB each): the
 *  first turn after shows a page already on the stand, and the next has its picture back in a third of the
 *  time two quick turns take. */
export const RESTED = 10_000;
/** How long after a turn the drawings of the pages round it are read: not
 *  while pages are flicked by, whose pictures are all that is seen of them. */
export const SETTLED = 200;
/** Small pictures read at a time: the first of them are here soon. */
const TOGETHER = 12;

export class Nearby {
  private turn = 0;
  private over = false;
  private aspect = 1.414;
  private failed = new Set<string>();        // pages the worker would not draw
  private asking = new Set<string>();        // small ones being asked for
  private absent = new Set<string>();        // and those the device had not: asked again once their picture was made
  constructor(private hands: Hands) {}

  stop(): void { this.over = true; this.turn++; }

  /** The stand is somewhere: what was being got ready for where it was is left. */
  async look(plan: Plan): Promise<void> {
    const mine = ++this.turn, gone = () => this.over || mine !== this.turn, began = this.hands.now();
    void this.glances(plan);
    // Their pictures by name first, in order, two at a time, so that the page a press comes to waits behind two at
    // most.  Their drawings, which a page is built with, once no page is being flicked by.
    const settled = (async () => { while (!gone()) { const left = SETTLED - Math.min(this.hands.still(), Infinity); if (left <= 0) return; await this.hands.wait(left + 10); } })();
    let next = 0;
    const missing: number[] = [];
    const named = async () => {
      while (!gone() && next < plan.near.length) {
        const k = next++, { of, picture } = plan.near[k];
        if (picture && !(await this.named(of, plan.density).catch(() => false))) missing.push(k);
      }
    };
    await Promise.all([named(), named()]);
    if (gone()) return;
    // Flicked by, none of them made before: small ones, by the worker alone, the page shown and those next first.
    // (Built and drawn whole for each page on the way, the first run through a piece was behind to its end.)
    if (plan.quick) for (const k of [...missing].sort((a, b) => a - b)) {
      const { of } = plan.near[k], id = of.drawing.pictureId(of.page);
      if (!id || this.hands.hasSmall(id) || this.asking.has(id)) continue;
      const made = await this.hands.glance(of.drawing.keyOf(of.page), id).catch(() => false);
      if (made) { this.absent.delete(id); await this.glances({ ...plan, far: [], near: [plan.near[k]] }); }
      if (gone()) return;
    }
    // (a page whose picture has to be drawn is asked for at once, and its picture made)
    const drawn = plan.quick ? null : Promise.all(missing.sort((a, b) => a - b).slice(0, 2).map((k) => plan.near[k].of.drawing.bring(plan.near[k].of.page).catch(() => {})));
    if (missing.length && drawn) await drawn; else await settled;
    if (gone()) return;
    // The drawings of all of them asked at once: those not on the device come from the server together.
    const here = plan.near.map(({ of }) => of.drawing.bring(of.page).catch(() => {}));
    let at = 0;
    const pictures = async () => {
      while (!gone() && at < missing.length) {
        const k = missing[at++];
        await here[k];
        if (!gone()) await this.picture(plan.near[k].of, plan.density).catch(() => {});
      }
    };
    await Promise.all([pictures(), pictures(), ...here]);
    for (const of of plan.far) {
      while (!gone()) { const left = STILL - this.hands.still(); if (left <= 0) break; await this.hands.wait(left + 10); }
      if (gone()) return;
      await this.keep(of, plan.density);
    }
    for (;;) {
      if (gone()) return;
      const left = RESTED - Math.min(this.hands.still(), this.hands.now() - began);
      if (left <= 0) break;
      await this.hands.wait(left + 10);
    }
    this.hands.rest(new Set(plan.near.slice(0, plan.shown).flatMap(({ of }) => { const svg = of.drawing.now(of.page)?.svg, id = of.drawing.pictureId(of.page); return svg || id ? [nameOf(id, svg ?? ""), svg ?? ""] : []; })));
  }

  /** The pages of the plan small, those the device has: all of them asked for
   *  as the piece is opened, before anything of it has been read. */
  private async glances(plan: Plan): Promise<void> {
    const pages = new Map<string, Near>();
    for (const of of [...plan.near.map((n) => n.of), ...plan.far]) {
      const id = of.drawing.pictureId(of.page);
      if (id && !this.asking.has(id) && !this.absent.has(id) && !this.hands.hasSmall(id)) { this.asking.add(id); pages.set(id, of); }
    }
    const ids = [...pages.keys()];
    for (let k = 0; k < ids.length; k += TOGETHER) {
      const some = ids.slice(k, k + TOGETHER), got = await this.hands.glances(some).catch(() => []);
      for (const id of some) { this.asking.delete(id); if (!got.some((g) => g.page === id)) this.absent.add(id); }
      for (const g of got) {
        const of = pages.get(g.page)!;
        of.drawing.spanIs(of.page, g.page, g.span);
        this.aspect = g.aspect;
        // (moved to other bars, or drawn again, meanwhile)
        if (this.over || of.drawing.pictureId(of.page) !== g.page || this.hands.hasSmall(g.page)) g.bitmap.close(); else this.hands.holdSmall(g.page, g.sizes, g.bitmap);
      }
    }
  }

  /** Its finished picture by its name: true where it is held, or none is wanted. */
  private async named(of: Near, density: number): Promise<boolean> {
    const id = of.drawing.pictureId(of.page);
    if (!id) return false;
    const { width, height } = pictureSize(of.width(this.aspect), this.aspect, density);
    if (width < 2 || this.hands.has(nameOf(id, ""), width, height)) return true;
    const got = await this.hands.whole(id, width, height);
    if (!got) return false;
    of.drawing.spanIs(of.page, id, got.span);
    if (this.hands.has(nameOf(id, ""), width, height)) { this.hands.drop(got.bitmap); return true; }   // (another look asked too: `drop` leaves the one held)
    if (this.over || of.drawing.pictureId(of.page) !== id) { this.hands.drop(got.bitmap); return false; }
    this.hands.hold(nameOf(id, ""), width, height, got.bitmap);
    return true;
  }

  private async picture(of: Near, density: number): Promise<void> {
    const svg = of.drawing.isFresh(of.page) ? of.drawing.now(of.page)?.svg : undefined;
    if (!svg) return;
    const aspect = aspectOf(svg) ?? 1.414, { width, height } = pictureSize(of.width(aspect), aspect, density), name = nameOf(of.drawing.pictureId(of.page), svg);
    this.aspect = aspect;
    if (width < 2 || this.hands.has(name, width, height)) return;
    const bitmap = await this.hands.make(svg, width, height);
    if (!bitmap) return;
    this.absent.delete(of.drawing.pictureId(of.page) ?? "");
    if (this.over) this.hands.drop(bitmap); else this.hands.hold(name, width, height, bitmap);
  }

  private async keep(of: Near, density: number): Promise<void> {
    // (most pages of a piece are of one shape; one that is not says so and is asked again)
    for (let aspect = this.aspect, k = 0; k < 2; k++) {
      const key = of.drawing.keyOf(of.page), id = of.drawing.pictureId(of.page), { width, height } = pictureSize(of.width(aspect), aspect, density);
      if (!id || width < 2 || this.failed.has(`${id}@${width}x${height}`) || this.hands.isReady(id, width, height)) return;
      const got = await this.hands.ready(key, id, width, height, aspect);
      if (!got) return;
      if (got.span) of.drawing.spanIs(of.page, id, got.span);
      if (got.small) {
        // (edited or printed another way meanwhile: its name is another's now)
        if (this.over || of.drawing.pictureId(of.page) !== id) got.small.close(); else this.hands.holdSmall(id, [`${width}x${height}`], got.small);
        return;
      }
      if (got.refused) { this.failed.add(`${id}@${width}x${height}`); return; }
      if (got.aspect === undefined) return;
      aspect = this.aspect = got.aspect;
    }
  }
}
