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
export type Near = { drawing: Pick<Drawing, "bring" | "now" | "keyOf" | "onDevice" | "isFresh">; page: number;
  /** Its width on the stand, from its shape. */
  width: (aspect: number) => number };
export type Plan = { near: { of: Near; picture: boolean }[]; far: Near[]; density: number };
export type Hands = {
  has(svg: string, width: number, height: number): boolean;
  make(svg: string, width: number, height: number): Promise<Bitmap | null> | null;
  hold(svg: string, width: number, height: number, bitmap: Bitmap): void;
  drop(bitmap: Bitmap): void;
  ready(key: string, width: number, height: number, aspect: number): Promise<{ kept: boolean; small: Bitmap | null; aspect?: number; refused?: boolean } | null> | null;
  isReady(key: string, width: number, height: number): boolean;
  holdSmall(key: string, width: number, height: number, small: Bitmap): void;
  /** How long nothing has been pressed. */
  still(): number;
  wait(ms: number): Promise<void>;
};
/** How long nothing has been pressed before a far page is got ready. */
export const STILL = 400;

export class Nearby {
  private turn = 0;
  private over = false;
  private aspect = 1.414;
  private failed = new Set<string>();        // pages the worker would not draw
  constructor(private hands: Hands) {}

  stop(): void { this.over = true; this.turn++; }

  /** The stand is somewhere: what was being got ready for where it was is left. */
  async look(plan: Plan): Promise<void> {
    const mine = ++this.turn, gone = () => this.over || mine !== this.turn;
    // The drawings of all of them asked at once: those not on the device come from the server together.
    const here = plan.near.map(({ of }) => of.drawing.bring(of.page).catch(() => {}));
    // Their pictures in order, two at a time, so that the page a press comes to waits behind two at most.
    let next = 0;
    const pictures = async () => {
      while (!gone() && next < plan.near.length) {
        const k = next++, { of, picture } = plan.near[k];
        if (!picture) continue;
        await here[k];
        if (!gone()) await this.picture(of, plan.density).catch(() => {});
      }
    };
    await Promise.all([pictures(), pictures(), ...here]);
    for (const of of plan.far) {
      while (!gone()) { const left = STILL - this.hands.still(); if (left <= 0) break; await this.hands.wait(left + 10); }
      if (gone()) return;
      await this.keep(of, plan.density);
    }
  }

  private async picture(of: Near, density: number): Promise<void> {
    const svg = of.drawing.isFresh(of.page) ? of.drawing.now(of.page)?.svg : undefined;
    if (!svg) return;
    const aspect = aspectOf(svg) ?? 1.414, { width, height } = pictureSize(of.width(aspect), aspect, density);
    this.aspect = aspect;
    if (width < 2 || this.hands.has(svg, width, height)) return;
    const bitmap = await this.hands.make(svg, width, height);
    if (!bitmap) return;
    if (this.over) this.hands.drop(bitmap); else this.hands.hold(svg, width, height, bitmap);
  }

  private async keep(of: Near, density: number): Promise<void> {
    // (most pages of a piece are of one shape; one that is not says so and is asked again)
    for (let aspect = this.aspect, k = 0; k < 2; k++) {
      const key = of.drawing.keyOf(of.page), { width, height } = pictureSize(of.width(aspect), aspect, density), name = `${key}@${width}x${height}`;
      if (width < 2 || this.failed.has(name) || !of.drawing.onDevice(of.page) || this.hands.isReady(key, width, height)) return;
      const got = await this.hands.ready(key, width, height, aspect);
      if (!got) return;
      if (got.small) {
        // (edited or printed another way meanwhile: its name is another's now)
        if (this.over || of.drawing.keyOf(of.page) !== key) got.small.close(); else this.hands.holdSmall(key, width, height, got.small);
        return;
      }
      if (got.refused) { this.failed.add(name); return; }
      if (got.aspect === undefined) return;
      aspect = this.aspect = got.aspect;
    }
  }
}
