// The page a piece opens on, known before the piece is opened, so that the
// press itself shows it (the owner, 2027-01-01: "When I click on one I want it
// to open as fast as possible").
//
// Opening is half a second and more on the tablet however each step of it is
// trimmed: the screen is made, the piece's row and its first page are read, the
// stand is built, the picture is made.  So it is the other way round: what the
// first page is made of is worked out in quiet moments for the pieces on the
// screen (`plan`), its finished picture is taken from the device as the finger
// lands, and the press lays it over everything in the next frame
// (`firstcover.svelte.ts`), while the piece's screen is built under it.
//
// What is shown is THE page or nothing: this version, this print, this way up,
// every marking that is on it.  Where anything of that is not known for certain
// there is no plan, and the piece opens as it did.
import { printAddress } from "../desk";
import type { Markings } from "../markstore";
import { laidOut, untold, type PageIndex, type Placed, type ScoreView } from "../marks";
import { indexPath, pictureCoarse, pictureSize } from "../pages";
import { inForce, placeOf, printOf, standSize, surroundOf, viewOf, type AllPrefs, type Prefs } from "../prefs";
import { leaves, leafOf, screens, type Bookmark } from "../viewer";
import type { Op } from "../editor";
import { pageKey, type KeptStore } from "./kept";
import { spots, type Boxes } from "./stack";

export type Size = { width: number; height: number };
/** A page of the plan: which drawing it is (`KeptStore.idOf`), where it stands and how large its picture is. */
export type PlannedPage = { page: number; id: string; left: number; top: number; width: number; height: number; aspect: number; picture: Size };
export type Plan = { piece: string; version: string; room: Size; paper: Prefs["paper"]; surround: string | null; pages: PlannedPage[];
  /** What its markings are placed by; null where it has none. */
  view: ScoreView | null; hidden: string[];
  /** What it was worked out from besides the version: another now, and it is not used (`stampOf`). */
  stamp: string;
  /** It is still THE page: nothing it was worked out from has been written anew.  Told at once, nothing is read. */
  still(): boolean };
/** What an address opens: a piece by itself, or an entry of a set list. */
export type Target = { piece: string; setlist?: string; cards?: boolean };

export type Deps = {
  /** An answer the device's copy has and can vouch for (`way.kept`). */
  read<T>(path: string): Promise<T | null>;
  /** What is kept of it this moment, another each time it is written (`way.stands`). */
  stands(path: string): object | null;
  /** The settings, the bookmark and the unsent edits of a piece as they are written down. */
  said(piece: string): string;
  prefs(): AllPrefs | null;
  bookmark(piece: string): Bookmark | null;
  /** Edits not sent yet: the page is drawn with them. */
  edits(piece: string): { on: string; ops: Op[] } | null;
  kept(): Promise<Pick<KeptStore, "has" | "idOf" | "spanOf">>;
  marks(piece: string): Markings;
  glances(ids: string[]): Promise<{ page: string; aspect: number; sizes: string[]; staves?: Boxes | null }[]>;
  /** The room the stand will have, once the screen is its own. */
  room(): Size;
  density(): number;
};

/** What a plan hangs on that can be read without waiting. */
export function stampOf(d: Deps, t: Target): string {
  const room = d.room();
  return [d.said(t.piece), room.width, room.height, d.density()].join();
}

/** Near enough to be the same staff: a thousandth of the page's width is a pixel. */
const NEAR = 0.002;
/** A page's staves as the server lists them, where they are those of the picture, staff for staff. */
function sameStaves(index: PageIndex, page: number, staves: Boxes): boolean {
  const order = (a: number[], b: number[]) => a[1] - b[1] || a[2] - b[2] || a[3] - b[3];
  const listed = index.boxes.filter((b) => b[0] === page).sort(order), drawn = [...staves.boxes].sort(order);
  return listed.length === drawn.length && listed.every((b, k) => b[1] === drawn[k][1] && b[2] === drawn[k][2] && [3, 4, 5, 6].every((i) => Math.abs(b[i] - drawn[k][i]) < NEAR));
}

