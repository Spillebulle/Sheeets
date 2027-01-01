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
//         the picture as runs (0.2 MB), in the worker's memory and on the
//         device.  Those the device has are read as the piece opens; those it
//         has not are made while nothing is pressed, once each: nothing runs
//         when all are ready.
//
// A page is got ready by its name on the device (version, edits, print, page)
// and its picture kept by the drawing's own text (`picshelf.ts`).
import { pictureSize } from "../pages";
import { aspectOf, type Boxes } from "./stack";
import type { Drawing } from "./drawing.svelte";

type Bitmap = ImageBitmap;
export type Near = { drawing: Pick<Drawing, "bring" | "now" | "keyOf" | "onDevice" | "isFresh" | "pictureId" | "spanIs"> & Partial<Pick<Drawing, "stavesAre">>; page: number;
  /** Its width on the stand, from its shape. */
  width: (aspect: number) => number };
/** `by`: how many screens on it is, the way the pages are turned; 0 the one shown. */
export type Plan = { near: { of: Near; picture: boolean; by?: number }[]; far: Near[]; density: number;
  /** How many of the near ones are on the stand already, or a turn away: the first. */
  shown: number;
  /** Pages are being flicked by: a page with no picture is drawn by the worker alone, from the device. */
  quick?: boolean;
  /** And how long there is between two turns, ms. */
  gap?: number };
/** What a page's pictures are held under: what the device calls its drawing,
 *  or, of a page the device has not (an edit not saved yet), the drawing. */
