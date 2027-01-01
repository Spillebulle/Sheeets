import type { Job } from "./progress";
import type { Doubt } from "./doubts";
import type { FrontMatter, Movement } from "./details";

export type Piece = {
  id: string; title: string; created: number; current_version_id: string | null;
  uploads: { position: number; filename: string; media_type: string }[];
  versions: { id: string; created: number; parent_id: string | null }[];
  job: Job | null;
  scan_pages?: number;
  origin?: "written" | "part" | "import";      // for a piece with no scan
  unsent?: boolean;        // uploaded with no network: it is on this device only
  markings?: number;       // the markings drawn on it now (a copy asks whether they go too)
  measuring?: boolean;     // made by the measuring run for itself: not listed
  // The piece's details (lib/details.ts).  `read` is what the page was read
  // as saying, by the file's names for the fields (and `instrument` for the
  // instruments the part's heading lists); `edited` the fields a person has
  // set, which no later reading overwrites.  `part` is the part's name
  // ("Percussion 2"), `instrument` the player's instruments.
  subtitle?: string; composer?: string; arranger?: string; lyricist?: string; part?: string; instrument?: string;
  movements?: Movement[];
  read?: Record<string, string>;
  edited?: string[];
};

export type Version = {
  id: string; piece_id: string; parent_id: string | null; created: number;
  provenance: Record<string, string | number>; doubts: Doubt[]; has_preview: boolean;
  front_matter?: FrontMatter | null;
  /** Of a piece of several printed parts, each one's parts of the file and its pages of the original: [page, first bar, bars] (`piece/printed.ts`). */
  printed?: { parts: string[]; pages: [number, number, number][] }[];
  warnings: string[]; readings: { bars_compared?: number; bars_agreed?: number; bars_unchecked?: number };
};
