import type { Job } from "./progress";
import type { Doubt } from "./doubts";

export type Piece = {
  id: string; title: string; created: number; current_version_id: string | null;
  uploads: { position: number; filename: string; media_type: string }[];
  versions: { id: string; created: number; parent_id: string | null }[];
  job: Job | null;
  scan_pages?: number;
};

export type Version = {
  id: string; piece_id: string; parent_id: string | null; created: number;
  provenance: Record<string, string | number>; doubts: Doubt[]; has_preview: boolean;
  warnings: string[]; readings: { bars_compared?: number; bars_agreed?: number; bars_unchecked?: number };
};
