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

/** The modes a piece offers: one not read yet is only played, and Check needs
 *  the original to check against. */
export function modesFor(piece: Has): Mode[] {
  if (!piece.current_version_id) return ["play"];
  return (piece.scan_pages ?? 0) > 0 ? ["play", "edit", "check"] : ["play", "edit"];
}

/** The mode to show when `wanted` is asked for: that, or Play where the piece does not offer it. */
export function settledMode(wanted: Mode, piece: Has): Mode {
  return modesFor(piece).includes(wanted) ? wanted : "play";
}