export const nameOf = (id: string | null, svg: string): string => (id ? `#${id}` : svg);
export type Hands = {
  has(name: string, width: number, height: number): boolean;
  make(svg: string, width: number, height: number): Promise<Bitmap | null> | null;
  /** A finished picture kept on the device, found by its name alone. */
  whole(id: string, width: number, height: number): Promise<{ bitmap: Bitmap; span: string; staves?: Boxes | null } | null>;
  hold(name: string, width: number, height: number, bitmap: Bitmap): void;
  drop(bitmap: Bitmap): void;
  ready(key: string, id: string, width: number, height: number, aspect: number, how?: "now"): Promise<{ kept: boolean; bitmap: Bitmap | null; aspect?: number; span?: string; staves?: Boxes | null; refused?: boolean } | null> | null;
  /** What the device knows of the pages of these names, those it has pictures of. */
  glances(ids: string[]): Promise<{ page: string; aspect: number; span: string; sizes: string[]; staves?: Boxes | null }[]>;
  /** Finished pictures taken into the worker's memory, in this order. */
  load(pages: { page: string; size: string }[]): Promise<void>;
  /** Nothing pressed for long and every page ready: only these pictures are held whole.  True where the worker's memory went too. */
  rest(names: ReadonlySet<string>): boolean;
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
/** Pages asked about at a time: the first of them are here soon. */
const TOGETHER = 12;

export class Nearby {
  private turn = 0;
  private over = false;
  private aspect = 1.414;
  private failed = new Set<string>();        // pages the worker would not draw
  private drawing: Promise<boolean> | null = null;
  private took = 150;                        // how long a page takes to be drawn, ms
  private told = new Set<string>();          // and answered: nothing more is asked of one it has not at this size
  private asked = new Set<string>();         // pages the device was asked about
  private sizes = new Map<string, Set<string>>();        // and the sizes each is kept in, those in the worker's memory
  constructor(private hands: Hands) {}

  stop(): void { this.over = true; this.turn++; }

  /** The stand is somewhere: what was being got ready for where it was is left. */
  async look(plan: Plan): Promise<void> {
    const mine = ++this.turn, gone = () => this.over || mine !== this.turn, began = this.hands.now();
    void this.glances(plan);
    const steps = plan.near.map((n, k) => n.by ?? k);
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
    for (const { of, picture } of plan.near) if (picture) this.nameIt(of, plan.density);
    // None made before, the drawing on the device: drawn by the worker alone, one after another.  While they are flicked
    // by, first the one that will be shown when it is done: a page takes the tablet 170 ms, and begun with the page
    // shown, or with the next at eight turns a second, each came as it was being left (2026-12-24).
    const left = missing.filter((k) => plan.near[k].of.drawing.pictureId(plan.near[k].of.page));
    while (left.length) {
      // (one at a time whatever look asked for it, and which one is next chosen as it can begin: with one more asked
      // for at every turn, 170 ms each and a turn every 128, they waited behind each other and all came late)
      while (this.drawing) { await this.drawing; if (gone()) return; }
      const gap = plan.gap ?? Infinity, on = plan.quick && this.hands.still() < gap * 1.5 ? Math.max(1, Math.ceil(this.took / gap)) : 0;
      const late = (k: number) => (steps[k] >= on ? steps[k] : steps[k] < 0 ? 200 - steps[k] : 100 + steps[k]);
      left.sort((a, b) => late(a) - late(b));
      const k = left.shift()!, began = this.hands.now();
      const going = this.keep(plan.near[k].of, plan.density, "now").catch(() => false);
      this.drawing = going;
      const made = await going;
      if (this.drawing === going) this.drawing = null;
      if (made) { this.took = this.took * 0.7 + (this.hands.now() - began) * 0.3; missing.splice(missing.indexOf(k), 1); }
      if (gone()) return;
    }
    // (a page whose picture has to be drawn is asked for at once, and its picture made)
    const drawn = plan.quick || !missing.length ? null : Promise.all(missing.sort((a, b) => a - b).slice(0, 2).map((k) => plan.near[k].of.drawing.bring(plan.near[k].of.page).catch(() => {})));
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
    const emptied = this.hands.rest(new Set(plan.near.slice(0, plan.shown).flatMap(({ of }) => { const svg = of.drawing.now(of.page)?.svg, id = of.drawing.pictureId(of.page); return svg || id ? [nameOf(id, svg ?? ""), svg ?? ""] : []; })));
    if (emptied) await this.load(plan, plan.far.map((of) => of.drawing.pictureId(of.page)));
  }

  /** The pages of the plan the device has pictures of, taken into the worker's
   *  memory: all of them asked for as the piece is opened, before anything of
   *  it has been read. */
  private async glances(plan: Plan): Promise<void> {
    const pages = new Map<string, Near>();
    for (const of of [...plan.near.map((n) => n.of), ...plan.far]) {
      const id = of.drawing.pictureId(of.page);
      if (id && !this.asked.has(id)) { this.asked.add(id); pages.set(id, of); }
    }
    const ids = [...pages.keys()];
    for (let k = 0; k < ids.length && !this.over; k += TOGETHER) {
      const some = ids.slice(k, k + TOGETHER), got = await this.hands.glances(some).catch(() => []);
      for (const id of some) this.told.add(id);
      for (const g of got) {
        const of = pages.get(g.page)!;
        of.drawing.spanIs(of.page, g.page, g.span);
        if (g.staves) of.drawing.stavesAre?.(g.page, g.staves);
        this.aspect = g.aspect;
        this.shapes.set(g.page, g.aspect);
        this.sizes.set(g.page, new Set([...(this.sizes.get(g.page) ?? []), ...g.sizes]));
      }
      await this.load(plan, some);
    }
  }
  /** Each page's own shape, where it is known. */
  private shapes = new Map<string, number>();
  private async load(plan: Plan, ids: (string | null)[]): Promise<void> {
    const wanted: { page: string; size: string }[] = [];
    for (const of of [...plan.near.map((n) => n.of), ...plan.far]) {
      const page = of.drawing.pictureId(of.page), aspect = page ? this.shapes.get(page) : undefined;
      if (!page || aspect === undefined || !ids.includes(page) || wanted.some((w) => w.page === page)) continue;
      const { width, height } = pictureSize(of.width(aspect), aspect, plan.density), size = `${width}x${height}`;
      if (this.sizes.get(page)?.has(size)) wanted.push({ page, size });
    }
    if (wanted.length && !this.over) await this.hands.load(wanted).catch(() => {});
  }

  /** Its finished picture by its name: true where it is held, or none is wanted. */
  private async named(of: Near, density: number): Promise<boolean> {
    const id = of.drawing.pictureId(of.page);
    if (!id) return false;
    const aspect = this.shapes.get(id) ?? this.aspect, { width, height } = pictureSize(of.width(aspect), aspect, density);
    if (width < 2 || this.hands.has(nameOf(id, ""), width, height)) return true;
    // (asked at each turn for every page near, the answers were 100 ms of the tablet in which no page was drawn)
    if (this.told.has(id) && !this.sizes.get(id)?.has(`${width}x${height}`)) return false;
    const got = await this.hands.whole(id, width, height);
    if (!got) return false;
    of.drawing.spanIs(of.page, id, got.span);
    if (got.staves) of.drawing.stavesAre?.(id, got.staves);
    if (this.hands.has(nameOf(id, ""), width, height)) { this.hands.drop(got.bitmap); return true; }   // (another look asked too: `drop` leaves the one held)
    if (this.over || of.drawing.pictureId(of.page) !== id) { this.hands.drop(got.bitmap); return false; }
    this.hands.hold(nameOf(id, ""), width, height, got.bitmap);
    return true;
  }

  /** A picture made from the drawing itself (the page just edited) is held, and the device does not know whose it is: it is
   *  told at once.  Let go again it was had by reading the page anew, and coming back to an edited page after quick turns
   *  showed it 0.1-0.4 s late (the owner's tablet, 2026-12-24). */
  private nameIt(of: Near, density: number): void {
    const id = of.drawing.pictureId(of.page), svg = of.drawing.now(of.page)?.svg, aspect = svg ? aspectOf(svg) : null;
    if (!id || !svg || !aspect || this.naming.has(id) || !of.drawing.onDevice(of.page)) return;
    const { width, height } = pictureSize(of.width(aspect), aspect, density);
    if (width < 2 || !this.told.has(id) || this.sizes.get(id)?.has(`${width}x${height}`) || !(this.hands.has(nameOf(id, ""), width, height) || this.hands.has(svg, width, height))) return;
    this.naming.add(id);
    this.shapes.set(id, aspect);
    void this.keep(of, density).catch(() => {}).finally(() => this.naming.delete(id));
  }
  private naming = new Set<string>();

  private async picture(of: Near, density: number): Promise<void> {
    const svg = of.drawing.isFresh(of.page) ? of.drawing.now(of.page)?.svg : undefined;
    if (!svg) return;
    const aspect = aspectOf(svg) ?? 1.414, { width, height } = pictureSize(of.width(aspect), aspect, density), name = nameOf(of.drawing.pictureId(of.page), svg);
    this.aspect = aspect;
    if (width < 2 || this.hands.has(name, width, height)) return;
    const bitmap = await this.hands.make(svg, width, height);
    if (!bitmap) return;
    if (this.over) this.hands.drop(bitmap); else this.hands.hold(name, width, height, bitmap);
  }

  /** Its picture made and kept, where it is not: whether it is; `how`: "now", and held to be shown. */
  private async keep(of: Near, density: number, how?: "now"): Promise<boolean> {
    const known = of.drawing.pictureId(of.page);
    // (most pages of a piece are of one shape; one that is not says so and is asked again)
    for (let aspect = (known && this.shapes.get(known)) || this.aspect, k = 0; k < 2; k++) {
      const key = of.drawing.keyOf(of.page), id = of.drawing.pictureId(of.page), { width, height } = pictureSize(of.width(aspect), aspect, density), size = `${width}x${height}`;
      if (!id || width < 2 || this.failed.has(`${id}@${size}`) || (how ? this.hands.has(nameOf(id, ""), width, height) : this.sizes.get(id)?.has(size))) return !!id && !this.failed.has(`${id}@${size}`);
      const got = await this.hands.ready(key, id, width, height, aspect, how);
      if (!got) return false;
      if (got.span) of.drawing.spanIs(of.page, id, got.span);
      if (got.staves) of.drawing.stavesAre?.(id, got.staves);
      if (got.kept) {
        this.shapes.set(id, aspect);
        this.sizes.set(id, (this.sizes.get(id) ?? new Set()).add(size));
        // (edited or printed another way meanwhile: its name is another's now)
        if (got.bitmap) { if (this.over || of.drawing.pictureId(of.page) !== id || this.hands.has(nameOf(id, ""), width, height)) this.hands.drop(got.bitmap); else this.hands.hold(nameOf(id, ""), width, height, got.bitmap); }
        return true;
      }
      if (got.refused) { this.failed.add(`${id}@${size}`); return false; }
      if (got.aspect === undefined) return false;
      aspect = this.aspect = got.aspect;
    }
    return false;
  }
}