export async function plan(d: Deps, t: Target): Promise<Plan | null> {
  const stamp = stampOf(d, t), prefs = d.prefs(), edits = d.edits(t.piece);
  // (a page with edits on it is another drawing, whose bars only the editor can name)
  if (!prefs || edits?.ops.length) return null;
  const rowPath = `/api/pieces/${t.piece}`, rowStands = d.stands(rowPath);
  if (!rowStands) return null;
  const row = await d.read<{ current_version_id: string | null }>(rowPath), version = row?.current_version_id;
  if (!version || (edits && edits.on !== version)) return null;
  const values = inForce(prefs, t.setlist ?? null, t.piece).values, mark = d.bookmark(t.piece);
  const surface = values.surface === "last" ? mark?.surface ?? "score" : values.surface;
  if (surface !== "score") return null;
  const room = d.room(), two = values.two && room.width > room.height && values.fit === "page";
  if (t.setlist && two) return null;                // (beside it may stand another piece's card)
  const print = printOf(values, placeOf(values, room.width, room.height)), address = printAddress(viewOf(print)), store = await d.kept();
  const listing = indexPath(version, print), listingStands = d.stands(listing), index = await d.read<PageIndex>(listing);
  let page = !t.setlist && mark?.surface === "score" ? mark.page : 1;
  // The bar the player was at says the page, as it does when the piece opens (`Entries.open`).
  if (!t.setlist && mark?.surface === "score" && mark.bar !== null) {
    // (no index: the bars the page kept says it holds, `first-end`)
    const on = index?.boxes.filter((b) => b[1] <= mark.bar!).reduce<PageIndex["boxes"][number] | null>((a, b) => (!a || b[1] > a[1] ? b : a), null);
    const held = index ? null : /^(\d+)-(\d+)$/.exec(store.spanOf(pageKey(version, address, page)) ?? "");
    if (index ? on?.[0] !== page : !held || mark.bar < +held[1] || mark.bar >= +held[2]) return null;
  }
  if (two && !index) return null;
  const all = leaves([Math.max(page, index?.pages ?? page)]), list = screens(all, two, values.step === "one"), at = leafOf(all, 0, page);
  const shown = list.find((s) => s.includes(at))!, pages = shown.map((l) => (all[l] as { page: number }).page);
  const ids = pages.map((p) => { const key = pageKey(version, address, p); return store.has(key) ? store.idOf(key) : null; });
  if (ids.some((id) => !id)) return null;
  const seen = await d.glances(ids as string[]), sizes = new Map<number, Size>(), glances = ids.map((id) => seen.find((g) => g.page === id));
  for (const [k, g] of glances.entries()) { if (!g) return null; sizes.set(shown[k], standSize(values, g.aspect, room, two, shown.length)); }
  const placed = spots("stand", shown.map((leaf) => ({ ...all[leaf], leaf, screen: 0 })), shown, sizes, room, null);
  const out: PlannedPage[] = [];
  for (const [k, g] of glances.entries()) {
    const { left, top, width, height } = placed[k], picture = pictureSize(width, g!.aspect, d.density());
    if (width < 2 || pictureCoarse(width, width * g!.aspect, d.density()) || !g!.sizes.includes(`${picture.width}x${picture.height}`)) return null;
    out.push({ page: pages[k], id: ids[k]!, left, top, width, height, aspect: g!.aspect, picture });
  }
  const marks = d.marks(t.piece);
  await marks.recalled();
  if (!marks.known) return null;
  let view: ScoreView | null = null;
  // (asked of every piece: one may be put on it before the press)
  if (index) {
    const glanced = glances.map((g, k) => ({ page: pages[k], staves: g!.staves }));
    if (glanced.every((g) => g.staves && sameStaves(index, g.page, g.staves))) {
      // Placed by the very staves of the picture, as the stand places them.
      const own = new Set(pages), boxes = [...index.boxes.filter((b) => !own.has(b[0])),
        ...glanced.flatMap((g) => g.staves!.boxes.map((b) => [g.page, b[1], b[2], b[3], b[4], b[5], b[6]] as PageIndex["boxes"][number]))].sort((a, b) => a[0] - b[0]);
      view = { surface: "score", version, index: { ...index, width: 1, height: out[0].aspect, unit: glanced[0].staves!.unit, boxes, numbers: [] }, maps: {} };
    }
  }
  const made: Plan = { piece: t.piece, version, room, paper: values.paper, surround: surroundOf(values), pages: out, view, hidden: (t.setlist ? d.bookmark(t.piece) : mark)?.hidden ?? [], stamp,
    still: () => d.stands(rowPath) === rowStands && d.stands(listing) === listingStands && stampOf(d, t) === stamp && pages.every((p, k) => store.idOf(pageKey(version, address, p)) === ids[k]) };
  return itemsOf(made, marks) ? made : null;
}

/** What is written on each page of a plan just now, those not sent yet too; null where that cannot be told for certain. */
export function itemsOf(p: Plan, marks: Markings): Placed[][] | null {
  if (!marks.known || marks.loose.length) return null;
  const on = [...marks.live.values()].filter((m) => m.anchor.surface === "score" && !p.hidden.includes(m.layer));
  if (!on.length) return p.pages.map(() => []);
  if (!p.view || !marks.knows(p.version)) return null;
  const view = { ...p.view, maps: marks.mapsTo(p.version) };
  if (marks.unsure(p.version) && on.some((m) => untold(view, m.anchor))) return null;
  const { pages } = laidOut(on, view);
  return p.pages.map(({ page }) => pages.get(page) ?? []);
}

/** The piece or set list an address opens in Play, null for any other. */
export function targetOf(hash: string): { piece: string } | { setlist: string; entry: number } | null {
  const one = /^#\/piece\/([^/]+)\/play$/.exec(hash), list = /^#\/play\/([^/]+)(?:\/(\d+))?$/.exec(hash);
  return one ? { piece: decodeURIComponent(one[1]) } : list ? { setlist: decodeURIComponent(list[1]), entry: Number(list[2] ?? 0) } : null;
}
