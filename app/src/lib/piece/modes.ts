import type { Piece } from "../types";
import type { Mode } from "./route";

export const MODE_NAMES: Record<Mode, string> = { play: "Play", edit: "Edit", check: "Check" };

const BY_DIGIT: Record<string, Mode> = { "1": "play", "2": "edit", "3": "check" };

/** Alt+1, Alt+2, Alt+3.  Any other modifier, or any other key, is not a mode. */
export function modeKey(e: Pick<KeyboardEvent, "key" | "altKey" | "ctrlKey" | "metaKey" | "shiftKey">): Mode | null {
  if (!e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return null;
  return BY_DIGIT[e.key] ?? null;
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
