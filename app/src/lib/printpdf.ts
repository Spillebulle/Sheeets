// A piece as a PDF, as Play shows it (the owner, 2026-12-20: "I want the PDF
// export to look as close to what I see in the app in play mode as
// possible").  The device says everything only it knows: the print string
// its pages are asked with (`printOf`, the player's settings in force for
// the piece), which layers of markings are hidden here, and the markings
// themselves, drawn by Play's own painting code (`marksSvg`).  The server
// (`POST /api/pieces/<id>/print`, `printing.py`) puts the pages, the paper
// and the markings together.
import type { Api } from "./api";
import type { Maps } from "./barlinks";
import { markingsKept } from "./markstore";
import { laidOut, type Marking, type PageIndex, type View } from "./marks";
import { marksSvg } from "./marksvg";
import { loadPrefs } from "./prefstore";
import { inForce, ownSheet, placeOf, printOf, type AllPrefs } from "./prefs";
import { loadBookmark, type Paper } from "./viewer";

/** Play's overlay's units across a page. */
const K = 1000;

export type PrintAsk = {
  /** The reading or the original, as Play shows the piece. */
  surface: "score" | "scan";
  /** White, for printing, or the paper Play is set to for the piece. */
  paper: "white" | "play";
  /** The place Play has for a page (only a page "as the window" depends on it). */
  place?: { width: number; height: number };
  prefs?: AllPrefs;
  /** The set list Play has the piece in: its settings are in force there. */
  setlist?: string | null;
};

/** The paper Play shows a piece on. */
export function playPaper(all: AllPrefs | null, piece: string, setlist: string | null = null): Paper {
  return all ? inForce(all, setlist, piece).values.paper : "white";
}

/** What the server is asked to print, from the settings in force, the
 *  markings and the layers hidden.  `index` is the reading's pages as the
 *  print string has them (not needed for the original). */
export function printBody(o: {
  all: AllPrefs; piece: string; version: string | null; ask: PrintAsk; markings: Iterable<Marking>;
  maps: Maps; hidden: string[]; index: PageIndex | null; print: string; fonts: { ui: string };
}) {
  const values = inForce(o.all, o.ask.setlist ?? null, o.piece).values;
  const paper: Paper = o.ask.paper === "play" ? values.paper : "white";
  const view: View | null = o.ask.surface === "scan" ? { surface: "scan" }
    : o.index && o.version ? { surface: "score", version: o.version, index: o.index, maps: o.maps } : null;
  const seen = [...o.markings].filter((m) => !o.hidden.includes(m.layer));
  const marks: Record<string, string> = {}, under: Record<string, string> = {};
  if (view) {
    for (const [page, items] of laidOut(seen, view).pages) {
      const drawn = marksSvg(items, { K, paper, fonts: o.fonts });
      if (drawn.over) marks[String(page)] = drawn.over;
      if (drawn.under) under[String(page)] = drawn.under;
    }
  }
  return { version: o.version ?? undefined, surface: o.ask.surface, print: o.print, paper, marks, under, k: K };
}

/** The print string Play asks a piece's pages with on this device. */
export function playPrint(all: AllPrefs, piece: string, place: { width: number; height: number }, setlist: string | null = null): string {
  const values = inForce(all, setlist, piece).values;
  return printOf(values, placeOf(values, place.width, place.height), ownSheet());
}

/** The piece as a PDF, as Play shows it. */
export async function printPiece(api: Api, piece: { id: string }, version: string | null, ask: PrintAsk): Promise<Blob> {
  const all = ask.prefs ?? await loadPrefs(api);
  const place = ask.place && ask.place.width > 0 ? ask.place : { width: window.innerWidth, height: window.innerHeight };
  const print = playPrint(all, piece.id, place, ask.setlist ?? null);
  const marks = await markingsKept(api, piece.id, version);
  const index = ask.surface === "score" && version ? await api.get<PageIndex>(`/api/versions/${version}/view/${print}`) : null;
  const ui = getComputedStyle(document.documentElement).getPropertyValue("--font-ui").trim() || "sans-serif";
  const body = printBody({ all, piece: piece.id, version, ask, markings: marks.live.values(), maps: marks.mapsTo(version ?? ""),
    hidden: loadBookmark(piece.id)?.hidden ?? [], index, print, fonts: { ui } });
  const response = await api.request("POST", `/api/pieces/${piece.id}/print`, body);
  return response.blob();
}
