import type { Piece } from "../types";
import type { Mode } from "./route";

export const MODE_NAMES: Record<Mode, string> = { play: "Play", edit: "Edit", check: "Check" };

const BY_DIGIT: Record<string, Mode> = { "1": "play", "2": "edit", "3": "check" };

type Keyed = Pick<KeyboardEvent, "key" | "altKey" | "ctrlKey" | "metaKey" | "shiftKey"> & { code?: string };

/** The mode a key asks for.  Alt+Shift+1, 2, 3 everywhere; Alt+1, 2, 3 too
 *  outside Edit, where Alt+number is a tuplet (Alt+3 a triplet, Alt+1 plain).
 *  Shift changes the key's character, so with Shift the key's place is read. */
export function modeKey(e: Keyed, inEdit = false): Mode | null {
  if (!e.altKey || e.ctrlKey || e.metaKey) return null;
  if (e.shiftKey) return BY_DIGIT[(e.code ?? "").replace(/^Digit/, "")] ?? null;
  return inEdit ? null : BY_DIGIT[e.key] ?? null;
}

/** What the mode buttons say the key is, in the mode shown. */
export function modeKeyName(to: Mode, shown: Mode): string {
  const digit = Object.keys(BY_DIGIT).find((k) => BY_DIGIT[k] === to)!;
  return shown === "edit" ? `Alt+Shift+${digit}` : `Alt+${digit}`;
}

type Has = Pick<Piece, "scan_pages" | "current_version_id">;
/** What is on the stand: a piece, or in a set list the card before one. */
export type OnStand = Has | { card: true };

/** The modes a piece offers: one not read yet is only played, and Check needs
 *  the original to check against.  A set list's card is only played. */
export function modesFor(entry: OnStand): Mode[] {
  if ("card" in entry) return ["play"];
  if (!entry.current_version_id) return ["play"];
  return (entry.scan_pages ?? 0) > 0 ? ["play", "edit", "check"] : ["play", "edit"];
}

/** The mode to show when `wanted` is asked for: that, or Play where what is on the stand does not offer it. */
export function settledMode(wanted: Mode, entry: OnStand): Mode {
  return modesFor(entry).includes(wanted) ? wanted : "play";
}
