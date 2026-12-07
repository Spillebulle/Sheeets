// The pictures of pages, fetched once and kept for as long as the tab lives.
//
// A page already fetched is turned to with no network at all: that is what
// keeps a piece playable when the connection drops in the middle of it.  The
// viewer fetches the pages either side of the one shown first, then the rest
// of what is being played while nothing else is happening.
import type { Api } from "./api";

export type Picture = { image: HTMLImageElement; aspect: number };
/** A stroke while it is being drawn, in the overlay's own units. */
export type Live = { d: string; fill: boolean; colour: string; width: number; highlighter: boolean };
/** The marking picked on a page: the box round it and what it can be taken by. */
export type Picked = { rect: { x0: number; y0: number; x1: number; y1: number }; handles: { x: number; y: number; kind: string }[] };

const held = new Map<string, Promise<Picture>>();
const ready = new Map<string, Picture>();

/** A page's picture, from the server the first time and from memory after. */
export function picture(api: Api, path: string): Promise<Picture> {
  let found = held.get(path);
  if (!found) {
    found = load(api, path);
    held.set(path, found);
    // A fetch that failed is tried again the next time the page is wanted.
    const mine = found;
    found.then((p) => {
      // Forgotten while it was on its way: nothing keeps it.
      if (held.get(path) === mine) ready.set(path, p); else URL.revokeObjectURL(p.image.src);
    }, () => { if (held.get(path) === mine) held.delete(path); });
  }
  return found;
}

/** The picture if it is already here, without waiting. */
export function pictureNow(path: string): Picture | null {
  return ready.get(path) ?? null;
}

/** Everything this tab holds of the pages and the pieces, for a measured cold
 *  open (`measure.svelte.ts`): the next open asks the server again.  The
 *  pictures' addresses are given back, so that each cold open does not keep
 *  the last one's pictures alive; it is called with no piece on the screen. */
export function forgetPages(): void {
  for (const p of ready.values()) URL.revokeObjectURL(p.image.src);
  held.clear(); ready.clear(); answers.clear(); coming.clear();
}

async function load(api: Api, path: string): Promise<Picture> {
  const response = await api.request("GET", path);
  const url = URL.createObjectURL(await response.blob());
  const image = new Image();
  image.decoding = "async";
  image.src = url;
  // The address is kept for as long as the picture is: an SVG is drawn again
  // from it whenever the page changes size.
  await image.decode();
  if (!image.naturalWidth) throw new Error("This page could not be drawn.");
  return { image, aspect: image.naturalHeight / image.naturalWidth };
}

/** How wide to ask for a scan page: enough for this screen's longer side at
 *  its pixel density, in steps so that two devices alike share a cache. */
export function scanWidth(longSide: number, density: number): number {
  const wanted = Math.ceil((longSide * Math.min(density || 1, 2)) / 400) * 400;
  return Math.max(1200, Math.min(2400, wanted));
}

export function scanPath(piece: string, page: number, width: number): string {
  return `/api/pieces/${piece}/scan/${page}.png?width=${width}`;
}

/** Where the pages of a print are listed: how many, and where every bar is. */
export function indexPath(version: string, print: string): string {
  const [profile, query] = print.split("?");
  return `/api/versions/${version}/view/${profile}${query ? `?${query}` : ""}`;
}

/** The most pixels a page's canvas is given (about 36 MB). */
export const CANVAS_CEILING = 9_000_000;

/** The size of a page's canvas in device pixels: the page's size on screen
 *  times the screen's density, held under a ceiling so that a page as wide
 *  as a large screen does not take a hundred megabytes. */
export function canvasSize(width: number, height: number, density: number, ceiling = CANVAS_CEILING): { width: number; height: number } {
  let k = Math.max(1, Math.min(density || 1, 3));
  if (width * height * k * k > ceiling) k = Math.sqrt(ceiling / (width * height));
  return { width: Math.max(1, Math.round(width * k)), height: Math.max(1, Math.round(height * k)) };
}

/** A page this size would be coarser as a picture than the screen shows it:
 *  `canvasSize`'s ceiling holds it under the screen's density, and the
 *  browser stretches it, soft.  A page fit to the width of a large or
 *  high-density screen (2560 x 1440 at 100 %: 2,375 pixels across shown in
 *  2,536; at 150 %, 2,375 in 2,526).  Such a page is laid out instead, which
 *  is sharp at any size.  (Over 3 times the density is never asked for: not
 *  coarse.) */
export function pictureCoarse(width: number, height: number, density: number, ceiling = CANVAS_CEILING): boolean {
  const k = Math.max(1, Math.min(density || 1, 3));
  return width * height * k * k > ceiling;
}

const answers = new Map<string, unknown>();
const coming = new Map<string, Promise<unknown>>();

/** Ask for something now that `remembered` will be asked for in a moment, so
 *  that a piece is not opened one question after another. */
export function ahead<T>(api: Api, path: string): Promise<T> {
  const asked = api.get<T>(path, true);
  coming.set(path, asked);
  const done = () => setTimeout(() => { if (coming.get(path) === asked) coming.delete(path); }, 2000);
  asked.then(done, done);
  return asked;
}

/** A GET whose last good answer is kept: asked of the server every time, and
 *  answered from memory when the server cannot be reached.  For what a piece
 *  being played is made of (the piece, its pages' index, the set list), so
 *  that going back into it with no network still works in this tab. */
export async function remembered<T>(api: Api, path: string): Promise<T> {
  try {
    const asked = coming.get(path) as Promise<T> | undefined;
    coming.delete(path);
    const answer = await (asked ?? api.get<T>(path, true));
    answers.set(path, answer);
    return answer;
  } catch (error) {
    if ((error as { status?: number }).status === 0 && answers.has(path)) return answers.get(path) as T;
    throw error;
  }
}

/** The width of a scan beside the reading: one bar cut out of it is still
 *  sharp.  The server has this one ready (`SCAN_WIDTH` in server/app.py). */
export const SCAN_WIDTH = 2200;

/** The scan of one piece, page by page, kept while its screen is open and
 *  fetched a page ahead of the one shown. */
export class Scans {
  private urls = new Map<number, Promise<string>>();
  constructor(private api: Api, private piece: string, private count: number) {}

  private fetch(page: number): Promise<string> {
    let found = this.urls.get(page);
    if (!found) {
      found = this.api.blobUrl(scanPath(this.piece, page, SCAN_WIDTH));
      this.urls.set(page, found);
      found.catch(() => this.urls.delete(page));
    }
    return found;
  }

  async page(page: number): Promise<string> {
    const url = await this.fetch(page);
    for (const near of [page + 1, page - 1]) if (near >= 1 && near <= this.count) this.fetch(near).catch(() => {});
    return url;
  }

  close(): void {
    for (const url of this.urls.values()) url.then((u) => URL.revokeObjectURL(u), () => {});
    this.urls.clear();
  }
}
