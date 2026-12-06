// Reading a piece again and deleting it: the two things done to a piece as a
// whole, from the Upload list and from Review alike.
import type { Api } from "./api";
import type { Job } from "./progress";
import type { Piece } from "./types";

/** A piece already waiting or being read is not queued twice (the server says 409). */
export function canRescan(piece: Piece): boolean {
  return piece.job?.state !== "queued" && piece.job?.state !== "running";
}

export function deleteQuestion(piece: Piece): string {
  const n = piece.versions.length;
  const what = n ? `, its original and ${n === 1 ? "its reading" : `the ${n} versions of its reading`}` : " and its original";
  return `Delete “${piece.title}”${what}? This cannot be undone.`;
}

/** `thorough`: the second engine reads it too, which takes about three times as long. */
export async function rescan(api: Api, pieceId: string, thorough = false): Promise<Job> {
  return (await api.post<{ job: Job }>(`/api/pieces/${pieceId}/rescan`, thorough ? { thorough } : undefined)).job;
}

export async function removePiece(api: Api, pieceId: string): Promise<void> {
  await api.del(`/api/pieces/${pieceId}`);
}
